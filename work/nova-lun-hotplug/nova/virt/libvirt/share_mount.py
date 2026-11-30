# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed lifecycle-owned share child contract (no independent authority).

Task5b restores pending resource keys before mounts are exposed. Task5e seals
this intent in the lifecycle journal before dispatch and supplies its live
child scope. A scope provides intent, check_native, worker, mark_incomplete;
its owning thread commits the returned result through the lifecycle writer.
Never construct a scope from a saved DISPATCHED/UNKNOWN child.
"""
import copy

from nova.compute import ceph_mount_source
from nova.compute import ceph_mount_state
from nova.compute import ceph_directory_contract
from nova.compute import ceph_mount_parent
from nova.compute import ceph_mount_profile
from nova.compute import device_mutation_contract as common
from nova.compute import pvs_contract
from nova import exception


def prepare(driver, instance, mapping, action):
    if action not in (
        'mount',
            'umount') or mapping.instance_uuid != instance.uuid:
        common.conflict()
    volume = driver._get_share_driver_manager(
        instance.host, mapping.share_proto)
    connection = public_connection(mapping)
    return dict(
        version=1,
        action=action,
        instance_uuid=instance.uuid,
        mapping_uuid=mapping.uuid,
        share_id=mapping.share_id,
        host=instance.host,
        fstype=volume.fstype,
        export=mapping.export_location,
        mountpoint=volume._get_mount_path(connection),
        mapping_before=pvs_contract.mapping_value(mapping))


def public_connection(mapping):
    # Mountpoint derivation needs only the protected export/name. In particular
    # an enriched OVO must not render unused credential fields during sealing.
    return dict(data=dict(export=mapping.export_location, name=mapping.share_id))


def prepare_lifecycle(driver, instance, mapping, action, context=None):
    """Read public Ceph evidence before publication/destructive stop."""
    base = prepare(driver, instance, mapping, action)
    if base['fstype'] != 'ceph':
        return base
    from nova.privsep import ceph_mount_observation
    from nova.virt.libvirt import ceph_resolver
    mounted = ceph_mount_observation.capture(base['mountpoint'])
    if mounted is None and action == 'umount':
        from nova.compute import lun_startup
        from nova.virt.libvirt.volume import mount
        with lun_startup.mount_gate(instance.host):
            mount.get_manager().refresh_reservations(instance.host, base['mountpoint'])
            with mount.get_manager().get_state() as state:
                return state.prepare_ceph_absent(base)
    if mounted is None:
        return _prepare_needed(driver, instance, mapping, base, context)
    source = ceph_resolver.resolve(base['export'])
    ceph_mount_observation.revalidate_binding(base['mountpoint'], mounted)
    return retained(base, source, mounted)


def _prepare_needed(driver, instance, mapping, base, context):
    """Public pre-stop template; credentials are checked then discarded.

    The native owner must fetch the same current rule privately again. Neither
    this preparation nor a later path's existence grants a creation/mount call.
    """
    import nova.conf
    from nova.privsep import ceph_mount
    from nova.privsep import ceph_mount_observation
    from nova.privsep import ceph_mount_worker
    from nova.share import ceph_access
    from nova.virt.libvirt import ceph_directory
    from nova.virt.libvirt import ceph_resolver
    if base['action'] != 'mount' or context is None:
        raise exception.DeviceMutationUnsupported()
    key, decoded = None, None
    try:
        volume = driver._get_share_driver_manager(instance.host, mapping.share_proto)
        configured = list(nova.conf.CONF.libvirt.ceph_mount_options or [])
        native = ceph_mount.candidate(configured)
        source = ceph_resolver.resolve(base['export'])
        recipe = ceph_directory.capture(volume._get_mount_point_base(), base['export'])
        access, key = ceph_access.read(context, mapping)
        decoded = ceph_mount_worker._key(key)
        parent = ceph_directory.parent(recipe)
        value = needed(base, source, access, native, recipe, parent)
        if (ceph_mount_observation.capture(base['mountpoint']) is not None or
                ceph_directory.capture(volume._get_mount_point_base(), base['export']) != recipe):
            common.conflict()
        return value
    except Exception:
        raise exception.DeviceMutationConflict() from None
    finally:
        key = None
        if decoded is not None:
            ceph_mount_worker._wipe(decoded)


def mount_helper(driver, context, instance, mapping, intent):
    """Fetch a needed key outside native/SQL; keep it only in a local closure."""
    validate(intent)
    check_base(intent, driver, instance, mapping, 'mount')
    if intent['version'] != 2 or intent['ceph']['mode'] != 'needed':
        return lambda scope: driver.mount_share(context, instance, mapping, mutation_scope=scope)
    from nova.share import ceph_access
    from nova.privsep import ceph_mount_worker
    key, decoded = None, None
    try:
        access, key = ceph_access.read(context, mapping, expected=intent['ceph']['access'])
        if access != intent['ceph']['access']:
            common.conflict()
        decoded = ceph_mount_worker._key(key)
    except BaseException:
        key = None
        raise exception.DeviceMutationConflict() from None
    finally:
        if decoded is not None:
            ceph_mount_worker._wipe(decoded)
    def execute(scope):
        nonlocal key
        try:
            if key is None or scope.intent != intent:
                common.conflict()
            return driver._mount_ceph_share(instance, mapping, scope, key)
        except BaseException:
            raise exception.DeviceMutationConflict() from None
        finally:
            key = None
    return execute


def check_base(intent, driver, instance, mapping, action):
    validate(intent)
    value = copy.deepcopy(intent)
    if value['version'] == 2:
        value.pop('ceph')
        value['version'] = 1
    if value != prepare(driver, instance, mapping, action):
        common.conflict()


def validate(intent):
    if isinstance(intent, dict) and type(intent.get('version')) is int and intent['version'] == 2:
        value = copy.deepcopy(intent)
        ceph = value.pop('ceph', None)
        value['version'] = 1
        validate(value)
        if not isinstance(ceph, dict):
            common.conflict()
        if ceph.get('mode') == 'prior_boot_absent':
            common.exact(ceph, ('version', 'mode', 'prior_mount', 'current'))
            ceph_mount_state.validate_binding(ceph['prior_mount'])
            ceph_mount_state.validate_epoch(ceph['current'])
            raw = ceph['prior_mount']['witness']
            if (intent['action'] != 'umount' or intent['fstype'] != 'ceph' or
                    type(ceph['version']) is not int or ceph['version'] != 1 or
                    raw['boot_id'] == ceph['current']['boot_id'] or
                    raw['mount']['mountpoint'] != intent['mountpoint']):
                common.conflict()
            return
        retained_mode = ceph.get('mode') == 'retained'
        common.exact(ceph, ('version', 'mode', 'source', 'mount') if retained_mode else
            ('version', 'mode', 'source', 'access', 'native', 'directory', 'directory_ready', 'parent'))
        if (intent['fstype'] != 'ceph' or type(ceph['version']) is not int or
                ceph['version'] != 1 or ceph['mode'] not in ('retained', 'needed')):
            common.conflict()
        ceph_mount_source.validate(ceph['source'])
        if ceph['source']['original'] != intent['export']:
            common.conflict()
        if not retained_mode:
            from nova.share import ceph_access
            ceph_access.validate(ceph['access'], intent['share_id'])
            ceph_mount_profile.validate(ceph['native'])
            recipe = ceph['directory']
            ceph_directory_contract.validate(recipe)
            if (intent['action'] != 'mount' or recipe['path'] != intent['mountpoint'] or
                    recipe['export'] != intent['export'] or
                    recipe['context']['namespace'] != ceph['native']['namespace'] or
                    recipe['context']['boot_id'] != ceph['native']['kernel']['boot_id']):
                common.conflict()
            ceph_mount_parent.bind(ceph['parent'], recipe['context'], recipe['existing'][-1])
            ready = ceph['directory_ready']
            if ready is not None:
                ceph_directory_contract.validate_ready(recipe, ready)
                ceph_mount_parent.bind(ceph['parent'], recipe['context'], ready['node'])
            return
        ceph_mount_state.validate_binding(ceph['mount'])
        mounted = ceph['mount']['witness']['mount']
        if (ceph['source']['original'] != intent['export'] or
                mounted['source'] != ceph['source']['source'] or
                mounted['mountpoint'] != intent['mountpoint']):
            common.conflict()
        return
    common.exact(
        intent,
        ('version',
         'action',
         'instance_uuid',
         'mapping_uuid',
         'share_id',
         'host',
         'fstype',
         'export',
         'mountpoint',
         'mapping_before'))
    if type(intent['version']) is not int or intent['version'] != 1:
        common.conflict()
    pvs_contract.mapping(intent['mapping_before'])
    for key, field in (('instance_uuid', 'instance_uuid'),
                       ('mapping_uuid', 'uuid'), ('share_id', 'share_id'),
                       ('export', 'export_location')):
        if intent[key] != intent['mapping_before'][field]:
            common.conflict()
    for key in ('host', 'export', 'mountpoint'):
        common.identity(intent[key])
    if (intent['action'] not in ('mount', 'umount') or
            intent['fstype'] != {'NFS': 'nfs', 'CEPHFS': 'ceph'}[
                intent['mapping_before']['share_proto']] or
            not intent['mountpoint'].startswith('/')):
        common.conflict()


def resource_key(intent):
    validate(intent)
    return {key: intent[key] for key in ('host', 'mountpoint')}


def expected_mount(intent):
    value = {key: intent[key] for key in ('fstype', 'export', 'mountpoint')}
    if intent['version'] == 2:
        value['export'] = intent['ceph']['source']['source']
    return value


def prior_boot_absent(base, prior, current):
    validate(base)
    if base['version'] != 1:
        common.conflict()
    value = dict(copy.deepcopy(base), version=2, ceph=dict(version=1,
        mode='prior_boot_absent', prior_mount=copy.deepcopy(prior), current=copy.deepcopy(current)))
    validate(value)
    return value


def retained(base, source, mounted):
    validate(base)
    if base['version'] != 1 or base['fstype'] != 'ceph':
        common.conflict()
    value = dict(copy.deepcopy(base), version=2, ceph=dict(version=1,
        mode='retained', source=copy.deepcopy(source), mount=copy.deepcopy(mounted)))
    validate(value)
    return value


def needed(base, source, access, native, directory, parent):
    validate(base)
    if base['version'] != 1:
        common.conflict()
    value = dict(copy.deepcopy(base), version=2, ceph=dict(version=1,
        mode='needed', source=copy.deepcopy(source), access=copy.deepcopy(access),
        native=copy.deepcopy(native), directory=copy.deepcopy(directory), directory_ready=None,
        parent=copy.deepcopy(parent)))
    validate(value)
    return value


def validate_template(value):
    validate(value)
    if value['version'] == 2 and value['ceph']['mode'] == 'needed' and value['ceph']['directory_ready'] is not None:
        common.conflict()


def children(record, template):
    """Realize only finite own-confirmed outputs, never rewrite the template."""
    validate_template(template)
    if template['version'] == 1 or template['ceph']['mode'] == 'retained':
        return [('mount:' + template['mapping_uuid'], template)]
    if (record['instance_uuid'] != template['instance_uuid'] or
            record['admitted_host'] != template['host']):
        common.conflict()
    common.uuid(record['id'])
    reference = copy.deepcopy(template)
    reference.pop('ceph')
    reference['version'] = 1
    recipe = template['ceph']['directory']
    phases, outputs = [], []
    for index in range(len(recipe['missing'])):
        phase = 'share_directory:' + template['mapping_uuid'] + ':' + str(index)
        intent = (dict(version=1, operation_id=record['id'], reference=reference,
            creation=ceph_directory_contract.creation(recipe, index, outputs))
            if len(outputs) == index else None)
        phases.append((phase, intent))
        state = record['phases'].get(phase)
        if state is not None and state['state'] == 'CONFIRMED':
            output = common.output(record, phase)
            receipt, grant = record['phase_results'][phase], state['grant']
            if (intent is None or state['intent']['arguments'] != intent or
                    grant['token_id'] != record['id'] or grant['phase'] != phase or
                    grant['owner_generation'] != record['owner_generation'] or
                    grant['revision'] > record['revision'] or receipt['grant'] != grant or
                    receipt['dispatch_revision'] != grant['revision'] or
                    receipt['owner_generation'] != grant['owner_generation'] or
                    state['hash'] != common.digest(state['intent']) or grant['seal_hash'] != state['hash']):
                common.conflict()
            ceph_directory_contract.result(recipe, index, output)
            outputs.append(output)
    realized = None
    if len(outputs) == len(recipe['missing']):
        realized = copy.deepcopy(template)
        realized['ceph']['directory_ready'] = ceph_directory_contract.ready(recipe, outputs)
        validate(realized)
    phases.append(('mount:' + template['mapping_uuid'], realized))
    return phases


def check(
        scope,
        action,
        instance,
        share_id,
        mountpoint,
        fstype=None,
        export=None):
    scope.check_native()
    intent = scope.intent
    validate(intent)
    if (
        intent['action'] != action or
        intent['instance_uuid'] != instance.uuid or
        intent['host'] != instance.host or
        intent['share_id'] != share_id or
        intent['mountpoint'] != mountpoint or
        (fstype is not None and intent['fstype'] != fstype) or
        (export is not None and intent['export'] != export)
    ):
        common.conflict()
    return intent


def directory_result(intent, result):
    common.exact(intent, ('version', 'operation_id', 'reference', 'creation'))
    if type(intent['version']) is not int or intent['version'] != 1:
        common.conflict()
    common.uuid(intent['operation_id'])
    validate(intent['reference'])
    ceph_directory_contract.validate_creation(intent['creation'])
    creation = intent['creation']
    if (intent['reference']['mountpoint'] != creation['recipe']['path'] or
            intent['reference']['export'] != creation['recipe']['export']):
        common.conflict()
    ceph_directory_contract.result(creation['recipe'], creation['index'], result)


def create_directory(scope):
    from nova.virt.libvirt import ceph_directory
    from nova.virt.libvirt.volume import mount
    scope.check_native()
    mount.get_manager().register_directory(scope)
    return scope.native_call(ceph_directory.create, scope.intent['creation'], scope.check_native)


def needed_mount_result(intent, binding):
    """Exact fresh-mount relation; dynamic IDs are observed, never guessed."""
    validate(intent)
    ceph = intent['ceph']
    if ceph['mode'] != 'needed' or ceph['directory_ready'] is None:
        common.conflict()
    ceph_mount_state.validate_binding(binding)
    raw, parent, native = binding['witness'], ceph['parent'], ceph['native']
    current, container = raw['mount'], parent['mount']
    options = native['options']
    if (raw['boot_id'] != parent['boot_id'] or raw['namespace'] != parent['namespace'] or
            current['mountpoint'] != intent['mountpoint'] or current['root'] != '/' or
            current['source'] != ceph['source']['source'] or
            current['parent'] != container['id'] or current['id'] == container['id'] or
            raw['directory']['mount_unique_id'] == parent['mount_unique_id'] or
            current['mount_options'] != options['mount_flags'] or
            binding['effective_congestion_kb'] != options['effective']['write_congestion_kb']):
        common.conflict()
    def without_congestion(values):
        # Both projections have already validated unique names. Order alone
        # is not policy; retain the untouched raw witness in the receipt.
        return sorted(item for item in values if item.partition('=')[0] != 'write_congestion_kb')
    if without_congestion(current['super_options']) != without_congestion(
            options['super_flags'] + options['show']):
        common.conflict()
    groups = [item for item in container['propagation'] if item.startswith('shared:')]
    if groups:
        if (len(current['propagation']) != 1 or
                not current['propagation'][0].startswith('shared:') or
                current['propagation'][0].partition(':')[2] in {
                    item.partition(':')[2] for item in container['propagation'] if ':' in item}):
            common.conflict()
    elif current['propagation']:
        common.conflict()


def validate_result(intent, result):
    validate(intent)
    fields = ('outcome', 'mount', 'resource', 'instance_uuid', 'mapping_uuid', 'share_id')
    common.exact(result, fields + (('ceph_mount',) if intent['version'] == 2 else ()))
    if intent['version'] == 2:
        if intent['ceph']['mode'] == 'prior_boot_absent' and result['outcome'] != 'unmounted':
            common.conflict()
        if result['outcome'] == 'unmounted':
            if result['ceph_mount'] is not None:
                common.conflict()
        elif intent['ceph']['mode'] == 'needed':
            needed_mount_result(intent, result['ceph_mount'])
        elif not ceph_mount_state.same(intent['ceph']['mount'], result['ceph_mount']):
            common.conflict()
    if (result['resource'] != resource_key(intent) or
            any(result[key] != intent[key] for key in (
                'instance_uuid', 'mapping_uuid', 'share_id'))):
        common.conflict()
    if intent['action'] == 'mount':
        if result['outcome'] != 'mounted' or not matches_mount(
                intent, result['mount']):
            common.conflict()
    elif result['outcome'] == 'retained':
        if not matches_mount(intent, result['mount']):
            common.conflict()
    elif result['outcome'] != 'unmounted' or result['mount'] is not None:
        common.conflict()


def result(intent, outcome, mounted, ceph_mount=None):
    value = dict(outcome=outcome, mount=mounted, resource=resource_key(intent),
        **{key: intent[key] for key in ('instance_uuid', 'mapping_uuid',
                                      'share_id')})
    if intent['version'] == 2:
        value['ceph_mount'] = copy.deepcopy(ceph_mount)
    elif ceph_mount is not None:
        common.conflict()
    validate_result(intent, value)
    return value


def matches_mount(intent, value):
    if not isinstance(value, dict) or set(value) != {
            'fstype', 'export', 'mountpoint'}:
        return False
    # mount -t nfs negotiates v3 or v4; /proc reports nfs or nfs4. Preserve
    # the actual kernel type in the receipt and pin it for subsequent users.
    types = ('nfs', 'nfs4') if intent['fstype'] == 'nfs' else ('ceph',)
    return (value['fstype'] in types and value['export'] ==
            expected_mount(intent)['export'] and value['mountpoint'] == intent['mountpoint'])


def check_prepared(driver, instance, session, mappings, templates):
    """Common current share proof before stop and each subsequent effect."""
    import nova.conf
    if len(mappings) != len(templates):
        common.conflict()
    if not templates:
        return
    from nova.compute import lun_startup
    from nova.virt.libvirt.volume import mount
    with lun_startup.mount_gate(instance.host):
        for intent in templates:
            mount.get_manager().refresh_reservations(instance.host,
                intent['mountpoint'], session.record)
        with mount.get_manager().get_state() as state:
            for mapping, intent in zip(mappings, templates):
                check_base(intent, driver, instance, mapping, 'mount')
                path = intent['mountpoint']
                state._require_settled(path)
                if intent['version'] == 2 and intent['ceph']['mode'] == 'needed':
                    from nova.privsep import ceph_mount
                    from nova.privsep import ceph_mount_observation
                    from nova.virt.libvirt import ceph_directory
                    recipe = intent['ceph']['directory']
                    phase = 'mount:' + intent['mapping_uuid']
                    derived = children(session.record, intent)
                    completed = session.record['phases'].get(phase)
                    point = state.mountpoints.get(path)
                    if completed is not None and completed['state'] == 'CONFIRMED':
                        realized = derived[-1][1]
                        result = common.output(session.record, phase)
                        if realized is None or completed['intent']['arguments'] != realized or point is None:
                            common.conflict()
                        validate_result(realized, result)
                        ceph_mount_observation.revalidate_binding(path, result['ceph_mount'])
                        point.require_reference(realized)
                    else:
                        current_epoch = ceph_mount_observation.epoch()
                        if current_epoch != {key: recipe['context'][key] for key in ('boot_id', 'namespace')}:
                            common.conflict()
                        with state._get_locked(path) as point:
                            state._require_settled(path)
                            point.require_prior_boot(intent, current_epoch)
                        expected = copy.deepcopy(recipe)
                        for child_phase, child_intent in derived[:-1]:
                            child = session.record['phases'].get(child_phase)
                            if child is not None and child['state'] == 'CONFIRMED':
                                expected['existing'].append(copy.deepcopy(
                                    common.output(session.record, child_phase)['node']))
                                expected['missing'].pop(0)
                        if (ceph_mount_observation.capture(path) is not None or
                                point is not None and point.ceph_mount is not None or
                                ceph_directory.capture(recipe['base'], intent['export']) != expected or
                                ceph_directory.parent(recipe) != intent['ceph']['parent']):
                            common.conflict()
                    if ceph_mount.candidate(list(nova.conf.CONF.libvirt.ceph_mount_options or [])) != intent['ceph']['native']:
                        common.conflict()
                    continue
                if intent['version'] == 2:
                    from nova.privsep import ceph_mount_observation
                    ceph_mount_observation.revalidate_binding(path, intent['ceph']['mount'])
                observed = mount.read_mount(path)
                point = state.mountpoints.get(path)
                if intent['version'] == 2 and point is not None and point.ceph_mount is not None:
                    from nova.compute import ceph_mount_state
                    if not ceph_mount_state.same_resource(point.ceph_mount, intent['ceph']['mount']):
                        common.conflict()
                if observed is None and intent['fstype'] == 'ceph' and intent['version'] == 1:
                    raise exception.DeviceMutationUnsupported()
                if (observed is not None and (not matches_mount(intent, observed) or
                        point is not None and point.identity is not None and point.identity != observed)):
                    common.conflict()
                phase = 'mount:' + intent['mapping_uuid']
                completed = session.record['phases'].get(phase)
                if completed is not None and completed['state'] == 'CONFIRMED':
                    if (observed != common.output(session.record, phase)['mount'] or point is None):
                        common.conflict()
                    point.require_reference(intent)



def complete(record, templates):
    for template in templates:
        for phase, intent in children(record, template):
            state = record['phases'].get(phase)
            if (intent is None or state is None or state['state'] != 'CONFIRMED' or
                    state['intent']['arguments'] != intent):
                common.conflict()
            output = common.output(record, phase)
            if phase.startswith('share_directory:'):
                directory_result(intent, output)
            else:
                validate_result(intent, output)
