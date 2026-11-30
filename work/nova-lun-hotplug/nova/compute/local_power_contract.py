# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Explicit local power requests; no startup or recovery authority."""
from nova.compute import device_mutation_contract as common

SERVICE_VERSION = 82
STOP_READINESS_VERSION = 2
START_READINESS_VERSION = 2
START_RPC_VERSION = '6.14'

KINDS = frozenset(('lifecycle_stop', 'lifecycle_start',
                   'lifecycle_reboot_soft', 'lifecycle_reboot_hard'))
TASKS = {'lifecycle_stop': 'powering-off',
         'lifecycle_start': 'powering-on',
         'lifecycle_reboot_soft': 'rebooting',
         'lifecycle_reboot_hard': 'rebooting_hard'}
STATES = {'lifecycle_stop': ('active', 'error'),
          'lifecycle_start': ('stopped',),
          'lifecycle_reboot_soft': ('active',),
          'lifecycle_reboot_hard': ('active', 'stopped', 'paused', 'suspended',
                                    'error')}


def selected(kind, version):
    return kind in KINDS and version == 2


def request(kind, value):
    keys = ['version']
    if kind == 'lifecycle_stop':
        keys.append('clean_shutdown')
    elif kind in ('lifecycle_reboot_soft', 'lifecycle_reboot_hard'):
        keys.append('reboot_type')
    common.exact(value, keys)
    if type(value['version']) is not int or value['version'] != 2:
        common.conflict()
    if kind == 'lifecycle_stop' and type(value['clean_shutdown']) is not bool:
        common.conflict()
    if kind.startswith('lifecycle_reboot_') and value['reboot_type'] != (
            'SOFT' if kind.endswith('_soft') else 'HARD'):
        common.conflict()


def intent(action, arguments):
    if action not in ('stop', 'start', 'reboot') or not isinstance(
            arguments, dict):
        common.conflict()
    common.exact(arguments, {'stop': ('clean_shutdown',), 'start': (),
                             'reboot': ('reboot_type',)}[action])
    kind = 'lifecycle_' + action
    if action == 'reboot':
        if arguments.get('reboot_type') not in ('SOFT', 'HARD'):
            common.conflict()
        kind += '_' + arguments['reboot_type'].lower()
    value = dict(arguments, version=2)
    request(kind, value)
    return kind, value


# Service77 requires protected snapshot v2; old before-images refuse.
RPC_VERSION = '6.12'
NATIVE_PROFILE = 'libvirt-10-qemu-8.2-kvm-x86-stop-v1'


def observation(value):
    common.exact(value, ('uuid', 'live_id', 'raw', 'active', 'persistent',
                         'policy', 'layout_hash'))
    common.uuid(value['uuid'])
    if (type(value['raw']) is not int or type(value['active']) is not bool or
            value['persistent'] is not True or
            (value['live_id'] is not None and
             (type(value['live_id']) is not int or value['live_id'] < 0))):
        common.conflict()
    common.exact(value['policy'], (
        'poweroff', 'reboot', 'crash', 'lockfailure',
                                    'autostart', 'no_shutdown_method'))
    policy = value['policy']
    if (policy['poweroff'] != 'destroy' or
            policy['reboot'] not in ('restart', 'destroy') or
            policy['crash'] not in (
                'destroy', 'coredump-destroy', 'preserve') or
            policy['lockfailure'] not in ('poweroff', 'pause', 'ignore',
                                          'stock_default_no_respawn') or
            type(policy['autostart']) is not bool or
            type(policy['no_shutdown_method']) is not bool):
        common.conflict()
    common.identity(value['layout_hash'])


def off(value):
    observation(value)
    return value['raw'] == 5 and not value['active'] and (
        value['live_id'] is None)


def numa_binding(value):
    """OVO dirty flags are transport bookkeeping, never CPU configuration."""
    if isinstance(value, dict):
        return {key: numa_binding(item) for key, item in value.items()
                if key != 'nova_object.changes'}
    if isinstance(value, (list, tuple)):
        return [numa_binding(item) for item in value]
    return value


