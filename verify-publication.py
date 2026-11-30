#!/usr/bin/env python3
"""Verify publication hashes without installing code or contacting a cloud."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath

root = Path(__file__).resolve().parent
metadata = json.loads((root / 'PUBLICATION.json').read_text())
for name, target in metadata['symlinks'].items():
    path = root / name
    if not path.is_symlink() or os.readlink(path) != target:
        raise SystemExit('Symlink mismatch: ' + name)
    if root not in path.resolve().parents or not path.resolve().exists():
        raise SystemExit('Invalid symlink target: ' + name)
count = 0
for line in (root / 'SHA256SUMS').read_text().splitlines():
    expected, name = line.split('  ', 1)
    relative = PurePosixPath(name)
    if relative.is_absolute() or '..' in relative.parts:
        raise SystemExit('Invalid manifest path: ' + name)
    path = root / name
    if not path.is_file() or path.is_symlink():
        raise SystemExit('Missing file or unexpected symlink: ' + name)
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise SystemExit('Checksum mismatch: ' + name)
    count += 1
print('Publication checksums verified:', count, 'files;',
      len(metadata['symlinks']), 'symlinks verified')
