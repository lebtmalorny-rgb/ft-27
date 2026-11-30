"""One-run ordinary iSCSI baseline on the fresh isolated AIO cloud.

Source admin-openrc first. This is NOT the managed LUN API test. It writes
only to a freshly created one-GiB volume after host/guest identity checks.
Resources remain available for inspection; never rerun blindly after failure.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time
import xml.etree.ElementTree as ET

ROOT = Path('/root/lun-lab')
assert Path('/etc/lun-aio-lab-id').read_text().strip() == 'lun-aio-20261127-vm189'
assert os.environ.get('OS_AUTH_URL', '').startswith('http://172.31.218.254:5000')
with (ROOT / 'smoke.started').open('x') as stream:
    stream.write(time.strftime('%Y-%m-%dT%H:%M:%S%z') + '\n')
state = {'scope': 'ordinary-iSCSI-baseline', 'managed_lun_test': False}


def save():
    (ROOT / 'smoke-state.json').write_text(json.dumps(state, indent=2) + '\n')


def run(args, timeout=120):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(str(args[:4]) + ': ' + result.stderr[-3000:])
    return result.stdout.strip()


def osc(*args):
    return json.loads(run(['openstack', *args, '-f', 'json']))


def create(key, *args):
    value = osc(*args)
    state[key] = value['id']
    save()
    print('CREATED', key, state[key], flush=True)
    return state[key]


def wait_status(kind, resource, expected, timeout=240):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        record = osc(kind, 'show', resource)
        status = record['status']
        if status == expected:
            return record
        if status.lower() == 'error':
            raise RuntimeError(kind + ' entered ERROR')
        time.sleep(4)
    raise RuntimeError(kind + ' did not reach ' + expected)


def virsh(*args):
    return run(['docker', 'exec', 'nova_libvirt', 'virsh', '-c', 'qemu:///system', *args])


def xml():
    return ET.fromstring(virsh('dumpxml', state['instance_name']))


def qemu_pid():
    return int(run(['docker', 'exec', 'nova_libvirt', 'cat',
                    '/var/run/libvirt/qemu/' + state['instance_name'] + '.pid']))


def guest(command):
    return run(['ssh', '-i', str(ROOT / 'guest-key'), '-o', 'BatchMode=yes',
                '-o', 'ConnectTimeout=5', '-o', 'StrictHostKeyChecking=accept-new',
                '-o', 'UserKnownHostsFile=' + str(ROOT / 'guest-known-hosts'),
                'cirros@' + state['floating_ip'], command])


image_path = ROOT / 'cirros-0.6.3-x86_64-disk.img'
if not image_path.exists():
    run(['curl', '-fsSL', '--retry', '2', '--max-time', '180',
         'https://download.cirros-cloud.net/0.6.3/cirros-0.6.3-x86_64-disk.img',
         '-o', str(image_path)], timeout=200)
sums = run(['curl', '-fsSL', '--max-time', '30',
            'https://download.cirros-cloud.net/0.6.3/SHA256SUMS'])
expected = [line.split()[0] for line in sums.splitlines()
            if line.split()[-1].lstrip('*') == image_path.name]
assert expected == [hashlib.sha256(image_path.read_bytes()).hexdigest()]
state['image_sha256'] = expected[0]
image = create('image', 'image', 'create', 'lun-aio-baseline-cirros',
               '--disk-format', 'qcow2', '--container-format', 'bare',
               '--file', str(image_path))
flavor = create('flavor', 'flavor', 'create', 'lun-aio-tiny',
                '--ram', '512', '--disk', '1', '--vcpus', '1')
run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(ROOT / 'guest-key')])
run(['openstack', 'keypair', 'create', '--public-key', str(ROOT / 'guest-key.pub'),
     'lun-aio-baseline'])
external = create('external_network', 'network', 'create', 'lun-aio-public',
                  '--external', '--provider-network-type', 'flat',
                  '--provider-physical-network', 'physnet1')
create('external_subnet', 'subnet', 'create', 'lun-aio-public-subnet',
       '--network', external, '--subnet-range', '172.31.219.0/24',
       '--gateway', '172.31.219.1', '--no-dhcp',
       '--allocation-pool', 'start=172.31.219.100,end=172.31.219.150')
network = create('network', 'network', 'create', 'lun-aio-private')
subnet = create('subnet', 'subnet', 'create', 'lun-aio-private-subnet',
                '--network', network, '--subnet-range', '10.219.0.0/24')
router = create('router', 'router', 'create', 'lun-aio-router')
run(['openstack', 'router', 'set', '--external-gateway', external, router])
run(['openstack', 'router', 'add', 'subnet', router, subnet])
group = create('security_group', 'security', 'group', 'create', 'lun-aio-ssh')
run(['openstack', 'security', 'group', 'rule', 'create', '--protocol', 'tcp',
     '--dst-port', '22', '--remote-ip', '172.31.219.1/32', group])
run(['openstack', 'security', 'group', 'rule', 'create', '--protocol', 'icmp', group])
server = create('server', 'server', 'create', 'lun-aio-baseline-vm',
                '--image', image, '--flavor', flavor, '--network', network,
                '--security-group', group, '--key-name', 'lun-aio-baseline')
record = wait_status('server', server, 'ACTIVE')
state['instance_name'] = record['OS-EXT-SRV-ATTR:instance_name']
assert re.fullmatch(r'instance-[0-9a-f]+', state['instance_name'])
floating = osc('floating', 'ip', 'create', external)
state['floating_ip'] = floating['floating_ip_address']
state['floating_ip_id'] = floating['id']
assert state['floating_ip'].startswith('172.31.219.')
save()
run(['openstack', 'server', 'add', 'floating', 'ip', server, state['floating_ip']])
deadline = time.monotonic() + 180
while True:
    try:
        state['guest_boot_id_before'] = guest('cat /proc/sys/kernel/random/boot_id')
        break
    except RuntimeError:
        if time.monotonic() >= deadline:
            raise
        time.sleep(5)
state['qemu_pid_before'] = qemu_pid()
state['guest_uptime_before'] = guest('cat /proc/uptime')
volume_type = create('volume_type', 'volume', 'type', 'create', 'lun-aio-iscsi')
run(['openstack', 'volume', 'type', 'set', '--property', 'volume_backend_name=lvm-1', volume_type])
volume = create('volume', 'volume', 'create', 'lun-aio-baseline-data',
                '--type', volume_type, '--size', '1')
wait_status('volume', volume, 'available')
run(['openstack', 'server', 'add', 'volume', server, volume])
wait_status('volume', volume, 'in-use')
disks = [disk for disk in xml().findall('./devices/disk')
         if disk.findtext('serial') == volume]
assert len(disks) == 1
disk = disks[0]
target = disk.find('target').get('dev')
assert re.fullmatch(r'vd[b-z]', target), target
state['attachment'] = {'device': disk.get('device'), 'type': disk.get('type'),
                       'target': target, 'bus': disk.find('target').get('bus'),
                       'source': dict(disk.find('source').attrib)}
state['iscsi_sessions'] = run(['docker', 'exec', 'iscsid', 'iscsiadm', '-m', 'session'])
assert '172.31.218.1:3260' in state['iscsi_sessions']
guest_serial = guest('cat /sys/block/' + target + '/serial').strip()
assert guest_serial in (volume, volume[:20]), guest_serial
assert int(guest('cat /sys/block/' + target + '/size')) == 2097152
guest('dd if=/dev/urandom of=/tmp/lun-aio-payload bs=1048576 count=8')
checksum = guest('sha256sum /tmp/lun-aio-payload').split()[0]
guest('sudo dd if=/tmp/lun-aio-payload of=/dev/' + target +
      ' bs=1048576 count=8 conv=fsync')
readback = guest('sudo dd if=/dev/' + target + ' bs=1048576 count=8 | sha256sum').split()[0]
assert re.fullmatch('[0-9a-f]{64}', checksum) and checksum == readback
state['guest_io'] = {'bytes': 8388608, 'written_sha256': checksum, 'read_sha256': readback}
save()
run(['openstack', 'server', 'remove', 'volume', server, volume])
wait_status('volume', volume, 'available')
assert not any(d.findtext('serial') == volume for d in xml().findall('./devices/disk'))
guest('test ! -e /sys/block/' + target)
state['guest_boot_id_after'] = guest('cat /proc/sys/kernel/random/boot_id')
state['guest_uptime_after'] = guest('cat /proc/uptime')
state['qemu_pid_after'] = qemu_pid()
assert state['guest_boot_id_before'] == state['guest_boot_id_after']
assert state['qemu_pid_before'] == state['qemu_pid_after']
guest('rm /tmp/lun-aio-payload')
state['result'] = 'ORDINARY_ISCSI_ATTACH_IO_DETACH_PASS'
state['server_status'] = osc('server', 'show', server)['status']
state['volume_status'] = osc('volume', 'show', volume)['status']
save()
print(json.dumps(state, indent=2), flush=True)
