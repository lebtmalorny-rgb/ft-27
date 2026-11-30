"""Reproduce the bounded Task5e1a static checks; no native/runtime actions."""
import json
from pathlib import Path
import subprocess
import sys

paths = [
    'nova/compute/device_mutation_contract.py',
    'nova/compute/local_power_contract.py',
    'nova/compute/lun_startup.py',
    'nova/compute/lun_target.py',
    'nova/db/main/device_mutation.py',
    'nova/db/main/local_power.py',
    'nova/objects/device_mutation.py',
    'nova/objects/service.py',
    'nova/tests/unit/compute/test_lun_local_power.py',
    'nova/tests/unit/compute/test_lun_target.py',
    'nova/tests/unit/db/main/test_device_mutation.py',
    'nova/tests/unit/objects/test_objects.py',
    'nova/virt/libvirt/driver.py',
]
commands = [
    [sys.executable, '-m', 'flake8', '--isolated', '--select=E,F,W',
     '--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731',
     *paths],
    ['git', 'diff', '--check'],
    ['git', 'diff', 'edb87093b54c99fc3b0ff5fe6124f48c74433b91', '--check'],
    ['git', 'diff', '1fe710bb5484e12afa41972f48d04e196bdafcef', '--check'],
]
results = []
for command in commands:
    result = subprocess.run(command, capture_output=True, text=True)
    results.append(dict(command=command, exit_code=result.returncode,
                        stdout=result.stdout, stderr=result.stderr))
for path in paths:
    compile(Path(path).read_text(), path, 'exec')
Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1a-i1-final-checks.json').write_text(json.dumps(
    dict(compiled=paths, checks=results), indent=2) + '\n')
print('compile13: OK')
print('style/diff exit codes:', [r['exit_code'] for r in results])
sys.exit(any(r['exit_code'] for r in results))
