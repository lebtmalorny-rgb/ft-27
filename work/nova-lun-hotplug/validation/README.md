# Local validation environment

This runner is for scoped unit tests on macOS, not for deployment or hardware qualification.

Python: CPython 3.11.15 arm64. Existing OpenStack Python dependencies were reused read-only from the local Nova checkpoint test environment; compiled extensions were replaced with compatible cached macOS wheels. No package in the original environment was edited. The resulting dependency set is not a clean Epoxy constraints installation. PyPI DNS was unavailable and the Docker socket was denied by the workspace sandbox.

`run-unit.py` makes Linux capabilities importable on macOS, but any actual prctl/capget/capset call raises RuntimeError. It supplies an empty import-only module for the unavailable vendor `storage_client`; VSBD functionality cannot execute through it. These substitutions are outside production code. SQLite, Nova objects, SQLAlchemy, XML generation and the tested Nova logic remain real. Native privsep, Linux host-device discovery, QEMU/libvirt/SAN, VSBD, multi-process database races on production MariaDB, guest hotplug and HA are not qualified by these runs.

Command from this checkout:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python validation/run-unit.py nova.tests.unit.virt.libvirt.test_config nova.tests.unit.objects.test_instance_boot_device
```

Baseline result on 2026-11-10: 240 tests passed. Log: `/Users/dmitry/Desktop/cinder/baseline-tests.log`. Existing pbr/distutils and oslo.concurrency/eventlet deprecation warnings remain visible.

On a Linux test host with all vendor dependencies installed, use the repository's normal tox/stestr environment, without this runner.


Optional fake-libvirt mode: `NOVA_UNIT_SYNC_TPOOL=1` runs eventlet tpool calls synchronously. In this sandbox, even a fake libvirt call otherwise fails because eventlet tries to bind a localhost socket; subsequent calls may hang after its partial initialization. Use this mode only for tests with fake external I/O. It does not verify tpool scheduling, asynchronous libvirt completion or native thread behavior. The original failed single-test diagnostic is retained in the plan workspace as volume-fixture-diagnostic.log.
