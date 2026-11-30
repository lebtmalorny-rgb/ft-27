# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Read-only cache preparation and invocation-local O_DIRECT probe handles."""
import copy
import mmap
import os
import stat

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova.compute import lifecycle_cache as contract
import nova.conf
from nova import exception

CONF = nova.conf.CONF


def file_id(value):
    return dict(dev=value.st_dev, ino=value.st_ino)


def direct_open(name, root_fd):
    return os.open(name, os.O_WRONLY | os.O_NOFOLLOW | os.O_DIRECT,
                   dir_fd=root_fd)


def direct_write(fd, buffer):
    return os.write(fd, buffer)


class Preparation:
    def __init__(self, driver, session, original=None):
        self.session = session
        self.captured = driver._disk_cachemode
        self.policy = copy.deepcopy(driver.disk_cachemodes)
        self.original = (etree.fromstring(original.encode())
                         if original is not None else None)
        self.slots = []
        self.probe = None
        self.root_fd = self.create_fd = self.direct_fd = self.buffer = None

    def select(self, driver, name, frontend):
        driver._set_cache_mode(frontend)
        if frontend.driver_cache is not None:
            return
        # Only the default passed to local-image libvirt_info is unresolved.
        # Backend defaults and explicit/shareable policy were applied above.
        if self.captured is not None:
            frontend.driver_cache = self.captured
        elif self.original is not None:
            current = frontend.format_dom()
            candidates = [disk for disk in self.original.findall('./devices/disk')
                if disk.find('target').get('dev') == frontend.target_dev and
                disk.get('type') == frontend.source_type and
                etree.tostring(disk.find('source'), method='c14n') ==
                etree.tostring(current.find('source'), method='c14n') and
                disk.find('driver') is not None and
                disk.find('driver').get('type') == frontend.driver_format]
            if len(candidates) > 1:
                common.conflict()
            if candidates and candidates[0].find('driver').get('cache') in (
                    'none', 'writeback'):
                frontend.driver_cache = candidates[0].find('driver').get('cache')
        if frontend.driver_cache is None:
            frontend.driver_cache = 'none'
            root = frontend.format_dom()
            self.slots.append(dict(name=name, target=frontend.target_dev,
                source_sha256=common.digest(etree.tostring(root.find('source'),
                    method='c14n').decode()), io=root.find('driver').get('io')))
        driver._set_cache_mode(frontend)

    def plan(self):
        if self.slots:
            root = os.path.abspath(CONF.instances_path)
            observed = os.lstat(root)
            if not stat.S_ISDIR(observed.st_mode):
                common.conflict()
            self.probe = dict(version=1, operation_id=self.session.record['id'],
                owner=copy.deepcopy(self.session.owner), root=root,
                root_id=file_id(observed), name=contract.filename(
                    self.session.record, self.session.owner), alignment=4096,
                unsupported=contract.UNSUPPORTED)
        return dict(version=1, captured=self.captured, policy=self.policy,
                    slots=copy.deepcopy(self.slots), probe=self.probe)

    def current(self, driver):
        if (driver._disk_cachemode != self.captured or
                driver.disk_cachemodes != self.policy):
            common.conflict()

    def _root(self, scope):
        observed = scope.native_call(os.fstat, self.root_fd)
        current = scope.native_call(os.lstat, self.probe['root'])
        if (not stat.S_ISDIR(observed.st_mode) or
                not stat.S_ISDIR(current.st_mode) or
                file_id(observed) != self.probe['root_id'] or
                file_id(current) != self.probe['root_id']):
            common.conflict()

    def _file(self, scope, fd):
        self._root(scope)
        observed = scope.native_call(os.fstat, fd)
        current = scope.native_call(os.stat, self.probe['name'],
            dir_fd=self.root_fd, follow_symlinks=False)
        if (not stat.S_ISREG(observed.st_mode) or
                not stat.S_ISREG(current.st_mode) or
                file_id(observed) != file_id(current)):
            common.conflict()
        return file_id(observed)

    def execute(self, scope):
        scope.check_native()
        if scope.session is not self.session or scope.intent != self.probe:
            common.conflict()
        phase = scope.grant['phase']
        if phase == 'guest_cache_create':
            self.root_fd = scope.native_call(os.open, self.probe['root'],
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self._root(scope)
            self.create_fd = scope.native_call(os.open, self.probe['name'],
                os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600,
                dir_fd=self.root_fd)
            selected = self._file(scope, self.create_fd)
            return dict(file=selected, root_id=self.probe['root_id'],
                        name=self.probe['name'])
        created = common.output(self.session.record, 'guest_cache_create')['file']
        if phase == 'guest_cache_write':
            if self._file(scope, self.create_fd) != created:
                common.conflict()

            def once():
                # Only a settled, explicitly classified direct-I/O rejection
                # chooses fallback. All other errors poison the invocation.
                try:
                    self.direct_fd = direct_open(self.probe['name'], self.root_fd)
                except OSError as exc:
                    if exc.errno not in self.probe['unsupported']:
                        raise
                    return dict(file=created, supported=False, stage='open',
                                errno=exc.errno, written=None)
                if self._file(scope, self.direct_fd) != created:
                    common.conflict()
                self.buffer = mmap.mmap(-1, self.probe['alignment'])
                self.buffer.write(b'x' * self.probe['alignment'])
                try:
                    written = direct_write(self.direct_fd, self.buffer)
                except OSError as exc:
                    if exc.errno not in self.probe['unsupported']:
                        raise
                    return dict(file=created, supported=False, stage='write',
                                errno=exc.errno, written=None)
                if written != self.probe['alignment']:
                    common.conflict()
                return dict(file=created, supported=True, stage='write',
                            errno=None, written=written)
            return scope.native_call(once)
        common.output(self.session.record, 'guest_cache_write')
        if phase == 'guest_cache_close':
            self._root(scope)
            for attribute in ('direct_fd', 'create_fd'):
                fd = getattr(self, attribute)
                if fd is not None:
                    if self._file(scope, fd) != created:
                        common.conflict()
                    scope.native_call(os.close, fd)
                    setattr(self, attribute, None)
            if self.buffer is not None:
                scope.native_call(self.buffer.close)
                self.buffer = None
            return dict(file=created, closed=True)
        if phase != 'guest_cache_unlink':
            common.conflict()
        common.output(self.session.record, 'guest_cache_close')
        self._root(scope)
        current = scope.native_call(os.stat, self.probe['name'],
            dir_fd=self.root_fd, follow_symlinks=False)
        if not stat.S_ISREG(current.st_mode) or file_id(current) != created:
            common.conflict()
        scope.native_call(os.unlink, self.probe['name'], dir_fd=self.root_fd)
        scope.native_call(os.close, self.root_fd)
        self.root_fd = None
        return dict(file=created, removed=True)
