"""One-shot, snapshot-bounded transport extraction; not a deployment tool."""
import ast
from pathlib import Path

root = Path(__file__).resolve().parents[2]
path = root / 'nova/virt/libvirt/storage_adapters.py'
old = path.read_text()
assert old == (Path(__file__).parent / 'before' /
               'nova/virt/libvirt/storage_adapters.py').read_text()
nodes = {n.name: n for n in ast.parse(old).body
         if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
lines = old.splitlines(True)


def body(name):
    n = nodes[name]
    return ''.join(lines[n.lineno - 1:n.end_lineno])


license = ''.join(lines[:4])
qualify = body('qualify_selected')
start = qualify.index('        (luks.LuksEncryptor.attach_volume,')
end = qualify.index('    )\n', start)
scsi_qualify = (qualify[:start] + qualify[end:]).replace(
    'def qualify_selected():', 'def qualify_scsi():')
ordinary_qualify = ('def qualify_selected():\n'
    '    scsi_transport.qualify_scsi()\n    signatures = (\n' +
    qualify[start:end] + qualify[end:])

disconnect = body('_Disconnect')
prep_start = disconnect.index('        symlink = None\n')
prep_end = disconnect.index('        self._disconnect_path =', prep_start)
prepare = disconnect[prep_start:prep_end]
unlink_start = disconnect.index(
    '            from nova.virt.libvirt.ordinary_nvme_swap import _AdapterScope')
unlink_end = disconnect.index('        self._disconnect_completed = True',
                              unlink_start)
unlink = disconnect[unlink_start:unlink_end]
disconnect = disconnect[:unlink_start] + (
    '            self._unlink_disconnect()\n') + disconnect[unlink_end:]
disconnect = disconnect[:prep_start] + (
    '        props, info, symlink = self._prepare_disconnect(props, info)\n'
) + disconnect[prep_end:]
disconnect = disconnect.replace(
    'The two qualified connector bodies with strict encrypted-link exit.',
    'Qualified connector removal with a verified physical absence result.')
hooks = '''
    def _incoming_call(self):
        if (getattr(self._mutation_scope, '_ordinary_attach_driver', None)
                is not None or
                getattr(self._mutation_scope, '_ordinary_incoming', None)
                is not None):
            contract.conflict()
        return None

    def _prepare_disconnect(self, props, info):
        if (props.get('encrypted') or
                getattr(self._mutation_scope, 'plain_crypto', None) is not None):
            raise exception.DeviceMutationUnsupported()
        return props, info, None

    def _unlink_disconnect(self):
        # An unencrypted whole LUN never grants an encrypted-link unlink.
        contract.conflict()
'''
disconnect += '\n' + hooks
ordinary_hooks = '''class _OrdinaryConnection:
    """Ordinary incoming and encryption extensions to the shared SCSI core."""

    def _incoming_call(self):
        from nova.virt.libvirt import ordinary_scoped_attach
        return ordinary_scoped_attach.current_call(self._mutation_scope)

    def _prepare_disconnect(self, props, info):
        scope = self._mutation_scope
''' + prepare + '''        return props, info, symlink

    def _unlink_disconnect(self):
        scope = self._mutation_scope
''' + ''.join(line[4:] if line.startswith('    ') else line
              for line in unlink.splitlines(True)) + '''

class _ISCSIConnector(_OrdinaryConnection, scsi_transport._ISCSIConnector):
    pass


class _FCConnector(_OrdinaryConnection, scsi_transport._FCConnector):
    pass
'''

core_names = ['qualify_iscsi', '_Executor', '_StorageSCSI', '_Disconnect',
              '_ISCSIConnector', 'iscsi_connector', '_WorkerProgress',
              '_FCConnector', 'qualify_fc', 'fc_connector',
              '_readonly_connector_execute', 'readonly_connector_properties',
              'connector_properties']
core_bodies = []
for name in core_names:
    value = disconnect if name == '_Disconnect' else body(name)
    value = value.replace('storage_mutation.qualify_dependencies()',
                          'storage_dependencies.qualify_dependencies()')
    value = value.replace('qualify_selected()', 'qualify_scsi()')
    value = value.replace(
        '        from nova.virt.libvirt import ordinary_scoped_attach\n'
        '        incoming = ordinary_scoped_attach.current_call(self._mutation_scope)',
        '        incoming = self._incoming_call()')
    core_bodies.append(value)

factory = body('volume_driver')
scsi_start = factory.index("    if (protocol not in ('iscsi', 'fibre_channel')")
binding_start = factory.index('    from nova.virt.libvirt import ordinary_scoped_attach',
                              scsi_start)
construct = factory[scsi_start:binding_start]
imports = factory[factory.index('    from nova.virt.libvirt.volume import fibrechannel'):]
imports = imports[:imports.index("    if protocol == 'nvmeof':")]
core_factory = '''def _volume_driver(host, scope, connection_info, iscsi_factory, fc_factory):
''' + imports + construct.replace(
    'factory = iscsi_connector if protocol', 'factory = iscsi_factory if protocol'
).replace('else fc_connector\n', 'else fc_factory\n') + '    return result\n'
public_factory = '''def volume_driver(host, scope, connection_info):
    """Construct only the owned, unencrypted FC/iSCSI LUN transport."""
    if (connection_info.get('data', {}).get('encrypted') or
            getattr(scope, 'plain_crypto', None) is not None):
        raise exception.DeviceMutationUnsupported()
    if (getattr(scope, '_ordinary_attach_driver', None) is not None or
            getattr(scope, '_ordinary_incoming', None) is not None):
        contract.conflict()
    return _volume_driver(host, scope, connection_info,
                          iscsi_connector, fc_connector)
'''
new_factory = factory[:scsi_start] + (
    '    result = scsi_transport._volume_driver(\n'
    '        host, scope, connection_info, iscsi_connector, fc_connector)\n'
) + factory[binding_start:]
for value in ['    from nova.virt.libvirt.volume import fibrechannel as volume_fc\n',
              '    from nova.virt.libvirt.volume import iscsi as volume_iscsi\n',
              '    from nova.virt.libvirt.volume import volume\n',
              '    conf = nova.conf.CONF.libvirt\n']:
    new_factory = new_factory.replace(value, '')

header = '''
"""Qualified owned FC/iSCSI transport, without ordinary backend engines."""
import copy
import inspect
import os
import platform
import sys

from eventlet import patcher
from os_brick.initiator import connector as brick_connector
from os_brick.initiator import linuxscsi
from os_brick.initiator.connectors import base
from os_brick.initiator.connectors import fibre_channel
from os_brick.initiator.connectors import iscsi
from os_brick.privileged import rootwrap
from os_brick import utils as brick_utils

from nova.compute import device_mutation_contract as contract
from nova.compute import storage_dependencies
import nova.conf
from nova import exception
from nova.privsep import libvirt as privileged
from nova import utils
from nova.virt.libvirt.mutation_native import OwnedHelper as _OwnedHelper
'''
new_core = license + header + '\n\n' + '\n\n'.join(
    [scsi_qualify, *core_bodies, core_factory, public_factory])
ast.parse(new_core)
target = root / 'nova/virt/libvirt/scsi_transport.py'
assert not target.exists()
target.write_text(new_core + '\n')

replacements = {name: '' for name in core_names}
# Preserve the ordinary factories and names, using ordinary subclasses.
for name in ('iscsi_connector', 'fc_connector'):
    replacements.pop(name)
replacements.update(qualify_selected=ordinary_qualify,
                    _Disconnect=ordinary_hooks, volume_driver=new_factory)
new_old = old
for name in sorted(replacements, key=lambda key: nodes[key].lineno,
                   reverse=True):
    node = nodes[name]
    begin = sum(map(len, lines[:node.lineno - 1]))
    end = sum(map(len, lines[:node.end_lineno]))
    new_old = new_old[:begin] + replacements[name] + new_old[end:]
for value in ['import platform\n', 'import sys\n',
              'from eventlet import patcher\n',
              'from os_brick.initiator import connector as brick_connector\n',
              'from os_brick.initiator.connectors import base\n',
              'from nova.virt.libvirt.mutation_native import OwnedHelper as _OwnedHelper\n']:
    new_old = new_old.replace(value, '')
aliases = ['_Executor', '_StorageSCSI', '_WorkerProgress', 'qualify_iscsi',
           'qualify_fc', '_readonly_connector_execute',
           'readonly_connector_properties', 'connector_properties']
new_old = new_old.replace(
    'from nova.virt.libvirt.mutation_native import OwnedHost as _OwnedHost\n',
    'from nova.virt.libvirt.mutation_native import OwnedHost as _OwnedHost\n'
    'from nova.virt.libvirt import scsi_transport\n' + ''.join(
        f'from nova.virt.libvirt.scsi_transport import {name} as {name}\n'
        for name in aliases))
while '\n\n\n\n' in new_old:
    new_old = new_old.replace('\n\n\n\n', '\n\n\n')
ast.parse(new_old)
path.write_text(new_old)

path = root / 'nova/compute/storage_mutation.py'
value = path.read_text()
assert value == (Path(__file__).parent / 'before' /
                 'nova/compute/storage_mutation.py').read_text()
tree = ast.parse(value)
dependency = next(n for n in tree.body if isinstance(n, ast.Assign) and
                  any(isinstance(t, ast.Name) and t.id == 'DEPENDENCIES'
                      for t in n.targets))
function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                and n.name == 'qualify_dependencies')
deptext = ast.get_source_segment(value, dependency)
fntext = ast.get_source_segment(value, function)
target = root / 'nova/compute/storage_dependencies.py'
assert not target.exists()
target.write_text(license + '''
"""Fixed installed dependency contract shared by storage and SCSI helpers."""
from importlib import metadata

from nova import exception


''' + deptext + '\n\n\n' + fntext + '\n')
value = value.replace('from importlib import metadata\n', '')
value = value.replace(deptext, '')
value = value.replace(fntext, '')
value = value.replace('from nova.compute import storage_contract\n',
    'from nova.compute import storage_contract\n'
    'from nova.compute.storage_dependencies import DEPENDENCIES as DEPENDENCIES\n'
    'from nova.compute.storage_dependencies import qualify_dependencies as qualify_dependencies\n')
