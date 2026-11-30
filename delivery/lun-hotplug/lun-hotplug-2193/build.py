"""Build candidate wheels offline in a new directory; never install them."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

sys.dont_write_bytecode = True
bundle = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('bundle_apply', bundle / 'apply.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--python', required=True, type=Path,
                        help='Python with installed pip/setuptools/pbr/wheel')
    args = parser.parse_args()
    manifest = helper.verify_bundle(bundle)
    sources = args.sources.resolve()
    for name, component in manifest['components'].items():
        helper.verify_tree(sources / name, component['result_tree'])
    output = args.destination.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('Build destination already exists')
    output.mkdir()
    wheels_dir = output / 'wheels'
    wheels_dir.mkdir()
    results = {}
    for name, source, version, prefix in (
            ('nova', sources / 'nova', '0.0.0.dev2193', 'nova'),
            ('os-brick', sources / 'os-brick', '6.11.1', 'os_brick'),
            ('client', sources / 'nova/tools/lun-hotplug-client', None,
             'nova_lun_hotplug')):
        tree = output / name
        shutil.copytree(source, tree, symlinks=True)
        # An archive lacks the SCM list used by pbr. Preserve package data,
        # particularly migration files in directories without __init__.py.
        with (tree / 'MANIFEST.in').open('a') as stream:
            stream.write('\ngraft ' + prefix + '\nglobal-exclude *.pyc\n')
        env = dict(os.environ, PIP_NO_INDEX='1', PYTHONDONTWRITEBYTECODE='1',
                   SOURCE_DATE_EPOCH='0')
        env.pop('PYTHONPATH', None)
        env.pop('PBR_VERSION', None)
        if version:
            env['PBR_VERSION'] = version
        before = set(wheels_dir.glob('*.whl'))
        subprocess.run([str(args.python.absolute()), '-m', 'pip', 'wheel',
                        '--no-deps', '--no-build-isolation', '--no-index',
                        '--wheel-dir', str(wheels_dir), '.'],
                       cwd=tree, env=env, check=True)
        created = set(wheels_dir.glob('*.whl')) - before
        if len(created) != 1:
            raise ValueError('Expected one wheel for ' + name)
        wheel = created.pop()
        checked = 0
        with zipfile.ZipFile(wheel) as archive:
            for path in sorted((source / prefix).rglob('*')):
                relative = path.relative_to(source)
                if not path.is_file() or 'tests' in relative.parts:
                    continue
                if archive.read(relative.as_posix()) != path.read_bytes():
                    raise ValueError('Wheel content mismatch: ' + str(relative))
                checked += 1
            metadata_path = next(n for n in archive.namelist()
                                 if n.endswith('.dist-info/METADATA'))
            metadata = archive.read(metadata_path).decode()
            if version and '\nVersion: ' + version + '\n' not in metadata:
                raise ValueError('Wrong wheel version for ' + name)
        results[name] = dict(file=wheel.name,
            sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
            runtime_files_verified=checked, installed=False)
    (output / 'BUILD.json').write_text(json.dumps(results, indent=2) + '\n')
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