def cpu_numa(value, instance_uuid):
    """Pure current-schema decode; never call the lazy DB migration loader."""
    from nova import objects

    def check(primitive, cls, version, required):
        common.exact(primitive, ('nova_object.namespace', 'nova_object.name',
                                 'nova_object.version', 'nova_object.data'))
        data = primitive['nova_object.data']
        if (primitive['nova_object.namespace'] != 'nova' or
                primitive['nova_object.name'] != cls.obj_name() or
                primitive['nova_object.version'] != version or
                not isinstance(data, dict) or set(data) - set(cls.fields) or
                not set(required).issubset(data)):
            common.conflict()
        return data

    value = numa_binding(value)
    data = check(value, objects.InstanceNUMATopology, '1.3',
                 ('instance_uuid', 'cells'))
    if data['instance_uuid'] != instance_uuid or not isinstance(
            data['cells'], list):
        common.conflict()
    for cell in data['cells']:
        check(cell, objects.InstanceNUMACell, '1.6',
              ('id', 'cpuset', 'pcpuset', 'memory'))
    return objects.InstanceNUMATopology.obj_from_primitive(value)


def cpu_plan(value):
    common.exact(value, ('enabled', 'numa', 'dedicated', 'targets', 'strategy',
                         'governor'))
    if type(value['enabled']) is not bool or value['strategy'] not in (
            'cpu_state', 'governor'):
        common.conflict()
    common.identity(value['governor'])
    for key in ('dedicated', 'targets'):
        cpus = value[key]
        if (not isinstance(cpus, list) or
                any(type(c) is not int or c < 0 for c in cpus) or
                cpus != sorted(set(cpus))):
            common.conflict()
    if not set(value['targets']).issubset(value['dedicated']):
        common.conflict()
    if not value['enabled'] and value['targets']:
        common.conflict()


def stop_plan(record, value):
    common.exact(value, ('profile', 'before', 'timeout', 'retry_interval',
                         'decision', 'serial', 'cpu', 'shares'))
    observation(value['before'])
    if (value['profile'] != NATIVE_PROFILE or
            value['before']['uuid'] != record['instance_uuid']):
        common.conflict()
    for key in ('timeout', 'retry_interval'):
        if type(value[key]) is not int or value[key] < 0:
            common.conflict()
    if off(value['before']):
        decision = 'already_off'
    elif not record['request']['clean_shutdown']:
        decision = 'explicit_nonclean'
    elif value['timeout'] == 0:
        decision = 'shutdown_disabled_by_timeout'
    elif value['before']['policy']['no_shutdown_method']:
        decision = 'no_shutdown_method'
    else:
        decision = 'clean'
    if value['decision'] != decision:
        common.conflict()
    if (not off(value['before']) and
            (not value['before']['active'] or
             value['before']['raw'] not in (1, 3, 4) or
             value['before']['live_id'] is None)):
        common.conflict()
    if not isinstance(value['serial'], list):
        common.conflict()
    for endpoint in value['serial']:
        common.exact(endpoint, ('host', 'port'))
        common.identity(endpoint['host'])
        if (type(endpoint['port']) is not int or
                not 0 < endpoint['port'] < 65536):
            common.conflict()
    if len({(e['host'], e['port']) for e in value['serial']}) != len(
            value['serial']):
        common.conflict()
    cpu_plan(value['cpu'])
    from nova.virt.libvirt import share_mount
    if not isinstance(value['shares'], list):
        common.conflict()
    for intent in value['shares']:
        share_mount.validate(intent)
        if (intent['action'] != 'umount' or
                intent['instance_uuid'] != record['instance_uuid'] or
                intent['host'] != record['admitted_host']):
            common.conflict()
    if (len({s['mapping_uuid'] for s in value['shares']}) !=
            len(value['shares'])):
        common.conflict()


