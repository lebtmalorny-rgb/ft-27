# Copyright 2016,2017 Red Hat, Inc.
#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

import collections
import copy
import re
import contextlib
import os.path
import threading

from oslo_concurrency import processutils
from oslo_log import log
from oslo_utils import fileutils

import nova.conf
from nova import exception
import nova.privsep.fs
import nova.privsep.path
from nova.virt.libvirt import share_mount
from nova.compute import ordinary_power_contract as ordinary
from nova.compute import device_mutation_contract as common
from nova.compute import ceph_mount_state
from nova.privsep import ceph_mount_observation

CONF = nova.conf.CONF
LOG = log.getLogger(__name__)


class _HostMountStateManager(object):
    """A global manager of filesystem mounts.

    _HostMountStateManager manages a _HostMountState object for the current
    compute node. Primarily it creates one on host_up(), destroys it on
    host_down(), and returns it via get_state().

    _HostMountStateManager manages concurrency itself. Independent callers do
    not need to consider interactions between multiple _HostMountStateManager
    calls when designing their own locking.

    _HostMountStateManager is a singleton, and must only be accessed via:

      mount.get_manager()
    """

    def __init__(self):
        self._reset_state()

    def _reset_state(self):
        """Reset state of global _HostMountStateManager.

        Should only be called by __init__ and tests.
        """

        self.state = None
        self.use_count = 0

        # Guards both state and use_count
        self.cond = threading.Condition()

        # Incremented each time we initialise a new mount state. Aids
        # debugging.
        self.generation = 0
        # Survives host connection generations; remote workers may outlive RPC.
        self.pending_mounts = {}
        self.owned_mounts = {}
        self.reservation_reader = None
        self.restore_retry = None
        self.directory_pending = []
        self.ceph_context = None

    def register_directory(self, scope):
        from nova.compute import share_reservations
        record, grant = scope.session.record, scope.grant
        candidates = [value for value in share_reservations.pending(record)
                      if value['phase'] == grant['phase']]
        if (len(candidates) != 1 or candidates[0]['state'] != 'DISPATCHED' or
                candidates[0]['grant'] != grant or candidates[0]['kind'] != 'directory'):
            common.conflict()
        value = candidates[0]
        with self.cond:
            if any(share_reservations.overlap(value['path'], existing['path'])
                   for existing in self.directory_pending):
                common.conflict()
            self.directory_pending.append(copy.deepcopy(value))

    def acknowledge_directory(self, scope, record, output):
        from eventlet import patcher
        from nova.compute import share_reservations
        from nova.virt.libvirt import ceph_directory
        scope.require_settled()
        if scope._owner_thread != patcher.original('_thread').get_ident():
            common.conflict()
        grant, intent = scope.grant, scope.intent
        phase = grant['phase']
        state = record['phases'].get(phase)
        templates = share_reservations.templates(record)
        selected = [value for value in templates
                    if value['mapping_uuid'] == intent['reference']['mapping_uuid']]
        if (len(selected) != 1 or state is None or state['state'] != 'CONFIRMED' or
                state['grant'] != grant or record['id'] != grant['token_id'] or
                record['owner_generation'] != grant['owner_generation'] or
                dict(share_mount.children(record, selected[0])).get(phase) != intent or
                common.output(record, phase) != output):
            common.conflict()
        share_mount.directory_result(intent, output)
        ceph_directory.revalidate_result(intent['creation'], output)
        with self.cond:
            entries = [value for value in self.directory_pending if value['grant'] == grant]
            if len(entries) != 1:
                common.conflict()
            value = entries[0]
            share_reservations.validate(value)
            if (value['plan_sha256'] != common.digest(templates) or
                    value['recipe_sha256'] != common.digest(intent['creation']['recipe']) or
                    value['path'] != output['node']['path'] or
                    value['anchor'] != intent['creation']['parents'][-1]):
                common.conflict()
            self.directory_pending.remove(value)

    def bind_reservations(self, context, host):
        from nova.compute import share_reservations
        if self.reservation_reader is None:
            self.reservation_reader = share_reservations.Reader(context, host)
        elif self.reservation_reader.host != host:
            common.conflict()
        self.reservation_reader.refresh()

    def refresh_reservations(self, host, path, record=None, *, invocation=None, incoming=None):
        # The caller owns mount_gate before it owns a use_count. A first-host
        # authority failure may be retried only as fixed readonly restoration.
        from nova.compute import ordinary_md_runtime
        if incoming is not None:
            from nova.virt.libvirt.ordinary_scoped_attach import ScopedCall
            if type(incoming) is not ScopedCall or invocation is not None:
                common.conflict()
            incoming._owner()
            # NativeControl snapshots are defensive copies with DB timestamps.
            # The exact live call, not this comparison, proves ownership.
            if record != incoming.record:
                common.conflict()
        elif record is not None and record['kind'] == 'ordinary_nvme_swap':
            if invocation is None or invocation.session.record is not record:
                common.conflict()
        elif invocation is not None:
            common.conflict()
        ordinary_md_runtime.STATE.require_mount_available(host, invocation, incoming=incoming)
        retry = self.restore_retry
        if retry is not None:
            from nova.compute import lun_startup
            context, saved_host, native_host = retry
            if saved_host != host:
                common.conflict()
            lun_startup._restore_mounts(context, host, self, native_host,
                                       continuation=retry)
        if self.reservation_reader is None or self.reservation_reader.host != host:
            common.conflict()
        self.reservation_reader.refresh()
        self.reservation_reader.require_available(path, record)
        from nova.compute import share_reservations
        with self.cond:
            if any(share_reservations.overlap(path, value['path']) for value in self.directory_pending):
                common.conflict()

    @contextlib.contextmanager
    def get_state(self):
        """Return the current mount state.

        _HostMountStateManager will not permit a new state object to be
        created while any previous state object is still in use.

        get_state will raise HypervisorUnavailable if the libvirt connection is
        currently down.

        :rtype: _HostMountState
        """

        # We hold the instance lock here so that if a _HostMountState is
        # currently initialising we'll wait for it to complete rather than
        # fail.
        with self.cond:
            state = self.state
            if state is None:
                raise exception.HypervisorUnavailable()
            self.use_count += 1

        try:
            LOG.debug('Got _HostMountState generation %(gen)i',
                      {'gen': state.generation})

            yield state
        finally:
            with self.cond:
                self.use_count -= 1
                self.cond.notify_all()

    def restore_pending(self, intents, host):
        """Retain every uncertain child; resource membership grants no effect."""
        pending = {}
        for value in intents:
            validate_pending(value)
            intent = value['reference']
            if intent['host'] != host:
                raise exception.DeviceMutationConflict()
            values = pending.setdefault(intent['mountpoint'], [])
            if value not in values:
                values.append(copy.deepcopy(value))
        with self.cond:
            if self.state is not None or self.use_count:
                raise exception.DeviceMutationConflict()
            for key, values in pending.items():
                previous = self.pending_mounts.setdefault(key, [])
                for value in values:
                    intent = value['reference']
                    point = self.owned_mounts.setdefault(key, _HostMountState._MountPoint())
                    point.add_reference(pending_reference(value))
                    if value not in previous:
                        previous.append(value)

    def restore_owned(self, children, host):
        """Restore current confirmed lifecycle users before exposing a host.

        Task5b supplies the current durable reference set, not historical
        receipts. Unsettled children additionally go through restore_pending.
        This restores exclusion/refcounts only and grants no effect authority.
        """
        children = list(children)
        current = ceph_mount_observation.epoch() if any('ceph_mount' in result for intent, result in children) else None
        if current is not None:
            ceph_mount_state.validate_epoch(current)
        restored = {}
        for intent, result in children:
            validate_reference_result(intent, result)
            if intent['host'] != host or intent['action'] != 'mount':
                raise exception.DeviceMutationConflict()
            path = intent['mountpoint']
            point = restored.setdefault(path, _HostMountState._MountPoint())
            point.add_reference(intent)
            if 'ceph_mount' in result:
                binding = result['ceph_mount']
                ceph_mount_state.validate_binding(binding)
                key = reference_key(runtime_reference(intent))
                if key in point.ceph_bindings and point.ceph_bindings[key] != binding:
                    common.conflict()
                point.ceph_bindings[key] = copy.deepcopy(binding)
                raw = binding['witness']
                if raw['boot_id'] != current['boot_id']:
                    # A prior boot retains the logical user, never a physical
                    # mount assertion. Pending exclusions remain independent.
                    continue
                if raw['namespace'] != current['namespace']:
                    common.conflict()
                if point.ceph_mount is not None and not ceph_mount_state.same_resource(point.ceph_mount, binding):
                    common.conflict()
                point.ceph_mount = copy.deepcopy(binding)
            if point.identity is not None and point.identity != result['mount']:
                common.conflict()
            point.identity = copy.deepcopy(result['mount'])
        with self.cond:
            if self.state is not None or self.use_count:
                raise exception.DeviceMutationConflict()
            if current is not None:
                if self.ceph_context is not None and self.ceph_context != current:
                    common.conflict()
                self.ceph_context = copy.deepcopy(current)
            for path, point in restored.items():
                previous = self.owned_mounts.get(path)
                if (
                    previous is not None and
                    previous.identity != point.identity
                ):
                    raise exception.DeviceMutationConflict()
                if (previous is not None and previous.ceph_mount is not None and
                        point.ceph_mount is not None and not ceph_mount_state.same_resource(
                            previous.ceph_mount, point.ceph_mount)):
                    common.conflict()
            for path, point in restored.items():
                previous = self.owned_mounts.get(path)
                if previous is None:
                    self.owned_mounts[path] = point
                else:
                    if point.ceph_mount is not None:
                        previous.ceph_mount = copy.deepcopy(point.ceph_mount)
                    for key, binding in point.ceph_bindings.items():
                        if key in previous.ceph_bindings and previous.ceph_bindings[key] != binding:
                            common.conflict()
                        previous.ceph_bindings[key] = copy.deepcopy(binding)
                    for key, reference in point.references.items():
                        if key in previous.references and previous.references[key] != reference:
                            raise exception.DeviceMutationConflict()
                        previous.references[key] = copy.deepcopy(reference)

    def restore_lifecycle(self, children, intents, host):
        """Restore durable current users and retain uncertain resource keys."""
        candidate = _HostMountStateManager()
        candidate.restore_owned(children, host)
        candidate.restore_pending(intents, host)
        with self.cond:
            if self.state is not None or self.use_count:
                raise exception.DeviceMutationConflict()
            # Local uncertainty may predate the fresh SQL snapshot. Neither
            # host-down nor apparently healthy mountinfo can settle it.
            for values in self.pending_mounts.values():
                for value in values:
                    validate_pending(value)
                    intent = value['reference']
                    key = intent['mountpoint']
                    retained = candidate.pending_mounts.setdefault(key, [])
                    if value not in retained:
                        retained.append(copy.deepcopy(value))
                    point = candidate.owned_mounts.setdefault(key, _HostMountState._MountPoint())
                    selected = pending_reference(value)
                    point.add_reference(selected)
                    previous = self.owned_mounts.get(key)
                    if previous is not None:
                        # A v2 local ACK may have removed its reference before
                        # local advancement failed. The still-held immutable
                        # pending record restores exclusion, not current use.
                        ref_key = point.require_reference(selected)
                        if value['version'] in (2, 3):
                            for peer_key, reference in previous.references.items():
                                if (reference_key(reference) != peer_key or
                                        peer_key in point.references and point.references[peer_key] != reference):
                                    common.conflict()
                                point.references.setdefault(peer_key, copy.deepcopy(reference))
                            if ref_key not in previous.references:
                                # No physical witness is carried across an
                                # interrupted local retirement. Peer logical
                                # exclusions remain until current restoration.
                                continue
                        if value['version'] not in (2, 3) or ref_key in previous.references:
                            previous.require_reference(selected)
                        if value['version'] in (2, 3) and ref_key in previous.nfs_swaps:
                            point.nfs_swaps[ref_key] = copy.deepcopy(previous.nfs_swaps[ref_key])
                        if ref_key in previous.ceph_bindings:
                            binding = previous.ceph_bindings[ref_key]
                            ceph_mount_state.validate_binding(binding)
                            # A confirmed remount may have advanced the DB
                            # binding while this local owner lost its ack.
                            # Keep canonical current evidence and the exact
                            # quarantine; history cannot overwrite either.
                            point.ceph_bindings.setdefault(ref_key, copy.deepcopy(binding))
                        for field in ('identity', 'ceph_mount'):
                            saved = getattr(previous, field)
                            present = getattr(point, field)
                            if saved is not None:
                                if present is not None and present != saved:
                                    common.conflict()
                                setattr(point, field, copy.deepcopy(saved))
            if (self.ceph_context is not None and candidate.ceph_context is not None and
                    self.ceph_context != candidate.ceph_context):
                common.conflict()
            self.ceph_context = candidate.ceph_context or self.ceph_context
            self.owned_mounts = candidate.owned_mounts
            self.pending_mounts.clear()
            self.pending_mounts.update(candidate.pending_mounts)

    def restore_nfs_swaps(self, slots, host, native_host, restoration=None):
        """Readonly actual Guest/graph proof before publishing logical users."""
        from nova.virt.libvirt import ordinary_nfs_swap
        return self._restore_nfs_files(slots, host, native_host, ordinary_nfs_swap.restore, restoration)

    def restore_nfs_attaches(self, slots, host, native_host, restoration=None):
        from nova.virt.libvirt import ordinary_nfs_attach
        return self._restore_nfs_files(slots, host, native_host, ordinary_nfs_attach.restore, restoration)

    def _restore_nfs_files(self, slots, host, native_host, observe, restoration):
        if not isinstance(slots, list) or len(slots) > 4096:
            common.conflict()
        if not slots:
            return
        guests = native_host.list_guests(only_running=False)
        if len(guests) > 4096:
            common.conflict()
        selected, seen = [], set()
        for slot in slots:
            ref = slot['reference']
            validate_reference(ref)
            key = reference_key(runtime_reference(ref))
            matches = [g for g in guests if g.uuid == ref['instance_uuid']]
            if ref['host'] != host or len(matches) != 1 or key in seen:
                common.conflict()
            seen.add(key)
            observed = observe(slot, matches[0])
            selected.append((copy.deepcopy(ref), observed))
        with self.cond:
            if (self.state is not None or self.use_count or
                    restoration is not None and self.restore_retry is not restoration):
                common.conflict()
            # Validate every collision before publishing any new reference.
            for ref, observed in selected:
                value = runtime_reference(ref); key = reference_key(value)
                point = self.owned_mounts.get(value['mountpoint'])
                identity = {k: observed['graph']['mount'][k] for k in ('mountpoint', 'fstype', 'export')}
                if point is not None and (point.identity not in (None, identity) or
                        key in point.references and point.references[key] != value):
                    common.conflict()
            for ref, observed in selected:
                value = runtime_reference(ref); key = reference_key(value)
                point = self.owned_mounts.setdefault(value['mountpoint'], _HostMountState._MountPoint())
                point.add_reference(ref)
                point.identity = {k: observed['graph']['mount'][k] for k in ('mountpoint', 'fstype', 'export')}
                point.nfs_swaps[key] = copy.deepcopy(observed)

    def pending_resources(self):
        with self.cond:
            return copy.deepcopy([intent for values in self.pending_mounts.values() for intent in values])

    def host_up(self, host, restoration=None):
        """Initialise a new _HostMountState when the libvirt connection comes
        up.

        host_up will destroy and re-initialise the current state if one
        already exists, but this is considered an error.

        host_up will block before creating a new state until all operations
        using a previous state have completed.

        :param host: A connected libvirt Host object
        """
        with self.cond:
            if restoration is not None and self.restore_retry is not restoration:
                common.conflict()
            if self.state is not None:
                LOG.warning("host_up called, but we think host is already up")
                self._host_down()

            # Wait until all operations using a previous state generation are
            # complete before initialising a new one. Note that self.state is
            # already None, set either by initialisation or by host_down. This
            # means the current state will not be returned to any new callers,
            # and use_count will eventually reach zero.
            # We do this to avoid a race between _HostMountState initialisation
            # and an on-going mount/unmount operation
            while self.use_count != 0:
                self.cond.wait()

            if restoration is not None and self.restore_retry is not restoration:
                common.conflict()

            # Another thread might have initialised state while we were
            # wait()ing
            if self.state is None:
                LOG.debug('Initialising _HostMountState generation %(gen)i',
                          {'gen': self.generation})
                self.state = _HostMountState(host, self.generation,
                                             self.pending_mounts,
                                             self.owned_mounts)
                self.generation += 1
            if restoration is not None:
                self.restore_retry = None

    def host_down(self):
        """Destroy the current _HostMountState when the libvirt connection
        goes down.
        """
        with self.cond:
            # A real disconnect cancels only the readonly retry context. It
            # never clears durable references or local UNKNOWN quarantine.
            self.restore_retry = None
            if self.state is None:
                LOG.warning("host_down called, but we don't think host is up")
                return

            self._host_down()

    def _host_down(self):
        LOG.debug('Destroying MountManager generation %(gen)i',
                  {'gen': self.state.generation})
        self.state = None


