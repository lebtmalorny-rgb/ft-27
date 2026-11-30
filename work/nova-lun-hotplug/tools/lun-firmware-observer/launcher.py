# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed source bootstrap. Install only at the qualified libexec path."""
import sys

_FIRMWARE_CODE = sys._getframe().f_code
_STDLIB_PATH = tuple(sys.path)
ROOT = '/usr/lib/nova-lun-firmware/python'
DEPENDENCIES = (
    're', 're._compiler', 're._parser', 're._constants', 're._casefix',
    'json', 'json.decoder', 'json.encoder', 'json.scanner', 'ast', 'fnmatch',
    'oslo_serialization.jsonutils', 'oslo_utils.strutils',
    'oslo_utils.uuidutils')
_CAPTURE = {}


def _record(frame, event, arg):
    name = frame.f_globals.get('__name__')
    if event == 'call' and frame.f_code.co_name == '<module>' and \
            name in DEPENDENCIES:
        if name in _CAPTURE:
            raise RuntimeError('ambiguous parser module execution')
        _CAPTURE[name] = (frame.f_code, frame.f_globals)


def _dependencies():
    # Single-threaded startup only. A prior import, failed hook or import on
    # another thread cannot be turned into an executed-module attestation.
    if _CAPTURE or any(name in sys.modules for name in DEPENDENCIES):
        raise RuntimeError('parser module already loaded')
    if sys.getprofile() is not None:
        raise RuntimeError('bootstrap profiler already installed')
    sys.setprofile(_record)
    try:
        for name in DEPENDENCIES:
            __import__(name)
    finally:
        sys.setprofile(None)
    if set(_CAPTURE) != set(DEPENDENCIES) or any(
            values[1] is not vars(sys.modules[name])
            for name, values in _CAPTURE.items()):
        raise RuntimeError('incomplete parser module execution')


def main():
    if sys.version_info[:2] != (3, 11) or not all((
            sys.flags.isolated, sys.flags.ignore_environment,
            sys.flags.no_site, sys.flags.no_user_site, sys.flags.safe_path,
            sys.flags.dont_write_bytecode)) or sys.flags.optimize != 0:
        raise RuntimeError('unsupported Python bootstrap')
    sys.path.insert(0, ROOT)
    _dependencies()
    from nova.cmd import lun_firmware_observer
    lun_firmware_observer.main()


if __name__ == '__main__':
    main()
