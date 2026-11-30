# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed current frontend publisher; never a native removal grant."""
from nova.compute import device_mutation_contract as common
from nova.compute import storage_contract
from nova.db.main import api as db
from nova.db.main import device_mutation as journal
from nova.db.main import local_power, ordinary_nvme_swap, share_reservations


@db.pick_context_manager_reader
def _initial(context, token):
    return journal._dict(journal._row(context, token))


def _checked(context, engine, initial, host, revision, owner, intent):
    if context.session.get_bind() is not engine:
        common.conflict()
    local_power.publication_barrier(context, host)
    nfs = intent.get('ordinary_nfs_mount')
    if (nfs is not None and nfs.get('version') == 3 and
            initial['request'].get('attachment_mode') == 'legacy'):
        from nova.compute import ordinary_detach_connector
        from nova.db.main import models
        services = context.session.query(models.Service.version).filter_by(
            host=host, binary='nova-compute', deleted=0).with_for_update().all()
        if (len(services) != 1 or type(services[0].version) is not int or
                services[0].version < ordinary_detach_connector.SERVICE_VERSION):
            common.conflict()
    # Explicit current own Instance precedes _locked's initial plain row read.
    # All history reads precede _seal's final current BDM comparison.
    ordinary_nvme_swap._instance(context, initial, host)
    locked = journal._locked(context, initial['id'], revision, owner=owner)
    row, topology, instance = locked
    record = journal._dict(row)
    if (record['kind'] != 'volume_detach' or record['admitted_host'] != host or
            record['instance_uuid'] != initial['instance_uuid'] or
            record['project_id'] != initial['project_id'] or record['owner_role'] != 'compute'):
        common.conflict()
    storage_contract.validate_intent(record, 'compute_volume_detach', intent)
    nfs = intent.get('ordinary_nfs_mount')
    incoming = nfs is not None and nfs['version'] == 3
    # Incoming references use the ordinary topology-bound detach baseline.
    # Historical swap/frontend paths retain their unmanaged-only contract.
    if topology is not None and not incoming:
        common.conflict()
    if 'frontend' not in intent and not incoming:
        common.conflict()
    if 'frontend' in intent:
        ordinary_nvme_swap.check_frontend_reference(context, host, record['project_id'],
            record['request']['binding'], intent['frontend'])
    if nfs is not None and nfs['version'] == 2:
        ordinary_nvme_swap.check_nfs_reference(context, host, record['project_id'],
            record['request']['binding'], nfs['selected_swap'])
    if incoming:
        from nova.db.main import ordinary_nfs_attach
        from nova.compute import ordinary_detach_connector
        from nova.db.main import models, ordinary_md_reservations
        # The new collector may create host identities. Publish its exclusion
        # before any helper, under the same Service-first current-read barrier.
        if record['request'].get('attachment_mode') == 'legacy':
            peers = ordinary_md_reservations.current(context, host)
            if any(value['operation_id'] != record['id'] for value in peers):
                common.conflict()
            if ordinary_detach_connector.selected(record):
                ordinary_detach_connector.state(record)
        ordinary_nfs_attach.check_reference(context, record, nfs['selected_attach'])
        rows = context.session.query(models.BlockDeviceMapping).filter_by(
            uuid=record['request']['binding']['uuid'], instance_uuid=record['instance_uuid'], deleted=0
        ).with_for_update().populate_existing().all()
        if len(rows) != 1 or storage_contract.bdm_binding(rows[0]) != record['request']['binding']:
            common.conflict()
    journal._check_baseline(topology, instance, intent['baseline'])
    return locked, record


@db.pick_context_manager_writer
def _seal(context, engine, initial, host, revision, owner, intent):
    locked, record = _checked(context, engine, initial, host, revision, owner, intent)
    return journal._seal(context, record['id'], expected_revision=revision, owner=owner,
                        phase='compute_volume_detach', intent=intent, locked=locked)


def seal(context, token, host, cell, revision, owner, intent):
    verified, engine = share_reservations._serving_host(context, host, cell)
    initial = _initial(verified, token)
    return _seal(verified, engine, initial, host, revision, owner, intent)


@db.pick_context_manager_writer
def _collector_current(context, engine, initial, host, revision, owner, grant, expected):
    from nova.compute import ordinary_detach_connector as collector
    value = collector.state(initial)
    unused, record = _checked(context, engine, initial, host, revision, owner, value['intent']['arguments'])
    current = collector.state(record)
    if (current != value or current['state'] != 'DISPATCHED' or current['grant'] != grant or
            record['request']['binding'] != expected):
        common.conflict()
    return dict(record=record, binding=expected)


def collector_current(context, token, host, cell, revision, owner, grant, expected):
    verified, engine = share_reservations._serving_host(context, host, cell)
    initial = _initial(verified, token)
    return _collector_current(verified, engine, initial, host, revision, owner, grant, expected)
