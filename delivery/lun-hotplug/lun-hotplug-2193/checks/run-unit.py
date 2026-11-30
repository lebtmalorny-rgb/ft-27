"""Local macOS-only unit runner; never a Linux/privsep integration proof.

The Nova suite imports Linux capabilities even when the test uses fake privsep.
On Darwin expose the constants but make actual capability syscalls fail loudly.
All other code (including the DB) is the real installed implementation.
"""
import os
from pathlib import Path
import sys
import unittest
import types
import importlib.util

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
sys.dont_write_bytecode = True

if sys.platform == 'darwin':
    import cffi

    original = cffi.FFI.dlopen

    class LinuxSymbolsUnavailable:
        def __init__(self, library):
            self.library = library

        def __getattr__(self, name):
            if name in ('prctl', 'capget', 'capset'):
                def unavailable(*args, **kwargs):
                    raise RuntimeError('Linux capability syscall on macOS: ' + name)
                return unavailable
            return getattr(self.library, name)

    def local_dlopen(self, name, *args, **kwargs):
        lib = original(self, name, *args, **kwargs)
        return LinuxSymbolsUnavailable(lib) if name is None else lib

    cffi.FFI.dlopen = local_dlopen
    try:
        import oslo_privsep.capabilities
    finally:
        cffi.FFI.dlopen = original
    print('UNIT ONLY: macOS capabilities shim; native syscalls fail closed.',
          file=sys.stderr)

if importlib.util.find_spec('storage_client') is None:
    # Vendor VSBD is outside this feature; import-only, no callable fake API.
    sys.modules['storage_client'] = types.ModuleType('storage_client')
    print('UNIT ONLY: storage_client unavailable; VSBD calls cannot run.',
          file=sys.stderr)

import nova.monkey_patch  # noqa: E402,F401
import nova
import os_brick
source_root = Path(__file__).resolve().parents[1]
assert Path(nova.__file__).resolve().is_relative_to(source_root)
assert Path(os_brick.__file__).resolve().is_relative_to(source_root.parent / 'os-brick')
print('PACKAGED SOURCE:', nova.__file__, os_brick.__file__, file=sys.stderr)


if os.environ.get('NOVA_UNIT_SYNC_TPOOL') == '1':
    # The sandbox forbids tpool's localhost socket. Use only with fake I/O;
    # this mode cannot verify scheduling or asynchronous libvirt behavior.
    from eventlet import tpool

    def synchronous_call(method, *args, **kwargs):
        return method(*args, **kwargs)

    tpool.execute = synchronous_call
    print('UNIT ONLY: tpool executes synchronously; no scheduling proof.',
          file=sys.stderr)

unittest.main(module=None, verbosity=2)
