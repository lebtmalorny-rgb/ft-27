"""Export exact base archives and allowlisted source deltas without git writes."""
import ast
import collections
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile

root = Path(__file__).resolve().parents[2]
here = Path(__file__).resolve().parent
delivery = root.parents[1] / 'delivery/lun-hotplug/lun-hotplug-2193'
delivery.mkdir()


def run(repo, *args, allowed=(0,)):
    result = subprocess.run(['git', *args], cwd=repo, capture_output=True)
    if result.returncode not in allowed:
        raise RuntimeError(result.stderr.decode())
    return result.stdout


def sha(data):
    return hashlib.sha256(data).hexdigest()


def put(name, data):
    path = delivery / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(data if isinstance(data, bytes) else data.encode())


def describe(path):
    if path.is_symlink():
        return dict(kind='symlink', target=os.readlink(path))
    return dict(kind='file', sha256=sha(path.read_bytes()),
                mode='0755' if path.stat().st_mode & 0o111 else '0644')


def selected(component, name):
    if component == 'os-brick':
        return name.startswith('os_brick/')
    return (name.startswith(('nova/', 'tools/lun-hotplug-client/',
                             'tools/lun-firmware-observer/')) or name in (
        'doc/source/admin/pvs-device-mutation-contract.rst',
        'doc/source/user/index.rst', 'doc/source/user/lun-hotplug.rst'))


def group(component, name):
    if component == 'os-brick':
        return ('002-tests' if name.startswith('os_brick/tests/') else
                '001-required-connector-helpers')
    if name.startswith(('nova/tests/', 'doc/')):
        return '004-tests-and-guides'
    if name.startswith('tools/'):
        return '003-client-and-observer'
    stem = Path(name).stem
    if ('lun' in stem or 'firmware' in stem or stem in (
            'boot_policy', 'guest_plan', 'local_power', 'local_power_contract',
            'volume_hotplug', 'scsi_transport')):
        return '002-lun-runtime'
    return '001-required-shared-admission-and-compatibility'


components = {}
snapshot = {}
composition = ['component\tpatch\tstatus\tpath\n']
for component, repo, base in (
        ('nova', root, 'fab4aa5258919dc40dc08a003fc5bbfeb884c179'),
        ('os-brick', root.parent / 'os-brick-lun-connector',
         'eb1854e64363ebf9f6e435b3702182c693b7bf5a')):
    archive = run(repo, 'archive', '--format=tar', base)
    base_name = 'bases/' + component + '-' + base + '.tar.gz'
    put(base_name, gzip.compress(archive, mtime=0))
    before = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:') as stream:
        for member in stream.getmembers():
            if member.issym():
                before[member.name] = dict(kind='symlink', target=member.linkname)
            elif member.isfile():
                before[member.name] = dict(kind='file',
                    sha256=sha(stream.extractfile(member).read()),
                    mode='0755' if member.mode & 0o111 else '0644')
    tracked = set(run(repo, 'ls-files', '-z').decode().strip('\0').split('\0'))
    untracked = set(run(repo, 'ls-files', '--others', '--exclude-standard', '-z'
                        ).decode().strip('\0').split('\0')) - {''}
    paths = sorted(p for p in before.keys() | tracked | untracked
                   if selected(component, p))
    result_tree = dict(before)
    groups = collections.defaultdict(list)
    frozen = {}
    for name in paths:
        path = repo / name
        value = describe(path) if path.exists() or path.is_symlink() else None
        frozen[name] = value
        if value == before.get(name):
            continue
        groups[group(component, name)].append(name)
        if value is None:
            result_tree.pop(name)
        else:
            result_tree[name] = value
    # Every current runtime/test Python source must be represented, including
    # untracked additions. Ignored development directories are not exported.
    source_dir = repo / ('nova' if component == 'nova' else 'os_brick')
    for path in source_dir.rglob('*.py'):
        name = path.relative_to(repo).as_posix()
        assert result_tree.get(name) == describe(path), name
    patches = []
    for label, names in sorted(groups.items()):
        existing = [p for p in names if p in tracked or p in before]
        data = run(repo, 'diff', '--binary', '--no-ext-diff', '--no-renames',
                   base, '--', *existing) if existing else b''
        for name in names:
            if name not in tracked and name not in before:
                data += run(repo, 'diff', '--no-index', '--binary',
                            '--no-ext-diff', '--', '/dev/null', name,
                            allowed=(1,))
            status = ('D' if frozen[name] is None else
                      'M' if name in before else 'A')
            composition.append('\t'.join((component, label, status, name)) + '\n')
        patch = 'patches/' + component + '/' + label + '.patch'
        assert data
        put(patch, data)
        patches.append(patch)
    put('patches/' + component + '/series',
        ''.join(Path(p).name + '\n' for p in patches))
    components[component] = dict(base_commit=base, base_archive=base_name,
        source_head=run(repo, 'rev-parse', 'HEAD').decode().strip(),
        patches=patches, result_tree=result_tree,
        changed_paths=sum(len(v) for v in groups.values()),
        patch_path_counts={key: len(value) for key, value in groups.items()})
    snapshot[component] = frozen

runner = (root / 'validation/run-unit.py').read_text()
needle = 'import nova.monkey_patch  # noqa: E402,F401'
assert needle in runner
runner = runner.replace(needle, needle + '''
import nova
import os_brick
source_root = Path(__file__).resolve().parents[1]
assert Path(nova.__file__).resolve().is_relative_to(source_root)
assert Path(os_brick.__file__).resolve().is_relative_to(source_root.parent / 'os-brick')
print('PACKAGED SOURCE:', nova.__file__, os_brick.__file__, file=sys.stderr)
''')
put('checks/run-unit.py', runner)
components['nova']['support'] = {'validation/run-unit.py': 'checks/run-unit.py'}
components['nova']['result_tree']['validation/run-unit.py'] = dict(
    kind='file', sha256=sha(runner.encode()), mode='0644')
put('apply.py', (here / 'apply-package.py').read_bytes())
put('COMPOSITION.tsv', ''.join(composition))
deps = ast.parse((root / 'nova/compute/storage_dependencies.py').read_text())
versions = next(ast.literal_eval(n.value) for n in deps.body
                if isinstance(n, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == 'DEPENDENCIES'
                    for t in n.targets))
manifest = dict(format_version=1, checkpoint=2193,
    status='SOURCE_CANDIDATE_RUNTIME_UNVERIFIED', components=components,
    required_python_distribution_versions=versions,
    scope='Current coupled LUN implementation, not an independent LUN-only core',
    excluded=['development ledgers', 'validation history', 'venvs', 'caches'],
    runtime_acceptance=False)
put('manifest.json', json.dumps(manifest, indent=2, sort_keys=True) + '\n')
(here / 'source-before.json').write_text(json.dumps(snapshot, indent=2,
                                                  sort_keys=True) + '\n')
(here / 'package-location.json').write_text(json.dumps(
    {'package': str(delivery)}, indent=2) + '\n')
print(json.dumps({name: {key: value[key] for key in (
    'base_commit', 'changed_paths', 'patch_path_counts')}
    for name, value in components.items()}, indent=2))
