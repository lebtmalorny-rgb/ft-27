# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Real generic journal dispatch against another persisted producer."""
from oslo_utils.fixture import uuidsentinel as uuids

from nova.compute import device_mutation_contract as common
from nova.db.main import api as db
from nova.db.main import models
from nova import exception
from nova import objects
from nova.tests.unit.db.main import test_device_mutation_v2


class SecretDispatchTest(test_device_mutation_v2.DeviceMutationV2Test):
    def pending_peer(self, volume_id):
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.Service).filter_by(
                host='compute1', binary='nova-compute').update(
                    {'version': objects.service.SERVICE_VERSION})
        db.instance_create(self.context, dict(uuid=uuids.secret_peer,
            project_id='project', user_id='user', host='compute1',
            vm_state='stopped', task_state=None))
        intent = dict(arguments=dict(volume_id=volume_id,
            bdm_uuid=uuids.peer_bdm, attachment_id=uuids.peer_attachment))
        request = dict(version=2, volume_id=volume_id)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.add(models.InstanceDeviceMutation(
                id=uuids.peer_operation, instance_uuid=uuids.secret_peer,
                project_id='project', kind='volume_attach', flow_version=2,
                admitted_host='compute1', request=common.canonical(request),
                request_hash=common.digest(request), admission_generation=1,
                revision=1, owner_generation=1, owner_role='compute',
                owner_id=uuids.peer_owner, owner_host='compute1',
                status='needs_reconciliation', action_receipts='{}',
                phase_results='{}', phases=common.canonical({
                    'compute_volume_attach': dict(state='UNKNOWN',
                        intent=intent, hash=common.digest(intent), grant={})})))

    def test_actual_generic_dispatch_refuses_other_pending_producer(self):
        self.pending_peer(uuids.volume)
        self.assertRaises(exception.DeviceMutationConflict, self.dispatched)
        self.assertEqual('NOT_SENT', self.get()['phases'][
            'compute_volume_attach']['state'])

    def test_actual_generic_dispatch_allows_unrelated_pending_volume(self):
        self.pending_peer(uuids.other_volume)
        record, grant = self.dispatched()
        self.assertEqual('DISPATCHED', record['phases'][
            'compute_volume_attach']['state'])
