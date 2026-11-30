# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

"""Read-only identity of internally connected whole FC/iSCSI block LUNs.

No block data is read and no command or sysfs write is issued. A single
read-only DM_TABLE_STATUS ioctl verifies active multipath target type.
The caller supplies os-brick's protected BDM path, never a tenant path.
Unsupported, missing or unreadable metadata raises a fixed, path-free error.
"""

import fcntl
import itertools
import os
from pathlib import Path
import re
import stat
import struct

from nova import exception
import nova.privsep


def normalize_wwid(value):
    """Normalize supported page-83 NAA/EUI sysfs and udev identifiers.

    os-brick LinuxSCSI.get_sysfs_wwid maps naa. to 3 and eui. to 2.
    Unknown/T10 representations are deliberately unsupported, not guessed.
    """
    if not isinstance(value, str):
        raise exception.LunHotplugUnsupported()
    value = value.strip().lower()
    if value.startswith('mpath-'):
        value = value[6:]
    if value.startswith('naa.'):
        value = '3' + value[4:]
    elif value.startswith('eui.'):
        value = '2' + value[4:]
    if (not re.fullmatch('[23][0-9a-f]+', value) or
            len(value) not in (17, 25, 33)):
        raise exception.LunHotplugUnsupported()
    return value


def normalize_target(protocol, value):
    if not isinstance(value, str):
        raise exception.LunHotplugUnsupported()
    if protocol == 'fibre_channel':
        value = value.lower().removeprefix('0x').replace(':', '')
        if re.fullmatch('[0-9a-f]{16}', value):
            return value
    elif protocol == 'iscsi':
        if (value.startswith(('iqn.', 'eui.', 'naa.')) and
                re.fullmatch(r'[\w.:-]+', value, re.ASCII)):
            return value
    raise exception.LunHotplugUnsupported()


def _read(path):
    value = path.read_text().strip()
    if not value:
        raise exception.LunHotplugUnsupported()
    return value


def _number(path):
    value = _read(path)
    if not re.fullmatch(r'\d+:\d+', value):
        raise exception.LunHotplugUnsupported()
    return tuple(int(x) for x in value.split(':'))


# Bound inventory work. Exceeding the bound is uncertainty, never absence.
_INVENTORY_LIMIT = 4096


def _inventory_names(path):
    # Path.iterdir uses eager os.listdir on supported Python versions.
    # scandir bounds consumption at the OS iterator and closes on rejection.
    with os.scandir(path) as entries:
        names = sorted(p.name for p in itertools.islice(
            entries, _INVENTORY_LIMIT + 1))
    if len(names) > _INVENTORY_LIMIT:
        raise exception.LunHotplugUnsupported()
    return names


def _whole(node, root):
    # Listing, unlike exists(), does not turn permission errors into absence.
    entries = set(_inventory_names(node))
    if 'partition' in entries or node.name.startswith('loop'):
        raise exception.LunHotplugUnsupported()
    number = _number(node / 'dev')
    if (root / 'dev/block' / ('%s:%s' % number)).resolve() != node.resolve():
        raise exception.LunHotplugUnsupported()
    return entries, number


def _scsi(node, expected, root):
    entries, number = _whole(node, root)
    if 'dm' in entries:
        raise exception.LunHotplugUnsupported()
    with os.scandir(node / 'slaves') as slaves:
        if next(slaves, None) is not None:
            raise exception.LunHotplugUnsupported()
    device = (node / 'device').resolve(strict=True)
    if (device / 'subsystem').resolve() != root / 'bus/scsi':
        raise exception.LunHotplugUnsupported()
    if _read(device / 'type') != '0':
        raise exception.LunHotplugUnsupported()
    if not re.fullmatch(r'\d+:\d+:\d+:\d+', device.name):
        raise exception.LunHotplugUnsupported()
    host, channel, target, lun = map(int, device.name.split(':'))
    sessions = [p.name for p in device.parents
                if re.fullmatch('session[0-9]+', p.name)]
    protocol = expected['protocol']
    if protocol == 'fibre_channel':
        if sessions:
            raise exception.LunHotplugUnsupported()
        transport = root / 'class/fc_transport' / (
            'target%s:%s:%s' % (host, channel, target))
        target_id = normalize_target(protocol, _read(transport / 'port_name'))
    elif protocol == 'iscsi' and len(sessions) == 1:
        target_id = normalize_target(protocol, _read(
            root / 'class/iscsi_session' / sessions[0] / 'targetname'))
    else:
        raise exception.LunHotplugUnsupported()
    path = {'target': target_id, 'lun': lun}
    if path not in expected['paths']:
        raise exception.LunHotplugConflict()
    return normalize_wwid(_read(device / 'wwid')), path, number