def stop_phases(plan):
    return [('stop_domain', {k: plan[k] for k in (
        'profile', 'before', 'timeout', 'retry_interval', 'decision')})] + [
        ('stop_serial:' + str(i), endpoint)
        for i, endpoint in enumerate(plan['serial'])] + [
        ('stop_cpu', plan['cpu'])] + [
        ('mount:' + intent['mapping_uuid'], intent)
        for intent in plan['shares']]


def stop_result(phase, intent, result):
    if phase == 'stop_domain':
        common.exact(result, (
            'mode', 'sent', 'acknowledged', 'before', 'after'))
        mode = {'already_off': 'already_off_no_send',
                'clean': 'clean_observed_off'}.get(
                    intent['decision'], 'destroy_returned_off')
        if (result['mode'] != mode or result['before'] != intent['before'] or
                type(result['sent']) is not bool or
                result['sent'] != (mode != 'already_off_no_send') or
                result['acknowledged'] != (0 if result['sent'] else None) or
                (result['sent'] and type(result['acknowledged']) is not int) or
                not off(result['after']) or
                any(result['after'][k] != result['before'][k] for k in (
                    'uuid', 'persistent', 'policy', 'layout_hash'))):
            common.conflict()
    elif phase.startswith('stop_serial:'):
        if result != dict(endpoint=intent, outcome='released'):
            common.conflict()
    elif phase == 'stop_cpu':
        common.exact(result, ('outcome', 'targets'))
        expected = ('completed_best_effort' if intent['targets'] else
                    'not_required')
        if result['outcome'] != expected or not isinstance(
                result['targets'], list):
            common.conflict()
        if [r.get('cpu') for r in result['targets']] != intent['targets']:
            common.conflict()
        for item in result['targets']:
            common.exact(item, ('cpu', 'returned', 'observed'))
            if intent['strategy'] == 'cpu_state':
                if (type(item['returned']) is not bool or
                        type(item['observed']) is not bool):
                    common.conflict()
            elif (not isinstance(item['returned'], str) or
                  not isinstance(item['observed'], str)):
                common.conflict()
    elif phase.startswith('share_directory:'):
        from nova.virt.libvirt import share_mount
        share_mount.directory_result(intent, result)
    elif phase.startswith('mount:'):
        from nova.virt.libvirt import share_mount
        share_mount.validate_result(intent, result)
    else:
        common.conflict()


