"""Verify the bounded target/adoption fix and its recorded local checks."""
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
after = {
    str(p.relative_to(root.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
    for base in (root / 'nova', root.parent / 'os-brick-lun-connector/os_brick')
    for p in sorted(base.rglob('*.py'))
}
assert after == freeze, 'Source changed during final regression checks'
expected = sorted([
    'nova/compute/lun_startup.py',
    'nova/virt/libvirt/storage_adapters.py',
    'nova/tests/unit/compute/test_lun_adoption.py',
    'nova/tests/unit/compute/test_lun_hotplug.py',
    'nova/tests/unit/compute/test_lun_target.py',
])
changed = sorted(p for p in before.keys() | after.keys()
                 if before.get(p) != after.get(p))
assert changed == [root.name + '/' + p for p in expected], changed
patch = []
for relative in expected:
    path = root / relative
    original = folder / 'before' / relative
    assert hashlib.sha256(original.read_bytes()).hexdigest() == before[
        root.name + '/' + relative], relative
    compile(path.read_bytes(), str(path), 'exec')
    patch.extend(difflib.unified_diff(
        original.read_text().splitlines(True), path.read_text().splitlines(True),
        fromfile='a/' + relative, tofile='b/' + relative))
(folder / 'incremental.patch').write_text(''.join(patch))
subprocess.run([str(root / '.venv/bin/python'), '-m', 'flake8', '--isolated',
                '--select=F,E9,W6', *expected], cwd=root, check=True)
subprocess.run(['git', 'diff', '--check', '--', *expected], cwd=root, check=True)


def masked_ast(path, allowed):
    tree = ast.parse(path.read_text())
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in allowed:
            node.body = [ast.Pass()]
        elif isinstance(node, ast.ClassDef):
            for method in node.body:
                if (isinstance(method, ast.FunctionDef) and
                        node.name + '.' + method.name in allowed):
                    method.body = [ast.Pass()]
    return ast.dump(tree, include_attributes=False)


production_scope = {
    'nova/compute/lun_startup.py': [
        'Session.native', 'Session._native_mount', 'Session._native'],
    'nova/virt/libvirt/storage_adapters.py': ['driver_for_attach'],
}
for relative, allowed in production_scope.items():
    assert masked_ast(folder / 'before' / relative, allowed) == masked_ast(
        root / relative, allowed), relative

commands = [json.loads(line) for line in (
    root / 'validation/task-5e1d2/commands.jsonl').read_text().splitlines()]
tests = {}
for number in (2179, 2181, 2182, 2183):
    exits = [row['exit_code'] for row in commands
             if row.get('name') == str(number) and 'exit_code' in row]
    assert exits == [0], (number, exits)
    log = (root / f'validation/task-5e1d2/{number}.log').read_text()
    summary = re.search(r'Ran (\d+) tests in ([\d.]+)s\s+OK\s*$', log)
    assert summary, number
    assert not re.search(r'^(?:ERROR|FAIL): ', log, re.M), number
    tests[str(number)] = {'tests': int(summary[1]),
                          'seconds': float(summary[2]), 'exit_code': 0}
assert tests['2179']['tests'] == 108
assert tests['2181']['tests'] == 432
assert tests['2182']['tests'] == 37
assert tests['2183']['tests'] == 494


def startup_failures(number):
    exits = [row['exit_code'] for row in commands
             if row.get('name') == str(number) and 'exit_code' in row]
    assert exits == [1], (number, exits)
    log = (root / f'validation/task-5e1d2/{number}.log').read_text()
    summary = re.search(
        r'Ran (\d+) tests in ([\d.]+)s\s+FAILED \(failures=(\d+), errors=(\d+)\)\s*$',
        log)
    assert summary and int(summary[1]) == 103, number
    tests[str(number)] = dict(tests=int(summary[1]), seconds=float(summary[2]),
                             failures=int(summary[3]), errors=int(summary[4]),
                             exit_code=1)
    failures = []
    for block in re.split(r'(?=^(?:ERROR|FAIL): )', log, flags=re.M)[1:]:
        title = block.splitlines()[0]
        details = re.findall(r'^[a-zA-Z_][\w.]*: .+$',
                             block[block.find('Traceback'):], re.M)
        assert details, title
        # Random fixture UUIDs, mock ids, addresses and timestamps differ
        # between processes. Preserve the rest of each exception message.
        message = re.sub(r'\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b',
                         '<fixture-uuid>', details[-1])
        message = re.sub(r'0x[0-9a-f]+', '<address>', message)
        message = re.sub(r"id='\d+'", "id='<mock-id>'", message)
        message = re.sub(r'datetime\.datetime\([^)]*\)', '<timestamp>', message)
        failures.append(dict(test=title, exception=message))
    assert len(failures) == int(summary[3]) + int(summary[4])
    return failures


startup_after = startup_failures(2184)
startup_before = startup_failures(2185)
assert startup_after == startup_before, 'Additional startup failures changed'

baseline = (root / 'validation/task-5e1d2/2170.log').read_text()
failed = re.findall(r'^(?:ERROR|FAIL): ([^\n]+)$', baseline, re.M)
assert len(failed) == 10
green = (root / 'validation/task-5e1d2/2179.log').read_text()
for case in failed:
    assert case in green, case

report = dict(
    source_count=len(after), changed=changed,
    existing_unchanged=sum(before.get(p) == v for p, v in after.items()),
    source_freeze_unchanged=True,
    production_change_scope=production_scope,
    resolved_baseline_cases=failed, checks=tests,
    additional_startup_before_after_identical_failures=startup_after,
    interrupted_check={'2180': 'Selection included unrelated inherited libvirt tests; interrupted with exit130, superseded by2183 and2184'},
    sha256={p: after[p] for p in changed},
    static_checks=['compile', 'flake8 F/E9/W6', 'scoped git diff --check',
                   'original snapshot hashes', 'source freeze',
                   'production AST outside four function bodies unchanged'],
    limits=['local tests with fake native peers, not runtime acceptance',
            'no independent minimal package build',
            'no Rocky 9.8, SAN, libvirt or Masakari/Ironic/etcd HA acceptance'])
(folder / 'verification.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({key: report[key] for key in (
    'source_count', 'existing_unchanged', 'source_freeze_unchanged', 'checks')},
    indent=2))
print('Five changed paths; four production function bodies; ten baseline cases resolved.')
print('Nineteen additional startup/local-power failures unchanged from pre-fix snapshot; remain OPEN.')
