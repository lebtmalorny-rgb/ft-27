"""Record selected unit argv/env and raw output before summarizing."""
import json
import os
from pathlib import Path
import subprocess
import sys

base = Path(__file__).resolve().parent
name = sys.argv[1]
argv = [str(Path('.venv/bin/python')), 'validation/run-unit.py', *sys.argv[2:]]
env = dict(os.environ, NOVA_UNIT_SYNC_TPOOL='1')
with (base / 'commands.jsonl').open('a') as stream:
    stream.write(json.dumps(dict(name=name, argv=argv,
        env={'NOVA_UNIT_SYNC_TPOOL': '1'}, cwd=os.getcwd())) + '\n')
with (base / (name + '.log')).open('w') as stream:
    result = subprocess.run(argv, env=env, stdout=stream,
                            stderr=subprocess.STDOUT)
with (base / 'commands.jsonl').open('a') as stream:
    stream.write(json.dumps(dict(name=name, exit_code=result.returncode)) +
                 '\n')
print('EXIT_CODE=' + str(result.returncode))
print('\n'.join((base / (name + '.log')).read_text().splitlines()[-35:]))
sys.exit(result.returncode)
