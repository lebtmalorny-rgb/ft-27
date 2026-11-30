"""Verify the final candidate, original-source preservation and clean results."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
root = Path(__file__).resolve().parents[2]
folder = Path(__file__).resolve().parent
record = json.loads((folder / 'apply-verification.json').read_text())
package, clean = Path(record['package']), Path(record['reconstructed'])
spec = importlib.util.spec_from_file_location('bundle_apply', package / 'apply.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
manifest = json.loads((package / 'manifest.json').read_text())
before = json.loads((folder / 'source-before.json').read_text())
for name, repo in (('nova', root), ('os-brick', root.parent / 'os-brick-lun-connector')):
    for relative, expected in before[name].items():
        path = repo / relative
        actual = helper.describe(path) if path.exists() or path.is_symlink() else None
        assert actual == expected, relative
    helper.verify_tree(clean / name, manifest['components'][name]['result_tree'])
python_freeze = json.loads((root / 'validation/startup-fixes-2026-11-25/source-freeze.json').read_text())
current = {str(p.relative_to(root.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
           for base in (root / 'nova', root.parent / 'os-brick-lun-connector/os_brick')
           for p in sorted(base.rglob('*.py'))}
assert current == python_freeze
rows = [json.loads(line) for line in (
    root / 'validation/task-5e1d2/commands.jsonl').read_text().splitlines()]
checks = {}
for number, count in ((2205, 494), (2206, 213), (2208, 141), (2209, 37)):
    assert [r['exit_code'] for r in rows if r.get('name') == str(number)
            and 'exit_code' in r] == [0]
    text = (root / f'validation/task-5e1d2/{number}.log').read_text()
    match = re.search(r'Ran (\d+) tests in ([\d.]+)s\s+OK\s*$', text)
    assert match and int(match[1]) == count
    if number != 2209:
        assert 'PACKAGED SOURCE: ' + str(clean / 'nova/nova/__init__.py') in text
        assert str(clean / 'os-brick/os_brick/__init__.py') in text
    checks[str(number)] = dict(tests=count, seconds=float(match[2]), exit_code=0)
env = dict(os.environ, PYTHONPATH=str(clean / 'nova/tools/lun-hotplug-client'),
           PYTHONDONTWRITEBYTECODE='1')
probe = subprocess.run([str(root / '.venv/bin/python'), '-c',
    'import nova_lun_hotplug; print(nova_lun_hotplug.__file__)'],
    cwd=clean / 'nova', env=env, capture_output=True, text=True, check=True)
assert Path(probe.stdout.strip()).is_relative_to(clean / 'nova/tools/lun-hotplug-client')
compile_script = '''from pathlib import Path
import sys
count = 0
for base in sys.argv[1:]:
    for path in Path(base).rglob('*.py'):
        compile(path.read_bytes(), str(path), 'exec')
        count += 1
print('Compiled', count, 'Python files without bytecode writes')
'''
subprocess.run([str(root / '.venv/bin/python'), '-c', compile_script,
                str(clean / 'nova/nova'), str(clean / 'os-brick/os_brick')], check=True)
for path in [package / 'apply.py', package / 'build.py', *sorted((package / 'checks').glob('*.py'))]:
    compile(path.read_bytes(), str(path), 'exec')
subprocess.run([str(root / '.venv/bin/python'), '-m', 'flake8', '--isolated',
                '--select=F,E9,W6', str(package / 'apply.py'), str(package / 'build.py'),
                str(package / 'checks/run-tests.py')], check=True)
wheels = json.loads((package / 'wheels/BUILD.json').read_text())
for value in wheels.values():
    path = package / 'wheels' / value['file']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == value['sha256']
assert [r['exit_code'] for r in rows if r.get('name') == '2207'
        and 'exit_code' in r] == [0]
report = dict(source_checkpoint=2193, packaging_checkpoint=2210,
    status='SOURCE_APPLY_BUILD_TESTED_SCOPED_RUNTIME_UNVERIFIED',
    tests=checks, total_test_executions=sum(c['tests'] for c in checks.values()),
    project_sources_imported_from_reconstructed_tree=True,
    dependencies_reused_from_existing_python311_environment=True,
    original_1957_python_sources_unchanged=True,
    original_allowlisted_sources_and_modes_unchanged=True,
    exact_reconstructed_trees=True,
    clean_apply_evidence=2195,
    refuses_corrupt_bundle_before_destination=True,
    refuses_existing_destination=True,
    wheels=wheels,
    missing_migration_data_fixed_by_explicit_build_manifest=True,
    nova_build_version='0.0.0.dev2193',
    os_brick_distribution_version='6.11.1',
    feature_enabled=False, installed=False, runtime_acceptance=False,
    limitations=['Local PVS19.10 base, not verified upstream Epoxy',
                 'Shared admission/compatibility layer still mandatory',
                 'Not an independent minimal LUN-only implementation',
                 'No fresh Linux dependency installation or Rocky9.8/container build',
                 'No SAN/libvirt/guest I/O/migration/Masakari-Ironic-etcd HA acceptance',
                 'Fake native peers; synchronous tpool for lifecycle tests'],
    intermediate_failures={
        '2196/2197': 'Missing Nova SCM/distribution version in archive-only test tree',
        '2201/2202': 'pbr rejected local +lun2193 version; use0.0.0.dev2193',
        '2200': 'Wheel omitted non-package migration data; explicit graft required',
        '2204': 'Dereferencing venv Python symlink lost its dependencies; preserve executable path'})
(folder / 'verification.json').write_text(json.dumps(report, indent=2) + '\n')
(package / 'VALIDATION.json').write_text(json.dumps(report, indent=2) + '\n')
print('Verified885 test executions, three candidate wheels, clean trees and unchanged original source.')
