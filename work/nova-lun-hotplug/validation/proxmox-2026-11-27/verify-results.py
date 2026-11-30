"""Verify bounded cluster-probe evidence without rerunning live operations."""
import hashlib
import json
from pathlib import Path
import re

folder = Path(__file__).resolve().parent
repo = folder.parents[1]
workspace = repo.parents[1]
delivery = workspace / 'delivery/lun-hotplug'


def output(name, wrapped=False):
    data = json.loads((folder / (name + '.json')).read_text())
    if wrapped:
        data = data['result']
    assert data['status'] == 'fulfilled'
    return data['value']


def document(data):
    return json.loads(data['output'][data['output'].index('{'):])


baseline = output('baseline-container', True)
candidate = output('candidate-container', True)
assert baseline['exit_code'] == 0 and candidate['exit_code'] == 1
normal, tested = document(baseline), document(candidate)
assert normal['packages']['nova'] == '31.3.2.dev3'
assert normal['SERVICE_VERSION'] == 68 and tested['SERVICE_VERSION'] == 83
assert tested['checks']['syntax'] == {'files': 1961, 'errors': []}
for name in ('nova.compute.manager', 'nova.compute.lun_hotplug'):
    assert tested['checks'][name]['error'] == "No module named 'storage_client'"
assert tested['checks']['nova_requirements']['conflicts'] == [
    {'requirement': 'storage_client>=1.3', 'installed': None}]
assert tested['checks']['nova.compute.storage_dependencies']['ok'] is True
health = output('controller-01-health')
assert health['exit_code'] == 0
observed = document(health)
assert observed['cinder']['DEFAULT']['enabled_backends'] == 'nfs-1'
assert observed['cinder']['nfs-1']['volume_driver'] == 'cinder.volume.drivers.nfs.NfsDriver'
assert 'primary view is not possible' in health['output']
assert 'Max connect timeout reached while reaching hostgroup 0' in health['output']
for name in ('controller-02-health', 'controller-03-health'):
    data = output(name)
    assert data['exit_code'] == 0 and 'NON_PRIM' in data['output']
assert output('nova-api-http')['exit_code'] == 22
assert '503' in output('nova-api-http')['output']
live = output('live-nova-preserved')
assert live['exit_code'] == 0 and '31.3.2.dev3 68' in live['output']
final_vms = output('proxmox-vms-final')
assert final_vms['exit_code'] == 0
assert final_vms['output'].count('status: running') == 5
before = json.loads((repo / 'validation/startup-fixes-2026-11-25/source-freeze.json').read_text())
current = {str(p.relative_to(repo.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
           for base in (repo / 'nova', repo.parent / 'os-brick-lun-connector/os_brick')
           for p in base.rglob('*.py')}
assert len(current) == 1957 and current == before
archive = delivery / 'lun-hotplug-2193.tar.gz'
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
assert digest == '3ffe292c11d389fe672095cc36cd6c2f4353717665bf84a3d02886dd1352d61b'
wheels = json.loads((delivery / 'lun-hotplug-2193/wheels/BUILD.json').read_text())
for record in wheels.values():
    assert hashlib.sha256((delivery / 'lun-hotplug-2193/wheels' / record['file']).read_bytes()).hexdigest() == record['sha256']
for path in (delivery / 'PROXMOX-CHECK-2026-11-27.md', delivery / 'STATUS.md'):
    for target in re.findall(r'\]\(([^)]+)\)', path.read_text()):
        assert (path.parent / target).exists(), target
for path in folder.glob('*.py'):
    compile(path.read_bytes(), str(path), 'exec')
result = {
    'status': 'REAL_IMAGE_PROBE_FAILED_NO_LUN_IO_ATTEMPT',
    'baseline_imports_pass': True,
    'candidate_python39_syntax_files': 1961,
    'pinned_four_dependencies_pass': True,
    'candidate_import_blocker': 'storage_client>=1.3 missing',
    'original_cluster_blockers': ['Galera NON_PRIM', 'NFS-only Cinder backend',
                                  'compute SSH identity unverified'],
    'runtime_lun_acceptance': False,
    'original_python_files_unchanged': 1957,
    'original_archive_sha256': digest,
    'source_and_wheels_unchanged': True,
    'original_nova_version_preserved': '31.3.2.dev3',
    'started_proxmox_vms_left_running': [148, 143, 128, 149, 107],
    'candidate_installed_in_live_service': False,
    'db_migrations_or_bootstrap_performed': False,
}
with (folder / 'verification.json').open('x') as stream:
    stream.write(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
