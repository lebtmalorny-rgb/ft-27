# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Finite owned serial probes; uncertain sockets remain referenced."""
import errno
import os

from oslo_utils import uuidutils

from nova.compute import device_mutation_contract as common
from nova.console import serial
from nova import exception
from nova import utils

_PID = os.getpid()
_INCARNATION = uuidutils.generate_uuid()
_PENDING = {}
_INHERITED = []


def incarnation():
    global _PID, _INCARNATION, _PENDING
    if os.getpid() != _PID:
        # Keep inherited uncertain sockets alive without claiming ownership
        # or closing them. A child cannot replay or clean a parent's effects.
        _INHERITED.append(_PENDING)
        _PENDING = {}
        serial.ALLOCATED_PORTS.difference_update(serial.OWNED_PORTS)
        serial.OWNED_PORTS.clear()
        _PID = os.getpid()
        _INCARNATION = uuidutils.generate_uuid()
    return _INCARNATION


def socket_factory():
    return serial.socket.socket()


def _create(key):
    if key in _PENDING:
        common.conflict()
    value = socket_factory()
    # Hold the reference inside this leaf, including a late completed create.
    _PENDING[key] = value
    return value


def _bind(value, address):
    try:
        value.bind(address)
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            return False
        raise
    return True


def _settle(key, available, instance_uuid):
    if key not in _PENDING:
        common.conflict()
    address = key[-2:]
    if available:
        if address in serial.ALLOCATED_PORTS or address in serial.OWNED_PORTS:
            common.conflict()
        serial.ALLOCATED_PORTS.add(address)
        serial.OWNED_PORTS[address] = dict(instance_uuid=instance_uuid,
                              incarnation=key[0], grant=key[1])
    del _PENDING[key]


@utils.synchronized(serial.SERIAL_LOCK)
def acquire(scope, entry):
    scope.check_native()
    if (entry['incarnation'] != incarnation() or
            entry['range'] != list(serial._get_port_range()) or
            entry['host'] != serial.CONF.serial_console.proxyclient_address):
        common.conflict()
    for port in range(*entry['range']):
        address = (entry['host'], port)
        if address in serial.ALLOCATED_PORTS:
            continue
        if any(key[-2:] == address for key in _PENDING) or address in serial.OWNED_PORTS:
            common.conflict()
        key = (incarnation(), scope.grant['id'], *address)
        value = scope.native_call(_create, key)
        available = scope.native_call(_bind, value, address)
        scope.native_call(value.close)
        scope.native_call(_settle, key, available,
                          scope.session.record['instance_uuid'])
        if available:
            return port
    raise exception.SocketPortRangeExhaustedException(host=entry['host'])


def current(instance_uuid, host, port, expected_incarnation):
    if expected_incarnation != incarnation():
        common.conflict()
    address = (host, port)
    owner = serial.OWNED_PORTS.get(address)
    if (address not in serial.ALLOCATED_PORTS or owner is None or
            owner['instance_uuid'] != instance_uuid or
            owner['incarnation'] != expected_incarnation):
        common.conflict()


@utils.synchronized(serial.SERIAL_LOCK)
def release(scope, endpoint):
    scope.check_native()
    incarnation()
    address = (endpoint['host'], endpoint['port'])
    if any(key[-2:] == address for key in _PENDING):
        common.conflict()
    owner = serial.OWNED_PORTS.get(address)
    if owner is not None:
        current(scope.session.record['instance_uuid'], *address, incarnation())
    # The caller has independently confirmed this same source domain OFF and
    # sealed its endpoint before dispatch. Legacy observations have no owner.
    serial.ALLOCATED_PORTS.discard(address)
    serial.OWNED_PORTS.pop(address, None)


def configuration():
    return dict(enabled=serial.CONF.serial_console.enabled,
                host=serial.CONF.serial_console.proxyclient_address,
                range=list(serial._get_port_range()), incarnation=incarnation())
