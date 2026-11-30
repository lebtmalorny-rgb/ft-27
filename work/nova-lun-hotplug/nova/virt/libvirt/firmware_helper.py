# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed supervisor-only native probe ABI."""
import json
import stat
import struct
import subprocess

from nova.virt.libvirt import firmware_observer
from nova.virt.libvirt import firmware_protocol as wire

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code

HELPER = '/usr/libexec/nova-lun-firmware-probe'
ROLES = ('loader', 'template', 'nvram')
FIELDS = ('role', 'dev_major', 'dev_minor', 'ino', 'mount_id', 'mount_flags',
          'uid', 'gid', 'mode', 'size', 'attributes', 'attributes_mask',
          'mount_id_old')


def probe(principal, roles):
    uid, gid, groups = (principal[k] for k in ('uid', 'gid', 'groups'))
    wire.require(type(uid) is int and type(gid) is int and
        0 < uid < 2**32 - 1 and 0 < gid < 2**32 - 1 and
        type(groups) is list and groups == sorted(set(groups)) and
        0 < len(groups) <= 256 and gid in groups and
        all(type(g) is int and 0 <= g < 2**32 - 1 for g in groups),
        'probe_principal')
    wire.require(set(roles) <= set(ROLES) and 0 < len(roles) <= 3,
                 'probe_roles')
    data = b'NVFWP001' + struct.pack('!4I', uid, gid, len(groups), len(roles))
    data += struct.pack('!%sI' % len(groups), *groups)
    for role, path in roles.items():
        path = firmware_observer.canonical_path(path).encode()
        data += struct.pack('!2I', ROLES.index(role), len(path)) + path
    try:
        result = subprocess.run([HELPER], input=data, env={}, cwd='/',
            close_fds=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise wire.Refused('native_probe_unavailable_or_timeout') from exc
    wire.require(result.returncode == 0, 'native_probe_exit_%s' %
                 result.returncode)
    wire.require(len(result.stdout) <= 8192, 'native_probe_output_size')
    try:
        output = json.loads(result.stdout, object_pairs_hook=wire._pairs)
        wire.exact(output, ('version', 'uid', 'gid', 'groups', 'resources'))
        wire.require(type(output['version']) is int and output[
            'version'] == 1 and
            output['uid'] == uid and output['gid'] == gid and
            output['groups'] == groups, 'probe_actual_credentials')
        wire.require(type(output['resources']) is list and
            [r['role'] for r in output['resources']] == list(roles),
            'probe_role_substitution')
        for resource in output['resources']:
            wire.exact(resource, FIELDS)
            wire.require(all(type(resource[k]) is int and resource[k] >= 0
                for k in FIELDS if k != 'role'), 'probe_metadata')
            wire.require(stat.S_ISREG(resource['mode']) and
                         resource['mount_id'] >= 2**32 and
                         not resource['mount_flags'] & 0x100000,
                         'probe_mount_or_type')
            if resource['role'] == 'nvram':
                wire.require(resource['uid'] == uid and resource[
                    'gid'] == gid and
                    resource['size'] > 0 and
                    resource['attributes_mask'] & 0x30 == 0x30 and
                    not resource['attributes'] & (
                        0x4 | 0x10 | 0x20 | 0x800) and
                    not resource['mount_flags'] & 1, 'nvram_access')
        return output
    except (ValueError, KeyError, TypeError) as exc:
        raise wire.Refused('native_probe_schema') from exc
