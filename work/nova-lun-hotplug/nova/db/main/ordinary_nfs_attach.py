# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Incoming NFS provenance read under the original detach seal transaction."""
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_nfs_attach as contract
from nova.compute import ordinary_scoped_attach as scoped
from nova.db.main import device_mutation as journal
from nova.db.main import models


def check_reference(context, detach, selected):
    """Journal lock stage before the final current BDM check; no native grant."""
    contract.reference(selected)
    marker, found = None, False
    while True:
        query = context.session.query(models.InstanceDeviceMutation).filter(
            models.InstanceDeviceMutation.instance_uuid == detach['instance_uuid'],
            models.InstanceDeviceMutation.kind.in_(('volume_attach', 'volume_attach_legacy')))
        if marker is not None:
            query = query.filter(models.InstanceDeviceMutation.id > marker)
        rows = query.order_by(models.InstanceDeviceMutation.id).limit(100).with_for_update().populate_existing().all()
        if not rows:
            break
        for row in rows:
            record = journal._dict(row)
            if not scoped.marked(record):
                continue
            state = scoped.state(record)
            if record['status'] != 'succeeded' or state['state'] != 'CONFIRMED':
                continue
            output = common.output(record, common.attach_phase(record))
            slot = output.get('ordinary_nfs_mount')
            if slot is None or not contract.matches_binding(slot['reference'], detach['request']['binding']):
                continue
            contract.output(record, output)
            cell = state['intent']['arguments'][scoped.MARKER]['source_cell_uuid']
            if (found or scoped.pending(record) or slot['reference'] != selected or
                    record['admitted_host'] != detach['admitted_host'] or
                    record['project_id'] != detach['project_id'] or cell != context.cell_uuid):
                common.conflict()
            found = True
        marker = rows[-1].id
    if not found:
        common.conflict()
