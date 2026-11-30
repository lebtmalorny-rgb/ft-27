### Spec Compliance

- ✅ Spec compliant for the task-scoped client contract. Standard POST/DELETE with fixed LUN/scsi/false schema and optional validated device are implemented at `tools/lun-hotplug-client/nova_lun_hotplug/client.py:215-251`; UUID normalization, pre-request printed key, and operation-based wait are wired at `tools/lun-hotplug-client/nova_lun_hotplug/cli.py:93-140`. Discovery requires advertised 2.108 without downgrade (`client.py:87-116`), and read-only show issues operation GET (`client.py:253-290`).
- ✅ Packaging, declared dependency, console/module entry points, fork distinction and operator/auth/exit documentation are present (`tools/lun-hotplug-client/pyproject.toml:1-22`, `nova_lun_hotplug/__main__.py:6-9`, `README.md:3-54,111-171`). No server changes or cloud mutation appear in the nine-file diff.
- ⚠️ Cannot verify deployed PVS compatibility, all declared Python/Keystone minimum combinations, or whole-branch/native/lifecycle readiness from this diff. These remain later gates, not claims made by this review. Author-reported 33/33 tests, style and wheel checks were not rerun.

### Strengths

- Mutation retry retains the same request arguments/key and disables Keystone resource redirects, status/connect retries and reauthentication (`client.py:118-155`); byte/key identity is tested through real Keystone request construction (`tests/test_client.py:147-164`).
- Acceptance is distinct from completion, identities and exact same-origin resource paths are bound before polling, and authenticated project scope narrowly permits actual4a's projectless Location (`client.py:87-116,184-213`; `tests/test_cli.py:185-201`).
- Status output is explicitly projected and validated rather than dumping server objects or transport exceptions; failed/reconciliation/timeout paths stay non-success (`client.py:253-313`, `cli.py:144-159`; `tests/test_client.py:284-375`). The actual4a safe view uses the same public field set (`nova/api/openstack/compute/views/lun_hotplug.py:12-20`).
- Remove's conservative LUN/identity precheck and explicit-key 404 replay exception are implemented and tested (`client.py:233-251`, `tests/test_client.py:246-282`); documentation states the accepted concurrency/replay limitations (`README.md:80-91`).

### Issues

#### Critical (Must Fix)

- None.

#### Important (Should Fix)

- None.

#### Minor (Nice to Have)

1. `tools/lun-hotplug-client/nova_lun_hotplug/client.py:192,206` — malformed bracketed Location can raise `ValueError` directly from `urljoin`, bypassing the intended accepted-response/unknown-outcome error. CLI then returns generic exit 1 through `cli.py:156-159`, rather than documented exit 6 and replay guidance. Narrow reproduction with `accepted(Location='https://[invalid')` observed `ValueError: Invalid IPv6 URL` after exactly one mutation request and no follow-up GET. This remains fail-closed and does not leak credentials or infer success, so it is nonblocking. Catch URL parsing `ValueError` alongside `ClientError` in `_accepted` and add this malformed URL case to `tests/test_client.py:214`.
2. `.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-4b-validation/package-final2.log:21,32` — final packaging output retains `build_py`/`install_lib` byte-compilation-disabled warnings. The report discloses them and syntax is checked separately, so they do not invalidate the artifact; a warning-free packaging check would make future unexpected warnings easier to identify.

### Focused Checks

- Read the supplied complete diff once; the first tool response truncated its middle, so only omitted sections were recovered from the same diff. No changed source file was reread separately, and no git commands were run.
- Named risk: hidden Keystone redirect/transport retry could forward credentials or replay a mutation. Inspected installed `.venv/lib/python3.11/site-packages/keystoneauth1/session.py:1139-1305`; explicit false/zero options terminate those internal redirect/retry paths. Existing tests also cover real request redirects and stable retries (`tests/test_client.py:147-164,239-244`).
- Named risk: client allowlist could reject or expose actual4a's public operation projection. Inspected only `nova/api/openstack/compute/views/lun_hotplug.py:1-20`; field/reason/timestamp projection matches. A focused phase-name search in `nova/db/main/lun_hotplug.py` located writer handling but does not independently establish every runtime phase; no broader executor review was performed.
- Named risk: malformed accepted Location parsing escapes safe unknown-outcome classification. Ran only the single HTTP-double reproduction described in Minor 1, with bytecode disabled. No suite or cloud access was run.
- Named risk: reported final warning noise. Read only warning matches from `package-final2.log`; both disclosed warnings are recorded above.

### Assessment

**Task quality:** Approved, with minor findings.

**Reasoning:** The scoped client preserves mutation identity, enforces the fork-specific schema/version, separates acceptance from operation completion, and provides conservative credential/output boundaries with meaningful real-transport doubles. The malformed-URL classification edge and disclosed build warnings do not undermine the safe fail-closed behavior; broader runtime and lifecycle claims remain outside this gate.