def _dm_target_type(dm_uuid, number):
    """Inspect the active DM target, never its table (which may hold keys).

    Linux uapi/linux/dm-ioctl.h: dm_ioctl=312 bytes, target_spec=40,
    DM_TABLE_STATUS command=12. NOFLUSH avoids flushing target state; neither
    STATUS_TABLE nor QUERY_INACTIVE_TABLE is set. Only one active segment
    is supported. The fixed buffer is never logged or returned to the caller.
    """
    buffer = bytearray(16384)
    encoded = dm_uuid.encode('ascii')
    if len(encoded) > 128:
        raise exception.LunHotplugUnsupported()
    struct.pack_into('=3I3IiI', buffer, 0,
                     4, 0, 0, len(buffer), 312, 0, 0, 1 << 11)
    buffer[176:176 + len(encoded)] = encoded
    fd = os.open('/dev/mapper/control', os.O_RDONLY | os.O_CLOEXEC)
    try:
        fcntl.ioctl(fd, 0xc138fd0c, buffer, True)
    finally:
        os.close(fd)
    major, _, _, size, start, count, _, flags = struct.unpack_from(
        '=3I3IiI', buffer)
    dev = struct.unpack_from('=Q', buffer, 40)[0]
    expected_dev = (number[0] << 8 | (number[1] & 0xff) |
                    ((number[1] & ~0xff) << 12))
    if (major != 4 or not 353 <= size <= len(buffer) or start != 312 or
            count != 1 or dev != expected_dev or
            not flags & (1 << 5) or flags & ((1 << 8) | (1 << 4)) or
            bytes(buffer[176:305]).split(b'\0')[0] != encoded):
        raise exception.LunHotplugUnsupported()
    sector, length, status, next_offset, target = struct.unpack_from(
        '=QQiI16s', buffer, start)
    if (sector != 0 or length == 0 or status != 0 or
            next_offset != (size - start + 7) & ~7 or
            0 not in buffer[start + 40:size]):
        raise exception.LunHotplugUnsupported()
    kind = target.split(b'\0')[0]
    if kind not in (b'multipath', b'crypt'):
        raise exception.LunHotplugUnsupported()
    return kind.decode('ascii')


def _multipath_target(dm_uuid, number):
    if _dm_target_type(dm_uuid, number) != 'multipath':
        raise exception.LunHotplugUnsupported()


