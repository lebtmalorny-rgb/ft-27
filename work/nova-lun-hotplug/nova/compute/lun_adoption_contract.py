# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Canonical read-only adoption inventory and safe public projections."""
import copy

from lxml import etree

from nova.compute import device_mutation_contract as contract


def digest(candidate):
    from nova.virt.libvirt import lun_topology
    canonical = copy.deepcopy(candidate)
    for topology in (canonical['topology'], canonical['snapshot']['topology']):
        if topology is None:
            continue
        for descriptor in topology['preserved_devices']:
            descriptor['address'] = dict(lun_topology._semantic_address(
                etree.Element('address', **descriptor['address'])))
        topology['preserved_devices'].sort(key=lambda d: d['identity'])
        topology['controllers'].sort(key=lambda c: c['index'])
        if topology['machine']:
            for key in ('pci_controllers', 'usb_controllers'):
                topology['machine'][key] = sorted(
                    lun_topology._port_signature(x)
                    for x in topology['machine'].get(key, []))
    return 'sha256:' + contract.digest(dict(
        domain='nova-lun-adoption-inventory-v1', inventory=canonical))


def status(record):
    receipt = record['action_receipts'].get('adoption', {})
    return dict(id=record['id'], instance_uuid=record['instance_uuid'],
                status=record['status'], reason_code=(record['reason_code']
                    if record['reason_code'] in ('adoption_disposed',
                        'adoption_rejected') else None),
                topology_revision=receipt.get('topology_revision'))


def preview(candidate):
    topology = candidate['topology']
    bindings = {b['volume_id']: b for b in candidate['snapshot']['bindings']
                if b['device_type'] == 'lun'}
    return dict(version=1, inventory_digest=digest(candidate),
        expected_revision=(candidate['snapshot']['topology']['revision']
            if candidate['snapshot']['topology'] is not None else None),
        eligible=True, reason_codes=[], volumes=[dict(volume_id=volume,
            root=bindings[volume]['boot_index'] == 0,
            **{k: a[k] for k in ('controller', 'bus', 'target', 'unit')})
            for volume, a in sorted(topology['allocations'].items())],
        controllers=[dict(index=c['index'], model=c['model'],
            occupant_count=sum(d['address'].get('type') == 'drive' and
                int(d['address']['controller'], 0) == c['index'] and
                d['shape'].get('target', {}).get('bus') == 'scsi'
                for d in topology['preserved_devices']))
            for c in topology['controllers']])


def public_preview(value):
    """Whitelist remote compute output before it reaches an administrator."""
    try:
        result = {key: value[key] for key in ('version', 'eligible',
            'inventory_digest', 'expected_revision')}
        if (type(result['version']) is not int or result['version'] != 1 or
                type(result['eligible']) is not bool):
            contract.conflict()
        revision = result['expected_revision']
        if revision is not None and (type(revision) is not int or
            revision < 0):
            contract.conflict()
        if result['eligible']:
            contract.request('lun_adopt', {key: result[key] for key in
                ('version', 'inventory_digest', 'expected_revision')})
        elif result['inventory_digest'] is not None:
            contract.conflict()
        volumes, controllers = [], []
        for volume in value['volumes']:
            item = {key: volume[key] for key in
                    ('volume_id', 'root', 'controller', 'bus', 'target',
                        'unit')}
            contract.uuid(item['volume_id'])
            if type(item['root']) is not bool or any(
                    type(item[k]) is not int or item[k] < 0
                    for k in ('controller', 'bus', 'target', 'unit')):
                contract.conflict()
            volumes.append(item)
        for controller in value['controllers']:
            item = {key: controller[key] for key in
                    ('index', 'model', 'occupant_count')}
            if item['model'] != 'virtio-scsi' or any(
                    type(item[k]) is not int or item[k] < 0
                    for k in ('index', 'occupant_count')):
                contract.conflict()
            controllers.append(item)
        return dict(result, volumes=volumes, controllers=controllers,
            reason_codes=[r for r in value['reason_codes'] if r in
                          ('inventory_ineligible', 'volume_type_ineligible')])
    except (KeyError, TypeError):
        contract.conflict()
