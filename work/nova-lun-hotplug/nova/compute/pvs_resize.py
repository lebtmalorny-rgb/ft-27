# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""One admitted extension: host refresh, native resize, exact size receipt."""
import contextlib
import copy

from oslo_concurrency import lockutils
from oslo_utils import units

from nova.compute import device_mutation as mutation
from nova.compute import device_mutation_contract as common
from nova.compute import device_mutation_repository as repository
from nova.compute import storage_contract
from nova.compute import storage_mutation
from nova import exception
from nova import objects

PHASE = 'compute_volume_extended'
PROTOCOLS = ('iscsi', 'fibre_channel', 'nfs', 'rbd')


def source(connection):
    protocol = connection['driver_volume_type']
    data = connection['data']
    if protocol in ('iscsi', 'fibre_channel'):
        return storage_mutation._attachment_source(connection)
    if protocol == 'nfs':
        return dict(
            type='file',
            attributes={
                'file': data['device_path']},
            children=[])
    if protocol == 'rbd':
        hosts, ports = data.get('hosts', []), data.get('ports', [])
        if len(hosts) != len(ports):
            common.conflict()
        return dict(
            type='network', attributes=dict(
                protocol='rbd', name=data['name']), children=[
                dict(
                    tag='host', attributes=dict(
                        name=host, port=str(port))) for host, port in zip(
                    hosts, ports)])
    raise exception.DeviceMutationUnsupported()


def validate_encryption(encryption, connection):
    from os_brick import encryptors
    if not isinstance(encryption, dict):
        common.conflict()
    if not encryption:
        return
    provider = encryption.get('provider')
    provider = encryptors.LEGACY_PROVIDER_CLASS_TO_FORMAT_MAP.get(
        provider, provider)
    if (encryption.get('control_location', '').lower() != 'front-end' or
            provider not in (encryptors.LUKS, encryptors.LUKS2) or
            (provider == encryptors.LUKS2 and
             not connection['data'].get('device_path'))):
        raise exception.DeviceMutationUnsupported()


def validate_intent(record, phase, intent):
    if phase != PHASE:
        common.conflict()
    common.exact(intent, ('binding', 'baseline', 'source', 'requested_bytes',
                          'encryption'))
    binding = intent['binding']
    storage_contract.validate_binding(binding)
    if (
        {k: v for k, v in binding.items() if k != 'volume_size'} !=
        record['request']['binding'] or
        binding['device_type'] not in (None, 'disk') or
        not binding['connection_info'] or
        binding['connection_info']['driver_volume_type'] not in PROTOCOLS or
        intent['source'] != source(binding['connection_info']) or
        intent['requested_bytes'] !=
        record['request']['target_size'] * units.Gi or
        record['request']['target_size'] < (binding['volume_size'] or 0) or
        not isinstance(intent['encryption'], dict)
    ):
        common.conflict()
    validate_encryption(intent['encryption'], binding['connection_info'])
    storage_contract._baseline(record, intent['baseline'], removal=True)


def validate_result(record, phase, result):
    args = record['phases'][phase]['intent']['arguments']
    common.exact(
        result,
        ('binding_hash',
         'baseline_hash',
         'source_hash',
         'target_size',
         'host_bytes',
         'guest_bytes',
         'payload_offset',
         'running',
         'frontend_hash'))
    running = 'live' in args['baseline']['scopes']
    if (
        result['binding_hash'] != common.digest(args['binding']) or
        result['baseline_hash'] != common.digest(args['baseline']) or
        result['source_hash'] != common.digest(args['source']) or
        result['target_size'] != record['request']['target_size'] or
        result['host_bytes'] != args['requested_bytes'] or
        type(result['running']) is not bool or
        result['running'] != running or
        type(result['payload_offset']) is not int or
        not 0 <= result['payload_offset'] < args['requested_bytes'] or
        type(result['guest_bytes']) is not int or
        result['guest_bytes'] !=
        (args['requested_bytes'] - result['payload_offset']) or
        result['frontend_hash'] !=
        common.digest(args['baseline']['snapshot'])
    ):
        common.conflict()
    if not args['encryption'] and result['payload_offset'] != 0:
        common.conflict()


