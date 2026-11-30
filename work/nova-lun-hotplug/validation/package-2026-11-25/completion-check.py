"""Read-only final checks of the sealed bundle, sources and delivery links."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import tarfile

sys.dont_write_bytecode = True
folder = Path(__file__).resolve().parent
repo = folder.parents[1]
workspace = repo.parents[1]
delivery = workspace / 'delivery/lun-hotplug'
package = delivery / 'lun-hotplug-2193'
archive = delivery / 'lun-hotplug-2193.tar.gz'
sealed = json.loads((folder / 'archive-verification.json').read_text())
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
assert digest == sealed['sha256']
assert archive.stat().st_size == sealed['bytes']
assert archive.with_suffix('.gz.sha256').read_text() == digest + '  ' + archive.name + '\n'
spec = importlib.util.spec_from_file_location('sealed_apply', package / 'apply.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
manifest = helper.verify_bundle(package)
expected_files = {p.relative_to(package).as_posix(): p.read_bytes()
                  for p in package.rglob('*') if p.is_file()}
with tarfile.open(archive, 'r:gz') as stream:
    members = stream.getmembers()
    assert all(m.isfile() and m.name.startswith(package.name + '/') for m in members)
    assert len(members) == len(expected_files)
    actual_files = {m.name[len(package.name) + 1:]: stream.extractfile(m).read()
                    for m in members}
    assert actual_files == expected_files
before = json.loads((folder / 'source-before.json').read_text())
for name, source in (('nova', repo), ('os-brick', repo.parent / 'os-brick-lun-connector')):
    for relative, expected in before[name].items():
        assert helper.describe(source / relative) == expected, relative
    helper.verify_tree(Path(sealed['shipped_reconstruction']) / name,
                       manifest['components'][name]['result_tree'])
freeze = json.loads((repo / 'validation/startup-fixes-2026-11-25/source-freeze.json').read_text())
current = {str(p.relative_to(repo.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
           for base in (repo / 'nova', repo.parent / 'os-brick-lun-connector/os_brick')
           for p in base.rglob('*.py')}
assert current == freeze and len(current) == 1957
rows = [json.loads(line) for line in
        (repo / 'validation/task-5e1d2/commands.jsonl').read_text().splitlines()]
for number in (2194, 2195, 2205, 2206, 2207, 2208, 2209, 2210, 2211):
    assert [r['exit_code'] for r in rows if r.get('name') == str(number)
            and 'exit_code' in r] == [0], number
validation = json.loads((package / 'VALIDATION.json').read_text())
for number, count in ((2205, 494), (2206, 213), (2208, 141), (2209, 37)):
    text = (repo / f'validation/task-5e1d2/{number}.log').read_text()
    match = re.search(r'Ran (\d+) tests in ([\d.]+)s\s+OK\s*$', text)
    assert match and int(match[1]) == count
assert validation['total_test_executions'] == 885
gates = {'device_mutation_enabled', 'enable_lun_hotplug', 'lun_firmware_observer_enabled'}
found = set()
for path in (repo / 'nova/conf').glob('*.py'):
    for node in ast.walk(ast.parse(path.read_bytes())):
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            name = node.args[0].value
            if name in gates:
                defaults = [v.value for v in node.keywords if v.arg == 'default']
                assert len(defaults) == 1 and isinstance(defaults[0], ast.Constant)
                assert defaults[0].value is False, name
                found.add(name)
assert found == gates
links = 0
for path in (delivery / 'STATUS.md', delivery / 'PACKAGE-2026-11-25.md',
             package / 'README.ru.md'):
    for target in re.findall(r'\]\(([^)]+)\)', path.read_text()):
        assert (path.parent / target).exists(), (path, target)
        links += 1
assert (delivery / 'STATUS-through-2193.md').is_file()
assert (repo / '.superpowers/sdd/2026-11-10-nova-lun-hotplug/ROOT-CURRENT-through-2193.md').is_file()
assert '- [ ]' not in (repo / 'docs/superpowers/plans/2026-11-25-lun-source-package.md').read_text()
result = dict(archive_sha256=digest, sealed_bundle_matches_archive=True,
              final_evidence_exits_verified=True, test_executions=885,
              original_python_files_unchanged=1957,
              original_allowlisted_files_and_modes_unchanged=True,
              shipped_reconstructed_trees_match=True,
              disabled_feature_gates=sorted(found), local_document_links_checked=links,
              runtime_acceptance=False)
with (folder / 'completion-check.json').open('x') as stream:
    stream.write(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
