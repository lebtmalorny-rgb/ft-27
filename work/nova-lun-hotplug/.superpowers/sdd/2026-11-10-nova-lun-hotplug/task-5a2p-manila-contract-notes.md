# Task5a2p — bounded Manila shared-principal contract check

Preparation only, 2026-11-12. No source/test/index/HEAD changes, suites,
dependency changes, live Manila/cloud/native requests or children. Only this
ignored note and its link from interface-notes are written. Primary sources
below are pinned **upstream Manila20.0.0**, read through raw source downloads
in memory; no source cache/files were created. An initial web cache miss and
piped curl DNS failure were resolved by direct read-only curl retrieval.
Missing supplied PVS Manila/server/backend sources remain a qualification limit.

## Finding

**Independent deletion-lock IDs exist; they do not implement atomic shared
reference acquisition versus last-rule denial.** Therefore the proposed
per-mapping lock + exact unlock + non-unrestrict deny scheme cannot establish
cross-cell same-principal safety from this upstream source alone. It can stop
a deny that observes another established lock, but not the relevant acquisition
race. This is a source-level ordering finding, not a reproduced live exploit.

## What the existing API actually supplies

* Resource locks start at2.81 and can target an `access_rule`. Creation returns
  a complete resource-lock object, including independent UUID, resource/action,
  owner context and reason; exact GET/DELETE and filtered/paginated list exist.
  Multiple deletion locks are allowed; visibility locks are limited to one.
  The lock API checks resource state before the separately called DB insert;
  queued_to_deny/denying/error/deleted reject a deletion lock if observed.
  There is no client idempotency key or atomic acquire-existing-rule method in
  the inspected API. [lock API](https://github.com/openstack/manila/blob/20.0.0/manila/lock/api.py),
  [controller](https://github.com/openstack/manila/blob/20.0.0/manila/api/v2/resource_locks.py#L137-L189),
  [response](https://github.com/openstack/manila/blob/20.0.0/manila/api/views/resource_locks.py#L29-L44),
  [states](https://github.com/openstack/manila/blob/20.0.0/manila/common/constants.py#L295-L302).
* `resource_lock_create` generates an ID and inserts a row. The DB method does
  not recheck or lock the target ACL's state. `resource_lock_delete` deletes
  only the selected lock; it does not recursively release a related share
  lock. `resource_id` is an ordinary string in the model, without an FK to
  the access rule. List filtering supports resource/action/reason/owner and
  all_projects; a reason is descriptive, not a unique reference constraint.
  [DB methods](https://github.com/openstack/manila/blob/20.0.0/manila/db/sqlalchemy/api.py#L7631-L7718),
  [model](https://github.com/openstack/manila/blob/20.0.0/manila/db/sqlalchemy/models.py#L1478-L1500).
* Allow does **not** acquire/reuse an existing tuple: share API checks existing
  share/type/principal and raises ShareAccessExists; controller maps that to400.
  The check precedes separate creation and is not an idempotent get-or-create
  reference operation. A newly created rule is queued before controller locks
  are added. Deny queues each share-instance mapping and sends update RPC.
  [share API](https://github.com/openstack/manila/blob/20.0.0/manila/share/api.py#L2533-L2630),
  [duplicate query](https://github.com/openstack/manila/blob/20.0.0/manila/db/sqlalchemy/api.py#L3179-L3216).
* The2.82 combined allow path adds an ACL deletion lock, a separate share
  deletion lock linked by reason containing its ACL-lock ID, and optional
  visibility lock. The allow response contains access ID, **not those lock
  IDs**. Listing could identify candidates, but Nova's constant `Lock by nova`
  is not a unique mapping identity; a lost create response cannot become a
  receipt merely by finding a similar lock. Adding a lock directly to an
  existing ACL does not automatically create the linked share deletion lock.
  [combined path](https://github.com/openstack/manila/blob/20.0.0/manila/api/v1/shares.py#L470-L608),
  [access response](https://github.com/openstack/manila/blob/20.0.0/manila/api/views/share_accesses.py#L60-L75).

Installed SDK4.4.1 already exposes `create_resource_lock`,
`delete_resource_lock(ignore_missing=True)` and lock queries in
`openstack/shared_file_system/v2/_proxy.py:1047-1163`; its resource class
declares these query fields and `_max_microversion='2.81'`. Actual2.82 adapter
negotiation would need a focused transport test before use. No new client
library is necessary to express the calls, but client support fixes no server
atomicity. Scoped mutations still require single-attempt request options.

## Exact failure ordering

The deny controller performs its lock-list check at v1/shares.py:610-657,
then later loads ACL/share and calls `share_api.deny_access` at660-690.
There is no shared transaction/coordination wrapper around this sequence.
Non-unrestrict deny refuses observed deletion locks. With `unrestrict=True`
it instead checks whether the caller may delete every observed lock; it does
not require one reference owned by the retiring Nova mapping. Admin context
can pass for other admin/service-created locks under lock API policy checks.
[deny controller](https://github.com/openstack/manila/blob/20.0.0/manila/api/v1/shares.py#L610-L691).

Concrete admissible interleaving, even using non-unrestrict deny:

1. A releases its exact last lock and deny reads no locks, then pauses before
   setting ACL state to queued_to_deny.
2. B sees the existing active ACL, creates a deletion lock successfully and
   observes active. B can accept its mapping while A is still paused.
3. A resumes and queues deny without rechecking locks; backend update removes
   access. No client read-after-lock can exclude this already-passed check.
4. `share_instance_access_delete` reads **all** ACL locks, removes their linked
   share locks, deletes the ACL locks, then removes its share-instance mapping.
   It does not reject deletion when B's lock exists. The global ACL is soft
   deleted after the final instance mapping disappears.
   [DB deletion](https://github.com/openstack/manila/blob/20.0.0/manila/db/sqlalchemy/api.py#L3221-L3275).

A second window exists when lock creation reads active, deny queues/removes,
then the independent lock insert commits. Existing per-share-instance helper
locks serialize access-state operations, not controller lock checks plus
resource-lock insertion. They cannot close either window.
[helper locking](https://github.com/openstack/manila/blob/20.0.0/manila/share/access.py#L28-L52).

## Completion boundary now established more precisely

Upstream aggregate ACL `active` means all surviving share-instance mappings
are active; error/denying/queued states take precedence. After the driver helper
returns, Manila processes updates and deletes denied instance mappings; the
last deletion removes the global ACL. This supports exact-ID absent polling
after an acknowledged deny **within a qualified normal server/driver path**.
It is not native-operation settlement for an unacknowledged/lost deny.
The helper includes migration read-only handling, IPv6 filtering and legacy
driver fallback; a successful global-row disappearance alone is not proof for
every backend or replica/migration state. No backend implementation was newly
qualified in this bounded check.
[aggregate state](https://github.com/openstack/manila/blob/20.0.0/manila/db/sqlalchemy/models.py#L1605-L1621),
[helper completion](https://github.com/openstack/manila/blob/20.0.0/manila/share/access.py#L328-L426).

## Nova scope and smallest honest alternatives

Current `nova/share/manila.py:30,285-293,332-334` requests2.82, adds both locks
with constant reason and calls deny with **unrestrict=True**. `Access` carries
no lock IDs. Manager share-UUID locks surround local allow/deny; usage lookup
is through cell-local `ShareMappingList.get_by_share_id`, not all cells.
`ShareMapping.set_access_according_to_protocol:163-169` selects configured
`my_shared_fs_storage_ip` for NFS and literal **cephx `nova`** for CephFS.
Different hosts/cells can therefore use the same Ceph principal; a local
last-user observation cannot establish global last use. NFS host-IP uniqueness
also must be established for the deployment, not inferred from the option.

`volume/mount.py:_HostMountState` tracks `(vol_name,instance_uuid)` references
for local mounts and preserves shared use. Those references do not become
Manila ACL references across compute hosts/cells. Keep both accounting domains.

Smallest qualified boundary without a new server capability: retain positive
allow/reuse and real NFS/CephFS lifecycle mount/unmount; preserve the existing
known-shared-user branch with exact retained-rule proof. Automatic final deny
needs independently established exclusive principal/user scope **and exclusion
of concurrent acquisition through settlement**, not locks/listing alone.
No such cross-cell exclusion contract was established here. Unproven final
deny remains inspectable/held, not successful deletion, a leaked-rule success,
or a reason to ban all share operations.

For general shared-principal automatic last-release, the smallest source-based
server alternative is to make existing resource-lock acquisition and
no-lock→deny-state transition mutually exclusive on the same ACL, with exact
reference release and irrevocable denial admission. This is a needed contract,
not an implementation proposal authorized here; it needs PVS Manila source,
policy and backend review. A new global Nova coordinator/table is unnecessary
as a default response. Preprovisioned retained ACL lifecycle or per-mapping
principals would be changed ownership/credential policies requiring an explicit
decision; neither is silently selected, especially for fixed cephx `nova`.

Root decision needed before claiming general cross-cell last-rule cleanup:
qualify an existing stronger deployed Manila contract, authorize a narrowly
scoped server fix, or explicitly bound principal ownership/retained ACL policy.
First boot/share producer RED slice is not blocked by that later integration
decision. No user mechanism question was asked and no source implementation
was started.
