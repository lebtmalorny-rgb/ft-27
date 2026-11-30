import ast
import os
from pathlib import Path
import subprocess
import sys
root = Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug')
selectors = [
'nova.tests.unit.compute.test_lun_startup',
'nova.tests.unit.compute.test_lun_target',
'nova.tests.unit.compute.test_lun_source_cleanup',
'nova.tests.unit.scheduler.test_manager',
'nova.tests.unit.scheduler.test_rpcapi',
'nova.tests.unit.compute.test_resource_tracker.TestUpdateComputeNode',
'nova.tests.unit.conductor.tasks.test_cross_cell_migrate',
'nova.tests.unit.objects.test_objects.TestObjectVersions',
'nova.tests.unit.objects.test_service',
'nova.tests.unit.objects.test_device_mutation',
'nova.tests.unit.compute.test_rpcapi',
'nova.tests.unit.compute.test_device_mutation_wire',
'nova.tests.unit.db.main.test_device_mutation',
'nova.tests.unit.db.main.test_lun_hotplug',
'nova.tests.unit.virt.libvirt.test_lun_hotplug',
'nova.tests.unit.virt.libvirt.test_lun_topology',
'nova.tests.unit.virt.libvirt.test_config',
]
command = [str(Path('.venv/bin/python').absolute()), 'validation/run-unit.py']
with (root / 'task-5c-final-affected.log').open('w') as log:
 print('COMMAND', ' '.join(command + selectors), file=log, flush=True)
 status = subprocess.run(command + selectors, stdout=log, stderr=subprocess.STDOUT).returncode
 print('EXIT', status, file=log)
print('affected', status, flush=True)
module = 'nova.tests.unit.virt.libvirt.test_driver'
tree = ast.parse(Path('nova/tests/unit/virt/libvirt/test_driver.py').read_text())
selected=[]
for cls in tree.body:
 if isinstance(cls, ast.ClassDef):
  for fun in cls.body:
   if isinstance(fun, ast.FunctionDef) and fun.name.startswith(('test_managed_guest_', 'test_pre_live_migration_')):
    selected.append(module + '.' + cls.name + '.' + fun.name)
with (root / 'task-5c-final-libvirt.log').open('w') as log:
 print('COMMAND NOVA_UNIT_SYNC_TPOOL=1', ' '.join(command + selected), file=log, flush=True)
 result = subprocess.run(command + selected, env=dict(os.environ, NOVA_UNIT_SYNC_TPOOL='1'), stdout=log, stderr=subprocess.STDOUT).returncode
 print('EXIT', result, file=log)
print('libvirt', result, flush=True)
sys.exit(bool(status or result))
