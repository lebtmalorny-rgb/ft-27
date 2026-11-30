"""Refresh checksums after deliberate package documentation/evidence updates."""
import hashlib
import json
from pathlib import Path

folder = Path(__file__).resolve().parent
package = Path(json.loads((folder / 'package-location.json').read_text())['package'])
rows = []
for path in sorted(package.rglob('*')):
    assert not path.is_symlink(), path
    if path.is_file() and path.name != 'SHA256SUMS':
        assert '__pycache__' not in path.parts, path
        rows.append(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' +
                    path.relative_to(package).as_posix() + '\n')
(package / 'SHA256SUMS').write_text(''.join(rows))
print('Checksummed', len(rows), 'package files')
