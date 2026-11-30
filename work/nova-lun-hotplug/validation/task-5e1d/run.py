"""Record selected unit argv/env and raw output before summarizing."""
import json
import os
from pathlib import Path
import subprocess
import sys

base = Path(__file__).resolve().parent
name = sys.argv[1]
raw = sys.argv[2:3] == ['--raw']
argv = (sys.argv[3:] if raw else
        [str(Path('.venv/bin/python')), 'validation/run-unit.py', *sys.argv[
            2:]])
overrides = {} if raw else {'NOVA_UNIT_SYNC_TPOOL': '1'}
env = dict(os.environ, **overrides)
if (base / (name + '.log')).exists():
    raise SystemExit('refusing reused raw log name: ' + name)
with (base / 'commands.jsonl').open('a') as stream:
    stream.write(json.dumps(dict(name=name, argv=argv,
        env=overrides, cwd=os.getcwd())) + '\n')
with (base / (name + '.log')).open('w') as stream:
    result = subprocess.run(argv, env=env, stdout=stream,
                            stderr=subprocess.STDOUT)
with (base / 'commands.jsonl').open('a') as stream:
    stream.write(json.dumps(dict(name=name, exit_code=result.returncode)) +
                 '\n')
print('EXIT_CODE=' + str(result.returncode))
print('\n'.join((base / (name + '.log')).read_text().splitlines()[-35:]))
sys.exit(result.returncode)
