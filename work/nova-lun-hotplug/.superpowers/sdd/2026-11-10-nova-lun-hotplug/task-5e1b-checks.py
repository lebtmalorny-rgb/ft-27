"""Full changed-path static checks; no native/runtime activity."""
import json
from pathlib import Path
import subprocess
import sys

base = '294ff14ec84b56dedd286ebf203aaf5d45b34603'
paths = sorted(set(subprocess.check_output(
    ['git', 'diff', '--name-only', base], text=True).splitlines() +
    subprocess.check_output(['git', 'ls-files', '--others',
                             '--exclude-standard'], text=True).splitlines()))
paths = [p for p in paths if p.endswith('.py')]
commands = [[sys.executable, '-m', 'flake8', '--isolated', '--select=E,F,W',
    '--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731',
    *paths], ['git', 'diff', '--check'], ['git', 'diff', base, '--check']]
results = []
for command in commands:
    result = subprocess.run(command, capture_output=True, text=True)
    results.append(dict(command=command, exit_code=result.returncode,
                        stdout=result.stdout, stderr=result.stderr))
for path in paths:
    compile(Path(path).read_text(), path, 'exec')
Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1b-final-checks.json').write_text(
    json.dumps(dict(compiled=paths, checks=results), indent=2) + '\n')
print('compiled:', len(paths))
for result in results:
    print('exit:', result['exit_code'])
    print(result['stdout'], result['stderr'])
sys.exit(any(r['exit_code'] for r in results))
