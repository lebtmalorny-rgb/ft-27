"""Run focused tests using reconstructed project code and existing dependencies."""
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
folder = Path(__file__).resolve().parent
clean = Path(json.loads((folder / 'apply-verification.json').read_text())[
    'reconstructed'])
rows = [json.loads(s) for s in (
    root / 'validation/task-5e1d2/commands.jsonl').read_text().splitlines()]
suite = sys.argv[1]
environment = dict(os.environ, PYTHONPATH=str(clean / 'os-brick'),
                   PYTHONDONTWRITEBYTECODE='1', OS_TEST_TIMEOUT='45',
                   PBR_VERSION='0.0.0.dev2193')
environment.pop('NOVA_UNIT_SYNC_TPOOL', None)
command = [str(root / '.venv/bin/python'),
           str(clean / 'nova/validation/run-unit.py')]
if suite in ('core', 'lifecycle'):
    number = '2192' if suite == 'core' else '2191'
    previous = next(r['argv'] for r in rows
                    if r.get('name') == number and 'argv' in r)
    marker = next(i for i, value in enumerate(previous)
                  if value.endswith('validation/run-unit.py'))
    command += previous[marker + 1:]
    if suite == 'lifecycle':
        environment['NOVA_UNIT_SYNC_TPOOL'] = '1'
elif suite == 'companion':
    command += [p.relative_to(clean / 'os-brick').with_suffix('').as_posix(
        ).replace('/', '.') for p in sorted(
            (clean / 'os-brick/os_brick/tests/privileged').glob(
                'test_ordinary_connector*.py'))]
    assert len(command) == 14
elif suite == 'client':
    environment['PYTHONPATH'] = str(clean / 'nova/tools/lun-hotplug-client')
    command = [str(root / '.venv/bin/python'), '-m', 'unittest', 'discover',
               '-s', 'tools/lun-hotplug-client/tests', '-v']
else:
    raise ValueError(suite)
record = dict(suite=suite, argv=command, cwd=str(clean / 'nova'),
              project_pythonpath=environment['PYTHONPATH'],
              pbr_version=environment['PBR_VERSION'],
              sync_tpool=environment.get('NOVA_UNIT_SYNC_TPOOL') == '1')
print(json.dumps(record), flush=True)
result = subprocess.run(command, cwd=clean / 'nova', env=environment)
record['exit_code'] = result.returncode
(folder / ('clean-' + suite + '.json')).write_text(
    json.dumps(record, indent=2) + '\n')
raise SystemExit(result.returncode)
