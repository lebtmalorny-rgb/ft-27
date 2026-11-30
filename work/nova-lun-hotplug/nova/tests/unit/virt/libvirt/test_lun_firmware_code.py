# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import contextlib
import importlib
from importlib.machinery import SourceFileLoader
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

from nova.virt.libvirt import firmware_code as code
from nova.virt.libvirt import firmware_protocol as wire


@contextlib.contextmanager
def source_peer():
    """Execute real source; bootstrap process and filesystem are peers."""
    modules = code.modules()
    source = Path('tools/lun-firmware-observer/launcher.py').read_bytes()
    loader = SourceFileLoader('_fixture_bootstrap', code.LAUNCHER)
    main = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(loader.name, loader))
    with mock.patch.object(loader, 'get_data', return_value=source):
        loader.exec_module(main)
    # Model the fixed script process; never execute the service main().
    main.__name__ = loader.name = '__main__'
    main.__spec__ = None
    for name in main.DEPENDENCIES:
        importlib.import_module(name)
    previous = sys.getprofile()
    sys.setprofile(main._record)
    try:
        # Existing test runner imports are reexecuted by the real source
        # loader. Production bootstrap rejects all preloaded dependencies.
        for name in reversed(main.DEPENDENCIES):
            importlib.reload(sys.modules[name])
    finally:
        sys.setprofile(previous)
    assert set(main._CAPTURE) == set(main.DEPENDENCIES)
    files = {m.__file__: Path(m.__file__).read_bytes() for m in modules}
    files.update({sys.modules[n].__file__: Path(
        sys.modules[n].__file__).read_bytes() for n in main.DEPENDENCIES})
    files[code.LAUNCHER] = source
    peer = types.SimpleNamespace(implementation=sys.implementation,
        version_info=sys.version_info,
        flags=types.SimpleNamespace(optimize=0, isolated=1,
            ignore_environment=1, no_site=1, no_user_site=1, safe_path=True,
            dont_write_bytecode=1), executable=code.INTERPRETER,
        argv=[code.LAUNCHER],
        orig_argv=[code.INTERPRETER, '-I', '-B', '-S', code.LAUNCHER],
        path=[code.ROOT, *main._STDLIB_PATH], getprofile=lambda: None,
        modules=dict(sys.modules, __main__=main))
    with mock.patch.object(code, 'sys', peer):
        yield files, main, peer


class CodeTest(unittest.TestCase):
    def test_actual_source_code_and_finite_capture(self):
        with source_peer() as (files, main, peer):
            self.assertEqual('__main__', main.__name__)
            self.assertIsNone(main.__spec__)
            self.assertEqual(code.LAUNCHER, main.__file__)
            self.assertEqual(len(code.PACKAGE) + len(code.DEPENDENCIES) + 1,
                             len(code.verify(files)))
            for name, (executed, globals_) in main._CAPTURE.items():
                self.assertIs(globals_, vars(sys.modules[name]))
                self.assertEqual('<module>', executed.co_name)
        self.assertIsNone(sys.getprofile())

    def test_real_finite_bootstrap_imports_capture_and_validate_source(self):
        with source_peer() as (files, main, peer):
            main._CAPTURE.clear()
            with mock.patch.dict(sys.modules):
                for name in main.DEPENDENCIES:
                    sys.modules.pop(name)
                main._dependencies()
                self.assertIsNone(sys.getprofile())
                peer.modules = dict(sys.modules, __main__=main)
                self.assertEqual(len(code.PACKAGE) +
                                 len(code.DEPENDENCIES) + 1,
                                 len(code.verify(files)))

    def test_missing_wrong_loaded_form_and_source_mismatch_refuse(self):
        with source_peer() as (files, main, peer):
            module = sys.modules['nova.virt.libvirt.firmware_host']
            path = module.__file__
            omitted = dict(files)
            del omitted[path]
            self.assertRaises(wire.Refused, code.verify, omitted)
            changed = dict(files, **{path: files[path] + b'\nX = 1\n'})
            self.assertRaises(wire.Refused, code.verify, changed)
            with mock.patch.object(module, '__loader__', object()):
                self.assertRaises(wire.Refused, code.verify, files)
            with mock.patch.object(module, '_FIRMWARE_CODE',
                    module._FIRMWARE_CODE.replace(co_filename='/elsewhere')):
                self.assertRaises(wire.Refused, code.verify, files)
            main._CAPTURE.pop('json')
            self.assertRaises(wire.Refused, code.verify, files)

    def test_bootstrap_preloaded_refuses_and_hook_cleanup_on_failure(self):
        with source_peer() as (files, main, peer):
            main._CAPTURE.clear()
            self.assertRaises(RuntimeError, main._dependencies)
            self.assertIsNone(sys.getprofile())
            # External interpreter module inventory and import failure only;
            # the actual finite bootstrap installs/removes its real hook.
            fake_sys = types.SimpleNamespace(modules={},
                getprofile=sys.getprofile, setprofile=sys.setprofile)
            with mock.patch.object(main, 'sys', fake_sys), \
                    mock.patch('builtins.__import__',
                               side_effect=ImportError('fixture')):
                self.assertRaises(ImportError, main._dependencies)
            self.assertIsNone(sys.getprofile())

    def test_ambiguous_capture_and_missing_import_event_refuse(self):
        with source_peer() as (files, main, peer):
            main._CAPTURE.clear()
            sys.setprofile(main._record)
            try:
                importlib.reload(sys.modules['json'])
                self.assertRaises(RuntimeError, importlib.reload,
                                  sys.modules['json'])
            finally:
                sys.setprofile(None)
            main._CAPTURE.clear()
            fake_sys = types.SimpleNamespace(modules={},
                getprofile=sys.getprofile, setprofile=sys.setprofile)
            with mock.patch.object(main, 'sys', fake_sys), \
                    mock.patch('builtins.__import__', return_value=None):
                self.assertRaises(RuntimeError, main._dependencies)
            self.assertIsNone(sys.getprofile())

    def test_runtime_flags_and_actual_launcher_are_required(self):
        with source_peer() as (files, main, peer):
            for flag in ('no_site', 'isolated', 'dont_write_bytecode'):
                with mock.patch.object(peer.flags, flag, 0):
                    self.assertRaises(wire.Refused, code.verify, files)
            with mock.patch.object(main, '_FIRMWARE_CODE',
                                   compile('pass', code.LAUNCHER, 'exec')):
                self.assertRaises(wire.Refused, code.verify, files)

    def test_added_dependency_search_root_refuses(self):
        with source_peer() as (files, main, peer):
            peer.path.append('/unqualified/search/root')
            self.assertRaises(wire.Refused, code.verify, files)
