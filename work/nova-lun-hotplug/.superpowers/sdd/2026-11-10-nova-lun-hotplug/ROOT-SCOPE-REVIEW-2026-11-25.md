# CURRENT: user scope correction; reassess dependencies before more implementation

## User steering 25.11.2026 — supersedes previous next-work queue

User: "мне кажется мы сильно ушли от цели разработки начальной".
No new production/test changes in this turn. Stop automatically executing the old NFSv3/DNS/IPv6/RBD/ordinary-backend expansion queue. Preserve all current work and immutable2150 evidence; no reset/delete/revert or changed runtime gates.

Verified evidence: original design lines7-9 define live FC/iSCSI whole-LUN attach/detach plus automatic virtio-scsi when possible; line28 excludes NFS/RBD/local files from NEW LUN mode while requiring ordinary compatibility. Lines161-176 require exclusion and same-cell lifecycle/migration/HA; those accepted outcomes are not waived. Task5e1d2 brief16-27 enlarged implementation to topology-free ordinary start/HARD under the same journal; later NFS default creation is an implementation choice, not a new user demand.

Diagnosis limited to supplied conversation and local design/plan/brief/source checkpoints, not a full historical transcript or skills audit: compatibility was expanded into generic device/storage infrastructure work and displaced the original hotplug outcome. Own this as scope-management error; do not attribute it to user approval of every internal ruling.

NEXT: audit dependencies of existing LUN attach/detach/API/topology/BDM/Cinder recovery; produce concrete minimal core patch composition and original end-to-end acceptance gaps. Distinguish necessary coexistence guards from optional/new ordinary storage behavior. Do not assume broad work can simply be deleted: trace current coupling before proposing extraction. Preserve accepted lifecycle/migration/HA requirements and current false feature gates. Update/review implementation plan against original outcome before resuming code expansion. No unrequested full session audit, external report, publication or seven-agent analysis needed to answer this scope correction.

Prior technical checkpoint follows as history, NOT an instruction to resume its backlog.

