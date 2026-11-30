"""Read-only compile and frozen source manifest verification."""
import hashlib
from pathlib import Path

base = Path(__file__).resolve().parent
count = 0
for line in (base / 'frozen-source-sha256.txt').read_text().splitlines():
    expected, name = line.split('  ', 1)
    source = Path(name).read_bytes()
    assert hashlib.sha256(source).hexdigest() == expected, name
    compile(source, name, 'exec', dont_inherit=True, optimize=0)
    count += 1
print('Frozen SHA256 and compile verified:', count, 'Python files')