def start_source(record, before, xmls, source_context):
    """Finite original-domain preparation view; no topology publication."""
    import copy
    from lxml import etree
    from nova.virt.libvirt import lun_boot
    from nova.virt.libvirt import lun_topology

    if record['kind'] not in ('lifecycle_start', 'lifecycle_reboot_hard'):
        common.conflict()
    snapshot = record['action_receipts']['local_power']
    topology = snapshot['topology']
    if before is None:
        if xmls is not None or topology is None or topology[
                'schema_version'] != 2:
            common.conflict()
        lun_boot.validate(topology)
        lun_boot.check_bindings(topology, snapshot['boot_inputs']['bdms'])
        return dict(version=1, mode='absent', before=None, source=None,
            view=copy.deepcopy(topology), inputs_sha256=common.digest(
                record['action_receipts']['guest_inputs']),
            cell_uuid=record['action_receipts']['local_power_cell'])
    common.exact(xmls, ('live', 'config'))
    observation(before)
    if (before['uuid'] != record['instance_uuid'] or
            record['kind'] == 'lifecycle_start' and not off(before)):
        common.conflict()
    snapshot = record['action_receipts']['local_power']
    topology = snapshot['topology']
    if topology is None:
        common.conflict()
    common.exact(source_context, ('instance_uuid', 'instances_path',
        'rbd_pool'))
    if source_context['instance_uuid'] != record['instance_uuid']:
        common.conflict()
    roots = [etree.fromstring(xmls[key].encode()) for key in ('live',
        'config')]
    live_id = roots[0].get('id')
    live_id = int(live_id) if live_id not in (None, '-1') else None
    if (live_id != before['live_id'] or
            any(root.findtext('uuid') != record['instance_uuid']
                for root in roots)):
        common.conflict()
    origin = (lun_boot.saved(topology)['origin'] if topology[
        'schema_version'] == 2 else dict(host=snapshot['source']['host'],
            node=snapshot['source']['node'],
            instance_uuid=record['instance_uuid']))
    boots = [lun_boot.capture(root, snapshot['boot_inputs']['bdms'], origin)
             for root in roots]
    if boots[0] != boots[1]:
        common.conflict()
    view = copy.deepcopy(topology)
    if topology['schema_version'] == 2:
        if boots[0] != lun_boot.saved(topology):
            common.conflict()
    else:
        view['schema_version'] = 2
        view['machine']['boot'] = boots[0]
    lun_boot.validate(view)
    lun_boot.check_bindings(view, snapshot['boot_inputs']['bdms'])
    from nova.virt.libvirt import lun_initial_source
    # Reuse the accepted full source/BDM/NIC association validator on the
    # private complete view; its result is never published during preparation.
    lun_initial_source.capture(view, record['action_receipts']['guest_inputs'],
                               xmls, source_context)
    for xml in xmls.values():
        restored = lun_topology.restore_xml(xml, view)
        actual = lun_topology._snapshot(xml, source_context)
        expected = lun_topology._snapshot(restored)
        if (actual[0] != expected[0] or
                not lun_topology._same_devices(actual[1], expected[1]) or
                actual[2:] != expected[2:]):
            common.conflict()
        for saved in topology['preserved_devices']:
            if not lun_topology._same_device(actual[1].get(
                    saved['identity']), saved):
                common.conflict()
    return dict(version=1, mode='present', before=copy.deepcopy(before),
        source={key: common.digest(value) for key, value in xmls.items()},
        view=view, inputs_sha256=common.digest(
            record['action_receipts']['guest_inputs']),
        cell_uuid=record['action_receipts']['local_power_cell'])


def boot_frontend(inputs, root):
    """Bind each protected boot identity to the single assembled frontend."""
    import copy
    from nova.virt.libvirt import lun_topology
    identities = {lun_topology._identity(node) for node in root.find('devices')
                  if node.tag in ('disk', 'interface')}
    result = []
    for bdm in inputs['bdms']:
        if bdm['no_device']:
            continue
        kind = bdm['device_type'] or 'disk'
        identity = 'disk:' + bdm['device_name'].removeprefix('/dev/')
        result.append(dict(device=dict(device_type='cdrom' if kind == 'cdrom'
            else 'disk', device_id=bdm['uuid']), identity=identity,
            device_type=kind, binding=copy.deepcopy(bdm)))
    instance = inputs['instance']
    if instance['image_ref'] and not any(not b['no_device'] and
            b['boot_index'] == 0 for b in inputs['bdms']):
        name = instance['root_device_name']
        if not name:
            common.conflict()
        result.append(dict(device=dict(device_type='disk', device_id='root'),
            identity='disk:' + name.removeprefix('/dev/'), device_type='disk',
            binding=dict(image_ref=instance['image_ref'],
                         root_device_name=name)))
    for nic in inputs['nics']:
        result.append(dict(device=dict(device_type='network',
            device_id=nic['uuid']), identity='interface:' + nic[
                'address'].lower(),
            device_type='interface', binding=copy.deepcopy(nic)))
    if any(item['identity'] not in identities for item in result):
        common.conflict()
    return result