class _HostMountState(object):
    """A data structure recording all managed mountpoints and the
    attachments in use for each one. _HostMountState ensures that the compute
    node only attempts to mount a single mountpoint in use by multiple
    attachments once, and that it is not unmounted until it is no longer in use
    by any attachments.

    Callers should not create a _HostMountState directly, but should obtain
    it via:

      with mount.get_manager().get_state() as state:
        state.mount(...)

    On creation _HostMountState inspects the compute host directly to discover
    all current mountpoints and the attachments on them. After creation it
    expects to have exclusive control of these mountpoints until it is
    destroyed.

    _HostMountState manages concurrency itself. Independent callers do not need
    to consider interactions between multiple _HostMountState calls when
    designing their own locking.
    """

    class _MountPoint(object):
        """A single mountpoint, and the set of attachments in use on it."""

        def __init__(self):
            # A guard for operations on this mountpoint
            # N.B. Care is required using this lock, as it will be deleted
            # if the containing _MountPoint is deleted.
            self.lock = threading.Lock()

            # The set of attachments on this mountpoint.
            self.attachments = set()
            self.references = {}
            self.observations = {}
            self.correlations = {}
            self.identity = None
            self.ceph_mount = None
            self.ceph_bindings = {}
            self.nfs_swaps = {}

        def add_attachment(self, vol_name, instance_uuid):
            self.attachments.add((vol_name, instance_uuid))

        def remove_attachment(self, vol_name, instance_uuid):
            if any(ref['name'] == vol_name and ref['instance_uuid'] == instance_uuid
                   for ref in self.references.values()):
                raise exception.DeviceMutationConflict()
            pair = (vol_name, instance_uuid)
            observed = [key for key in self.observations if key[0] == instance_uuid
                        and os.path.basename(key[1]) == vol_name]
            if pair not in self.attachments and not observed:
                raise KeyError(pair)
            self.attachments.discard(pair)
            for key in observed:
                del self.observations[key]
            self._correlate()

        def in_use(self):
            return bool(self.attachments or self.references or self.observations)

        def add_reference(self, intent):
            value = runtime_reference(intent)
            key = reference_key(value)
            if key in self.references and self.references[key] != value:
                raise exception.DeviceMutationConflict()
            self.references[key] = copy.deepcopy(value)
            self._correlate()

        def require_reference(self, intent):
            value = runtime_reference(intent)
            key = reference_key(value)
            if self.references.get(key) != value:
                raise exception.DeviceMutationConflict()
            return key

        def require_prior_boot(self, intent, current):
            """Classify only authoritative confirmed logical users; no I/O."""
            ceph_mount_state.validate_epoch(current)
            if (self.attachments or self.observations or self.identity is not None or
                    self.ceph_mount is not None or set(self.references) != set(self.ceph_bindings)):
                common.conflict()
            expected = runtime_reference(intent)
            for key, ref in self.references.items():
                if (ref['kind'] != 'share' or ref['fstype'] != 'ceph' or
                        any(ref[field] != expected[field] for field in
                            ('host', 'mountpoint', 'name', 'fstype', 'export'))):
                    common.conflict()
                binding = self.ceph_bindings[key]
                ceph_mount_state.validate_binding(binding)
                raw = binding['witness']
                if (raw['boot_id'] == current['boot_id'] or
                        raw['mount']['mountpoint'] != intent['mountpoint']):
                    common.conflict()

        def other_users(self, intent):
            key = self.require_reference(intent)
            return bool(self.attachments or set(self.references) - {key} or
                any(self.correlations.get(observed) != key for observed in self.observations))

        def remove_reference(self, intent):
            key = self.require_reference(intent)
            for observed in list(self.observations):
                if self.correlations.get(observed) == key:
                    del self.observations[observed]
            del self.references[key]
            self.ceph_bindings.pop(key, None)
            self.nfs_swaps.pop(key, None)
            self._correlate()

        def observe_disk(self, instance_uuid, disk):
            observed = (instance_uuid, disk.source_path, disk.target_dev,
                        disk.serial, disk.target_bus, disk.source_device,
                        disk.driver_format)
            self.observations[observed] = self.observations.get(observed, 0) + 1
            self._correlate()

        def _correlate(self):
            self.correlations = {}
            for observed, count in self.observations.items():
                matches = []
                instance, path, target, serial, bus, device, image_format = observed
                for key, ref in self.references.items():
                    if ref['kind'] in ('ordinary_nfs_swap', 'ordinary_nfs_attach'):
                        binding = ref['binding']
                        if (count == 1 and ref['instance_uuid'] == instance and
                                path == binding['source'] and serial == binding['serial'] and
                                binding['target'] == '/dev/' + (target or '') and device == binding.get('device', 'disk') and
                                ('bus' not in binding or binding['bus'] == bus) and
                                image_format == binding['format']):
                            matches.append(key)
                        continue
                    if ref['kind'] != 'ordinary_bdm':
                        continue
                    binding = ref['binding']
                    if (count == 1 and ref['instance_uuid'] == instance and
                            path == ref['mountpoint'] + '/' + ref['name'] and
                            serial == binding['volume_id'] and
                            binding['device_name'] == '/dev/' + (target or '') and
                            (binding['disk_bus'] is None or binding['disk_bus'] == bus) and
                            (binding['device_type'] or 'disk') == device and
                            image_format == binding['connection_info']['data'].get('format', 'raw')):
                        matches.append(key)
                if len(matches) == 1:
                    self.correlations[observed] = matches[0]

    def __init__(
            self,
            host,
            generation,
            pending_mounts=None,
            owned_mounts=None):
        """Initialise a _HostMountState by inspecting the current compute
        host for mountpoints and the attachments in use on them.

        :param host: A connected libvirt Host object
        :param generation: An integer indicating the generation of this
                           _HostMountState object. This is 0 for the first
                           _HostMountState created, and incremented for each
                           created subsequently. It is used in log messages to
                           aid debugging.
        """
        self.generation = generation
        self.pending_mounts = (pending_mounts if pending_mounts is not None
                               else {})
        self.owned_mounts = owned_mounts if owned_mounts is not None else {}
        self.mountpoints = collections.defaultdict(self._MountPoint)
        self.mountpoints.update(self.owned_mounts)
        for point in self.mountpoints.values():
            # Rebuild current inventory; old observations confer no ownership.
            point.observations.clear()
            point.correlations.clear()

        # Iterate over all guests on the connected libvirt
        for guest in host.list_guests(only_running=False):
            for disk in guest.get_all_disks():

                # All remote filesystem volumes are files
                if disk.source_type != 'file':
                    continue

                if disk.source_path is None:
                    # Missing parsed path alone is not proof of an empty
                    # tray: this config parser also loses the device kind.
                    # Classify and check resources in the original XML.
                    from nova.virt.libvirt import ordinary_cdrom
                    ordinary_cdrom.require_empty(guest, disk.target_dev)
                    continue

                # NOTE(mdbooth): We're assuming that the mountpoint is our
                # immediate parent, which is currently true for all
                # volume drivers. We deliberately don't do anything clever
                # here, because we don't want to, e.g.:
                # * Add mountpoints for non-volume disks
                # * Get it wrong when a non-running domain references a
                #   volume which isn't mounted because the host just rebooted.
                # and this is good enough. We could probably do better here
                # with more thought.

                mountpoint = os.path.dirname(disk.source_path)
                if not os.path.ismount(mountpoint):
                    continue

                name = os.path.basename(disk.source_path)
                mount = self.mountpoints[mountpoint]
                mount.observe_disk(guest.uuid, disk)

                LOG.debug('Discovered volume %(vol)s in use for existing '
                          'mountpoint %(mountpoint)s',
                          {'vol': name, 'mountpoint': mountpoint})

    @contextlib.contextmanager
    def _get_locked(self, mountpoint):
        """Get a locked mountpoint object

        :param mountpoint: The path of the mountpoint whose object we should
                           return.
        :rtype: _HostMountState._MountPoint
        """
        # This dance is because we delete locks. We need to be sure that the
        # lock we hold does not belong to an object which has been deleted.
        # We do this by checking that mountpoint still refers to this object
        # when we hold the lock. This is safe because:
        # * we only delete an object from mountpounts whilst holding its lock
        # * mountpoints is a defaultdict which will atomically create a new
        #   object on access
        while True:
            mount = self.mountpoints[mountpoint]
            with mount.lock:
                if self.mountpoints[mountpoint] is mount:
                    yield mount
                    break

    def mount(self, fstype, export, vol_name, mountpoint, instance, options,
              mutation_scope=None):
        """Ensure a mountpoint is available for an attachment, mounting it
        if necessary.

        If this is the first attachment on this mountpoint, we will mount it
        with:

          mount -t <fstype> <options> <export> <mountpoint>

        :param fstype: The filesystem type to be passed to mount command.
        :param export: The type-specific identifier of the filesystem to be
                       mounted. e.g. for nfs 'host.example.com:/mountpoint'.
        :param vol_name: The name of the volume on the remote filesystem.
        :param mountpoint: The directory where the filesystem will be
                           mounted on the local compute host.
        :param instance: The instance the volume will be attached to.
        :param options: An arbitrary list of additional arguments to be
                        passed to the mount command immediate before export
                        and mountpoint.
        """

        # NOTE(mdbooth): mount() may currently be called multiple times for a
        # single attachment. Any operation which calls
        # LibvirtDriver._hard_reboot will re-attach volumes which are probably
        # already attached, resulting in multiple mount calls.

        if mutation_scope is not None and mutation_scope.intent.get('version') == 2:
            share_mount.check(mutation_scope, 'mount', instance, vol_name,
                              mountpoint, fstype, export)
            return self._ceph_owned(mountpoint, mutation_scope)
        LOG.debug('_HostMountState.mount(fstype=%(fstype)s, '
                  'export=%(export)s, vol_name=%(vol_name)s, %(mountpoint)s, '
                  'options=%(options)s) generation %(gen)s',
                  {'fstype': fstype, 'export': export, 'vol_name': vol_name,
                   'mountpoint': mountpoint, 'options': options,
                   'gen': self.generation}, instance=instance)
        with self._get_locked(mountpoint) as mount:
            self._require_settled(mountpoint)
            if mutation_scope is not None:
                return self._mount_owned(mount, fstype, export, vol_name,
                    mountpoint, instance, options, mutation_scope)
            if os.path.ismount(mountpoint):
                LOG.debug(('Mounting %(mountpoint)s generation %(gen)s, '
                           'mountpoint already mounted'),
                          {'mountpoint': mountpoint, 'gen': self.generation},
                          instance=instance)
            else:
                LOG.debug('Mounting %(mountpoint)s generation %(gen)s',
                          {'mountpoint': mountpoint, 'gen': self.generation},
                          instance=instance)

                fileutils.ensure_tree(mountpoint)

                try:
                    nova.privsep.fs.mount(fstype, export, mountpoint, options)
                except processutils.ProcessExecutionError:
                    # Check to see if mountpoint is mounted despite the error
                    # eg it was already mounted
                    if os.path.ismount(mountpoint):
                        # We're not going to raise the exception because we're
                        # in the desired state anyway. However, this is still
                        # unusual so we'll log it.
                        LOG.exception(
                            'Error mounting %(fstypes export %(export)s on '
                            '%(mountpoint)s. Continuing because mountpount is '
                            'mounted despite this.',
                            {'fstype': fstype, 'export': export,
                             'mountpoint': mountpoint}, instance=instance)
                    else:
                        # If the mount failed there's no reason for us to keep
                        # a record of it. It will be created again if the
                        # caller retries.

                        # Delete while holding lock
                        del self.mountpoints[mountpoint]

                        raise

            mount.add_attachment(vol_name, instance.uuid)

        LOG.debug('_HostMountState.mount() for %(mountpoint)s '
                  'generation %(gen)s completed successfully',
                  {'mountpoint': mountpoint, 'gen': self.generation},
                  instance=instance)

    def umount(self, vol_name, mountpoint, instance, mutation_scope=None, connection_info=None):
        """Mark an attachment as no longer in use, and unmount its mountpoint
        if necessary.

        :param vol_name: The name of the volume on the remote filesystem.
        :param mountpoint: The directory where the filesystem is be
                           mounted on the local compute host.
        :param instance: The instance the volume was attached to.
        :returns: True if the mountpoint is still in used by another instance
        """
        if (mutation_scope is not None and connection_info is None and
                mutation_scope.intent.get('version') == 2):
            share_mount.check(mutation_scope, 'umount', instance, vol_name, mountpoint)
            return self._ceph_owned(mountpoint, mutation_scope)
        LOG.debug('_HostMountState.umount(vol_name=%(vol_name)s, '
                  'mountpoint=%(mountpoint)s) generation %(gen)s',
                  {'vol_name': vol_name, 'mountpoint': mountpoint,
                   'gen': self.generation}, instance=instance)
        with self._get_locked(mountpoint) as mount:
            self._require_settled(mountpoint)
            if mutation_scope is not None:
                if connection_info is not None:
                    return self._umount_bdm_owned(mount, vol_name, mountpoint, instance,
                                                  mutation_scope, connection_info)
                return self._umount_owned(
                    mount, vol_name, mountpoint, instance, mutation_scope)
            try:
                mount.remove_attachment(vol_name, instance.uuid)
            except KeyError:
                LOG.warning("Request to remove attachment (%(vol_name)s from "
                            "%(mountpoint)s, but we don't think it's in use.",
                            {'vol_name': vol_name, 'mountpoint': mountpoint},
                            instance=instance)

            if not mount.in_use():
                mounted = os.path.ismount(mountpoint)

                if mounted:
                    mounted = self._real_umount(mountpoint)

                # Delete our record entirely if it's unmounted
                if not mounted:
                    del self.mountpoints[mountpoint]
                    self.owned_mounts.pop(mountpoint, None)

            LOG.debug('_HostMountState.umount() for %(mountpoint)s '
                      'generation %(gen)s completed successfully',
                      {'mountpoint': mountpoint, 'gen': self.generation},
                      instance=instance)

            return mount.in_use()

    def _require_settled(self, mountpoint):
        if mountpoint in self.pending_mounts:
            raise exception.DeviceMutationConflict()

    def prepare_ceph_absent(self, base):
        share_mount.validate(base)
        if base['version'] != 1 or base['action'] != 'umount' or base['fstype'] != 'ceph':
            common.conflict()
        current = ceph_mount_observation.epoch()
        if ceph_mount_observation.capture(base['mountpoint']) is not None:
            common.conflict()
        with self._get_locked(base['mountpoint']) as point:
            self._require_settled(base['mountpoint'])
            point.require_prior_boot(base, current)
            key = point.require_reference(base)
            prior = copy.deepcopy(point.ceph_bindings[key])
        return share_mount.prior_boot_absent(base, prior, current)

    def _ceph_absent(self, path, scope):
        intent = scope.intent
        current = ceph_mount_observation.epoch()
        if (current != intent['ceph']['current'] or
                ceph_mount_observation.capture(path) is not None):
            common.conflict()
        pending = pending_scope(scope, intent)
        with self._get_locked(path) as point:
            self._require_settled(path)
            point.require_prior_boot(intent, current)
            key = point.require_reference(intent)
            if point.ceph_bindings[key] != intent['ceph']['prior_mount']:
                common.conflict()
            self.retain_pending(path, pending)
            self.owned_mounts[path] = point
        try:
            scope.check_native()
            if (ceph_mount_observation.epoch() != current or
                    ceph_mount_observation.capture(path) is not None):
                common.conflict()
            return share_mount.result(intent, 'unmounted', None)
        except BaseException:
            scope.mark_incomplete()
            raise

    def _ceph_needed(self, scope, key):
        from nova.privsep import ceph_mount
        intent = scope.intent
        share_mount.validate(intent)
        if intent['version'] != 2 or intent['ceph']['mode'] != 'needed':
            common.conflict()
        path, pending = intent['mountpoint'], pending_scope(scope, intent)
        current = ceph_mount_observation.epoch()
        context = intent['ceph']['directory']['context']
        if (current != {field: context[field] for field in ('boot_id', 'namespace')} or
                ceph_mount_observation.capture(path) is not None):
            common.conflict()
        with self._get_locked(path) as point:
            self._require_settled(path)
            point.require_prior_boot(intent, current)
            self.retain_pending(path, pending)
            point.add_reference(intent)
            self.owned_mounts[path] = point
        try:
            current = scope.native_call(ceph_mount.mount_owned, intent,
                scope.grant['token_id'], scope.grant['id'], key)
            basic = share_mount.expected_mount(intent)
            result = share_mount.result(intent, 'mounted', basic, current)
            with self._get_locked(path) as current_point:
                if current_point is not point or pending not in self.pending_mounts.get(path, []):
                    common.conflict()
                point.require_reference(intent)
                point.identity = copy.deepcopy(basic)
                point.ceph_mount = copy.deepcopy(current)
            return result
        except BaseException:
            scope.mark_incomplete()
            raise exception.DeviceMutationConflict() from None
        finally:
            key = None

    def _ceph_owned(self, path, scope):
        """V2 bookkeeping under point lock; all observation/effects outside."""
        intent = scope.intent
        share_mount.validate(intent)
        if intent['ceph']['mode'] == 'prior_boot_absent':
            return self._ceph_absent(path, scope)
        pending = pending_scope(scope, intent)
        before = ceph_mount_observation.revalidate_binding(path, intent['ceph']['mount'])
        basic = share_mount.expected_mount(intent)
        with self._get_locked(path) as point:
            self._require_settled(path)
            if ((point.identity is not None and point.identity != basic) or
                    (point.ceph_mount is not None and not ceph_mount_state.same_resource(point.ceph_mount, before))):
                common.conflict()
            if intent['action'] == 'umount':
                point.require_reference(intent)
            else:
                point.add_reference(intent)
            self.retain_pending(path, pending)
            point.identity = copy.deepcopy(basic)
            point.ceph_mount = copy.deepcopy(before)
            self.owned_mounts[path] = point
            remove = intent['action'] == 'umount' and not point.other_users(intent)
        try:
            # Pending membership now excludes every later local consumer.
            # No point lock crosses the native worker or any owner callback.
            with scope.worker():
                current = ceph_mount_observation.revalidate_binding(path, before)
                if remove:
                    from nova.privsep import ceph_mount
                    if ceph_mount.umount_owned(intent) != dict(outcome='unmounted'):
                        common.conflict()
                    scope.check_native()
                    if ceph_mount_observation.capture(path) is not None:
                        common.conflict()
                    return share_mount.result(intent, 'unmounted', None, ceph_mount=None)
                scope.check_native()
                return share_mount.result(intent,
                    'mounted' if intent['action'] == 'mount' else 'retained',
                    basic, ceph_mount=current)
        except BaseException:
            scope.mark_incomplete()
            raise

    def retain_pending(self, mountpoint, value):
        validate_pending(value)
        if value['reference']['mountpoint'] != mountpoint:
            common.conflict()
        values = self.pending_mounts.setdefault(mountpoint, [])
        if any(old['grant']['id'] == value['grant']['id'] and old != value for old in values):
            common.conflict()
        if value not in values:
            values.append(copy.deepcopy(value))

    def _mount_owned(self, mount, fstype, export, vol_name, mountpoint,
                     instance, options, scope):
        intent = share_mount.check(scope, 'mount', instance, vol_name,
                                   mountpoint, fstype, export)
        before = read_mount(mountpoint)
        if before is not None and (
            not share_mount.matches_mount(
                intent, before) or (
                mount.identity is not None and before != mount.identity)):
            raise exception.DeviceMutationConflict()
        if before is None and intent['fstype'] == 'ceph' and intent['version'] == 1:
            # Historical/public-only v1 carries no needed credential authority.
            # Existing mounted retention remains key-free; never upgrade rows.
            raise exception.DeviceMutationUnsupported()
        self.retain_pending(mountpoint, pending_scope(scope, intent))
        mount.add_reference(intent)
        self.owned_mounts[mountpoint] = mount
        if before is None:
            # Save the exact affected resource before the first possible send.
            try:
                with scope.worker():
                    fileutils.ensure_tree(mountpoint)
                    nova.privsep.fs.mount(fstype, export, mountpoint, options)
                    scope.check_native()
                    before = read_mount(mountpoint)
                    if not share_mount.matches_mount(intent, before):
                        raise exception.DeviceMutationConflict()
            except BaseException:
                scope.mark_incomplete()
                raise
        mount.identity = copy.deepcopy(before)
        mount.add_reference(intent)
        self.owned_mounts[mountpoint] = mount
        return share_mount.result(intent, 'mounted', before)

    def _umount_owned(self, mount, vol_name, mountpoint, instance, scope):
        intent = share_mount.check(scope, 'umount', instance, vol_name,
                                   mountpoint)
        before = read_mount(mountpoint)
        if (not share_mount.matches_mount(intent, before) or
                (mount.identity is not None and before != mount.identity)):
            raise exception.DeviceMutationConflict()
        return self._release_owned(mount, mountpoint, intent, scope, before,
            lambda outcome, current: share_mount.result(intent, outcome, current))

    def _umount_bdm_owned(self, mount, vol_name, mountpoint, instance, scope, connection_info):
        scope.require_removal()
        value = scope.nfs_mount
        ordinary.nfs_removal(scope.snapshot, value)
        intent = value['reference']
        if (connection_info != intent['binding']['connection_info'] or
                instance.uuid != intent['instance_uuid'] or instance.host != intent['host'] or
                vol_name != reference_name(intent) or mountpoint != intent['mountpoint']):
            raise exception.DeviceMutationConflict()
        before = read_mount(mountpoint)
        if before != value['mount_before'] or mount.identity != before:
            raise exception.DeviceMutationConflict()
        def result(outcome, current):
            result = dict(outcome=outcome, mount=current, instance_uuid=instance.uuid,
                bdm_uuid=intent['binding']['uuid'],
                resource={key: intent[key] for key in ('host', 'mountpoint')})
            ordinary.nfs_removal_result(value, result)
            scope.record_nfs_removal(result)
            return result
        return self._release_owned(mount, mountpoint, intent, scope, before, result)

    def _release_owned(self, mount, mountpoint, intent, scope, before, result):
        mount.require_reference(intent)
        self.retain_pending(mountpoint, pending_scope(scope, intent))
        if mount.other_users(intent):
            return result('retained', before)
        try:
            with scope.worker():
                nova.privsep.fs.umount_once(mountpoint)
                scope.check_native()
                if read_mount(mountpoint) is not None:
                    raise exception.DeviceMutationConflict()
        except BaseException:
            # A local return/timeout is not remote settlement. Retain both the
            # reference and exclusion, across subsequent host generations.
            scope.mark_incomplete()
            raise
        # Directory removal adds no useful effect and is unsafe on uncertainty.
        return result('unmounted', None)

    def acknowledge(self, record, grant, output):
        value = pending_record(record, grant)
        intent = value['reference']
        phase = grant['phase']
        receipt = record['phase_results'].get(phase)
        if (common.output(record, phase) != output or receipt['grant'] != grant or
                receipt['dispatch_revision'] != grant['revision'] or
                receipt['owner_generation'] != grant['owner_generation']):
            common.conflict()
        if phase == 'compute_volume_detach':
            from nova.compute import storage_contract
            storage_contract.validate_result(record, phase, output)
            result = output['ordinary_nfs_mount']
        else:
            validate_reference_result(intent, output)
            result = output
        path = intent['mountpoint']
        prior_absent = intent.get('version') == 2 and intent['ceph']['mode'] == 'prior_boot_absent'
        if prior_absent:
            current = ceph_mount_observation.epoch()
            if current != intent['ceph']['current']:
                common.conflict()
        if intent.get('version') == 2:
            if result['mount'] is None:
                if ceph_mount_observation.capture(path) is not None:
                    common.conflict()
            else:
                ceph_mount_observation.revalidate_binding(path, result['ceph_mount'])
                current = ceph_mount_observation.epoch()
                raw = result['ceph_mount']['witness']
                if current != dict(boot_id=raw['boot_id'], namespace=raw['namespace']):
                    common.conflict()
        with self._get_locked(path) as point:
            # All validation precedes accounting changes. No native/SQL/RPC.
            values = self.pending_mounts.get(path, [])
            if value not in values:
                common.conflict()
            key = point.require_reference(intent)
            remaining = [old for old in values if old != value]
            if result['mount'] is not None and point.identity != result['mount']:
                common.conflict()
            if (intent.get('version') == 2 and result['mount'] is not None and
                    (point.ceph_mount is None or not ceph_mount_state.same(
                        point.ceph_mount, result['ceph_mount']))):
                common.conflict()
            if intent.get('version') == 2 and intent['action'] == 'mount':
                point.ceph_bindings[key] = copy.deepcopy(result['ceph_mount'])
            same_reference_pending = any(reference_key(runtime_reference(old['reference'])) == key for old in remaining)
            if intent['action'] == 'umount':
                if prior_absent:
                    if remaining or point.ceph_bindings[key] != intent['ceph']['prior_mount']:
                        common.conflict()
                    point.require_prior_boot(intent, current)
                if result['outcome'] == 'unmounted' and point.other_users(intent) and not prior_absent:
                    common.conflict()
                if not same_reference_pending:
                    point.remove_reference(intent)
            if remaining:
                self.pending_mounts[path] = remaining
            else:
                del self.pending_mounts[path]
            if not point.in_use() and not remaining:
                del self.mountpoints[path]
                self.owned_mounts.pop(path, None)

    def _real_umount(self, mountpoint):
        # Unmount and delete a mountpoint.
        # Return mount state after umount (i.e. True means still mounted)
        LOG.debug('Unmounting %(mountpoint)s generation %(gen)s',
                  {'mountpoint': mountpoint, 'gen': self.generation})

        try:
            nova.privsep.fs.umount(mountpoint)
        except processutils.ProcessExecutionError as ex:
            LOG.error("Couldn't unmount %(mountpoint)s: %(reason)s",
                      {'mountpoint': mountpoint, 'reason': str(ex)})

        if not os.path.ismount(mountpoint):
            nova.privsep.path.rmdir(mountpoint)
            return False

        return True


