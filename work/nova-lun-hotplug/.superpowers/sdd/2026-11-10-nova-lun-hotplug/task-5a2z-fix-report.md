# Task5a2z M1 — permanent FC connect-loss regression

Completed narrow test-only follow-up to the independently approved closure. Base `fc9f4b55af5c145e4da0cf6d19e134c27e5bfe7d`; local commit `3907da947711f514b7fd375f9e8aba90bad868f7` (`Retain core FC connect reply-loss regression`). Only `nova/tests/unit/compute/test_lun_owned_connection.py` changed:14 insertions,3 deletions. Production code, versions and dependencies are unchanged. Tracked tree is clean. No push/merge or forced SDD tracking.

Added `LunOwnedConnectionTest.test_fc_lost_reply_blocks_cleanup_and_replay`. Shared finite `_connect_lost_reply(protocol)` helper retains the same actual-core fixture and real installed connector bodies for FC/iSCSI with deterministic external peers. Both cases assert exactly one command, connect UNKNOWN, needs_reconciliation, sticky uncertainty, zero outstanding workers, retained BDM, no attachment deletion, unchanged command/event history on duplicate, and one factory call. iSCSI retains its exact login command assertion. This is retention of the passing review probe, not a production bug fix; no artificial failing product RED is claimed.

## Validation

Run directory `/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug`. Bytecode disabled, existing bounded60s runner, no synchronous-tpool substitution. Exactly the specified four protocol/direction loss cases ran:4 passed in1.585s, runner exit0/elapsed2.918s. No broad rerun. Full raw output follows, including exact inner command; outer invocation was `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python .superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5a2z-run.py fix-loss` followed by those four selectors.

```text
COMMAND ['.venv/bin/python', 'validation/run-unit.py', 'nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_fc_lost_reply_blocks_cleanup_and_replay', 'nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_iscsi_lost_reply_blocks_cleanup_and_replay', 'nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_fc_core_disconnect_loss_retains_attachment', 'nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_iscsi_core_disconnect_loss_retains_attachment']
UNIT ONLY: macOS capabilities shim; native syscalls fail closed.
UNIT ONLY: storage_client unavailable; VSBD calls cannot run.
2026-11-13 03:51:49.187 80246 INFO oslo_service.periodic_task [-] Skipping periodic task _heal_instance_info_cache because its interval is negative
test_fc_lost_reply_blocks_cleanup_and_replay (nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_fc_lost_reply_blocks_cleanup_and_replay)
nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_fc_lost_reply_blocks_cleanup_and_replay ... /Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/pbr/packaging.py:32: DeprecationWarning: The distutils package is deprecated and slated for removal in Python 3.12. Use setuptools or check PEP 632 for potential alternatives
  from distutils import log
/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/nova/db/api/migrations/versions/cdeec0c85668_drop_legacy_migrate_version_table.py:32: SADeprecationWarning: The from_engine() method on Inspector is deprecated and will be removed in a future release.  Please use the sqlalchemy.inspect() function on an Engine or Connection in order to acquire an Inspector. (deprecated since: 1.4)
  inspector = reflection.Inspector.from_engine(conn)
/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/oslo_concurrency/lockutils.py:102: DeprecationWarning: Eventlet support is deprecated and will be removed.
  debtcollector.deprecate(
/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/nova/db/main/migrations/versions/1b91788ec3a6_drop_legacy_migrate_version_table.py:32: SADeprecationWarning: The from_engine() method on Inspector is deprecated and will be removed in a future release.  Please use the sqlalchemy.inspect() function on an Engine or Connection in order to acquire an Inspector. (deprecated since: 1.4)
  inspector = reflection.Inspector.from_engine(conn)
ok
test_iscsi_lost_reply_blocks_cleanup_and_replay (nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_iscsi_lost_reply_blocks_cleanup_and_replay)
nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_iscsi_lost_reply_blocks_cleanup_and_replay ... /Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/oslo_concurrency/lockutils.py:102: DeprecationWarning: Eventlet support is deprecated and will be removed.
  debtcollector.deprecate(
ok
test_fc_core_disconnect_loss_retains_attachment (nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_fc_core_disconnect_loss_retains_attachment)
nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_fc_core_disconnect_loss_retains_attachment ... /Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/oslo_concurrency/lockutils.py:102: DeprecationWarning: Eventlet support is deprecated and will be removed.
  debtcollector.deprecate(
ok
test_iscsi_core_disconnect_loss_retains_attachment (nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_iscsi_core_disconnect_loss_retains_attachment)
nova.tests.unit.compute.test_lun_owned_connection.LunOwnedConnectionTest.test_iscsi_core_disconnect_loss_retains_attachment ... /Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/lib/python3.11/site-packages/oslo_concurrency/lockutils.py:102: DeprecationWarning: Eventlet support is deprecated and will be removed.
  debtcollector.deprecate(
ok

----------------------------------------------------------------------
Ran 4 tests in 1.585s

OK

EXIT 0 ELAPSED 2.918
```

## Static checks

Established cached flake8 E/F/W toolchain with unchanged ignore list, affected test file only. Environment: `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH=/Users/dmitry/.cache/uv/archive-v0/b-ozlxJn5cKEUcwSWGElE/lib/python3.11/site-packages`. Builtin compile emitted no bytecode. Full fix-range whitespace checked before and after commit. Exact captured output:

```text
COMMAND ['/Users/dmitry/Desktop/cinder/work/nova-lun-hotplug/.venv/bin/python', '-m', 'flake8', '--isolated', '--select=E,F,W', '--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731', 'nova/tests/unit/compute/test_lun_owned_connection.py']
STYLE_EXIT 0
COMPILE passed nova/tests/unit/compute/test_lun_owned_connection.py
COMMAND git diff --check fc9f4b55af5c145e4da0cf6d19e134c27e5bfe7d
DIFF_EXIT 0
```

## Warnings and scope

Completed output contains pbr/distutils, SQLAlchemy Inspector.from_engine and Eventlet deprecation warnings, plus ordinary periodic-task INFO. The macOS native-syscall fail-closed and VSBD import-only notices remain explicit qualification limits. No real host/cloud/native device or power operation ran. No children or dependency changes. This test does not resolve the separate inconclusive nested FC callback cancellation experiment or qualify Linux/QEMU/SAN/HA. Both feature gates and all deferred5b–h/6/7 boundaries remain as documented in the approved full closure. Root owns targeted M1 confirmation and downstream source release.
