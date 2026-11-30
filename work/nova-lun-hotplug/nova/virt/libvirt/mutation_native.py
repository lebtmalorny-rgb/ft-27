# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Shared local native-call accounting for an explicitly retained scope."""
import copy
import functools


class OwnedHelper:
    def __init__(self, scope, helper):
        self._scope = scope
        self._helper = helper

    def __getattr__(self, name):
        value = getattr(self._helper, name)
        if callable(value):
            return functools.partial(self._scope.native_call, value)
        return value


class OwnedHost(OwnedHelper):
    def get_guest(self, instance):
        from nova.virt.libvirt import guest as libvirt_guest
        guest = self._scope.native_call(self._helper.get_guest, instance)
        if isinstance(guest, libvirt_guest.Guest):
            guest = copy.copy(guest)
            guest._domain = OwnedHelper(self._scope, guest._domain)
        return OwnedHelper(self._scope, guest)