__manager__ = _HostMountStateManager()


def get_manager():
    """Return the _HostMountStateManager singleton.

    :rtype: _HostMountStateManager
    """
    return __manager__


def mount(fstype, export, vol_name, mountpoint, instance, options=None,
          mutation_scope=None):
    """A convenience wrapper around _HostMountState.mount(), called via the
    _HostMountStateManager singleton.
    """
    from nova.compute import lun_startup
    # Restore takes this gate before draining use_count. Admission must follow
    # the same order; scoped lifecycle/removal callers already hold the gate.
    with (lun_startup.mount_gate(instance.host) if mutation_scope is None else
            contextlib.nullcontext()):
        if mutation_scope is None:
            __manager__.refresh_reservations(instance.host, mountpoint)
        with __manager__.get_state() as mount_state:
            kwargs = ({'mutation_scope': mutation_scope}
                      if mutation_scope is not None else {})
            return mount_state.mount(
                fstype, export, vol_name, mountpoint, instance, options, **kwargs)


def umount(vol_name, mountpoint, instance, mutation_scope=None, connection_info=None):
    """A convenience wrapper around _HostMountState.umount(), called via the
    _HostMountStateManager singleton.
    """
    from nova.compute import lun_startup
    with (lun_startup.mount_gate(instance.host) if mutation_scope is None else
            contextlib.nullcontext()):
        if mutation_scope is None:
            __manager__.refresh_reservations(instance.host, mountpoint)
        with __manager__.get_state() as mount_state:
            kwargs = ({'mutation_scope': mutation_scope}
                      if mutation_scope is not None else {})
            if connection_info is not None:
                kwargs['connection_info'] = connection_info
            return mount_state.umount(vol_name, mountpoint, instance, **kwargs)


