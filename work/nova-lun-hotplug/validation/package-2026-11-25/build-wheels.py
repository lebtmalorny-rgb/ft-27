"""Offline structural wheel check in expendable source copies; never install."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

root = Path(__file__).resolve().parents[2]
folder = Path(__file__).resolve().parent
record = json.loads((folder / 'apply-verification.json').read_text())
clean = Path(record['reconstructed'])
build = Path(tempfile.mkdtemp(prefix='wheel-build-', dir=clean.parent))
output = build / 'wheels'
output.mkdir()
results = {}
for name, source, version, prefix in (
        ('nova', clean / 'nova', '0.0.0.dev2193', 'nova'),
        ('os-brick', clean / 'os-brick', '6.11.1', 'os_brick'),
        ('client', clean / 'nova/tools/lun-hotplug-client', None,
         'nova_lun_hotplug')):
    tree = build / name
    shutil.copytree(source, tree, symlinks=True,
                    ignore=shutil.ignore_patterns('__pycache__'))
    # git archives have neither SCM file lists nor sdist SOURCES metadata.
    # Include package data such as migration env.py/versions without __init__.
    with (tree / 'MANIFEST.in').open('a') as manifest:
        manifest.write('\ngraft ' + prefix + '\nglobal-exclude *.pyc\n')
    environment = dict(os.environ, PIP_NO_INDEX='1',
                       PYTHONDONTWRITEBYTECODE='1')
    environment.pop('PYTHONPATH', None)
    if version:
        environment['PBR_VERSION'] = version
    before = set(output.glob('*.whl'))
    command = [str(root / '.venv/bin/python'), '-m', 'pip', 'wheel',
               '--no-deps', '--no-build-isolation', '--no-index',
               '--wheel-dir', str(output), '.']
    subprocess.run(command, cwd=tree, env=environment, check=True)
    wheels = set(output.glob('*.whl')) - before
    assert len(wheels) == 1, wheels
    wheel = wheels.pop()
    checked = []
    with zipfile.ZipFile(wheel) as archive:
        for path in sorted((source / prefix).rglob('*.py')):
            if 'tests' in path.relative_to(source).parts:
                continue
            relative = path.relative_to(source).as_posix()
            assert archive.read(relative) == path.read_bytes(), relative
            checked.append(relative)
        metadata_name = next(n for n in archive.namelist()
                             if n.endswith('.dist-info/METADATA'))
        metadata = archive.read(metadata_name).decode()
        if version:
            assert '\nVersion: ' + version + '\n' in metadata
    results[name] = dict(wheel=str(wheel),
        sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
        runtime_python_files_verified=len(checked), build_version=version,
        installed=False)
(folder / 'wheel-verification.json').write_text(json.dumps(results, indent=2) + '\n')
print(json.dumps(results, indent=2))
