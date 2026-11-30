import ast
import os
from pathlib import Path
import subprocess
import sys
root = Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug')
command = [str(Path('.venv/bin/python').absolute()), 'validation/run-unit.py']
affected = [
'nova.tests.unit.api.openstack.compute.test_lun_adoption',
'nova.tests.unit.api.openstack.compute.test_lun_hotplug',
'nova.tests.unit.db.main.test_lun_adoption',
'nova.tests.unit.db.main.test_lun_hotplug',
'nova.tests.unit.db.main.test_device_mutation',
'nova.tests.unit.db.main.test_device_mutation_concurrency',
'nova.tests.unit.objects.test_lun_hotplug',
'nova.tests.unit.objects.test_device_mutation',
'nova.tests.unit.objects.test_objects.TestObjectVersions',
'nova.tests.unit.objects.test_service',
'nova.tests.unit.compute.test_rpcapi',
'nova.tests.unit.privsep.test_lun_hotplug',
]
native = [
'nova.tests.unit.compute.test_lun_adoption',
'nova.tests.unit.compute.test_lun_hotplug',
'nova.tests.unit.compute.test_lun_hotplug_conductor',
'nova.tests.unit.compute.test_lun_startup',
'nova.tests.unit.compute.test_lun_target',
'nova.tests.unit.virt.libvirt.test_lun_hotplug',
'nova.tests.unit.virt.libvirt.test_lun_topology',
'nova.tests.unit.virt.libvirt.test_lun_connector',
]
tree = ast.parse(Path('nova/tests/unit/virt/libvirt/test_driver.py').read_text())
for cls in tree.body:
 if isinstance(cls, ast.ClassDef):
  for fun in cls.body:
   if isinstance(fun, ast.FunctionDef) and fun.name.startswith(('test_managed_guest_', 'test_pre_live_migration_')):
    native.append('nova.tests.unit.virt.libvirt.test_driver.' + cls.name + '.' + fun.name)
results=[]
for label, selectors, environment in (
    ('affected', affected, os.environ.copy()),
    ('fake-libvirt', native, dict(os.environ, NOVA_UNIT_SYNC_TPOOL='1'))):
 with (root / ('task-5d-final-' + label + '.log')).open('w') as log:
  print('COMMAND', ('NOVA_UNIT_SYNC_TPOOL=1 ' if label == 'fake-libvirt' else '') + ' '.join(command + selectors), file=log, flush=True)
  result=subprocess.run(command+selectors, env=environment, stdout=log, stderr=subprocess.STDOUT).returncode
  print('EXIT', result, file=log)
 results.append(result)
 print(label, result, flush=True)
args=[command[0], '-m', 'unittest', 'discover', '-s', 'tools/lun-hotplug-client/tests']
with (root / 'task-5d-final-client.log').open('w') as log:
 print('COMMAND PYTHONPATH=tools/lun-hotplug-client', ' '.join(args),file=log,flush=True)
 result=subprocess.run(args,env=dict(os.environ, PYTHONPATH='tools/lun-hotplug-client'),stdout=log,stderr=subprocess.STDOUT).returncode
 print('EXIT',result,file=log)
results.append(result)
print('client',result,flush=True)
sys.exit(any(results))