def read_mount(mountpoint):
    ("Read exact kernel mount identity; "
     "duplicate/overlaid targets fail closed.")

    def decode(value):
        return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), value)
    matches = []
    with open('/proc/self/mountinfo') as stream:
        for line in stream:
            left, right = line.rstrip().split(' - ', 1)
            fields, fs = left.split(), right.split()
            if decode(fields[4]) == mountpoint:
                matches.append(dict(mountpoint=mountpoint, fstype=fs[0],
                                    export=decode(fs[1])))
    if len(matches) > 1:
        raise exception.DeviceMutationConflict()
    return matches[0] if matches else None


def validate_reference(intent):
    if intent.get('kind') == 'ordinary_nfs_attach':
        from nova.compute import ordinary_nfs_attach
        return ordinary_nfs_attach.reference(intent)
    if intent.get('kind') == 'ordinary_nfs_swap':
        from nova.compute import ordinary_nfs_swap
        return ordinary_nfs_swap.reference(intent)
    if intent.get('resource_kind') == 'ordinary_nfs_bdm':
        ordinary.nfs_mount(intent, allow_umount=True)
    else:
        share_mount.validate(intent)


def validate_reference_result(intent, result):
    if intent.get('resource_kind') == 'ordinary_nfs_bdm':
        ordinary.nfs_mount_result(intent, result)
    else:
        share_mount.validate_result(intent, result)


