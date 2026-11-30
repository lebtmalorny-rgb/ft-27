"""Offline package build/smoke; no installation, no dependency resolution."""
import email
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from setuptools import build_meta

root = Path.cwd()
package = root / 'tools/lun-hotplug-client'
output = root / '.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4b-validation'
for path in package.rglob('*.py'):
    compile(path.read_text(), str(path), 'exec')
print('Syntax compilation: all package/test Python files passed')
with tempfile.TemporaryDirectory(prefix='lun-client-package-') as scratch:
    scratch = Path(scratch)
    staged = scratch / 'source'
    shutil.copytree(package, staged, ignore=shutil.ignore_patterns('__pycache__'))
    os.chdir(staged)
    wheel = output / build_meta.build_wheel(str(output))
    unpacked = scratch / 'unpacked'
    with zipfile.ZipFile(wheel) as archive:
        metadata_name = next(n for n in archive.namelist()
                             if n.endswith('.dist-info/METADATA'))
        metadata = email.message_from_bytes(archive.read(metadata_name))
        assert metadata['Name'] == 'nova-lun-hotplug-client'
        assert 'keystoneauth1>=3.16.0' in metadata.get_all('Requires-Dist')
        assert 'nova_lun_hotplug/cli.py' in archive.namelist()
        assert not any(name.startswith('nova/') for name in archive.namelist())
        assert any(name.endswith('/LICENSE') for name in archive.namelist())
        archive.extractall(unpacked)
    environment = {k: v for k, v in os.environ.items()
                   if not k.startswith('OS_')}
    environment['PYTHONPATH'] = str(unpacked)
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    console = (
        'from importlib.metadata import distribution; import sys; '
        'ep = next(ep for ep in distribution("nova-lun-hotplug-client").'
        'entry_points if ep.name == "nova-lun-hotplug"); '
        'sys.argv = ["nova-lun-hotplug", "--help"]; '
        'sys.exit(ep.load()())')
    for name, arguments in [('console', ['-c', console]),
                            ('module', ['-m', 'nova_lun_hotplug', '--help'])]:
        result = subprocess.run([sys.executable, *arguments], cwd=scratch,
                                env=environment, text=True,
                                capture_output=True, check=True)
        assert 'operation' in result.stdout
        assert 'PVS2.108' in result.stdout
        assert result.stderr == '', result.stderr
        print(name + ' entrypoint: help passed from unpacked wheel')
    print('Wheel:', wheel.name)
    print('Requires-Dist:', metadata.get_all('Requires-Dist'))
print('No dependency installation or remote access performed')
