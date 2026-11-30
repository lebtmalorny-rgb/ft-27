"""Check the four-file test correction and preserved runtime source."""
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
assert after == freeze, 'Source changed during final verification'
expected = sorted([
    'nova/tests/unit/compute/test_lun_local_power.py',
    'nova/tests/unit/compute/test_lun_local_start.py',
    'nova/tests/unit/compute/test_lun_startup.py',
    'nova/tests/unit/virt/libvirt/test_lun_initial_startup.py',
])
changed = sorted(p for p in before.keys() | after.keys()
                 if before.get(p) != after.get(p))
assert changed == [root.name + '/' + p for p in expected], changed


def declared_tests(path, relative):
    module = relative[:-3].replace('/', '.')
    return {module + '.' + node.name + '.' + method.name
            for node in ast.parse(path.read_text()).body
            if isinstance(node, ast.ClassDef) for method in node.body
            if isinstance(method, ast.FunctionDef)
            and method.name.startswith('test_')}


old_tests, new_tests, patch = set(), set(), []
for relative in expected:
    original, current = folder / 'before' / relative, root / relative
    assert hashlib.sha256(original.read_bytes()).hexdigest() == before[
        root.name + '/' + relative], relative
    compile(current.read_bytes(), str(current), 'exec')
    patch.extend(difflib.unified_diff(
        original.read_text().splitlines(True), current.read_text().splitlines(True),
        fromfile='a/' + relative, tofile='b/' + relative))
    old_tests.update(declared_tests(original, relative))
    new_tests.update(declared_tests(current, relative))
policy_tests = (
    'test_policy_clear_is_distinct_from_absent_policy',
    'test_changed_boot_device_identity_refuses_before_admission',
    'test_boot_policy_tracks_current_replacement_attachment',
)
prefix = 'nova.tests.unit.compute.test_lun_local_power.'
moved = {prefix + 'LocalPowerAdmissionTest.' + name:
         prefix + 'ManagedBootPolicyAdmissionTest.' + name
         for name in policy_tests}
retained = {moved.get(name, name) for name in old_tests}
assert retained <= new_tests, retained - new_tests
added = new_tests - retained
assert added == {
    prefix + 'LocalPowerAdmissionTest.test_unmanaged_boot_policy_remains_ordinary',
    'nova.tests.unit.compute.test_lun_local_start.LocalStartInputsTest.'
    'test_current_start_readiness_admits_and_hands_off_real_operation',
}, added
assert len(old_tests) == 103 and len(new_tests) == 105
(folder / 'incremental.patch').write_text(''.join(patch))
subprocess.run([str(root / '.venv/bin/python'), '-m', 'flake8', '--isolated',
                '--select=F,E9,W6', *expected], cwd=root, check=True)
subprocess.run(['git', 'diff', '--check', '--', *expected], cwd=root, check=True)

commands = [json.loads(line) for line in (
    root / 'validation/task-5e1d2/commands.jsonl').read_text().splitlines()]
tests = {}
for number, count in ((2189, 60), (2190, 45), (2191, 213), (2192, 494)):
    assert [row['exit_code'] for row in commands
            if row.get('name') == str(number) and 'exit_code' in row] == [0]
    log = (root / f'validation/task-5e1d2/{number}.log').read_text()
    summary = re.search(r'Ran (\d+) tests in ([\d.]+)s\s+OK\s*$', log)
    assert summary and int(summary[1]) == count, number
    tests[str(number)] = dict(tests=count, seconds=float(summary[2]), exit_code=0)
baseline = (root / 'validation/task-5e1d2/2187.log').read_text()
assert re.search(r'Ran 19 tests in [\d.]+s\s+FAILED \(failures=4, errors=15\)',
                 baseline)
failures = re.findall(r'^(?:ERROR|FAIL): \w+ \(([^)]+)\)$', baseline, re.M)
assert len(failures) == 19
green = (root / 'validation/task-5e1d2/2191.log').read_text()
for name in failures:
    assert '(' + moved.get(name, name) + ')' in green, name

report = dict(
    source_count=len(after), changed=changed, existing_unchanged=len(after) - 4,
    production_and_companion_unchanged=True, source_freeze_unchanged=True,
    declared_tests_before=len(old_tests), declared_tests_after=len(new_tests),
    moved_policy_tests=moved, added_tests=sorted(added),
    resolved_baseline_cases={name: moved.get(name, name) for name in failures},
    checks=tests, sha256={p: after[p] for p in changed},
    static_checks=['compile', 'flake8 F/E9/W6', 'scoped git diff --check',
                   'source freeze', 'original snapshot hashes',
                   'all existing declared test methods retained or mapped'],
    limits=['native and external peers simulated',
            'initial-startup tpool executes synchronously',
            'no standalone package or Rocky 9.8/SAN/libvirt/HA acceptance'])
(folder / 'verification.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({key: report[key] for key in (
    'source_count', 'existing_unchanged', 'production_and_companion_unchanged',
    'declared_tests_before', 'declared_tests_after', 'checks')}, indent=2))
print('Nineteen baseline cases passed; three policy tests moved, none removed.')
