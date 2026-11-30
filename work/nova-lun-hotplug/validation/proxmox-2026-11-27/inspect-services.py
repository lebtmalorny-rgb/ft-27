"""Read-only, redacted service health and recent error evidence."""
import configparser
import json
from pathlib import Path
import re
import socket
import subprocess


def redact(text):
    text = re.sub(r'([a-z][a-z0-9+.-]*://)[^\s/@]+:[^\s/@]+@',
                  r'\1[redacted]@', text, flags=re.I)
    text = re.sub(r'(?i)((?:password|passwd|token|secret|authorization)\s*[=:]\s*)\S+',
                  r'\1[redacted]', text)
    return text


result = {'host': socket.gethostname()}
names = ['mariadb', 'rabbitmq', 'nova_api', 'nova_conductor',
         'nova_scheduler', 'cinder_volume', 'cinder_scheduler', 'ha_drs_api']
probe = subprocess.run(['docker', 'inspect'] + names, capture_output=True, text=True)
rows = json.loads(probe.stdout or '[]')
result['services'] = []
for row in rows:
    state = row['State']
    health = state.get('Health', {})
    result['services'].append({
        'name': row['Name'], 'status': state['Status'],
        'health': health.get('Status'), 'exit_code': state['ExitCode'],
        'last_health': [{'exit_code': item['ExitCode'], 'output': redact(item['Output'])}
                        for item in health.get('Log', [])[-1:]]})
result['logs'] = {}
for name in ('mariadb/mariadb.log', 'nova/nova-conductor.log',
             'cinder/cinder-volume.log', 'keystone/keystone.log'):
    path = Path('/var/log/kolla') / name
    if not path.is_file():
        continue
    with path.open('rb') as stream:
        stream.seek(max(0, path.stat().st_size - 48000))
        lines = stream.read().decode(errors='replace').splitlines()
    result['logs'][name] = [redact(line) for line in lines if re.search(
        r'WSREP|OperationalError|ERROR|Connection refused|not ready', line)][-10:]
config = configparser.ConfigParser(interpolation=None, strict=False)
config.read('/etc/kolla/cinder-volume/cinder.conf')
result['cinder'] = {section: {key: value for key, value in config.items(section)
                             if key in ('enabled_backends', 'volume_driver',
                                        'volume_backend_name', 'target_protocol')}
                    for section in ['DEFAULT'] + config.sections()}
print(json.dumps(result, indent=2))
