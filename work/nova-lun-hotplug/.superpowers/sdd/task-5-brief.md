## Task 5: Lifecycle, scheduler and startup integration

**Files:** compute API/manager, libvirt driver, conductor migration tasks, scheduler request filters, compute traits/capabilities, appropriate tests.
**Interfaces:** One shared guard checks durable active operation and topology; invoke for all mutating VM lifecycle/device paths including force-delete and startup cleanup. Acquire through same instance task_state transaction semantics to prevent guard check races. Target compute requires new service contract + custom Placement trait and driver preflight; validate direct target paths too. Persisted topology restored on reboot/start/rebuild/rescue/shelve/unshelve and same-cell migration/resize with stable addresses and rollback. Cross-cell rejected before effects. Evacuation completed topology only after existing fencing/source-down requirements; unknown operations block until recovery. Do not change unrelated power or storage policy.
- [ ] Tests first: admission versus lifecycle races, bypass task-state paths, startup preserves unknown task/guard, feature-disabled boot/detach, target unsupported/cross-cell reject, confirmed/reverted resize and live migration topology preservation, HA owner change and stale source refusal.
- [ ] Integrate guards and target/preflight contracts. Reject unsupported machine/image changes early with explicit reason.
- [ ] Run lifecycle/scheduler regression selections, commit.