def start_guest_topology(record, plan):
    import copy
    from nova.virt.libvirt import lun_boot
    source = record['action_receipts'].get('local_power_source')
    inputs = record['action_receipts'].get('guest_inputs')
    if (record['kind'] not in ('lifecycle_start', 'lifecycle_reboot_hard') or
            record['flow_version'] != 2 or source is None or inputs is None or
            source['inputs_sha256'] != common.digest(inputs) or
            plan['boot_mode'] != 'local_power' or
            inputs['source']['task_state'] != TASKS[record['kind']] or
            inputs['source']['vm_state'] not in STATES[record['kind']]):
        common.conflict()
    from lxml import etree
    root = etree.fromstring(plan['frontend'].encode())
    value = plan['boot_transition']
    common.exact(value, ('defaults', 'frontend', 'desired', 'mode', 'policy'))
    if value['frontend'] != boot_frontend(record['action_receipts'][
            'local_power']['boot_inputs'], root):
        common.conflict()
    overlay = lun_boot.prepare_boot_overlay(record['action_receipts'][
        'local_power'], lun_boot.saved(source['view']), value['defaults'],
        value['frontend'])
    if (overlay.desired != value['desired'] or overlay.mode != value['mode'] or
            overlay.policy_reference != value['policy']):
        common.conflict()
    view = copy.deepcopy(source['view'])
    view['machine']['boot'] = overlay.desired
    outputs = plan['clone_outputs']
    common.exact(outputs, ('vcpu_model', 'default_ephemeral_device',
                           'default_swap_device', 'machine_type'))
    if outputs['machine_type'] not in (None, view['machine']['type']):
        common.conflict()
    clone_outputs(outputs, inputs, view, root)
    return view


def clone_outputs(outputs, inputs, topology, root):
    from oslo_serialization import jsonutils
    from nova import objects
    from nova.compute import guest_plan
    inventory = guest_plan.local_inventory(inputs, topology)
    for field, slot in (('default_ephemeral_device', 'disk.local'),
                        ('default_swap_device', 'disk.swap')):
        expected = ('/dev/' + inventory[slot]['dev'] if slot in inventory else
                    inputs['instance'][field])
        if outputs[field] != expected:
            common.conflict()
    cpu = root.find('cpu')
    if cpu is None:
        if outputs['vcpu_model'] is not None:
            common.conflict()
        return
    if not isinstance(outputs['vcpu_model'], str):
        common.conflict()
    data = jsonutils.loads(outputs['vcpu_model'])
    model = objects.VirtCPUModel(**{key: cpu.findtext(key) for key in
                                   ('arch', 'vendor', 'model')},
        mode=cpu.get('mode'), match=cpu.get('match'))
    native_topology = cpu.find('topology')
    model.topology = (objects.VirtCPUTopology(**{key: int(
        native_topology.get(key))
        for key in ('sockets', 'cores', 'threads')})
        if native_topology is not None else None)
    model.features = [objects.VirtCPUFeature(name=feature.get('name'),
        policy=feature.get('policy', 'require')) for feature in cpu.findall(
            'feature')]
    actual = numa_binding(data)
    expected = numa_binding(model.obj_to_primitive())
    for primitive in (actual, expected):
        features = primitive['nova_object.data']['features']
        primitive['nova_object.data']['features'] = sorted(
            features, key=common.canonical)
    if actual != expected:
        common.conflict()


