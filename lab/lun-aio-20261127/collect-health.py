"""Collect bounded, non-secret evidence on the owned AIO after deployment."""
import json
from pathlib import Path
import re
import subprocess
import time

root = Path('/root/lun-lab')
assert Path('/etc/lun-aio-lab-id').read_text().strip() == 'lun-aio-20261127-vm189'


def command(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=90)
    return {'exit': result.returncode, 'stdout': result.stdout.strip(),
            'stderr': result.stderr.strip()}


checks = {
    'hostname': ['hostname', '-f'],
    'os': ['cat', '/etc/rocky-release'],
    'kernel': ['uname', '-r'],
    'kvm': ['test', '-c', '/dev/kvm'],
    'disk': ['lsblk', '-J', '-o', 'NAME,SIZE,SERIAL,FSTYPE,MOUNTPOINTS'],
    'vg': ['vgs', '--reportformat', 'json', '-o', 'vg_name,pv_count,lv_count,vg_size,vg_free'],
    'network': ['ip', '-j', 'address', 'show'],
    'containers': ['docker', 'ps', '-a', '--format', '{{json .}}'],
    'images': ['docker', 'images', '--digests', '--no-trunc', '--format', '{{json .}}'],
    'etcd': ['docker', 'exec', 'etcd', 'etcdctl', 'endpoint', 'health'],
    'cinder_backend': ['docker', 'exec', 'cinder_volume', 'grep', '-E',
                       r'^(volume_driver|volume_group|target_protocol|target_helper|target_ip_address|volume_backend_name|enabled_backends)\s*=',
                       '/etc/cinder/cinder.conf'],
    'compute': ['openstack', 'compute', 'service', 'list', '-f', 'json'],
    'hypervisors': ['openstack', 'hypervisor', 'list', '-f', 'json'],
    'network_agents': ['openstack', 'network', 'agent', 'list', '-f', 'json'],
    'volume': ['openstack', 'volume', 'service', 'list', '-f', 'json'],
    'endpoints': ['openstack', 'endpoint', 'list', '-f', 'json'],
    'horizon_http': ['curl', '-LsS', '--max-time', '10', '-o', '/dev/null',
                     '-w', '%{http_code}', 'http://172.31.218.254/'],
}
result = {'collected': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
          'checks': {name: command(args) for name, args in checks.items()}}
result['deployment_recaps'] = {}
for stage in ('bootstrap-servers', 'prechecks', 'deploy', 'post-deploy'):
    path = root / 'logs' / (stage + '.log')
    result['deployment_recaps'][stage] = (
        re.findall(r'^localhost\s+:.*$', path.read_text(), re.MULTILINE)
        if path.exists() else [])
result['deployment_exit'] = (root / 'resume-deploy.exit').read_text().strip()
(root / 'health.json').write_text(json.dumps(result, indent=2) + '\n')
for name, record in result['checks'].items():
    print(name, 'exit=' + str(record['exit']))
