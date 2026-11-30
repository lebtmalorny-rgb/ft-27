import ast
import os
from pathlib import Path
import subprocess
import sys
base = Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug')
normal = [
    'nova.tests.unit.db.main.test_lun_adoption',
    'nova.tests.unit.db.main.test_lun_hotplug',
    'nova.tests.unit.objects.test_lun_hotplug',
    'nova.tests.unit.objects.test_device_mutation',
]
fake = [
    'nova.tests.unit.virt.libvirt.test_lun_topology',
    'nova.tests.unit.virt.libvirt.test_lun_hotplug',
    'nova.tests.unit.compute.test_lun_adoption',
    'nova.tests.unit.compute.test_lun_startup',
    'nova.tests.unit.compute.test_lun_target',
]
for cls in ast.parse(Path('nova/tests/unit/virt/libvirt/test_driver.py').read_text()).body:
    if isinstance(cls, ast.ClassDef):
        for fun in cls.body:
            if isinstance(fun, ast.FunctionDef) and fun.name.startswith((
                    'test_managed_guest_adopted_',
                    'test_managed_guest_owned_local_boot_')):
                fake.append('nova.tests.unit.virt.libvirt.test_driver.' +
                            cls.name + '.' + fun.name)
results = []
for label, selectors, env in [
        ('normal', normal, os.environ.copy()),
        ('fake', fake, dict(os.environ, NOVA_UNIT_SYNC_TPOOL='1'))]:
    args = ['.venv/bin/python', 'validation/run-unit.py'] + selectors
    with (base / ('task-5d-i2-i3-final-' + label + '.log')).open('w') as log:
        print('COMMAND', ('NOVA_UNIT_SYNC_TPOOL=1 ' if label == 'fake' else '') +
              ' '.join(args), file=log, flush=True)
        rc = subprocess.run(args, env=env, stdout=log,
                            stderr=subprocess.STDOUT).returncode
        print('EXIT', rc, file=log)
    results.append(rc)
    print(label, rc, flush=True)
sys.exit(any(results))
