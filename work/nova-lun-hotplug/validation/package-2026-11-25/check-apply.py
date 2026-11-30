"""Reconstruct in isolation and verify refusal of corruption/overwrite."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

folder = Path(__file__).resolve().parent
package = Path(json.loads((folder / 'package-location.json').read_text())['package'])
parent = Path(tempfile.mkdtemp(prefix='lun-package-2193-', dir='/private/tmp'))
target = parent / 'reconstructed'
subprocess.run([sys.executable, str(package / 'apply.py'), str(target)], check=True)
marker = target / 'existing-target-marker'
marker.write_text('do not overwrite\n')
before = hashlib.sha256(marker.read_bytes()).hexdigest()
result = subprocess.run([sys.executable, str(package / 'apply.py'), str(target)],
                        capture_output=True, text=True)
assert result.returncode != 0 and 'already exists' in result.stderr
assert hashlib.sha256(marker.read_bytes()).hexdigest() == before
corrupt = parent / 'corrupt-bundle'
shutil.copytree(package, corrupt)
with (corrupt / 'README.ru.md').open('a') as stream:
    stream.write('deliberate test corruption\n')
failed_target = parent / 'must-not-exist'
result = subprocess.run([sys.executable, str(corrupt / 'apply.py'), str(failed_target)],
                        capture_output=True, text=True)
assert result.returncode != 0 and 'Checksum mismatch' in result.stderr
assert not failed_target.exists()
report = dict(reconstructed=str(target), package=str(package),
              clean_apply_and_exact_tree=True, refuses_existing_destination=True,
              refuses_corrupt_bundle_before_destination=True)
(folder / 'apply-verification.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
