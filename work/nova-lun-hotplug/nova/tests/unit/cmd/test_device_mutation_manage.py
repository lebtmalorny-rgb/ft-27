# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
import argparse
import contextlib
from types import SimpleNamespace
from unittest import mock
import io

from oslo_serialization import jsonutils
from oslo_utils.fixture import uuidsentinel as uuids
from oslo_utils import timeutils

from nova.cmd import manage
from nova import context
from nova.db.main import api as db
from nova import objects
from nova import test
from nova.tests.unit.db.main import test_device_mutation as local


class DeviceMutationManageTest(test.TestCase):
    begin = local.DeviceMutationTest.begin
    get = local.DeviceMutationTest.get
    owner = local.DeviceMutationTest.owner
    action = local.DeviceMutationTest.action
    handoff = local.DeviceMutationTest.handoff
    reserve = local.DeviceMutationTest.reserve
    create_dispatched = local.DeviceMutationTest.create_dispatched
    repo = local.DeviceMutationTest.repo

    def setUp(self):
        super().setUp()
        admin = context.get_admin_context()
        self.cell = self.cell_mappings['cell1']
        with context.target_cell(admin, self.cell) as cell_context:
            self.context = cell_context
            db.instance_create(
                cell_context,
                dict(
                    uuid=uuids.instance,
                    project_id='project',
                    user_id='user',
                    host='compute1',
                    vm_state='active',
                    task_state=None,
                    launched_at=timeutils.utcnow(),
                ),
            )
        objects.InstanceMapping(
            admin,
            instance_uuid=uuids.instance,
            project_id='project',
            user_id='user',
            cell_mapping=self.cell,
        ).create()

    def command(self, action, **kwargs):
        self.assertIn('device_mutation', manage.CATEGORIES)
        commands = manage.CATEGORIES['device_mutation']()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            binding = dict(cell_uuid=self.cell.uuid,
                           instance_uuid=uuids.instance, project_id='project')
            binding.update(kwargs)
            code = getattr(commands, action)(**binding)
        return code, jsonutils.loads(output.getvalue())

    def test_show_and_discovery_only_project_safe_fields(self):
        row, unused = self.begin(request=dict(local.REQUEST,
                                              tag='private-request-tag'))
        code, value = self.command('show', token_uuid=row['id'])
        self.assertEqual(0, code)
        self.assertEqual(row['id'], value['id'])
        self.assertNotIn('private-request-tag', str(value))
        self.assertNotIn('phase_results', value)
        code, values = self.command('list', limit=1)
        self.assertEqual(0, code)
        self.assertEqual([row['id']], [v['id'] for v in values['operations']])

    def test_cancel_exact_expected_owner_replays_lost_reply(self):
        row, unused = self.begin()
        args = dict(token_uuid=row['id'], expected_revision=row['revision'],
                    expected_owner=jsonutils.dumps(self.owner(row)),
                    action_key=uuids.action)
        code, value = self.command('cancel', **args)
        self.assertEqual(0, code)
        self.assertEqual('cancelled', value['status'])
        self.assertEqual((code, value), self.command('cancel', **args))
        code, value = self.command(
            'cancel',
            **dict(
                args, expected_owner=jsonutils.dumps(self.owner(self.get()))
            ),
        )
        self.assertNotEqual(0, code)
        self.assertEqual('conflict', value['error'])

    def test_dispatched_cannot_cancel_or_reconcile(self):
        row, grant = self.create_dispatched()
        args = dict(token_uuid=row['id'], expected_revision=row['revision'],
                    expected_owner=jsonutils.dumps(self.owner(row)),
                    action_key=uuids.action)
        for action in ('cancel', 'reconcile'):
            code, value = self.command(action, **args)
            self.assertNotEqual(0, code)
            self.assertEqual('conflict', value['error'])
        self.assertEqual('DISPATCHED', self.get()['phases'][
            'attachment_create']['state'])

    def test_wrong_instance_and_invalid_action_are_bounded_errors(self):
        row, unused = self.begin()
        code, value = self.command('show', token_uuid=uuids.absent)
        self.assertNotEqual(0, code)
        self.assertEqual('not_found', value['error'])
        code, value = self.command(
            'cancel',
            token_uuid=row['id'],
            expected_revision=True,
            expected_owner='{}',
            action_key='bad',
        )
        self.assertNotEqual(0, code)
        self.assertNotIn('Traceback', str(value))

    def test_waiting_cancel_is_discoverable_as_closed_event(self):
        row = objects.InstanceDeviceMutation.enqueue_pvs_event(
            self.context,
            uuids.event,
            uuids.instance,
            'project',
            'volume_extended',
            dict(
                version=1,
                name='volume-extended',
                tag=uuids.volume,
                volume_id=uuids.volume,
                status='completed',
                source=dict(
                    cell_uuid=self.cell.uuid,
                    host='compute1',
                    node=None,
                    compute_id=None,
                ),
                binding=None,
                target_size=None,
            ),
        )
        code, value = self.command('list')
        self.assertEqual([row['id']], [r['id'] for r in value['operations']])
        code, value = self.command(
            'cancel',
            token_uuid=row['id'],
            expected_revision=0,
            expected_owner=self.owner(row),
            action_key=uuids.action,
        )
        self.assertEqual(0, code)
        self.assertEqual('cancelled', value['status'])
        self.assertEqual([], self.command('list')[1]['operations'])
        history = self.command('list', events=True)[1]['operations']
        self.assertEqual([row['id']], [r['id'] for r in history])
        self.assertEqual('cancelled', history[0]['status'])

    def test_revoked_resources_are_retained_and_discoverable(self):
        row = self.reserve()
        code, result = self.command(
            'cancel',
            token_uuid=row['id'],
            expected_revision=row['revision'],
            expected_owner=self.owner(row),
            action_key=uuids.action,
        )
        self.assertEqual(0, code)
        self.assertEqual('revoked', result['status'])
        self.assertIsNone(self.get()['closed_at'])
        self.assertEqual(
            uuids.bdm,
            db.block_device_mapping_get_all_by_instance(
                self.context, uuids.instance
            )[0].uuid,
        )
        self.assertEqual([row['id']], [r['id'] for r in
                                       self.command('list')[1]['operations']])

    def test_wrong_cell_project_role_and_revision_refuse(self):
        row, unused = self.begin()
        for overrides in (dict(cell_uuid=uuids.absent),
                          dict(project_id='wrong-project')):
            code, value = self.command(
                'show', token_uuid=row['id'], **overrides)
            self.assertNotEqual(0, code)
            self.assertNotIn('phases', value)
        tenant = context.RequestContext('user', 'project', is_admin=False)
        with mock.patch.object(
            context, 'get_admin_context', return_value=tenant
        ):
            self.assertEqual((5, {'error': 'forbidden'}),
                             self.command('show', token_uuid=row['id']))
        code, result = self.command(
            'cancel',
            token_uuid=row['id'],
            expected_revision=row['revision'] + 1,
            expected_owner=self.owner(row),
            action_key=uuids.action,
        )
        self.assertEqual((2, {'error': 'conflict'}), (code, result))
        self.assertEqual(row['revision'], self.get()['revision'])

    def test_real_cli_parser_dispatches_show_with_required_scope(self):
        row, unused = self.begin()
        parser = argparse.ArgumentParser()
        manage.add_command_parsers(parser.add_subparsers())
        args = parser.parse_args(
            [
                'device_mutation',
                'show',
                '--cell-uuid',
                self.cell.uuid,
                '--instance-uuid',
                uuids.instance,
                '--project-id',
                'project',
                '--token-uuid',
                row['id'],
            ]
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = args.action_fn(**{k: getattr(args, 'action_kwarg_' + k)
                                     for k in args.action_kwargs})
        self.assertEqual(0, code)
        self.assertEqual(row['id'], jsonutils.loads(output.getvalue())['id'])

    def reconcile_boot(self, after_finish):
        from nova.compute import api as compute_api
        from nova.compute import device_mutation_repository as repository
        api = object.__new__(compute_api.API)
        api._pvs_mutation_transport = SimpleNamespace(
            require_pvs_contract=lambda *args: 1)
        instance = objects.Instance.get_by_uuid(self.context, uuids.instance)
        original = repository.finish

        def lost(*args, **kwargs):
            if after_finish:
                original(*args, **kwargs)
            raise TimeoutError('lost finish transport')
        with mock.patch.object(repository, 'finish', side_effect=lost):
            self.assertRaises(TimeoutError, api.set_instance_boot_order,
                              self.context, instance, [])
        from nova.db.main import models
        with db.get_context_manager(self.context).reader.using(self.context):
            token = (
                self.context.session.query(models.InstanceDeviceMutation.id)
                .filter_by(instance_uuid=uuids.instance)
                .one()[0]
            )
        row = repository.get(self.context, token, instance_uuid=uuids.instance,
                             project_id='project')
        args = dict(token_uuid=token, expected_revision=row['revision'],
                    expected_owner=self.owner(row), action_key=uuids.action)
        code, result = self.command('reconcile', **args)
        self.assertEqual(0, code)
        self.assertEqual('succeeded', result['status'])
        self.assertEqual((code, result), self.command('reconcile', **args))
        actual = repository.get(
            self.context,
            token,
            instance_uuid=uuids.instance,
            project_id='project',
        )
        self.assertEqual(result['revision'], actual['revision'])
        self.assertIsNotNone(actual['closed_at'])

    def test_reconcile_finalizes_complete_local_chain(self):
        self.reconcile_boot(False)

    def test_reconcile_lost_final_reply_is_exactly_once(self):
        self.reconcile_boot(True)
