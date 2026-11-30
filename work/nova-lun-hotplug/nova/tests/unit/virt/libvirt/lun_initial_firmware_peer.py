# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""External Linux/socket/libvirt peers only; actual observer and wire code."""
import contextlib
import json
import os
import struct
import sys
import types
from unittest import mock

from nova.tests.unit.virt.libvirt.test_lun_firmware_host import HostTest
from nova.tests.unit.virt.libvirt.test_lun_firmware_protocol import Stream
from nova.virt.libvirt import firmware_helper
from nova.virt.libvirt import firmware_observer
from nova.virt.libvirt import firmware_transport


@contextlib.contextmanager
def peer(testcase, instance, domain, machine, reject=False):
    state = dict(absent=False, nonces=[], purposes=[])

    class NoDomain(Exception):
        def get_error_code(self):
            return 42
    libvirt = types.SimpleNamespace(libvirtError=NoDomain,
        VIR_ERR_NO_DOMAIN=42, VIR_DOMAIN_XML_INACTIVE=2, VIR_DOMAIN_RUNNING=1)
    with HostTest.runtime_peer(testcase, node=instance.node,
            cell_uuid=testcase.context.cell_uuid,
            machine_pattern=machine) as (runtime, files, launch):
        domain.isActive = lambda: domain.running

        def lookup(uuid):
            testcase.assertEqual(instance.uuid, uuid)
            if state['absent']:
                raise NoDomain()
            return domain
        runtime.connection.lookupByUUIDString.side_effect = lookup
        observer = firmware_observer.Observer(runtime, testcase.context)

        def kernel_peer(argv, **kwargs):
            testcase.assertEqual([firmware_helper.HELPER], argv)
            if reject:
                return mock.Mock(returncode=27, stdout=b'', stderr=b'')
            data = kwargs['input']
            uid, gid, ngroups, nroles = struct.unpack('!4I', data[8:24])
            groups = list(struct.unpack('!%sI' % ngroups,
                                        data[24:24 + ngroups * 4]))
            offset, resources = 24 + ngroups * 4, []
            for unused in range(nroles):
                role, length = struct.unpack('!2I', data[offset:offset + 8])
                offset += 8
                path = data[offset:offset + length].decode()
                offset += length
                role = firmware_helper.ROLES[role]
                mutable = role == 'nvram'
                resources.append(dict(role=role, dev_major=0, dev_minor=8,
                    ino=abs(hash(path)), mount_id=2**32 + 4, mount_id_old=1,
                    mount_flags=0, uid=uid if mutable else 0,
                    gid=gid if mutable else 0, mode=33188,
                    size=len(files[path]),
                    attributes=0, attributes_mask=52))
            return mock.Mock(returncode=0, stderr=b'', stdout=json.dumps(dict(
                version=1, uid=uid, gid=gid, groups=groups,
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
                    request = json.loads(self.sent[4:])
                    state['nonces'].append(request['nonce'])
                    state['purposes'].append(request['purpose'])
                    server = ServerStream(self.sent)
                    firmware_transport.serve_one(server, observer)
                    self.incoming = server.sent
                return super().recv(count)
        with mock.patch.dict(sys.modules, libvirt=libvirt), \
                mock.patch.object(firmware_transport.socket, 'SO_PEERCRED',
                                  17, create=True), \
                mock.patch.object(firmware_helper.subprocess, 'run',
                                  side_effect=kernel_peer), \
                mock.patch.object(firmware_transport.socket, 'socket',
                                  ClientSocket), \
                mock.patch.object(firmware_transport, '_socket_identity',
                                  return_value=(1, 2)):
            yield state, files
