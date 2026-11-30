# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Real startup/provider/client with faked external Linux peers."""
import copy
import json
import os
import struct
import subprocess
import sys
import types
from unittest import mock

from lxml import etree
from nova import exception
from nova.db.main import api as db
from nova.db.main import models
from nova.tests.unit.virt.libvirt import test_driver
from nova.compute import lun_startup
from nova.tests.unit.virt.libvirt.test_lun_firmware_host import HostTest
from nova.tests.unit.virt.libvirt import test_lun_firmware_observer
from nova.tests.unit.virt.libvirt.test_lun_firmware_protocol import Stream
from nova.virt.libvirt import firmware_helper
from nova.virt.libvirt import firmware_observer
from nova.virt.libvirt import firmware_transport
from nova.virt.libvirt import lun_firmware


class FirmwareStartupTest(test_driver.LibvirtConnTestCase):
    USES_DB = True

    def _run_firmware(self, stateless, reject=False, conductor=False,
                      retained=False):
        self.assertTrue(hasattr(lun_firmware, 'configure'),
                        'actual PreparedGuest firmware consumer missing')
        self.test_instance['node'] = 'node1'
        from nova.virt.libvirt import lun_topology
        captured_xml = []
        original_plan = lun_topology.plan

        def capture(*args, **kwargs):
            captured_xml.append(args[0])
            return original_plan(*args, **kwargs)
        with mock.patch.object(lun_topology, 'plan', side_effect=capture):
            drvr, instance, topology = self._guest_plan_fixture()
        self.flags(lun_firmware_observer_enabled=True, group='libvirt')
        from nova.tests.unit.compute import test_lun_firmware_inputs
        test_lun_firmware_inputs.bind_test_cell(self, instance.uuid)
        # Accepted protected DB boot. The transport request carries no paths.
        inputs, request = test_lun_firmware_observer.ObserverTest.fixture(
            self, stateless)
        boot = topology['machine']['boot']
        boot['os'].update({key: copy.deepcopy(inputs['topology']['machine'][
            'boot']['os'][key]) for key in ('firmware', 'loader', 'nvram',
                                          'features')})
        if reject == 'format':
            boot['os']['nvram']['attributes']['format'] = 'qcow2'
        if reject == 'template_format':
            boot['os']['nvram']['attributes']['templateFormat'] = 'raw'
        boot['origin'] = dict(host=instance.host, node=instance.node,
                              instance_uuid=instance.uuid)
        with db.get_context_manager(self.context).writer.using(self.context):
            self.context.session.query(models.InstanceLunTopology).filter_by(
                instance_uuid=instance.uuid).update(
                    {'machine': json.dumps(topology['machine'])})
        sessions = []
        load_instance = lun_startup.Session.instance

        def owned(session):
            result = load_instance(session)
            sessions.append((session, result))
            return result
        self.stub_out('nova.compute.lun_startup.Session.instance', owned)
        if conductor:
            from nova.conductor import rpcapi
            from nova.tests.unit.compute import test_lun_hotplug_conductor
            transport = test_lun_hotplug_conductor.ConductorWire(self)

            def outside_native(method, request):
                for session, owned_instance in sessions:
                    invocation = getattr(owned_instance,
                                         '_startup_invocation', None)
                    self.assertTrue(invocation is None or invocation._settled,
                        'conductor inside unsettled native closure')
                return request
            transport.before = outside_native
            with mock.patch('nova.rpc.get_client', return_value=transport):
                indirection = rpcapi.ConductorAPI()
            self.stub_out('nova.objects.base.NovaObject.indirection_api',
                          indirection)
            self.stub_out('nova.db.main.api.DISABLE_DB_ACCESS', True)
        retained_guest = None
        state = [1 if retained == 'running_transition' else 4]
        if retained:
            from nova.virt.libvirt import lun_hotplug
            root = etree.fromstring(captured_xml[0])
            os_node = root.find('os')
            os_node.set('firmware', 'efi')
            etree.SubElement(os_node, 'loader', **boot['os']['loader'][
                'attributes']).text = boot['os']['loader']['path']
            if boot['os']['nvram']:
                etree.SubElement(os_node, 'nvram', **boot['os']['nvram'][
                    'attributes']).text = boot['os']['nvram']['path']
            if boot['os']['features']:
                firmware = etree.SubElement(os_node, 'firmware')
                for feature in boot['os']['features']:
                    etree.SubElement(firmware, 'feature', **feature)
            etree.SubElement(root.find('features'), 'smm', state='on')
            etree.SubElement(root.find('devices'), 'emulator').text = (
                '/usr/bin/qemu-system-x86_64')
            adapter = lun_hotplug.NativeAdapter(drvr, instance)
            for controller in topology['controllers']:
                root.find('devices').append(
                    adapter.controller_config(controller).format_dom())
            xml = lun_topology.restore_xml(etree.tostring(root).decode(),
                                           topology)
            retained_guest = mock.Mock(uuid=instance.uuid)
            retained_guest.get_xml_desc.return_value = xml
            retained_guest.get_power_state.side_effect = lambda *a: state[0]
            drvr._host.get_guest = mock.Mock(return_value=retained_guest)
        original = instance.obj_to_primitive()
        effects, nonces, emitted = [], [], []

        def plug(*args):
            effects.append('vifs')
            if retained == 'running_transition':
                state[0] = 4
        drvr.plug_vifs = plug
        drvr._host.get_loader = mock.Mock(side_effect=AssertionError(
            'unrelated cached loader selection'))

        class NoDomain(Exception):
            def get_error_code(self):
                return 42
        libvirt = types.SimpleNamespace(libvirtError=NoDomain,
            VIR_ERR_NO_DOMAIN=42, VIR_DOMAIN_XML_INACTIVE=2)
        faults = {}
        with HostTest.runtime_peer(self, node=instance.node, faults=faults,
                cell_uuid=self.context.cell_uuid,
                machine_pattern=topology['machine']['type']) as (
                    runtime, files, launch):
            if retained:
                domain = runtime.connection.lookupByUUIDString.return_value
                domain.UUIDString.return_value = instance.uuid
                domain.isActive.side_effect = lambda: state[0] == 1
                domain.XMLDesc.return_value = xml

                def start(flags):
                    effects.append('create')
                    state[0] = 1
                retained_guest._domain.createWithFlags.side_effect = start
            else:
                runtime.connection.lookupByUUIDString.side_effect = NoDomain()
            observer = firmware_observer.Observer(runtime, self.context)
            if reject == 'dispatch_drift':
                materialize = lun_startup.materialize_resume

                def after_materialize(*args):
                    materialize(*args)
                    files['/etc/libvirt/qemu.conf'] += b'changed'
                self.stub_out('nova.compute.lun_startup.materialize_resume',
                              after_materialize)
            if reject in ('loader', 'config', 'nss', 'descriptor'):
                path = {'loader': '/usr/share/OVMF/CODE.fd',
                    'config': '/etc/libvirt/qemu.conf', 'nss': '/etc/passwd',
                    'descriptor': '/usr/share/qemu/firmware/10-test.json'}[
                        reject]
                files[path] += b'changed'
            if reject == 'missing':
                del files['/var/lib/libvirt/nvram/guest.fd']
            if reject == 'empty':
                files['/var/lib/libvirt/nvram/guest.fd'] = b''
            if reject == 'daemon':
                runtime.daemon.poll = lambda: 1

            def kernel_peer(argv, **kwargs):
                self.assertEqual([firmware_helper.HELPER], argv)
                if reject is True or reject == 'permission':
                    return mock.Mock(returncode=27, stdout=b'', stderr=b'')
                if reject == 'syscall':
                    return mock.Mock(returncode=23, stdout=b'', stderr=b'')
                if reject == 'timeout':
                    raise subprocess.TimeoutExpired(argv, 3)
                data = kwargs['input']
                uid, gid, ngroups, nroles = struct.unpack('!4I', data[8:24])
                groups = list(struct.unpack('!%sI' % ngroups,
                                            data[24:24 + ngroups * 4]))
                offset, resources = 24 + ngroups * 4, []
                for unused in range(nroles):
                    role, length = struct.unpack('!2I', data[
                        offset:offset + 8])
                    offset += 8
                    path = data[offset:offset + length].decode()
                    offset += length
                    role = firmware_helper.ROLES[role]
                    mutable = role == 'nvram'
                    resources.append(dict(role=role, dev_major=0, dev_minor=8,
                        ino=abs(hash(path)), mount_id=2**32 + 4,
                            mount_id_old=1,
                        mount_flags=0, uid=uid if mutable else 0,
                        gid=gid if mutable else 0, mode=33188,
                        size=len(files[path]), attributes=0,
                            attributes_mask=52))
                if reject == 'inode':
                    resources[-1]['ino'] += 1
                if reject == 'uid':
                    resources[-1]['uid'] = 0
                if reject in ('immutable', 'append'):
                    resources[-1][
                        'attributes'] = 16 if reject == 'immutable' else 32
                if reject in ('readonly', 'idmap'):
                    resources[-1][
                        'mount_flags'] = (1 if reject == 'readonly'
                                          else 0x100000)
                if reject == 'acl_drift':
                    faults['/var/lib/libvirt/nvram/guest.fd'] = {
                        'acl_sha256': 'b' * 64}
                if reject == 'groups':
                    groups = [gid, gid + 1]
                return mock.Mock(returncode=0, stderr=b'', stdout=json.dumps(
                    dict(version=1, uid=uid, gid=gid, groups=groups,
                         resources=resources)).encode())

            class ServerStream(Stream):
                def getsockopt(self, *args):
                    return struct.pack('3i', 99, 1001, 1002)

            class ClientSocket(Stream):
                def __init__(self, *args):
                    super().__init__(b'')
                    self.delivered = False

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    pass

                def connect(self, path):
                    assert path == firmware_transport.wire.SOCKET

                def getsockopt(self, *args):
                    return struct.pack('3i', os.getpid(), 0, 0)

                def recv(self, count):
                    if not self.delivered:
                        self.delivered = True
                        server = ServerStream(self.sent)
                        request = json.loads(self.sent[4:])
                        nonces.append(request['nonce'])
                        firmware_transport.serve_one(server, observer)
                        if reject in ('nonce', 'peer_pid', 'incarnation'):
                            reply = json.loads(server.sent[4:])
                            if reject == 'nonce':
                                reply['nonce'] = '0' * 64
                            elif reject == 'peer_pid':
                                reply['observer_pid'] += 1
                            elif len(nonces) > 1:
                                reply['observer_incarnation'] = 'f' * 64
                            encoded = json.dumps(reply).encode()
                            server.sent = struct.pack('!I', len(
                                encoded)) + encoded
                        self.incoming = server.sent
                    return super().recv(count)

            def create(context, xml, owned):
                emitted.append(xml)
                effects.append('create')
                return mock.Mock(get_power_state=lambda *a: 1)
            with mock.patch.dict(sys.modules, libvirt=libvirt), \
                    mock.patch.object(firmware_transport.socket,
                        'SO_PEERCRED', 17, create=True), \
                    mock.patch.object(firmware_helper.subprocess, 'run',
                                      side_effect=kernel_peer), \
                    mock.patch.object(firmware_transport.socket, 'socket',
                                      ClientSocket), \
                    mock.patch.object(firmware_transport, '_socket_identity',
                                      return_value=(1, 2)), \
                    mock.patch.object(drvr, '_create_guest',
                        side_effect=create), \
                    mock.patch.object(drvr.image_backend, 'by_name',
                        wraps=drvr.image_backend.by_name) as backend:
                if reject or retained == 'running_transition':
                    try:
                        lun_startup.driver_resume(drvr, self.context, instance,
                                                 [], [], {})
                    except (exception.LunHotplugUnsupported,
                            exception.DeviceMutationConflict):
                        pass
                    else:
                        self.fail('firmware refusal did not stop startup')
                    self.assertEqual(['vifs'] if retained ==
                        'running_transition' or reject == 'dispatch_drift'
                        else [], effects)
                    if retained:
                        self.assertFalse(
                            retained_guest._domain.createWithFlags.called)
                    backend.assert_not_called()
                    return
                self.assertTrue(lun_startup.driver_resume(drvr, self.context,
                    instance, [], [], {}))
                self.assertEqual(['vifs', 'create'], effects)
                self.assertEqual(0 if retained else 1, backend.call_count)
        if retained:
            self.assertGreater(len(nonces), 1)
            return
        self.assertEqual(original, instance.obj_to_primitive())
        self.assertGreater(len(nonces), 1)
        self.assertEqual(len(nonces), len(set(nonces)))
        root = etree.fromstring(emitted[0].encode())
        self.assertEqual(boot['os']['loader']['path'],
                         root.findtext('./os/loader'))
        self.assertEqual(boot['os']['loader']['attributes'],
                         dict(root.find('./os/loader').attrib))
        self.assertEqual({'state': 'on'}, dict(root.find(
            './features/smm').attrib))
        self.assertEqual(0, len(root.find('./features/smm')))
        if stateless:
            self.assertIsNone(root.find('./os/nvram'))
        else:
            self.assertEqual(boot['os']['nvram']['attributes'],
                             dict(root.find('./os/nvram').attrib))
            self.assertEqual(boot['os']['nvram']['path'],
                             root.findtext('./os/nvram'))

    def test_retained_inactive_firmware_resume(self):
        self._run_firmware(False, retained=True, conductor=True)

    def test_retained_permission_refuses_before_effects(self):
        self._run_firmware(False, retained=True, reject='permission')

    def test_retained_config_drift_refuses_before_effects(self):
        self._run_firmware(False, retained=True, reject='config')

    def test_retained_predispatch_drift_has_no_create(self):
        self._run_firmware(False, retained=True, reject='dispatch_drift',
                           conductor=True)

    def test_retained_running_to_inactive_has_no_create_authority(self):
        self._run_firmware(False, retained='running_transition')

    def test_actual_stateful_firmware_startup(self):
        self._run_firmware(False)

    def test_actual_stateless_firmware_startup(self):
        self._run_firmware(True)

    def test_actual_firmware_refusal_precedes_first_effect(self):
        self._run_firmware(False, reject=True)

    def test_actual_sql_disabled_remote_admission_and_firmware_startup(self):
        self._run_firmware(False, conductor=True)


# Fresh real DB fixtures, with fake external Linux/libvirt peers.
def _negative(case):
    def check(self):
        self._run_firmware(False, reject=case)
    return check


for _case in ('loader', 'config', 'nss', 'descriptor', 'missing', 'empty',
              'daemon', 'syscall', 'timeout', 'inode', 'uid', 'immutable',
              'append', 'readonly', 'idmap', 'acl_drift', 'groups', 'nonce',
              'peer_pid', 'incarnation', 'format', 'template_format'):
    setattr(FirmwareStartupTest, 'test_firmware_refusal_' + _case,
            _negative(_case))