while '\n\n\n\n' in value:
    value = value.replace('\n\n\n\n', '\n\n\n')
path.write_text(value)

path = root / 'nova/virt/libvirt/lun_hotplug.py'
value = path.read_text().replace('storage_adapters', 'scsi_transport')
value = value.replace('scsi_transport.qualify_selected()',
                      'scsi_transport.qualify_scsi()')
path.write_text(value)
path = root / 'nova/virt/libvirt/driver.py'
value = path.read_text()
for name in ('supports_lun_target', 'get_lun_connector'):
    tree = ast.parse(value)
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                and n.name == name)
    fragment = ast.get_source_segment(value, node)
    value = value.replace(fragment, fragment.replace('storage_adapters',
        'scsi_transport').replace('qualify_selected()', 'qualify_scsi()'))
path.write_text(value)

path = root / 'nova/tests/unit/compute/test_lun_hotplug.py'
path.write_text(path.read_text().replace(
    'nova.virt.libvirt.storage_adapters.volume_driver',
    'nova.virt.libvirt.scsi_transport.volume_driver'))
path = root / 'nova/tests/unit/compute/test_lun_owned_connection.py'
value = path.read_text().replace('from nova.virt.libvirt import storage_adapters',
    'from nova.virt.libvirt import scsi_transport\n'
    'from nova.virt.libvirt import storage_adapters')
value = value.replace('original = storage_adapters.volume_driver',
                      'original = scsi_transport.volume_driver')
value = value.replace("self.patch(storage_adapters, 'volume_driver'",
                      "self.patch(scsi_transport, 'volume_driver'")
value = value.replace("self.patch(storage_adapters, 'qualify_selected'",
                      "self.patch(scsi_transport, 'qualify_scsi'")
path.write_text(value)
print('Extracted SCSI core and preserved ordinary extensions')
