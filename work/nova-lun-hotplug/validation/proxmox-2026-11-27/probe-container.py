"""Qualify candidate Python payload in an isolated existing Rocky image.

No service/configuration/DB access. Candidate files are extracted into disposable
container /tmp, while the supplied package is mounted read-only.
"""
import importlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback
import zipfile

sys.dont_write_bytecode = True
base = Path(__file__).resolve().parent
candidate = '--candidate' in sys.argv
result = {'candidate': candidate, 'python': sys.version, 'checks': {}}
if candidate:
    payload = Path(tempfile.mkdtemp(prefix='lun-python-'))
    for wheel in sorted((base / 'wheels').glob('*.whl')):
        with zipfile.ZipFile(wheel) as archive:
            for name in archive.namelist():
                assert not name.startswith('/') and '..' not in Path(name).parts
            archive.extractall(payload)
    sys.path.insert(0, str(payload))
    os.environ['PBR_VERSION'] = '0.0.0.dev2193'
    result['payload'] = str(payload)
    errors = []
    count = 0
    for package in ('nova', 'os_brick', 'nova_lun_hotplug'):
        for path in (payload / package).rglob('*.py'):
            count += 1
            try:
                compile(path.read_bytes(), str(path), 'exec')
            except Exception as error:
                errors.append({'file': str(path.relative_to(payload)),
                               'error': str(error)})
    result['checks']['syntax'] = {'files': count, 'errors': errors}
names = ['nova', 'os-brick', 'keystoneauth1', 'oslo.concurrency', 'python-cinderclient']
result['packages'] = {name: metadata.version(name) for name in names}
for module in ('nova.version', 'nova.objects.service',
               'nova.api.openstack.api_version_request',
               'nova.compute.manager', 'nova.conductor.manager'):
    try:
        imported = importlib.import_module(module)
        result['checks'][module] = {'ok': True, 'file': imported.__file__}
        for attribute in ('SERVICE_VERSION', 'MAX_API_VERSION'):
            if hasattr(imported, attribute):
                result[attribute] = getattr(imported, attribute)
    except Exception as error:
        result['checks'][module] = {'ok': False, 'type': type(error).__name__,
                                   'error': str(error),
                                   'traceback': traceback.format_exc()}
if candidate:
    for module in ('nova.compute.storage_dependencies',
                   'nova.compute.lun_hotplug_api',
                   'nova.compute.lun_hotplug'):
        try:
            imported = importlib.import_module(module)
            if module.endswith('storage_dependencies'):
                imported.qualify_dependencies()
            result['checks'][module] = {'ok': True, 'file': imported.__file__}
        except Exception as error:
            result['checks'][module] = {'ok': False, 'type': type(error).__name__,
                                       'error': str(error),
                                       'traceback': traceback.format_exc()}
    try:
        from packaging.requirements import Requirement
        conflicts = []
        for line in metadata.requires('nova') or []:
            requirement = Requirement(line)
            if requirement.marker and not requirement.marker.evaluate():
                continue
            try:
                installed = metadata.version(requirement.name)
            except metadata.PackageNotFoundError:
                installed = None
            if installed is None or installed not in requirement.specifier:
                conflicts.append({'requirement': line, 'installed': installed})
        result['checks']['nova_requirements'] = {'conflicts': conflicts}
    except Exception as error:
        result['checks']['nova_requirements'] = {'error': str(error)}
print(json.dumps(result, indent=2))
failed = any(check.get('ok') is False or check.get('errors') or
             check.get('conflicts') or 'error' in check
             for check in result['checks'].values())
raise SystemExit(1 if failed else 0)
