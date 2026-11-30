# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed pre-start libvirt supervisor and same-host observation service."""
import json
import os
import socket
import stat
import sys

import oslo_messaging

from nova.virt.libvirt import firmware_observer
from nova.virt.libvirt import firmware_protocol as wire
from nova.virt.libvirt import firmware_runtime
from nova.virt.libvirt import firmware_transport

# Actual module execution retained for the finite firmware observer.
import sys as _firmware_sys
_FIRMWARE_CODE = _firmware_sys._getframe().f_code

CONFIG = '/etc/nova-lun-firmware/observer.conf'


def rpc_configuration(conf, profile):
    import nova.conf
    transport = oslo_messaging.TransportURL.parse(nova.conf.CONF,
                                                  conf.transport_url)
    rabbit = conf.oslo_messaging_rabbit
    wire.require(conf.host == profile[
        'host'] and transport.transport == 'rabbit' and
        transport.hosts and all(h.username and h.password
            for h in transport.hosts), 'observer_service_authentication')
    wire.require(rabbit.ssl and rabbit.ssl_ca_file and
        rabbit.ssl_enforce_hostname_verification and
        CONFIG in profile['artifacts'], 'observer_service_tls')
    for path in (rabbit.ssl_ca_file, rabbit.ssl_cert_file,
        rabbit.ssl_key_file):
        wire.require(not path or path in profile['artifacts'],
                     'unpinned_rpc_trust_configuration')


def run_server(observer):
    directory = os.path.dirname(wire.SOCKET)
    info = os.lstat(directory)
    profile = observer.runtime.profile
    wire.require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and
        info.st_gid == profile['client_gid'] and stat.S_IMODE(info.st_mode) ==
        0o750 and not os.path.lexists(wire.SOCKET), 'observer_socket_setup')
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    bound = False
    try:
        listener.bind(wire.SOCKET)
        bound = True
        os.chown(wire.SOCKET, 0, profile['client_gid'])
        os.chmod(wire.SOCKET, 0o660)
        listener.listen(8)
        listener.settimeout(1)
        while observer.runtime.daemon.poll() is None:
            try:
                stream, unused = listener.accept()
            except TimeoutError:
                continue
            with stream:
                try:
                    firmware_transport.serve_one(stream, observer)
                except Exception:
                    # Malformed/unauthorized peer receives no data. Never echo
                    # credentials, paths, SQL URLs or arbitrary exception text.
                    continue
    finally:
        listener.close()
        if bound:
            os.unlink(wire.SOCKET)


def main():
    wire.require(len(sys.argv) == 1, 'fixed_supervisor_arguments')
    # Read-only mount and inode checks precede loading the service credentials.
    unused, config_pin = firmware_runtime.file_snapshot(CONFIG, pinned=True)
    profile_data, unused = firmware_runtime.file_snapshot(
        firmware_runtime.PROFILE, pinned=True)
    profile = json.loads(profile_data, object_pairs_hook=wire._pairs)
    from nova import config
    import nova.conf
    from oslo_messaging._drivers import impl_rabbit
    nova.conf.CONF.register_opts(impl_rabbit.rabbit_opts,
                                group='oslo_messaging_rabbit')
    config.parse_args(['nova-lun-firmware-observer', '--config-file', CONFIG],
                      configure_db=False, init_rpc=False)
    wire.require(nova.conf.CONF.libvirt.lun_firmware_observer_enabled,
                 'observer_disabled')
    rpc_configuration(nova.conf.CONF, profile)
    unused, after = firmware_runtime.file_snapshot(CONFIG, pinned=True)
    wire.require(after == config_pin and config_pin['sha256'] == profile[
        'artifacts'][CONFIG], 'service_configuration_changed')
    from nova import context
    from nova import objects
    from nova import rpc
    from nova.conductor import rpcapi
    from nova.db.main import api as db
    from nova.objects import base
    objects.register_all()
    db.DISABLE_DB_ACCESS = True
    rpc.init(nova.conf.CONF)
    base.NovaObject.indirection_api = rpcapi.ConductorAPI()
    # The RPC transport uses pinned dedicated service credentials and trusted
    # cell-specific broker configuration. No credentials come from requests.
    service_context = context.get_admin_context()
    runtime = firmware_runtime.Runtime.start()
    wire.require(runtime.profile == profile, 'supervisor_profile_changed')
    observer = firmware_observer.Observer(runtime, service_context)
    run_server(observer)


if __name__ == '__main__':
    main()