class _ExtendInvocation(mutation._AttachInvocation):
    _phase = PHASE

    def __init__(self, *args):
        super().__init__(*args)
        self._resize_sent = False
        self._size = None

    @property
    def args(self):
        return self.snapshot['phases'][PHASE]['intent']['arguments']

    def resize(self, block, size):
        self.check_native()
        if (
            type(size) is not int or
            not 0 < size <= self.args['requested_bytes']
        ):
            common.conflict()
        with self._lock:
            if self._resize_sent:
                common.conflict()
            self._resize_sent = True
        self._check_block(block)
        self.native_call(block.resize, size)
        if self.capacity(block) != size:
            common.conflict()
        self._size = size

    def _check_block(self, block):
        binding = self.args['binding']
        if block._disk not in (
            binding['device_name'][5:],
            binding['connection_info']['data'].get('device_path'),
        ):
            common.conflict()

    def capacity(self, block):
        self._check_block(block)
        info = self.native_call(block._guest._domain.blockInfo, block._disk, 0)
        if not isinstance(info, (list, tuple)) or len(
                info) != 3 or type(info[0]) is not int:
            common.conflict()
        return info[0]

    def complete(self, result):
        with self._rpc():
            with self._lock:
                self._ready()
                if not self._settled or self._workers:
                    common.conflict()
                record = copy.deepcopy(self._record)
            try:
                current = repository._action(
                    self._context,
                    record['id'],
                    'complete_pvs_extension',
                    expected_revision=record['revision'],
                    owner=self._owner,
                    grant=self._grant,
                    result=result)[0]
            except BaseException:
                self.mark_incomplete()
                raise
            with self._lock:
                self._record = current
            return current


def execute(compute, context, instance, record):
    from os_brick import encryptors
    from nova.virt.libvirt import device_mutation as descriptors
    from nova.virt.libvirt import storage_adapters
    repository.require_storage(context)
    storage_adapters.qualify_extension()
    try:
        topology = dict(objects.InstanceLunTopology.get_by_instance_uuid(
            context, instance.uuid))
    except exception.LunHotplugNotFound:
        topology = None
    # Admission already excludes first-LUN creation until this row closes.
    # Unmanaged independent targets use the accepted target-specific proofs.
    lock = (lockutils.lock(instance.uuid, lock_file_prefix='nova-',
                           external=True)
            if topology is not None else contextlib.nullcontext())
    with lock:
        instance = objects.Instance.get_by_uuid(context, instance.uuid)
        bdm = objects.BlockDeviceMapping.get_by_volume_and_instance(context,
            record['request']['volume_id'], instance.uuid)
        binding = storage_contract.bdm_binding(bdm)
        if {k: v for k, v in binding.items() if k != 'volume_size'} != record[
            'request'
        ]['binding']:
            common.conflict()
        storage_contract.validate_binding(binding, allow_lun=True)
        if binding['device_type'] == 'lun':
            # This v1 adapter has not qualified SCSI passthrough capacity
            # semantics. This is not a claim about all QEMU/libvirt versions.
            raise exception.DeviceMutationUnsupported()
        connection = binding['connection_info']
        expected_source = source(connection)
        encryption = encryptors.get_encryption_metadata(context,
            compute.volume_api, binding['volume_id'], connection)
        validate_encryption(encryption, connection)
        running, observed = storage_mutation._observations(
            compute.driver, instance)
        capture = (descriptors.capture_rbd_resize if connection['driver_volume_type'] == 'rbd'
                   else descriptors.capture_file_block_resize)
        baseline = capture(instance.uuid, observed,
            storage_mutation._descriptor_binding(binding), expected_source,
            running=running, topology=topology, connection_info=connection)
        args = dict(binding=binding, source=expected_source, baseline=baseline,
            requested_bytes=record['request']['target_size'] * units.Gi,
            encryption=encryption)
        record = storage_mutation._action(context, record, 'seal', phase=PHASE,
                                          intent=args)
        record, grant = storage_mutation._action(context, record, 'dispatch',
            phase=PHASE, intent_hash=record['phases'][PHASE]['hash'])
        scope = _ExtendInvocation(
            context, record, mutation.owner(record), grant)
        from nova.compute import instance_actions
        if objects.InstanceAction.get_by_request_id(
                context, instance.uuid, context.request_id) is None:
            objects.InstanceAction.action_start(context, instance.uuid,
                instance_actions.EXTEND_VOLUME, want_result=False)
        owned = copy.copy(compute)
        owned._pvs_resize_scope = scope
        owned.driver = storage_adapters.driver_for_extend(
            compute.driver, scope)
        try:
            sizes = scope.run_helper(lambda: owned.extend_volume(
                context, instance, binding['volume_id']))
            after_running, observed = storage_mutation._observations(
                compute.driver, instance)
            if after_running != running:
                common.conflict()
            descriptors.check_before(baseline, observed)
            result = dict(
                binding_hash=common.digest(binding),
                baseline_hash=common.digest(baseline),
                source_hash=common.digest(expected_source),
                target_size=record['request']['target_size'],
                running=running,
                frontend_hash=common.digest(
                    baseline['snapshot']),
                **sizes)
            record = scope.complete(result)
            return storage_mutation._action(context, record, 'finish',
                outcome='succeeded', completion=result)
        except BaseException:
            scope.mark_incomplete()
            current = scope.poll()
            if current['phases'][PHASE]['state'] == 'DISPATCHED':
                storage_mutation._action(context, current, 'mark_unknown',
                    grant=grant, reason_code='volume_extension_incomplete')
            raise