def _inspect(device_path, expected, saved_wwid, root):
    """Implementation with an injectable sysfs root for metadata-only tests."""
    try:
        root = Path(root)
        before = os.stat(device_path)
        if not stat.S_ISBLK(before.st_mode):
            raise exception.LunHotplugUnsupported()
        number = (os.major(before.st_rdev), os.minor(before.st_rdev))
        node = (root / 'dev/block' / ('%s:%s' % number)).resolve(strict=True)
        entries, actual = _whole(node, root)
        if actual != number:
            raise exception.LunHotplugUnsupported()
        slaves = []
        if 'dm' in entries:
            dm_uuid = _read(node / 'dm/uuid')
            if not dm_uuid.startswith('mpath-'):
                raise exception.LunHotplugUnsupported()
            _multipath_target(dm_uuid, number)
            wwid = normalize_wwid(dm_uuid)
            slaves = [node / 'slaves' / name
                      for name in _inventory_names(node / 'slaves')]
            if not slaves:
                raise exception.LunHotplugUnsupported()
            identities = [_scsi(slave.resolve(strict=True), expected, root)
                          for slave in slaves]
            if any(identity[0] != wwid for identity in identities):
                raise exception.LunHotplugUnsupported()
        else:
            identity = _scsi(node, expected, root)
            wwid, identities = identity[0], [identity]
        if saved_wwid is not None and normalize_wwid(saved_wwid) != wwid:
            raise exception.LunHotplugConflict()
        after = os.stat(device_path)
        if (not stat.S_ISBLK(after.st_mode) or
                after.st_rdev != before.st_rdev or
                _number(node / 'dev') != number or
                (root / 'dev/block' / ('%s:%s' % number)).resolve() != node):
            raise exception.LunHotplugUnsupported()
        if slaves and slaves != [node / 'slaves' / name for name in
                                 _inventory_names(node / 'slaves')]:
            raise exception.LunHotplugUnsupported()
        checked = [_scsi(p.resolve(strict=True), expected, root)
                   for p in (slaves or [node])]
        if checked != identities:
            raise exception.LunHotplugUnsupported()
        # Return only allocation-safe facts. Local major/minor is not a
        # durable identity and the host device path must remain in the BDM.
        paths = [dict(target=t, lun=l) for t, l in sorted(
            {(i[1]['target'], i[1]['lun']) for i in identities})]
        return {'protocol': expected['protocol'], 'wwid': wwid,
                'paths': paths, 'multipath': bool(slaves)}
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        raise exception.LunHotplugUnsupported() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_device(device_path, expected, saved_wwid=None):
    """Read trusted os-brick path against normalized target/LUN allowlist.

    ``expected`` is {protocol, paths: [{target, lun}]}; no credentials.
    Returns {protocol, wwid, paths, multipath}, or raises Unsupported. The
    caller must persist the derived WWID and require it on every reconnect.
    """
    return _inspect(device_path, expected, saved_wwid, Path('/sys'))


