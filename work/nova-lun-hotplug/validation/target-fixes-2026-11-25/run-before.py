"""Load saved pre-fix modules without changing the working tree."""
import hashlib
import importlib.abc
import importlib.util
import json
from pathlib import Path
import runpy
import sys

root = Path(__file__).resolve().parents[2]
folder = Path(__file__).resolve().parent
before = folder / 'before'
manifest = json.loads((folder / 'source-before.json').read_text())


class BeforeFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        saved = before.joinpath(*fullname.split('.')).with_suffix('.py')
        if saved.is_file():
            relative = root.name + '/' + str(saved.relative_to(before))
            assert hashlib.sha256(saved.read_bytes()).hexdigest() == manifest[
                relative], relative
            return importlib.util.spec_from_file_location(fullname, saved)
        return None


sys.meta_path.insert(0, BeforeFinder())
sys.argv[0] = str(root / 'validation/run-unit.py')
runpy.run_path(sys.argv[0], run_name='__main__')