def reference_name(intent):
    validate_reference(intent)
    if intent.get('resource_kind') == 'ordinary_nfs_bdm':
        return intent['connection_info']['data']['name']
    return intent['share_id']


def reference_key(value):
    return value['kind'], value['id'], value['instance_uuid']


def runtime_reference(intent):
    """No raw-name identity: only validated protected lifecycle consumers."""
    validate_reference(intent)
    if intent.get('kind') in ('ordinary_nfs_swap', 'ordinary_nfs_attach'):
        return dict(kind=intent['kind'], id=intent['bdm_uuid'], instance_uuid=intent['instance_uuid'],
            host=intent['host'], mountpoint=os.path.dirname(intent['source']),
            name=os.path.basename(intent['source']), fstype='nfs', export=intent['export'],
            binding=copy.deepcopy(intent))
    ordinary_bdm = intent.get('resource_kind') == 'ordinary_nfs_bdm'
    if ordinary_bdm:
        original = intent['binding']
        binding = {key: original[key] for key in ('uuid', 'instance_uuid', 'volume_id',
            'attachment_id', 'device_name', 'disk_bus', 'device_type')}
        binding['connection_info'] = copy.deepcopy(intent['connection_info'])
        kind, identifier = 'ordinary_bdm', original['uuid']
        fstype, export = 'nfs', intent['connection_info']['data']['export']
    else:
        binding = {key: intent['mapping_before'][key] for key in ('uuid', 'instance_uuid',
            'share_id', 'share_proto', 'export_location')}
        kind, identifier = 'share', intent['mapping_uuid']
        fstype, export = intent['fstype'], intent['export']
    return dict(kind=kind, id=identifier, instance_uuid=intent['instance_uuid'],
        host=intent['host'], mountpoint=intent['mountpoint'], name=reference_name(intent),
        fstype=fstype, export=export, binding=binding)


