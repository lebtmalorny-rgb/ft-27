# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Read-only ordinary storage identities; no managed-LUN eligibility policy."""
import os
from pathlib import Path
import re
import stat

from nova.compute import device_mutation_contract as common
from nova import exception
import nova.privsep
from nova.privsep import lun_hotplug as scsi
from nova.privsep import ordinary_dm


def _inspect_scsi(path, expected, root, allow_absent=False):
    root = Path(root)
    if expected['protocol'] not in ('iscsi', 'fibre_channel'):
        common.conflict()
    if allow_absent:
        try:
            os.stat(path)
        except FileNotFoundError:
            return None

    def snapshot():
        observed = os.stat(path)
        if not stat.S_ISBLK(observed.st_mode):
            common.conflict()
        number = os.major(observed.st_rdev), os.minor(observed.st_rdev)
        selected = (root / 'dev/block' / ('%s:%s' % number)).resolve(strict=True)
        visiting = set()

        def graph(node, depth=0):
            node = node.resolve(strict=True)
            if node in visiting or depth >= 16:
                common.conflict()
            visiting.add(node)
            entries = scsi._inventory_names(node)
            dev = scsi._number(node / 'dev')
            if (root / 'dev/block' / ('%s:%s' % dev)).resolve(strict=True) != node:
                common.conflict()
            sectors = int(scsi._read(node / 'size'))
            if sectors <= 0:
                common.conflict()
            result = dict(number=list(dev), sectors=sectors)
            if 'partition' in entries:
                start = int(scsi._read(node / 'start'))
                parent = graph(node.parent, depth + 1)
                if start < 0 or start + sectors > parent['sectors']:
                    common.conflict()
                result.update(kind='partition',
                    partition=int(scsi._read(node / 'partition')),
                    start=start, parent=parent)
            elif 'dm' in entries:
                dm_uuid = scsi._read(node / 'dm/uuid')
                table = ordinary_dm.active_table(dm_uuid, list(dev))
                names = scsi._inventory_names(node / 'slaves')
                if not names or len(names) > 64:
                    common.conflict()
                slaves = [graph(node / 'slaves' / name, depth + 1)
                          for name in names]
                by_number = {tuple(s['number']): s for s in slaves}
                used = set()
                end = 0
                for segment in table['segments']:
                    if segment['start'] != end:
                        common.conflict()
                    paths = ([path['number'] for group in segment['groups']
                              for path in group['paths']]
                             if segment['kind'] == 'multipath' else
                             [segment['number']])
                    offset = (segment['start'] if segment['kind'] == 'multipath'
                              else segment['offset'])
                    for path_number in paths:
                        number = tuple(path_number)
                        slave = by_number.get(number)
                        if (slave is None or offset + segment['sectors'] >
                                slave['sectors']):
                            common.conflict()
                        used.add(number)
                    end += segment['sectors']
                if end != sectors or used != set(by_number):
                    common.conflict()
                result.update(kind='dm', table=table, slaves=slaves)
            else:
                if scsi._inventory_names(node / 'slaves'):
                    common.conflict()
                device = (node / 'device').resolve(strict=True)
                if (device / 'subsystem').resolve() != root / 'bus/scsi':
                    common.conflict()
                address = device.name
                if (scsi._read(device / 'type') != '0' or
                        not re.fullmatch(r'\d+:\d+:\d+:\d+', address)):
                    common.conflict()
                host, channel, target, lun = map(int, address.split(':'))
                sessions = [p.name for p in device.parents
                            if re.fullmatch('session[0-9]+', p.name)]
                if expected['protocol'] == 'iscsi':
                    if len(sessions) != 1:
                        common.conflict()
                    value = scsi._read(root / 'class/iscsi_session' /
                                       sessions[0] / 'targetname')
                else:
                    if sessions:
                        common.conflict()
                    value = scsi._read(root / 'class/fc_transport' /
                        ('target%s:%s:%s' % (host, channel, target)) / 'port_name')
                transport = dict(target=scsi.normalize_target(
                    expected['protocol'], value), lun=lun)
                if transport not in expected['paths']:
                    common.conflict()
                identifier = scsi._read(device / 'wwid')
                if len(identifier) > 1024:
                    common.conflict()
                result.update(kind='scsi', identifier=identifier,
                              transport=transport)
            visiting.remove(node)
            return result

        return dict(version=1, protocol=expected['protocol'],
                    graph=graph(selected))

    first = snapshot()
    if snapshot() != first:
        common.conflict()
    return first


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_scsi(path, expected, allow_absent=False):
    return _inspect_scsi(path, expected, '/sys', allow_absent)