def _connection_snapshot(expected, saved_wwid, root):
    """Complete FC/iSCSI SCSI-device and DM inventory, without block I/O.

    Inspect SCSI devices, not only block names: a remaining device without a
    usable block child is UNKNOWN. FC transport and iSCSI session membership
    comes from sysfs, never the connection's saved /dev path. Orphan multipath
    maps with this WWID count as connected even when they have no slaves.
    The returned metadata is private comparison evidence, not an API result.
    """
    classes = _inventory_names(root / 'class')
    required = ('fc_transport' if expected['protocol'] == 'fibre_channel'
                else 'iscsi_session')
    if required not in classes:
        raise exception.LunHotplugUnsupported()
    scsi = _inventory_names(root / 'class/scsi_device')
    blocks = _inventory_names(root / 'class/block')
    fc = (_inventory_names(root / 'class/fc_transport')
          if 'fc_transport' in classes else [])
    sessions = (_inventory_names(root / 'class/iscsi_session')
                if 'iscsi_session' in classes else [])
    targets = {name: normalize_target('fibre_channel', _read(
        root / 'class/fc_transport' / name / 'port_name')) for name in fc}
    iqns = {name: normalize_target('iscsi', _read(
        root / 'class/iscsi_session' / name / 'targetname'))
        for name in sessions}
    evidence = [classes, scsi, blocks, targets, iqns]
    present = False
    for name in scsi:
        if not re.fullmatch(r'\d+:\d+:\d+:\d+', name):
            raise exception.LunHotplugUnsupported()
        device = (root / 'class/scsi_device' / name / 'device').resolve(
            strict=True)
        if device.name != name:
            raise exception.LunHotplugUnsupported()
        h, c, t, lun = map(int, name.split(':'))
        ancestors = [p.name for p in device.parents]
        session_names = [p for p in ancestors
                         if re.fullmatch('session[0-9]+', p)]
        fc_name = 'target%s:%s:%s' % (h, c, t)
        if session_names:
            if len(session_names) != 1 or fc_name in targets:
                raise exception.LunHotplugUnsupported()
            protocol, target = 'iscsi', iqns[session_names[0]]
        elif fc_name in targets:
            protocol, target = 'fibre_channel', targets[fc_name]
        elif any(p.startswith('rport-') for p in ancestors):
            # An FC device with missing transport metadata is not local SCSI.
            raise exception.LunHotplugUnsupported()
        elif any(re.fullmatch(r'(ata|virtio)\d+', p) for p in ancestors):
            evidence.append((name, 'local_transport', str(device)))
            continue
        else:
            # Unknown SCSI is not proof of an unrelated local device.
            raise exception.LunHotplugUnsupported()
        kind = _read(device / 'type')
        path = {'target': target, 'lun': lun}
        authorized = (protocol == expected['protocol'] and
                      path in expected['paths'])
        if kind != '0':
            if authorized:
                raise exception.LunHotplugConflict()
            evidence.append((name, protocol, target, kind))
            continue
        wwid = normalize_wwid(_read(device / 'wwid'))
        evidence.append((name, protocol, target, wwid, str(device)))
        if not authorized and wwid != saved_wwid:
            continue
        if not authorized or wwid != saved_wwid:
            raise exception.LunHotplugConflict()
        children = _inventory_names(device / 'block')
        if len(children) != 1 or children[0] not in blocks:
            raise exception.LunHotplugUnsupported()
        block = (root / 'class/block' / children[0]).resolve(strict=True)
        if (block / 'device').resolve(strict=True) != device:
            raise exception.LunHotplugUnsupported()
        actual, actual_path, number = _scsi(block, expected, root)
        if actual != saved_wwid or actual_path != path:
            raise exception.LunHotplugConflict()
        evidence.append((children[0], number))
        present = True
    for name in blocks:
        node = (root / 'class/block' / name).resolve(strict=True)
        entries = _inventory_names(node)
        if 'dm' not in entries:
            if name.startswith('dm-'):
                raise exception.LunHotplugUnsupported()
            if 'device' in entries:
                device = (node / 'device').resolve(strict=True)
                subsystem = (device / 'subsystem').resolve(strict=True)
                if subsystem == root / 'bus/scsi':
                    if device.name not in scsi:
                        raise exception.LunHotplugUnsupported()
                elif subsystem not in [root / 'bus' / bus for bus in
                                       ('nvme', 'virtio', 'xen', 'nd',
                                        'mmc', 'ccw')]:
                    raise exception.LunHotplugUnsupported()
                evidence.append((name, str(device), str(subsystem)))
            elif ('partition' not in entries and
                  not re.fullmatch(r'(loop|zram|ram)\d+', name)):
                raise exception.LunHotplugUnsupported()
            continue
        dm_uuid = _read(node / 'dm/uuid')
        evidence.append((name, dm_uuid))
        if not dm_uuid.startswith('mpath-'):
            continue
        if normalize_wwid(dm_uuid) == saved_wwid:
            _, number = _whole(node, root)
            _multipath_target(dm_uuid, number)
            evidence.append((name, number, _inventory_names(node / 'slaves')))
            present = True
    return present, evidence


def _observe_connection(expected, saved_wwid, root):
    try:
        saved_wwid = normalize_wwid(saved_wwid)
        if (expected['protocol'] not in ('fibre_channel', 'iscsi') or
                not expected['paths']):
            raise exception.LunHotplugUnsupported()
        for path in expected['paths']:
            if (normalize_target(expected['protocol'], path['target']) !=
                    path['target'] or type(path['lun']) is not int or
                    path['lun'] < 0):
                raise exception.LunHotplugUnsupported()
        first = _connection_snapshot(expected, saved_wwid, Path(root))
        second = _connection_snapshot(expected, saved_wwid, Path(root))
        if first != second:
            return {'state': 'UNKNOWN'}
        return {'state': 'CONNECTED' if first[0] else 'ABSENT'}
    except exception.LunHotplugConflict:
        return {'state': 'MISMATCH'}
    except (exception.LunHotplugUnsupported, OSError, ValueError, KeyError,
            TypeError, RuntimeError):
        return {'state': 'UNKNOWN'}


@nova.privsep.sys_admin_pctxt.entrypoint
def observe_connection(expected, saved_wwid):
    """Read-only bounded two-snapshot FC/iSCSI and multipath inventory.

    Returns CONNECTED, ABSENT, MISMATCH or UNKNOWN. CONNECTED only means
    matching resources remain; it does not authorize disk attachment. ABSENT
    requires two complete equal inventories. This is observation at a point
    in time, not exclusion of outstanding native or remote mutations.
    """
    return _observe_connection(expected, saved_wwid, Path('/sys'))


