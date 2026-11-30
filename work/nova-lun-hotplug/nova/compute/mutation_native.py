# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Finite native-only controls. Durable authority belongs to each consumer."""
import contextlib

from eventlet import patcher

from nova.compute import device_mutation_contract as contract


class NativeControl:
    def __init__(self):
        self._lock = patcher.original('_thread').allocate_lock()
        self._started = False
        self._settled = False
        self._workers = 0
        self._uncertain = False

    @property
    def uncertain(self):
        with self._lock:
            return self._uncertain

    def _ready(self):
        if self._uncertain:
            contract.conflict()

    def mark_incomplete(self):
        with self._lock:
            self._uncertain = True

    def check_native(self):
        """Local grant state; safe from an explicitly registered worker."""
        with self._lock:
            self._ready()
            if not self._started or self._settled or not self._workers:
                contract.conflict()

    def native_call(self, function, *args, **kwargs):
        # No repository/OVO/RPC here. Results return through worker joins to
        # the owner context before checkpoint, authority or confirmation RPC.
        with self.worker():
            result = function(*args, **kwargs)
            self.check_native()
            return result

    def _run_native_helper(self, helper):
        # Helper and its subcalls can yield freely. Neither lock is retained.
        try:
            result = helper()
        except BaseException:
            self.mark_incomplete()
            raise
        else:
            with self._lock:
                self._settled = True
            return result
        finally:
            with self._lock:
                self._workers -= 1

    @contextlib.contextmanager
    def worker(self):
        # Register before launching a subcall; explicitly pass this same scope
        # to the worker. Never infer scope through thread/context globals.
        with self._lock:
            self._ready()
            if not self._started or self._settled:
                contract.conflict()
            self._workers += 1
        try:
            yield self
        except BaseException:
            self.mark_incomplete()
            raise
        finally:
            with self._lock:
                self._workers -= 1

    def require_settled(self):
        with self._lock:
            self._ready()
            if not self._settled or self._workers:
                self._uncertain = True
                contract.conflict()
