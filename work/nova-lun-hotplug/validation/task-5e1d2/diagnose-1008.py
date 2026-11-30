from pathlib import Path
source = Path('validation/run-unit.py').read_text()
source = source.replace('unittest.main(module=None, verbosity=2)', '''
from unittest import mock
from nova.tests.unit.compute import test_compute
from nova.compute import lun_startup
original = lun_startup.lockutils.lock
import contextlib
@contextlib.contextmanager
def inspect_admission(*args, **kwargs):
    try:
        with original(*args, **kwargs) as result:
            yield result
    except BaseException as error:
        import traceback
        print('ADMISSION_EXCEPTION_TYPE=' + type(error).__name__, file=sys.stderr)
        traceback.print_tb(error.__traceback__, file=sys.stderr)
        raise
with mock.patch.object(lun_startup.lockutils, 'lock', inspect_admission):
    unittest.main(module=None, verbosity=2)
''')
exec(compile(source, 'validation/run-unit.py', 'exec'), dict(__name__='__main__', __file__=str(Path('validation/run-unit.py').resolve())))