def start_plan(record, plan):
    from nova.compute import guest_plan
    from nova.virt.libvirt import share_mount
    common.exact(plan, ('source_sha256', 'guest_sha256', 'serial', 'cpu_down',
                        'cpu_up', 'network_sha256', 'shares', 'connections'))
    receipts = record['action_receipts']
    source, guest = receipts.get('local_power_source'), receipts.get(
        'guest_plan')
    if (source is None or guest is None or
            plan['source_sha256'] != common.digest(source) or
            plan['guest_sha256'] != common.digest(guest)):
        common.conflict()
    guest_plan.validate(guest, record)
    from nova.compute import device_mutation
    from nova.compute import storage_contract
    snapshot = receipts['local_power']
    if set(plan['connections']) != {b['uuid'] for b in snapshot['bindings']}:
        common.conflict()
    for binding in snapshot['bindings']:
        intent = plan['connections'][binding['uuid']]
        storage_contract.regeneration_intent(snapshot['topology'], binding,
                                             intent, record['instance_uuid'])
        storage_contract.validate_provenance(binding,
            device_mutation.owner(record), record['admitted_host'],
            intent['provenance'])
        if intent['provenance'] != receipts['connections'][binding['uuid']]:
            common.conflict()
    for key in ('cpu_down', 'cpu_up'):
        cpu_plan(plan[key])
    if {k: v for k, v in plan['cpu_down'].items() if k != 'governor'} != {
            k: v for k, v in plan['cpu_up'].items() if k != 'governor'}:
        common.conflict()
    common.identity(plan['network_sha256'])
    for endpoint in plan['serial']:
        common.exact(endpoint, ('host', 'port'))
        common.identity(endpoint['host'])
        if type(endpoint['port']) is not int or not 0 < endpoint[
            'port'] < 65536:
            common.conflict()
    if len({(e['host'], e['port']) for e in plan['serial']}) != len(
            plan['serial']):
        common.conflict()
    for mount in plan['shares']:
        share_mount.validate_template(mount)
        if (mount['action'] != 'mount' or
                mount['instance_uuid'] != record['instance_uuid'] or
                mount['host'] != record['admitted_host']):
            common.conflict()


def start_phases(record):
    from nova.virt.libvirt import share_mount
    from nova.compute import guest_plan
    from nova.compute import lifecycle_cache
    plan = record['action_receipts']['start']
    source = record['action_receipts']['local_power_source']
    guest = record['action_receipts']['guest_plan']
    phases = [(p, guest_plan.intent(guest, p, record))
              for p in lifecycle_cache.phases(guest['cache'])]
    phases += [('start_stop', dict(source=source)),
              ('start_save', dict(source=source))]
    phases += [('stop_serial:' + str(i), e)
               for i, e in enumerate(plan['serial'])]
    phases += [('start_cpu_down', plan['cpu_down']),
               ('start_unplug', {'network_sha256': plan['network_sha256']}),
               ('start_plug', {'network_sha256': plan['network_sha256']})]
    phases += [child for template in plan['shares']
               for child in share_mount.children(record, template)]
    phases += [(p, None if p.startswith('connect:') else
                guest_plan.intent(guest, p, record))
               for p in guest_plan.phases(guest)
               if p not in lifecycle_cache.PHASES]
    phases += [('start_cpu_up', plan['cpu_up']),
               ('start_define', {'guest_sha256': plan['guest_sha256']}),
               ('start_launch', {'guest_sha256': plan['guest_sha256']}),
               ('start_observe', {'guest_sha256': plan['guest_sha256']})]
    return phases


