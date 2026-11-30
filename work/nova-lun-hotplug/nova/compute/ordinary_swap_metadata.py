# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Forward current-producer metadata candidate; no historical inference."""
import copy
import re

from nova import exception
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_frontend_metadata as metadata


def validate(candidate, volume_id, binding=None):
    common.exact(candidate, ('version', 'selector', 'entry_hash'))
    if type(candidate['version']) is not int or candidate['version'] != 1:
        common.conflict()
    selector = candidate['selector']
    metadata.validate(selector)
    if (selector['version'] not in (2, 3) or selector['volume_id'] != volume_id or
            not isinstance(candidate['entry_hash'], str) or
            not re.fullmatch('[0-9a-f]{64}', candidate['entry_hash'])):
        common.conflict()
    if binding is not None and (binding['volume_id'] != volume_id or
            binding['tag'] != selector['tag'] or binding.get('disk_bus') not in
            (None, metadata._CURRENT_BUSES[selector['kind']])):
        common.conflict()


def candidate(binding, value):
    """None means no authenticated candidate, never absence or cleanup proof."""
    if not binding['tag']:
        return None
    value = common.metadata_value(value)
    found = [entry for entry in common.metadata_devices(value)
             if isinstance(entry, dict) and entry.get('nova_object.name') == 'DiskMetadata'
             and entry.get('nova_object.data', {}).get('serial') == binding['volume_id']]
    if len(found) != 1:
        return None
    bus = found[0]['nova_object.data'].get('bus')
    if not isinstance(bus, dict) or bus.get('nova_object.name') not in metadata._CURRENT_BUSES:
        return None
    kind = bus['nova_object.name']
    selector = dict(version=2 if kind == 'SCSIDeviceBus' else 3,
        kind=kind, volume_id=binding['volume_id'], tag=binding['tag'])
    result = dict(version=1, selector=selector, entry_hash=common.digest(found[0]))
    try:
        validate(result, binding['volume_id'], binding)
        metadata.entries(value, selector, required=True)
    except exception.DeviceMutationConflict:
        return None  # Initial unsupported candidate preserves metadata unchanged.
    return result


def selected(candidate, binding, value):
    """After capture, any mismatch is uncertainty, never a missing candidate."""
    validate(candidate, binding['volume_id'], binding)
    value = common.metadata_value(value)
    entry, = metadata.entries(value, candidate['selector'], required=True)
    if common.digest(entry) != candidate['entry_hash']:
        common.conflict()
    return entry


def refresh(candidate, binding, value, save_volume_id):
    """Compute the exact current-entry CAS and preserve every unrelated entry."""
    common.uuid(save_volume_id)
    value = common.metadata_value(value)
    checked = selected(candidate, binding, value)
    devices = common.metadata_devices(value)
    entry = next(item for item in devices if item == checked)
    for peer in devices:
        if (peer is not entry and isinstance(peer, dict) and
                peer.get('nova_object.name') == 'DiskMetadata' and
                peer.get('nova_object.data', {}).get('serial') == save_volume_id):
            common.conflict()
    changed = copy.deepcopy(entry)
    changed['nova_object.data']['serial'] = save_volume_id
    after = copy.deepcopy(value)
    after['nova_object.data']['devices'][devices.index(entry)] = changed
    result = dict(version=1, before_hash=candidate['entry_hash'], after_hash=common.digest(changed))
    return after, result


def corroborate(candidate, binding, observations, value, save_volume_id):
    """Corroborate the sealed current entry against the owned Guest target."""
    selected(candidate, binding, value)
    if metadata.capture_current(binding, observations, value) != candidate['selector']:
        common.conflict()
    unused_after, result = refresh(candidate, binding, value, save_volume_id)
    return result
