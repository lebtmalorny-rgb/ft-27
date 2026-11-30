import os
from pathlib import Path
import subprocess
import sys
import time
label, *selectors = sys.argv[1:]
command = ['.venv/bin/python', 'validation/run-unit.py', *selectors]
path = Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2z-' + label + '.log')
start = time.monotonic()
with path.open('w') as stream:
    stream.write('COMMAND ' + repr(command) + '\n')
    stream.flush()
    try:
        result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT,
            timeout=60, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
        code = result.returncode
    except subprocess.TimeoutExpired:
        code = 124
    stream.write('\nEXIT %s ELAPSED %.3f\n' % (code, time.monotonic()-start))
print(path)
print('\n'.join(path.read_text().splitlines()[-65:]))
sys.exit(code)
