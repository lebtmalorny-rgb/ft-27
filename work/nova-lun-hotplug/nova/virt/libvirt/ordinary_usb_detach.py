# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Preserve an observed USB disk for one already-owned stopped removal.

The ordinary config parser omits USB addresses. This private route retains the
actual selected DOM; it neither teaches that parser new forms nor grants detach.
"""
import copy

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova.virt.libvirt import config
from nova.virt.libvirt import device_mutation as descriptors


class _ObservedDisk(config.LibvirtConfigGuestDisk):
    def __init__(self, disk):
        super().__init__()
        self._observed = copy.deepcopy(disk)
        self.parse_dom(copy.deepcopy(disk))

    def format_dom(self):
        return copy.deepcopy(self._observed)


def selected(scope):
    from nova.compute import storage_mutation
    if type(scope) is not storage_mutation._DetachInvocation:
        return False
    args = scope.snapshot['phases']['compute_volume_detach']['intent']['arguments']
    selector = args.get('frontend_metadata')
    return (isinstance(selector, dict) and selector.get('version') == 3 and
            selector.get('kind') == 'USBDeviceBus')


def configuration(scope, guest, disk_dev, *, persistent):
    scope.check_native()
    if not selected(scope) or persistent is not True:
        common.conflict()
    baseline = scope.baseline
    if (baseline['scopes'] != ['config'] or
            baseline['snapshot']['removal']['binding']['device_name'] != '/dev/' + disk_dev):
        common.conflict()
    xml = guest.get_xml_desc(dump_inactive=True)
    scope.check_native()
    root = descriptors._ordinary_root(xml)
    descriptors._check_domain(baseline, root, 'config')
    found = [disk for disk in root.findall('./devices/disk')
             if any(target.get('dev') == disk_dev for target in disk.findall('target'))]
    if len(found) > 1:
        common.conflict()
    if not found:
        # Initial absence is refused by _detach_with_retry. After own send this
        # is only an observation; full disk_detach proof precedes backend work.
        return None
    scope.check_before({'config': xml})
    # The new private raw-DOM profile also pins its original whole config.
    # Generic target_v1 deliberately permits unrelated changes; it is not the
    # whole-before check required for this finite stopped-USB route.
    if descriptors._ordinary_hash(root) != baseline['snapshot']['ordinary']['scope_hashes']['config']:
        common.conflict()
    disk = found[0]
    descriptors.check_detach_configuration(baseline, etree.tostring(disk))
    result = _ObservedDisk(disk)
    scope.check_device_configuration(result)
    scope.check_native()
    return result
