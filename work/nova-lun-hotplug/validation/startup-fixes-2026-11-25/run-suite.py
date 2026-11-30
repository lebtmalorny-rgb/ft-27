"""Run bounded startup tests, excluding inherited general libvirt tests."""
import ast
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
module = 'nova.tests.unit.virt.libvirt.test_lun_initial_startup'
tree = ast.parse((root / (module.replace('.', '/') + '.py')).read_text())
initial = [module + '.' + node.name + '.' + method.name
           for node in tree.body if isinstance(node, ast.ClassDef)
           for method in node.body if isinstance(method, ast.FunctionDef)
           and method.name.startswith('test_')]
assert len(initial) == 6
selected = [
    'nova.tests.unit.compute.test_lun_startup',
    'nova.tests.unit.compute.test_lun_local_power',
    'nova.tests.unit.compute.test_lun_local_start',
    *initial,
    'nova.tests.unit.compute.test_lun_target',
    'nova.tests.unit.compute.test_lun_adoption',
]
raise SystemExit(subprocess.call([
    sys.executable, str(root / 'validation/scope-audit-2026-11-25/run-evidence.py'),
    sys.argv[1], 'env', 'OS_TEST_TIMEOUT=45', 'NOVA_UNIT_SYNC_TPOOL=1',
    'PYTHONPATH=' + str(root.parent / 'os-brick-lun-connector'),
    str(root / '.venv/bin/python'), 'validation/run-unit.py', *selected], cwd=root))
