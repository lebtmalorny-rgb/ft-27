"""Verify this source bundle and reconstruct it in a new directory only."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def relative(name):
    path = PurePosixPath(name)
    if path.is_absolute() or '..' in path.parts or not path.parts:
        raise ValueError('Unsafe relative path: ' + name)
    return path


def verify_bundle(bundle):
    expected = {}
    for line in (bundle / 'SHA256SUMS').read_text().splitlines():
        checksum, name = line.split('  ', 1)
        relative(name)
        path = bundle / name
        if path.is_symlink() or not path.resolve().is_relative_to(bundle):
            raise ValueError('Unexpected bundle link: ' + name)
        if name in expected or digest(path.read_bytes()) != checksum:
            raise ValueError('Checksum mismatch or duplicate: ' + name)
        expected[name] = checksum
    actual = {p.relative_to(bundle).as_posix() for p in bundle.rglob('*')
              if p.is_file() and p.name != 'SHA256SUMS'}
    if set(expected) != actual:
        raise ValueError('Bundle file inventory mismatch')
    return json.loads((bundle / 'manifest.json').read_text())


def extract(archive, destination):
    with tarfile.open(archive, 'r:gz') as stream:
        members = stream.getmembers()
        links = {m.name for m in members if m.issym()}
        names = set()
        for member in members:
            path = relative(member.name)
            if member.name in names:
                raise ValueError('Duplicate archive entry: ' + member.name)
            names.add(member.name)
            if any(parent.as_posix() in links for parent in path.parents):
                raise ValueError('Archive path traverses a link')
            if not (member.isfile() or member.isdir() or member.issym()):
                raise ValueError('Unsupported archive entry: ' + member.name)
            if member.issym():
                target = Path(os.path.normpath(
                    str(destination / path.parent / member.linkname)))
                if not target.is_relative_to(destination):
                    raise ValueError('Archive link escapes destination')
        for member in members:
            path = destination / member.name
            if member.isdir():
                path.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as output:
                    output.write(stream.extractfile(member).read())
                path.chmod(member.mode & 0o777)
        for member in members:
            if member.issym():
                path = destination / member.name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.symlink_to(member.linkname)


def describe(path):
    if path.is_symlink():
        return {'kind': 'symlink', 'target': os.readlink(path)}
    return {'kind': 'file', 'sha256': digest(path.read_bytes()),
            'mode': '0755' if path.stat().st_mode & 0o111 else '0644'}


def verify_tree(root, expected):
    actual = {p.relative_to(root).as_posix(): describe(p)
              for p in root.rglob('*') if p.is_file() or p.is_symlink()}
    if actual != expected:
        changed = sorted(name for name in actual.keys() | expected.keys()
                         if actual.get(name) != expected.get(name))
        raise ValueError('Reconstructed source mismatch: ' + repr(changed[:20]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', nargs='?', type=Path)
    args = parser.parse_args()
    bundle = Path(__file__).resolve().parent
    manifest = verify_bundle(bundle)
    if args.destination is None:
        print('Bundle checksums and inventory verified; no files applied.')
        return
    raw = args.destination.absolute()
    if raw.exists() or raw.is_symlink():
        raise ValueError('Destination already exists; refusing to overwrite')
    destination = raw.resolve()
    destination.mkdir()
    for name, component in manifest['components'].items():
        root = destination / name
        root.mkdir()
        extract(bundle / component['base_archive'], root)
        for patch in component['patches']:
            command = ['git', '-c', 'core.autocrlf=false', 'apply',
                       '--whitespace=nowarn']
            subprocess.run(command + ['--check', str(bundle / patch)],
                           cwd=root, check=True)
            subprocess.run(command + [str(bundle / patch)], cwd=root, check=True)
        for target, source in component.get('support', {}).items():
            relative(target)
            path = root / target
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as output:
                output.write((bundle / source).read_bytes())
        verify_tree(root, component['result_tree'])
        print(name + ': applied and verified ' +
              str(len(component['result_tree'])) + ' source entries')
    print('Source reconstruction complete. No install, service or cloud action.')


if __name__ == '__main__':
    main()
