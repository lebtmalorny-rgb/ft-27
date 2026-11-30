"""Read-only import identity diagnostic, no process/FD/native actions."""
import json
import unittest
from eventlet import patcher
from nova.virt.libvirt import ordinary_connector_process as native


class ImportDiagnostic(unittest.TestCase):
    def test_loaded_dependency_identities(self):
        popen = native.subprocess.Popen
        spawn_os = popen._execute_child.__globals__['os']
        init_threads = popen.__init__.__globals__['threading']
        original_os = patcher.original('os')
        original_threads = patcher.original('threading')
        facts = dict(
            process_module_original=native.subprocess is patcher.original('subprocess'),
            popen_os_module_original=spawn_os is original_os,
            popen_os_read_original=spawn_os.read is original_os.read,
            popen_os_close_original=spawn_os.close is original_os.close,
            popen_os_waitpid_original=spawn_os.waitpid is original_os.waitpid,
            popen_thread_module_original=init_threads is original_threads,
            popen_lock_original=init_threads.Lock is original_threads.Lock,
            popen_fork_exec_builtin=type(popen._execute_child.__globals__['_fork_exec']).__name__ == 'builtin_function_or_method')
        print('IMPORT_DIAGNOSTIC ' + json.dumps(facts, sort_keys=True), flush=True)
