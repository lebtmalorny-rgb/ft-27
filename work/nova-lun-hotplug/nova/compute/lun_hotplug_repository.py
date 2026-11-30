# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Compute repository access through versioned conductor object actions.

No DB fallback, retry, ownership inference or phase logic belongs here. Only
the acknowledged action result advances the caller's snapshot. In particular,
a missing dispatch/claim response is never permission to send a native effect.
Protected journal fields stay on the internal cell object transport.
"""

import copy

from nova import objects


TERMINAL = frozenset(('succeeded', 'failed'))


def _snapshot(obj):
    return copy.deepcopy(dict(obj))


def get_operation(context, operation_id):
    return _snapshot(objects.VolumeHotplugOperation.get_by_id(
        context, operation_id))


def get_topology(context, instance_uuid):
    return _snapshot(objects.InstanceLunTopology.get_by_instance_uuid(
        context, instance_uuid))


def _action(context, operation_id, method, *args, **kwargs):
    # The conductor loads immutable intent by ID; mutable local copies of
    # request/CI/XML/identity are not supplied as writer authority.
    operation = objects.VolumeHotplugOperation(context, id=operation_id)
    getattr(operation, method)(*args, **kwargs)
    return _snapshot(operation)


def claim(context, operation_id, expected_revision, host, executor_id):
    return _action(context, operation_id, 'claim', expected_revision,
                   host, executor_id)


def update(context, operation_id, expected_revision, changes, topology=None,
           owner=None):
    return _action(context, operation_id, 'update', expected_revision, changes,
                   topology=topology, owner=owner)


def seal_native_intent(context, operation_id, expected_revision, phase,
                       payload, owner):
    return _action(context, operation_id, 'seal_native_intent',
                   expected_revision, phase, payload, owner)


def dispatch(context, operation_id, expected_revision, phase, owner):
    return _action(context, operation_id, 'dispatch', expected_revision,
                   phase, owner)


def confirm(context, operation_id, expected_revision, phase, owner,
            observations=None):
    return _action(context, operation_id, 'confirm', expected_revision,
                   phase, owner, observations=observations)


def unknown(context, operation_id, expected_revision, phase, owner,
            observations=None):
    return _action(context, operation_id, 'unknown', expected_revision,
                   phase, owner, observations=observations)


def finish(context, operation_id, expected_revision, status, owner=None,
           reason_code=None):
    return _action(context, operation_id, 'finish', expected_revision, status,
                   owner=owner, reason_code=reason_code)


def write_bdm(context, operation_id, expected_revision, phase, owner):
    return _action(context, operation_id, 'write_bdm', expected_revision,
                   phase, owner)


def write_detach(context, operation_id, expected_revision, phase, owner):
    return _action(context, operation_id, 'write_detach', expected_revision,
                   phase, owner)


def initial_source_inputs(context, operation_id, revision, owner):
    return _action(context, operation_id, 'initial_source_inputs', revision,
                   owner)


def initial_source_candidate(context, operation_id, revision, owner, xmls,
                             source_context):
    return _action(context, operation_id, 'initial_source_candidate', revision,
                   owner, xmls, source_context)


def initial_source_publish(context, operation_id, revision, owner, xmls,
                           evidence):
    return _action(context, operation_id, 'initial_source_publish', revision,
                   owner, xmls, evidence)
