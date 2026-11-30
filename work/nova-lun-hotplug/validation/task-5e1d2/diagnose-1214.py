import os
import runpy
import sys
os.environ['NOVA_UNIT_SYNC_TPOOL'] = '1'
def trace(frame, event, value):
    if event == 'exception' and frame.f_code.co_filename.endswith(('ordinary_nvme_swap.py', 'storage_adapters.py')):
        print('SAFE_FRAME', frame.f_code.co_filename.rsplit('/', 1)[-1], frame.f_code.co_name,
              frame.f_lineno, value[0].__name__)
    return trace
sys.settrace(trace)
sys.argv = ['validation/run-unit.py', 'nova.tests.unit.db.main.test_ordinary_nvme_swap.SwapDBTest.test_actual_manager_iscsi_to_nvme_uses_owned_fixed_scsi_half']
runpy.run_path('validation/run-unit.py', run_name='__main__')
