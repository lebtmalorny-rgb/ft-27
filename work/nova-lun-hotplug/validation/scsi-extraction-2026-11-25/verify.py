"""Record the bounded extraction diff, retained source and baseline gaps."""
import ast
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess

root = Path(__file__).resolve().parents[2]
folder = Path(__file__).resolve().parent
before = json.loads((folder / 'source-before.json').read_text())
freeze = json.loads((folder / 'source-freeze.json').read_text())
after = {str(p.relative_to(root.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
         for base in (root / 'nova', root.parent / 'os-brick-lun-connector/os_brick')
         for p in sorted(base.rglob('*.py'))}
assert after == freeze, 'Source changed after final core check started'
changed = sorted(p for p in before.keys() | after.keys()
                 if before.get(p) != after.get(p))
expected = [
    'nova/compute/storage_dependencies.py', 'nova/compute/storage_mutation.py',
    'nova/virt/libvirt/scsi_transport.py', 'nova/virt/libvirt/storage_adapters.py',
    'nova/virt/libvirt/lun_hotplug.py', 'nova/virt/libvirt/driver.py',
    'nova/tests/unit/compute/test_lun_hotplug.py',
    'nova/tests/unit/compute/test_lun_owned_connection.py',
    'nova/tests/unit/virt/libvirt/test_lun_connector.py',
    'nova/tests/unit/virt/libvirt/test_lun_hotplug.py',
    'nova/tests/unit/virt/libvirt/test_scsi_transport.py',
]
assert changed == sorted(root.name + '/' + p for p in expected), changed
patch = []
for relative in expected:
    path = root / relative
    compile(path.read_bytes(), str(path), 'exec')
    original = folder / 'before' / relative
    old = original.read_text().splitlines(True) if original.exists() else []
    patch.extend(difflib.unified_diff(old, path.read_text().splitlines(True),
        fromfile='a/' + relative if original.exists() else '/dev/null',
        tofile='b/' + relative))
(folder / 'incremental.patch').write_text(''.join(patch))
subprocess.run([str(root / '.venv/bin/python'), '-m', 'flake8', '--isolated',
                '--select=F,E9,W6', *expected], cwd=root, check=True)
subprocess.run(['git', 'diff', '--check', '--', *expected], cwd=root, check=True)


def symbols(path):
    return {n.name: ast.dump(n, include_attributes=False)
            for n in ast.parse(path.read_text()).body
            if isinstance(n, (ast.FunctionDef, ast.ClassDef))}


original = symbols(folder / 'before/nova/virt/libvirt/storage_adapters.py')
current = symbols(root / 'nova/virt/libvirt/scsi_transport.py')
identical = ['_Executor', '_StorageSCSI', '_WorkerProgress', 'iscsi_connector',
             'fc_connector', '_readonly_connector_execute', 'connector_properties']
for name in identical:
    assert original[name] == current[name], name
assert symbols(folder / 'before/nova/compute/storage_mutation.py')[
    'qualify_dependencies'] == symbols(root / 'nova/compute/storage_dependencies.py')[
        'qualify_dependencies']


def failures(number):
    text = (root / f'validation/task-5e1d2/{number}.log').read_text()
    result = []
    for block in re.split(r'(?=^(?:ERROR|FAIL): )', text, flags=re.M)[1:]:
        title = block.splitlines()[0]
        trace = block[block.find('Traceback'):]
        details = re.findall(r'^[a-zA-Z_][\w.]*: .+$', trace, re.M)
        assert details, title
        result.append(dict(test=title, exception=details[-1]))
    return result


baseline = failures(2169)
assert len(baseline) == 10
assert baseline == failures(2170), 'Target/adoption changed failure signatures'
report = dict(source_count=len(after), changed=changed,
    existing_unchanged=sum(before.get(p) == v for p, v in after.items()),
    source_freeze_unchanged=True, unchanged_ast_symbols=identical,
    dependency_qualification_ast_unchanged=True,
    target_adoption_before_after_identical_failures=baseline,
    sha256={p: after[p] for p in changed},
    checks=['compile', 'flake8 F/E9/W6', 'scoped git diff --check',
            'source freeze', 'mechanical symbol relocation',
            'pre-extraction import overlay regression comparison'])
(folder / 'verification.json').write_text(json.dumps(report, indent=2) + '\n')
print('Verified11 changed/new paths,7 mechanically identical symbols,')
print('unchanged version qualification and10 identical pre-existing failures.')
