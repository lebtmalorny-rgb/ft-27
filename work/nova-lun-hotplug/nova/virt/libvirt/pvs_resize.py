# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

from nova.compute import device_mutation_contract as common
from nova.compute import power_state


def extend(driver, scope, context, connection, instance, requested_size):
    scope.check_native()
    args = scope.args
    if (connection != args['binding']['connection_info'] or
            requested_size != args['requested_bytes']):
        common.conflict()
    size = driver._extend_volume(connection, instance, requested_size)
    if type(size) is not int or size != requested_size:
        common.conflict()
    guest = driver._host.get_guest(instance)
    running = guest.get_power_state(driver._host) in (
        power_state.RUNNING, power_state.PAUSED)
    if running != ('live' in args['baseline']['scopes']):
        common.conflict()
    # Pin the BDM target; never choose the first matching mutable serial.
    block = guest.get_block_device(args['binding']['device_name'][5:])
    encryption = args['encryption']
    if running:
        if encryption:
            guest_size = driver._resize_attached_encrypted_volume(context,
                size, block, instance, connection, encryption)
        else:
            driver._resize_attached_volume(size, block, instance)
            guest_size = size
    else:
        # No live resize for a stopped guest. Read the exact configured source
        # through libvirt; a driver skip/no-op is not size confirmation.
        expected = (driver._resize_attached_encrypted_volume(context, size,
            block, instance, connection, encryption, resize=False)
            if encryption else size)
        guest_size = scope.capacity(block)
        if guest_size != expected:
            common.conflict()
    if type(guest_size) is not int or not 0 < guest_size <= size:
        common.conflict()
    return dict(host_bytes=size, guest_bytes=guest_size,
                payload_offset=size - guest_size)
