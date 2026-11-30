# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Private crypto continuation of the original scoped SCSI attach."""
import copy

from nova.compute import device_mutation_contract as common


class Permit:
    def __init__(self, call):
        from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
        if type(call) is not ScopedCall:
            common.conflict()
        call._owner()
        if (not getattr(call, '_connecting', False) or
                getattr(call, '_scsi_permit', None) is not None or
                call.connection['driver_volume_type'] not in ('iscsi', 'fibre_channel')):
            common.conflict()
        self.call, self.scope = call, call.scope
        self.grant = copy.deepcopy(call.scope.grant)
        self.realized = []
        self.formatted = False

    def check(self, host, instance, ci, action):
        from nova.virt.libvirt.ordinary_scoped_attach import require_driver
        call = self.call
        call._owner()
        if (getattr(call, '_scsi_permit', None) is not self or
                call.scope is not self.scope or self.scope.grant != self.grant or
                instance is not call.instance or ci is not call.connection or
                action != 'connect' or not call._connecting or
                getattr(call, '_connect_complete', False)):
            common.conflict()
        binding = require_driver(self.scope)
        if host is not binding.owned_host:
            common.conflict()
        call._continuation_record()

    def original_driver(self, driver, instance, ci):
        from nova.virt.libvirt.ordinary_scoped_attach import require_driver
        self.check(driver._host, instance, ci, 'connect')
        if driver is not require_driver(self.scope).driver or driver is not self.call._continuation_driver:
            common.conflict()
        return self.call.driver

    def realization(self, host, instance, ci):
        from os_brick import utils
        from nova.compute import storage_contract
        from nova.privsep import ordinary_nvme_header as header
        self.check(host, instance, ci, 'connect')
        selected = getattr(self.call, '_scsi_new', None)
        if selected is None or self.realized != [ci]:
            common.conflict()
        header.validate_scsi_ready(selected['ready'])
        raw, ready = selected['raw'], selected['ready']
        if (raw != self.call._lower_result_snapshot['path'] or
                ready['source']['path'] != raw or
                ready['mapping'] != storage_contract.connection_mapping(ci) or
                ci['data']['device_path'] != utils._symlink_name_from_device_path(raw)):
            common.conflict()
        return raw

    def consume_format(self, driver, instance, scope, volume):
        ci = self.call.connection
        self.original_driver(driver, instance, ci)
        self.realization(driver._host, instance, ci)
        if (scope is not self.scope or volume != self.call.before['volume_id'] or
                ci['data'].get('encrypted') is not True or self.formatted):
            common.conflict()
        self.formatted = True