# Bound the dependency closure of one same-domain source, not host inventory.
_BACKING_LIMIT = 64


def _backing_snapshot(device_path, kind, root):
    source = os.stat(device_path)
    if kind == 'block' and stat.S_ISBLK(source.st_mode):
        dev = source.st_rdev
        source_key = (source.st_mode, dev)
    elif kind == 'file' and stat.S_ISREG(source.st_mode):
        dev = source.st_dev
        source_key = (source.st_mode, dev, source.st_ino)
    else:
        raise exception.LunHotplugUnsupported()
    evidence, wwids, visited = [], set(), set()

    def walk(number, ancestors):
        if number in ancestors or len(evidence) >= _BACKING_LIMIT:
            raise exception.LunHotplugUnsupported()
        if number in visited:
            return
        node = (root / 'dev/block' / ('%s:%s' % number)).resolve(strict=True)
        entries = _inventory_names(node)
        if _number(node / 'dev') != number:
            raise exception.LunHotplugUnsupported()
        ancestors = ancestors | {number}
        visited.add(number)
        evidence.append((number, str(node), entries))
        if 'partition' in entries:
            evidence.append(('partition', _read(node / 'partition')))
            walk(_number(node.parent / 'dev'), ancestors)
            return
        slaves = _inventory_names(node / 'slaves')
        evidence.append(('slaves', slaves))
        dm_wwid = None
        if 'dm' in entries:
            dm_uuid = _read(node / 'dm/uuid')
            evidence.append(('dm', dm_uuid))
            if dm_uuid.startswith('mpath-'):
                _multipath_target(dm_uuid, number)
                dm_wwid = normalize_wwid(dm_uuid)
                wwids.add(dm_wwid)
            if not slaves:
                raise exception.LunHotplugUnsupported()
        elif 'md' in entries:
            if not slaves:
                raise exception.LunHotplugUnsupported()
        elif slaves:
            raise exception.LunHotplugUnsupported()
        if slaves:
            for name in slaves:
                slave = (node / 'slaves' / name).resolve(strict=True)
                if dm_wwid is not None:
                    actual = normalize_wwid(_read(slave / 'device/wwid'))
                    if actual != dm_wwid:
                        raise exception.LunHotplugUnsupported()
                walk(_number(slave / 'dev'), ancestors)
            return
        device = (node / 'device').resolve(strict=True)
        subsystem = (device / 'subsystem').resolve(strict=True)
        # A missing WWID on an apparently unrelated disk is still unknown.
        # No transport expectation from the departing LUN is imposed here.
        if subsystem != root / 'bus/scsi' or _read(device / 'type') != '0':
            raise exception.LunHotplugUnsupported()
        wwid = normalize_wwid(_read(device / 'wwid'))
        evidence.append(('scsi', str(device), wwid))
        wwids.add(wwid)

    walk((os.major(dev), os.minor(dev)), set())
    return source_key, evidence, sorted(wwids)


def _inspect_backing(device_path, kind, root):
    try:
        root = Path(root)
        first = _backing_snapshot(device_path, kind, root)
        second = _backing_snapshot(device_path, kind, root)
        if first != second:
            raise exception.LunHotplugUnsupported()
        return {'wwids': first[2]}
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        raise exception.LunHotplugUnsupported() from None


@nova.privsep.sys_admin_pctxt.entrypoint
def inspect_backing(device_path, kind):
    """Identify one explicit XML source's primary block dependency closure.

    File identity starts at stat.st_dev, never at pathname inequality. Follow
    partitions and DM/MD slaves to SCSI disk WWIDs in two equal observations.
    Missing metadata, non-SCSI leaves, non-block filesystems, empty maps,
    cycles and excessive depth are unsupported, never disjoint evidence.
    This does not discover hidden filesystem devices or host mount/journal
    use. Dedicated LUNs must not be used by the host. No mount discovery,
    host inventory, block reads or writes are performed.
    """
    return _inspect_backing(device_path, kind, Path('/sys'))
