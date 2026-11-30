# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Source-qualified local_file_dac_v1 host evidence; no security changes."""
import ast
import fnmatch
import grp
import os
import pwd

from nova.virt.libvirt import firmware_protocol as wire

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code

# Defaults from the qualified privileged v10.0.0 QEMU driver. This parser is a
# strict subset of virConf, not a replacement for arbitrary deployment config.
DEFAULTS = dict(dynamic_ownership=1, security_default_confined=1,
                security_require_confined=0)


def parse_qemu(data):
    values = {}
    try:
        for line in data.decode('utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            name, value = line.split('=', 1)
            name = name.strip()
            wire.require(name not in values and name in
                set(DEFAULTS) | {'user', 'group', 'security_driver',
                                'namespaces', 'remember_owner'},
                'unsupported_qemu_configuration')
            values[name] = ast.literal_eval(value.strip())
    except (ValueError, SyntaxError, UnicodeError) as exc:
        raise wire.Refused('unsupported_qemu_configuration') from exc
    result = dict(DEFAULTS, **values)
    wire.require(all(isinstance(result.get(k), str) and result[k]
        for k in ('user', 'group')) and result.get('security_driver') in
        ('none', ['none']) and result.get('namespaces') == ['mount'] and
        result['security_default_confined'] in (0, 1) and
        result['security_require_confined'] == 0 and
        result['dynamic_ownership'] in (0, 1) and
        result.get('remember_owner') in (0, 1),
            'unqualified_qemu_configuration')
    return result


def local_nss(data):
    found = {}
    try:
        for line in data.decode('utf-8').splitlines():
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            name, backends = line.split(':', 1)
            if name.strip() in ('passwd', 'group'):
                wire.require(name.strip() not in found, 'duplicate_nss')
                found[name.strip()] = backends.split()
    except (ValueError, UnicodeError) as exc:
        raise wire.Refused('unsupported_nss') from exc
    wire.require(found == {'passwd': ['files'], 'group': ['files']},
                 'unsupported_nss')


def _account_id(selected, lookup, field):
    if not selected.startswith('+'):
        try:
            return getattr(lookup(selected), field)
        except KeyError:
            pass
    numeric = selected[1:] if selected.startswith('+') else selected
    wire.require(numeric.isascii() and numeric.isdigit(),
                 'unqualified_principal')
    value = int(numeric)
    wire.require(0 < value < 2**32 - 1, 'unqualified_principal')
    return value


def principal(config, files=None):
    try:
        uid = _account_id(config['user'], pwd.getpwnam, 'pw_uid')
        gid = _account_id(config['group'], grp.getgrnam, 'gr_gid')
        # virGetGroupList resolves uid through getpwuid_r before getgrouplist.
        user = pwd.getpwuid(uid)
        groups = sorted(set(os.getgrouplist(user.pw_name, user.pw_gid)) |
                        {gid})
    except (KeyError, ValueError, OSError) as exc:
        raise wire.Refused('unqualified_principal') from exc
    wire.require(user.pw_uid > 0 and gid > 0 and
                 len(groups) <= 256, 'unqualified_principal')
    result = dict(uid=user.pw_uid, gid=gid, groups=groups)
    if files is not None:
        try:
            users = [line.split(':') for line in files['/etc/passwd'].decode(
                'utf-8').splitlines() if line and not line.startswith('#')]
            entries = [line.split(':') for line in files['/etc/group'].decode(
                'utf-8').splitlines() if line and not line.startswith('#')]
            wire.require(all(len(row) == 7 and row[2].isdigit() and
                row[3].isdigit() for row in users) and
                all(len(row) == 4 and row[2].isdigit() for row in entries),
                'unsupported_local_account_files')
            selected = [row for row in users if int(row[2]) == user.pw_uid]
            wire.require(len(selected) == 1 and selected[0][
                0] == user.pw_name and
                int(selected[0][3]) == user.pw_gid,
                'local_account_resolution_mismatch')
            for name, rows, numeric in ((config['user'], users, uid),
                                        (config['group'], entries, gid)):
                matches = [row for row in rows if row[0] == name]
                if name.startswith('+') or not matches and name.isdigit():
                    wire.require(int(name.lstrip('+')) == numeric,
                                 'local_account_resolution_mismatch')
                else:
                    wire.require(len(matches) == 1 and
                        int(matches[0][2]) == numeric,
                        'local_account_resolution_mismatch')
            expected = sorted({int(row[2]) for row in entries
                if user.pw_name in row[3].split(',')} |
                {user.pw_gid, gid})
            wire.require(groups == expected, 'local_group_resolution_mismatch')
        except (KeyError, ValueError, UnicodeError) as exc:
            raise wire.Refused('unsupported_local_account_files') from exc
    return result


def descriptor_matches(descriptor, boot, machine):
    try:
        mapping = descriptor['mapping']
        executable = mapping['executable']
        attrs = boot['loader']['attributes']
        if ('uefi' not in descriptor['interface-types'] or
                mapping['device'] != 'flash' or
                executable != dict(filename=boot['loader']['path'],
                                   format='raw') or not any(
                target['architecture'] == machine['arch'] and any(
                    fnmatch.fnmatchcase(machine['type'], pattern)
                    for pattern in target['machines'])
                for target in descriptor['targets'])):
            return False
        features = set(descriptor['features'])
        if features - {'requires-smm', 'secure-boot', 'enrolled-keys',
                       'amd-sev', 'verbose-dynamic', 'verbose-static'}:
            return False
        if (attrs.get('secure') == 'yes') != ('secure-boot' in features):
            return False
        if any((f['enabled'] == 'yes') != (f['name'] in features)
               for f in boot['features']):
            return False
        if boot['nvram'] is None:
            return attrs.get('stateless') == 'yes'
        nvram = boot['nvram']['attributes']
        return mapping.get('nvram-template') == dict(
            filename=nvram.get('template'), format=nvram.get(
                'templateFormat', 'raw'))
    except (KeyError, TypeError):
        return False


def resource_projection(value):
    transient = {'size', 'mtime_ns', 'ctime_ns'} if value[
        'role'] == 'nvram' else set()
    return {k: v for k, v in value.items() if k not in transient}
