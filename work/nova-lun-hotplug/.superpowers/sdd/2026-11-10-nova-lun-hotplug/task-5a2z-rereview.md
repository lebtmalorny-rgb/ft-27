# Task5a2z targeted M1 re-review

Range: `fc9f4b55af5c145e4da0cf6d19e134c27e5bfe7d` to
`3907da947711f514b7fd375f9e8aba90bad868f7`.

**Spec disposition: Approved; M1 closed.**
**Quality disposition: Approved; no new findings in the narrow fix.**

Read the fix brief, completed fix report and complete supplied one-file diff.
The permanent `test_fc_lost_reply_blocks_cleanup_and_replay` now exercises the
existing actual-core fixture with `fibre_channel` and first-command reply loss
(`nova/tests/unit/compute/test_lun_owned_connection.py:205`). The shared helper
at line 187 retains exactly one command, UNKNOWN/needs_reconciliation, sticky
uncertainty, settled workers, retained BDM, no attachment deletion and unchanged
events/commands on duplicate delivery with only one factory invocation.

The iSCSI case at line 208 calls the same helper and still asserts the exact
`[('iscsiadm', '--login')]` command list. The extraction does not weaken its
previous assertions; worker settlement, BDM retention and unchanged command
history are additional checks. Production code and version contracts are
unchanged in this test-only diff.

Accepted root-verified evidence: exactly the new FC connect-loss case and the
three specified existing iSCSI connect/FC disconnect/iSCSI disconnect cases
passed, `Ran 4 tests in 1.585s`, `OK`, `EXIT 0 ELAPSED 2.918`. Established E/F/W
check returned 0, builtin compilation passed, and full fix-range whitespace
check passed. Root verified exact clean HEAD and one-file scope. No suite,
probe, source/index/HEAD change or child agent was used for this re-review;
this ignored report is the only file written.

Reported pbr/distutils, Inspector.from_engine and Eventlet deprecations and
ordinary periodic INFO are not new failures. Explicit macOS native-syscall and
VSBD import-only limitations remain. This M1 closure does not resolve the
separate inconclusive nested FC callback cancellation experiment or provide
Linux/QEMU/SAN/HA acceptance.

Prior Task5a2z source approval remains valid. Later 5b–h/6/7, both default-false
gates, all rollout prerequisites and deployment qualification boundaries remain
as recorded in `task-5a2z-review.md`. Root owns downstream scope release.
