import difflib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

base = '7e50fc431e7a2bcd872ba82bbce7d0bcd3ea95a9'
root = Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug')
changed = subprocess.check_output(['git', 'diff', '--name-only', base], text=True).splitlines()
new = subprocess.check_output(['git', 'ls-files', '--others', '--exclude-standard'], text=True).splitlines()
files = sorted({p for p in changed + new if p.endswith('.py')})
command = [sys.executable, '-m', 'flake8', '--isolated', '--select=E,F,W',
    '--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731']
print('COMMAND', ' '.join(command + files), flush=True)
current = subprocess.run(command + files, capture_output=True, text=True)
(root / 'task-5c-fix-style-current.log').write_text(current.stdout + current.stderr)
print('CURRENT RAW EXIT', current.returncode, 'FINDINGS', len(current.stdout.splitlines()))
with tempfile.TemporaryDirectory() as folder:
    baseline = []
    maps = {}
    for name in files:
        result = subprocess.run(['git', 'show', base + ':' + name], capture_output=True, text=True)
        if result.returncode: continue
        path = Path(folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(result.stdout)
        baseline.append(str(path))
        maps[name] = {}
        for block in difflib.SequenceMatcher(None, result.stdout.splitlines(), Path(name).read_text().splitlines(), autojunk=False).get_matching_blocks():
            for offset in range(block.size):
                maps[name][block.b + offset + 1] = block.a + offset + 1
    before = subprocess.run(command + baseline, capture_output=True, text=True)
    baseline_lines = {line.replace(folder + '/', '') for line in before.stdout.splitlines()}
    (root / 'task-5c-fix-style-baseline.log').write_text('\n'.join(sorted(baseline_lines)) + '\n' + before.stderr)
    introduced = []
    retained = []
    for line in current.stdout.splitlines():
        match = re.match(r'([^:]+):(\d+):(.*)', line)
        old = maps.get(match[1], {}).get(int(match[2])) if match else None
        if old is not None and f'{match[1]}:{old}:{match[3]}' in baseline_lines:
            retained.append(line)
        else: introduced.append(line)
    print('BASELINE RAW EXIT', before.returncode, 'FINDINGS', len(baseline_lines))
    print('EXACT UNCHANGED', len(retained), '\n'.join(retained))
    print('INTRODUCED', len(introduced), '\n'.join(introduced))
    sys.exit(bool(introduced or current.stderr or before.stderr))