def pending_reference(value):
    if value['version'] == 3:
        return value['selected_attach']
    return value['selected_swap'] if value['version'] == 2 else value['reference']


def validate_pending(value):
    selected = value.get('version') in (2, 3)
    field = 'selected_attach' if value.get('version') == 3 else 'selected_swap'
    common.exact(value, ('version', 'reference', 'grant') + ((field,) if selected else ()))
    ref, grant = value['reference'], value['grant']
    validate_reference(ref)
    common.exact(grant, ('id', 'token_id', 'phase', 'seal_hash', 'revision', 'owner_generation'))
    common.uuid(grant['id'])
    common.uuid(grant['token_id'])
    if (type(value['version']) is not int or value['version'] not in (1, 2, 3) or
            type(grant['revision']) is not int or grant['revision'] < 1 or
            type(grant['owner_generation']) is not int or grant['owner_generation'] < 0 or
            not isinstance(grant['seal_hash'], str) or not re.fullmatch('[0-9a-f]{64}', grant['seal_hash'])):
        common.conflict()
    if ref.get('resource_kind') == 'ordinary_nfs_bdm':
        expected = 'ordinary_mount:' + ref['binding']['uuid'] if ref['action'] == 'mount' else 'compute_volume_detach'
        if ref['operation_id'] != grant['token_id']:
            common.conflict()
    else:
        expected = 'mount:' + ref['mapping_uuid']
    if grant['phase'] != expected:
        common.conflict()
    if selected:
        from nova.compute import ordinary_nfs_attach, ordinary_nfs_swap
        validator = ordinary_nfs_attach if value['version'] == 3 else ordinary_nfs_swap
        validator.detach_reference(ref, value[field])
        if expected != 'compute_volume_detach':
            common.conflict()


