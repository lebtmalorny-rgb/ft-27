import ast
import autopep8
import json
from pathlib import Path
import re
import subprocess

root = Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug')
tracked = subprocess.check_output(['git', 'diff', '--name-only'], text=True).splitlines()
new = subprocess.check_output(['git', 'ls-files', '--others', '--exclude-standard'], text=True).splitlines()
files = sorted({p for p in tracked + new if p.endswith('.py')})
expected = {p: ast.dump(ast.parse(Path(p).read_text())) for p in files}
(root / 'task-5a2z-format-ast.json').write_text(json.dumps(expected))
for name in files:
    path = Path(name)
    source = path.read_text()
    if name in new:
        ranges = [(1, len(source.splitlines()))]
    else:
        diff = subprocess.check_output(['git', 'diff', '-U0', '--', name], text=True)
        ranges = []
        for match in re.finditer(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', diff, re.M):
            first, count = int(match[1]), int(match[2] or 1)
            if count: ranges.append((first, first + count - 1))
    for start, end in reversed(ranges):
        source = autopep8.fix_code(source, options={'select':['E','W'],
            'ignore':['E121','E122','E123','E124','E125','E126','E127','E128','E129','E131','E251','W504','E731'],
            'line_range':[start, end]})
    assert ast.dump(ast.parse(source)) == expected[name], name
    path.write_text(source)
    print('AST identical', name)
