"""Verify the bounded source change against the preceding scope audit."""
import hashlib
import json
from pathlib import Path
import subprocess


root = Path(__file__).resolve().parents[2]
folder = Path(__file__).resolve().parent
paths = list(json.loads((folder / 'before.json').read_text()))
for relative in paths:
    source = root / relative
    compile(source.read_bytes(), str(source), 'exec')
subprocess.run([
    str(root / '.venv/bin/python'), '-m', 'flake8', '--isolated',
    '--select=F,E9,W6', *paths], cwd=root, check=True)
subprocess.run(['git', 'diff', '--check', '--', *paths],
               cwd=root, check=True)
before = json.loads((root / 'validation/scope-audit-2026-11-25/'
                     'source-after.json').read_text())
after = {
    str(path.relative_to(root.parent)):
        hashlib.sha256(path.read_bytes()).hexdigest()
    for base in (root / 'nova', root.parent / 'os-brick-lun-connector/os_brick')
    for path in sorted(base.rglob('*.py'))
}
changed = sorted(path for path in before.keys() | after.keys()
                 if before.get(path) != after.get(path))
expected = sorted(root.name + '/' + path for path in paths)
assert changed == expected, changed
report = dict(
    source_count=len(after), changed=changed,
    unchanged_count=len(after) - len(changed),
    sha256={path: after[path] for path in changed},
    checks=['compile', 'flake8 F/E9/W6', 'scoped git diff --check',
            'full Nova/os-brick source scope against audit snapshot'],
)
(folder / 'verification.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