def pending_record(record, grant):
    phase = grant['phase']
    state = record['phases'].get(phase)
    if (state is None or state['state'] not in ('DISPATCHED', 'UNKNOWN', 'CONFIRMED') or
            state['grant'] != grant or state['hash'] != grant['seal_hash'] or
            state['hash'] != common.digest(state['intent']) or grant['token_id'] != record['id'] or
            grant['owner_generation'] != record['owner_generation'] or
            grant['revision'] > record['revision']):
        common.conflict()
    arguments = state['intent']['arguments']
    if phase == 'compute_volume_detach':
        from nova.compute import storage_contract
        storage_contract.validate_intent(record, phase, arguments)
        ordinary.nfs_removal(record, arguments['ordinary_nfs_mount'])
        ref = arguments['ordinary_nfs_mount']['reference']
    else:
        ref = arguments
    value = dict(version=1, reference=copy.deepcopy(ref), grant=copy.deepcopy(grant))
    if phase == 'compute_volume_detach' and arguments['ordinary_nfs_mount']['version'] in (2, 3):
        wrapped = arguments['ordinary_nfs_mount']
        field = 'selected_attach' if wrapped['version'] == 3 else 'selected_swap'
        value.update(version=wrapped['version'])
        value[field] = copy.deepcopy(wrapped[field])
    validate_pending(value)
    if ref['host'] != record['admitted_host'] or ref['instance_uuid'] != record['instance_uuid']:
        common.conflict()
    return value


def pending_scope(scope, intent):
    scope.check_native()
    record = scope.session.record if hasattr(scope, 'session') else scope.snapshot
    value = pending_record(record, scope.grant)
    if value['reference'] != intent:
        common.conflict()
    return value


def settle(scope, record, output):
    """Fixed owner-thread accounting after durable acknowledgement, no effect."""
    from eventlet import patcher
    scope.require_settled()
    if getattr(scope, '_owner_thread', None) != patcher.original('_thread').get_ident():
        common.conflict()
    selected = getattr(scope, '_nfs_swap_detach', None)
    if selected is not None:
        return selected.acknowledge(record, output)
    with get_manager().get_state() as state:
        state.acknowledge(record, scope.grant, output)
