# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Short host publication barrier; never performs native or external I/O."""
from nova.compute import device_mutation_contract as common
from nova.compute import volume_secret_contract as secrets
from nova.db.main import device_mutation as journal
from nova.db.main import models


def barrier(context, record):
    from nova.db.main import local_power
    local_power.publication_barrier(context, record['admitted_host'])


PAGE_SIZE = 100
MAX_VOLUMES = 65536


def current(context, host, exclude=None):
    """Service-first locking pages; never infer freshness from the ORM cache."""
    volumes, hostwide, marker = set(), False, None
    while True:
        query = context.session.query(models.InstanceDeviceMutation).filter(
            models.InstanceDeviceMutation.admitted_host == host,
            models.InstanceDeviceMutation.kind.in_(secrets.KINDS))
        if marker is not None:
            query = query.filter(models.InstanceDeviceMutation.id > marker)
        rows = query.order_by(models.InstanceDeviceMutation.id).limit(
            PAGE_SIZE).with_for_update().populate_existing().all()
        if not rows:
            break
        for row in rows:
            if row.id == exclude:
                continue
            selected, broad = secrets.exclusion(journal._dict(row))
            volumes.update(selected)
            hostwide = hostwide or broad
            if len(volumes) > MAX_VOLUMES:
                common.conflict()
        marker = rows[-1].id
    return volumes, hostwide


def check(context, record, resources):
    if not resources:
        return
    volumes, hostwide = current(context, record['admitted_host'], record['id'])
    if hostwide or resources & volumes:
        common.conflict()


def plan_resources(plan):
    if 'volumes' in plan:
        return {volume['binding']['volume_id'] for volume in plan['volumes']}
    return {intent['volume_id'] for intent in plan['connections'].values()}
