"""Record read-only audit checks using the existing numbered evidence format."""
import json
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
folder = root / 'validation/task-5e1d2'
name, *argv = sys.argv[1:]
log = folder / (name + '.log')
with log.open('x') as stream:
    with (folder / 'commands.jsonl').open('a') as record:
        record.write(json.dumps(dict(name=name, argv=argv, env={},
                                     cwd=str(root))) + '\n')
    result = subprocess.run(argv, cwd=root, stdout=stream,
                            stderr=subprocess.STDOUT)
with (folder / 'commands.jsonl').open('a') as record:
    record.write(json.dumps(dict(name=name, exit_code=result.returncode)) + '\n')
print('evidence', name, 'exit', result.returncode)
print('\n'.join(log.read_text().splitlines()[-12:]))
sys.exit(result.returncode)
