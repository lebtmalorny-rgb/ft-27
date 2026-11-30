# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed consumed-policy references; no publication or native authority."""
import re

from nova.compute import device_mutation_contract as common

BDM_FIELDS = ('uuid', 'volume_id', 'attachment_id', 'device_name',
    'device_type',
              'disk_bus', 'source_type', 'destination_type', 'image_id',
              'snapshot_id', 'no_device', 'boot_index')
INSTANCE_FIELDS = ('uuid', 'image_ref', 'kernel_id', 'ramdisk_id',
                   'root_device_name', 'architecture', 'os_type', 'vm_mode',
                   'default_ephemeral_device', 'default_swap_device',
                   'config_drive', 'root_gb', 'ephemeral_gb')
NIC_FIELDS = ('uuid', 'address', 'network_id')


def _positive(value):
    if type(value) is not int or value < 1:
        common.conflict()


def _sha(value):
    if not isinstance(value, str) or re.fullmatch('[0-9a-f]{64}',
        value) is None:
        common.conflict()


def policy_reference(value):
    common.exact(value, ('token_id', 'generation', 'request_hash'))
    common.uuid(value['token_id'])
    _positive(value['generation'])
    _sha(value['request_hash'])


def validate_anchor(value):
    if value is None:
        return
    common.exact(value, ('version', 'policy', 'publication'))
    if type(value['version']) is not int or value['version'] != 1:
        common.conflict()
    if value['policy'] is not None:
        policy_reference(value['policy'])
    pub = value['publication']
    common.exact(pub, ('token_id', 'owner_generation', 'topology_revision',
                       'boot_sha256'))
    common.uuid(pub['token_id'])
    _positive(pub['owner_generation'])
    _positive(pub['topology_revision'])
    _sha(pub['boot_sha256'])


def reference(record):
    return dict(token_id=record['id'],
        generation=record['admission_generation'],
                request_hash=record['request_hash'])


def validate_publication(record, anchor, instance_uuid):
    """Validate a future d/e terminal receipt, never create one here.

    action_receipts.boot_publication has exactly version, policy,
    owner_generation, topology_revision, boot_sha256, boot. The token and
    instance identity come from its retained journal row. The boot descriptor
    is historical; current topology may have since removed a boot device.
    """
    from nova.virt.libvirt import lun_boot
    pub = anchor['publication']
    if (record['id'] != pub['token_id'] or
            record['instance_uuid'] != instance_uuid or
            record['kind'] not in ('lifecycle_start', 'lifecycle_reboot_hard',
                                   'lifecycle_reboot_soft') or
            record['flow_version'] != 2 or record['status'] != 'succeeded' or
            record['closed_at'] is None or
            record['owner_generation'] != pub['owner_generation']):
        common.conflict()
    receipt = record['action_receipts'].get('boot_publication')
    common.exact(receipt, ('version', 'policy', 'owner_generation',
                           'topology_revision', 'boot_sha256', 'boot'))
    _positive(receipt['owner_generation'])
    _positive(receipt['topology_revision'])
    _sha(receipt['boot_sha256'])
    if (type(receipt['version']) is not int or receipt['version'] != 1 or
            receipt['policy'] != anchor['policy'] or
            any(receipt[k] != pub[k] for k in (
                'owner_generation', 'topology_revision', 'boot_sha256')) or
            common.digest(receipt['boot']) != pub['boot_sha256'] or
            common.digest(record['request']) != record['request_hash']):
        common.conflict()
    lun_boot.validate(dict(schema_version=2,
        machine={'boot': receipt['boot']}))


def validate_policy_record(record, instance_uuid):
    from nova.compute import pvs_contract
    if (record['instance_uuid'] != instance_uuid or
            record['kind'] != 'boot_order_replace' or
            record['status'] != 'succeeded' or record['closed_at'] is None or
            record['flow_version'] != record['request']['version'] or
            common.digest(record['request']) != record['request_hash']):
        common.conflict()
    policy_reference(reference(record))
    pvs_contract.request(record['kind'], record['request'])
    state = record['phases']['boot_order_replace']
    if state['hash'] != common.digest(state['intent']):
        common.conflict()
    pvs_contract.validate_intent(
        record, 'boot_order_replace', state['intent']['arguments'])
    result = common.output(record, 'boot_order_replace')
    pvs_contract.validate_result(record, 'boot_order_replace', result)
    return result
