# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Short-lived caller provenance; neither CLI failure nor RPC mints this."""
import copy
import os

from eventlet import patcher
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nvme_legacy

THREAD = patcher.original('_thread')


class Initialization:
    def __init__(self, driver, instance, connections, origin):
        from nova.virt.libvirt.driver import LibvirtDriver
        from nova.virt.libvirt.host import Host
        if (not isinstance(driver, LibvirtDriver) or not isinstance(driver._host, Host) or
                origin not in ('initial_build', 'attach') or
                not isinstance(connections, list) or not 1 <= len(connections) <= 1920):
            common.conflict()
        common.uuid(instance.uuid); common.identity(instance.project_id)
        self.driver, self.host = driver, driver._host
        self.instance_uuid, self.project_id = instance.uuid, instance.project_id
        self.thread, self.pid = THREAD.get_ident(), os.getpid()
        self.inputs, self.origin = copy.deepcopy(connections), origin
        for ci in self.inputs:
            if (not isinstance(ci, dict) or ci.get('driver_volume_type') != 'nvmeof' or
                    not isinstance(ci.get('data'), dict) or ordinary_nvme_legacy.volume_id(ci) is None):
                common.conflict()
        self.entered = self.active = False
        self.claimed = set()

    def _owner(self):
        if self.thread != THREAD.get_ident() or self.pid != os.getpid(): common.conflict()

    def _check(self, driver, instance):
        self._owner()
        if (not self.active or driver is not self.driver or driver._host is not self.host or
                instance.uuid != self.instance_uuid or instance.project_id != self.project_id):
            common.conflict()

    def __enter__(self):
        self._owner()
        if self.entered: common.conflict()
        self.entered = self.active = True
        return self

    def __exit__(self, *unused):
        self.active = False
        self.inputs.clear()

    def claim(self, driver, instance, ci):
        self._check(driver, instance)
        matches = [index for index, value in enumerate(self.inputs) if ci == value]
        if len(matches) != 1 or matches[0] in self.claimed: common.conflict()
        self.claimed.add(matches[0])
        return _Claim(self, matches[0], ordinary_nvme_legacy.volume_id(ci))


class _Claim:
    def __init__(self, context, index, volume):
        self.context, self.index, self.volume = context, index, volume
        self.scope = None
        self.formatted = False

    def audit(self):
        self.context._owner()
        if not self.context.active: common.conflict()
        return dict(version=1, origin=self.context.origin, volume_id=self.volume)

    def prepare(self, driver, instance, ci):
        self.context._check(driver, instance)
        if self.scope is not None or ci != self.context.inputs[self.index]:
            common.conflict()
        return self.audit()

    def bind(self, driver, instance, ci, scope):
        self.prepare(driver, instance, ci)
        if scope is None: common.conflict()
        self.scope = scope

    def check(self, driver, instance, scope):
        self.context._check(driver, instance)
        if self.scope is None or scope is not self.scope: common.conflict()


    def consume_format(self, driver, instance, scope, volume):
        self.check(driver, instance, scope)
        if self.formatted or volume != self.volume: common.conflict()
        self.formatted = True
