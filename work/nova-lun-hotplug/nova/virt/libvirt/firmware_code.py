# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Finite CPython source-package association, never a caller code interface."""
from importlib.machinery import SourceFileLoader
import os
import sys
import types

from nova.virt.libvirt import firmware_protocol as wire

_FIRMWARE_CODE = sys._getframe().f_code
LAUNCHER = '/usr/libexec/nova-lun-firmware-observer.py'
INTERPRETER = '/usr/bin/python3.11'
ROOT = '/usr/lib/nova-lun-firmware/python'
PACKAGE = (
    'nova.cmd.lun_firmware_observer',
    'nova.virt.libvirt.firmware_code',
    'nova.virt.libvirt.firmware_protocol',
    'nova.virt.libvirt.firmware_transport',
    'nova.virt.libvirt.firmware_runtime',
    'nova.virt.libvirt.firmware_observer',
    'nova.virt.libvirt.firmware_host',
    'nova.virt.libvirt.firmware_helper',
    'nova.virt.libvirt.lun_boot', 'nova.virt.libvirt.lun_topology',
    'nova.virt.libvirt.config', 'nova.compute.device_mutation_contract')
DEPENDENCIES = (
    're', 're._compiler', 're._parser', 're._constants', 're._casefix',
    'json', 'json.decoder', 'json.encoder', 'json.scanner', 'ast', 'fnmatch',
    'oslo_serialization.jsonutils', 'oslo_utils.strutils',
    'oslo_utils.uuidutils')


def modules():
    # Fixed package membership. No request, profile or caller selects a module.
    return [__import__(name, fromlist=['']) for name in PACKAGE]


def _source(module, executed, globals_, data):
    origin = getattr(module, '__file__', None)
    spec = getattr(module, '__spec__', None)
    loader = getattr(module, '__loader__', None)
    wire.require(type(loader) is SourceFileLoader and
        isinstance(origin, str) and
        origin.startswith('/') and origin.endswith('.py') and
        os.path.normpath(origin) == origin and
        loader.path == origin and loader.name == module.__name__ and
        (spec is None and module.__name__ == '__main__' or
         spec is not None and spec.loader is loader and
         spec.name == module.__name__ and spec.origin == origin) and
        type(executed) is types.CodeType and
        executed.co_name == '<module>' and executed.co_filename == origin and
        globals_ is vars(module), 'unsupported_loaded_python_form')
    wire.require(origin in data, 'missing_python_package_artifact')
    expected = compile(data[origin], origin, 'exec', flags=0,
                       dont_inherit=True, optimize=0)
    wire.require(executed == expected, 'loaded_python_source_mismatch')
    return origin


def verify(data):
    wire.require(sys.implementation.name == 'cpython' and
        sys.version_info[:2] == (3, 11) and sys.flags.optimize == 0 and
        all((sys.flags.isolated, sys.flags.ignore_environment,
             sys.flags.no_site, sys.flags.no_user_site, sys.flags.safe_path,
             sys.flags.dont_write_bytecode)) and
        sys.executable == INTERPRETER and sys.argv == [LAUNCHER] and
        sys.orig_argv == [INTERPRETER, '-I', '-B', '-S', LAUNCHER] and
        sys.path[0] == ROOT and sys.getprofile() is None,
        'unsupported_python_bootstrap')
    main = sys.modules['__main__']
    wire.require(getattr(main, '__file__', None) == LAUNCHER and
        getattr(main, 'ROOT', None) == ROOT and
        getattr(main, 'DEPENDENCIES', None) == DEPENDENCIES and
        type(getattr(main, '_STDLIB_PATH', None)) is tuple and
        sys.path == [ROOT, *main._STDLIB_PATH],
        'unsupported_python_launcher')
    result = [_source(main, getattr(main, '_FIRMWARE_CODE', None),
                      vars(main), data)]
    captures = getattr(main, '_CAPTURE', {})
    wire.require(set(captures) == set(DEPENDENCIES),
                 'missing_executed_parser_module')
    for name in DEPENDENCIES:
        module = sys.modules.get(name)
        wire.require(module is not None, 'missing_loaded_parser_module')
        executed, globals_ = captures[name]
        result.append(_source(module, executed, globals_, data))
    for module in modules():
        result.append(_source(module, getattr(module, '_FIRMWARE_CODE', None),
                              vars(module), data))
    return result
