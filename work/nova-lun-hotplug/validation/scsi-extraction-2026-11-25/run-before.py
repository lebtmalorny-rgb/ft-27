"""Read-only pre-extraction import overlay for regression comparison.

Only saved modules are loaded from before/. The worktree is never reverted.
The test selection and all unchanged modules use the current normal runner.
"""
import importlib.abc
import importlib.util
from pathlib import Path
import runpy
import sys


root = Path(__file__).resolve().parents[2]
before = Path(__file__).resolve().parent / 'before'


class BeforeFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        saved = before.joinpath(*fullname.split('.')).with_suffix('.py')
        if saved.is_file():
            return importlib.util.spec_from_file_location(fullname, saved)
        return None


sys.meta_path.insert(0, BeforeFinder())
sys.argv[0] = str(root / 'validation/run-unit.py')
runpy.run_path(sys.argv[0], run_name='__main__')
