# LUN FC/iSCSI transport extraction

Execution: existing inline plan, no branch reset, agents or publication. Original LUN design and25Nov scope audit remain authoritative.

Goal: let the LUN native adapter observe/qualify/use its owned FC/iSCSI transport without importing ordinary attach/NFS/NVMe/encryption engines. This is a dependency split, not removal of cross-device admission guards or a standalone Nova package.

Architecture: move common qualified SCSI helpers into `nova/virt/libvirt/scsi_transport.py`; move exact dependency-version validation into lightweight `nova/compute/storage_dependencies.py`. The SCSI core retains native-call ownership, one-attempt execution, worker settlement and physical disconnect proof. Explicit ordinary subclasses in storage_adapters retain incoming-call bindings, encrypted-link and plaintext-publication handling. General storage qualification still checks LUKS and existing public storage/network/PVS admission is unchanged. LUN-specific readiness/connector/target paths use SCSI qualification only; broader producer admission still decides eligibility.

- [x] RED: real LUN attach with ordinary transport imports denied; LUKS-signature drift cannot affect SCSI-only native qualification, while ordinary qualification still rejects it.
- [x] Move qualified core helpers and dependency checks; leave ordinary extensions behind deliberate hooks, with no request-controlled factory or ownership bypass. Repoint LUN-specific consumers and test native boundaries.
- [x] Check core refusal of encrypted/plain-publication/foreign ordinary bindings and unsupported protocols; exercise existing ordinary connect/disconnect/encryption checks to prove coexistence.
- [x] Run core/Cinder/CLI and affected ordinary adapter suites, lint and source-scope verification; review incremental diff and record evidence.

Boundary: no new backend functionality, no dropped lifecycle/HA requirements, no version or gate activation, no SAN/libvirt/syscall effects. An extracted module does not establish independent deployment or Rocky runtime readiness. Keep the old mixed adapter public names needed by ordinary consumers and tests; never fall back to ordinary engines from the LUN core.

Completed through2174:2164 RED2,2165 initialGREEN33,2166 ordinaryGREEN432,2171 finalcoreGREEN494,2172 CLI37,2174static/source/AST comparisonGREEN.2167/2168 exposed old native factory stubs and an incorrect set/list fixture; corrected test boundaries. Additional target/adoption107 tests retain10 identical pre-existing failures in before-overlay2169 and current2170; those are not waived or fixed by this extraction. No production/test edits after final freeze;8existing+3new files,1946 prior files unchanged. Remaining admission/source/lifecycle package work stays separate from this completed transport split.
