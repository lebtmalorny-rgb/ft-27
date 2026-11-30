import ast
from collections import defaultdict
from pathlib import Path
import re
import subprocess

ruff = '/Users/dmitry/.cache/uv/archive-v0/kFALaZ_NGen0IwopCHqW7/ruff-0.12.0.data/scripts/ruff'
paths = defaultdict(list)
for line in Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2p-fix-style-fifth.log').read_text().splitlines():
    match = re.match(r'([^:]+):(\d+):\d+: (E\d+)', line)
    if match:
        paths[match[1]].append(int(match[2]))
for name, lines in paths.items():
    path = Path(name)
    source = path.read_text()
    before = ast.dump(ast.parse(source))
    for line in sorted(set(lines), reverse=True):
        command = [ruff, 'format', '--isolated', '--no-cache', '--target-version=py310', '--line-length=79', '--config', "format.quote-style='single'", '--range', f'{line}-{line+1}', '--stdin-filename', name, '-']
        result = subprocess.run(command, input=source, text=True, capture_output=True, check=True).stdout
        if ast.dump(ast.parse(result)) == before:
            source = result
        else:
            print('AST rejected range', name, line)
    path.write_text(source)
    print('AST identical', name)