def start_result(record, phase, intent, result):
    from nova.compute import guest_plan
    if phase == 'start_stop':
        common.exact(result, ('mode', 'acknowledged', 'before', 'after'))
        source = intent['source']
        before = source['before']
        if source['mode'] == 'absent':
            if result != dict(mode='absent_no_send', acknowledged=None,
                              before=None, after=None):
                common.conflict()
            return
        if (result['before'] != before or not off(result['after']) or
                any(result['after'][k] != before[k] for k in (
                    'uuid', 'persistent', 'policy', 'layout_hash'))):
            common.conflict()
        expected = 'already_off_no_send' if off(
            before) else 'destroy_returned_off'
        if result['mode'] != expected or result['acknowledged'] != (
                None if off(before) else 0) or not off(before) and type(
                    result['acknowledged']) is not int:
            common.conflict()
    elif phase == 'start_save':
        common.exact(result, ('mode', 'acknowledged', 'present_after'))
        if (result['mode'] not in ('absent_domain', 'no_saved_memory',
                                  'removed_saved_memory') or
                result['present_after'] is not False or
                result['acknowledged'] != (0 if result['mode'] ==
                    'removed_saved_memory' else None) or
                (result['mode'] == 'absent_domain') !=
                (intent['source']['mode'] == 'absent') or
                result['mode'] == 'removed_saved_memory' and
                type(result['acknowledged']) is not int):
            common.conflict()
    elif phase.startswith('stop_serial:'):
        stop_result(phase, intent, result)
    elif phase in ('start_cpu_down', 'start_cpu_up'):
        stop_result('stop_cpu', intent, result)
    elif phase in ('start_unplug', 'start_plug'):
        if result != {'completed': True}:
            common.conflict()
    elif phase.startswith(('guest_disk:', 'guest_serial:', 'guest_cache_')):
        guest_plan.result(record['action_receipts']['guest_plan'], phase,
            result, record)
    elif phase.startswith('share_directory:'):
        from nova.virt.libvirt import share_mount
        share_mount.directory_result(intent, result)
    elif phase.startswith('mount:'):
        from nova.virt.libvirt import share_mount
        share_mount.validate_result(intent, result)
    elif phase == 'start_define':
        common.exact(result, ('xml', 'config_sha256', 'uuid', 'active'))
        if (result['uuid'] != record['instance_uuid'] or result[
            'active'] is not
                False or common.digest(result['xml']) != result[
                    'config_sha256']):
            common.conflict()
        _start_observed_xml(record, result['xml'])
    elif phase == 'start_launch':
        common.exact(result, ('uuid', 'live_id', 'raw', 'active'))
        if (result['uuid'] != record['instance_uuid'] or result['raw'] != 1 or
                type(result['raw']) is not int or result[
                    'active'] is not True or
                type(result['live_id']) is not int or result['live_id'] < 0):
            common.conflict()
    elif phase == 'start_observe':
        common.exact(result, ('live', 'config'))
        from nova.virt.libvirt import lun_boot
        for view in ('live', 'config'):
            observation = result[view]
            common.exact(observation, ('view', 'read_id', 'binding', 'xml'))
            common.uuid(observation['read_id'])
            launch = common.output(record, 'start_launch')
            binding = dict(token_id=record['id'],
                owner_generation=record['owner_generation'],
                topology_revision=record['action_receipts'][
                    'local_power']['topology']['revision'],
                instance_uuid=record['instance_uuid'], live_id=launch[
                    'live_id'])
            if observation['view'] != view or observation[
                'binding'] != binding:
                common.conflict()
            _start_observed_xml(record, observation['xml'])
            from lxml import etree
            root = etree.fromstring(observation['xml'].encode())
            if (view == 'live' and root.get('id') != str(launch['live_id']) or
                    view == 'config' and root.get('id') not in (None, '-1')):
                common.conflict()
        if result['live']['read_id'] == result['config']['read_id']:
            common.conflict()
        source = record['action_receipts']['local_power']['topology']
        if source['schema_version'] == 1:
            plan = record['action_receipts']['guest_plan']
            lun_boot._promote_schema1(source, plan['boot_transition'][
                'desired'],
                record['action_receipts']['local_power']['boot_inputs'][
                    'bdms'],
                plan['frontend'], result['live'], result['config'], binding)
    else:
        common.conflict()


def _start_observed_xml(record, xml):
    from lxml import etree
    from nova.virt.libvirt import lun_boot
    from nova.virt.libvirt import lun_topology
    plan = record['action_receipts']['guest_plan']
    topology = start_guest_topology(record, plan)
    root = etree.fromstring(xml.encode())
    if root.findtext('uuid') != record['instance_uuid']:
        common.conflict()
    restored = lun_topology.restore_xml(xml, topology)
    actual = lun_topology._snapshot(xml)
    expected = lun_topology._snapshot(plan['frontend'])
    if (actual[0] != expected[0] or
            not lun_topology._same_devices(actual[1], expected[1]) or
            actual[2:] != expected[2:] or
            lun_topology._snapshot(restored) != actual):
        common.conflict()
    desired = plan['boot_transition']['desired']
    if lun_boot.capture(root, record['action_receipts']['local_power'][
            'boot_inputs']['bdms'], desired['origin']) != desired:
        common.conflict()
