"""Seal the candidate archive and reconstruct once from its shipped contents."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

folder = Path(__file__).resolve().parent
package = Path(json.loads((folder / 'package-location.json').read_text())['package'])
subprocess.run([sys.executable, str(package / 'apply.py')], check=True)
archive = package.with_suffix('.tar.gz')
buffer = io.BytesIO()
with tarfile.open(fileobj=buffer, mode='w', format=tarfile.PAX_FORMAT) as stream:
    for path in sorted(package.rglob('*')):
        assert not path.is_symlink()
        if not path.is_file():
            continue
        assert '__pycache__' not in path.parts
        data = path.read_bytes()
        member = tarfile.TarInfo(package.name + '/' + path.relative_to(package).as_posix())
        member.size = len(data)
        member.mode = 0o644
        member.mtime = 0
        stream.addfile(member, io.BytesIO(data))
with archive.open('xb') as stream:
    stream.write(gzip.compress(buffer.getvalue(), mtime=0))
checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
with archive.with_suffix(archive.suffix + '.sha256').open('x') as stream:
    stream.write(checksum + '  ' + archive.name + '\n')
test_root = Path(tempfile.mkdtemp(prefix='lun-shipped-2193-', dir='/private/tmp'))
with tarfile.open(archive, 'r:gz') as stream:
    for member in stream.getmembers():
        assert member.isfile() and '..' not in Path(member.name).parts
        assert member.name.startswith(package.name + '/')
        target = test_root / member.name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as output:
            output.write(stream.extractfile(member).read())
shipped = test_root / package.name
subprocess.run([sys.executable, str(shipped / 'apply.py'), str(test_root / 'sources')],
               check=True)
report = dict(archive=str(archive), sha256=checksum, bytes=archive.stat().st_size,
              shipped_archive_verified_and_applied=True,
              shipped_reconstruction=str(test_root / 'sources'))
(folder / 'archive-verification.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
