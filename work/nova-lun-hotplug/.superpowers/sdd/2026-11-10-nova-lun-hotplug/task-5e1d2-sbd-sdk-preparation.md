# SBD/VSBD narrow source preparation while NFS is active

Read-only preparation, not a new source release or completion disposition.
Root inspected current nova/virt/libvirt/volume/sbd.py and requirements.txt.
No storage SDK, native command, socket or backend was executed or installed.

The same module contains both drivers; there is no separate volume/vsbd.py.
LibvirtSBDVolumeDriver.get_config emits network protocol sbd, name, 0x-prefixed
volume, membership and client. connect_volume only sets the existing deterministic
client string from the first seven UUID bytes after base connect; disconnect
removes that field and then calls base disconnect. This differs from VSBD's effects.
The current base volume.py143-150 connect/disconnect bodies are both no-ops.

LibvirtVSBDVolumeDriver89-127 constructs StorageTool with MetadataServerInfo,
CredentialInfo(secret_file) and ShellCommander, then vhost.attach using the
cluster/volume/instance socket name and shared-rw or exclusive lease. On an
error containing 'already attached', existing code detaches and retries attach.
That implicit effect/retry sequence is not an authorized settled one-shot
producer merely because an outer wrapper has an UNKNOWN receipt. Its returned
result.socket becomes CI.device_path and XML is vhostuser, not a block device.
Disconnect129-146 calls vhost.detach and catches an SDK exception; actual SDK
transport/command/retry/query/error semantics are still not known from this
wrapper alone. Do not infer them or change secrets/privileges to make it work.

requirements.txt5 declares storage_client>=1.3, not an exact installed profile.
Filename/path search under /Users/dmitry/Desktop/cinder and
/Users/dmitry/Desktop/nova found wrapper copies and tests, but no matching
storage_client Python source or named package archive; the current unit runner
also reports that the optional SDK is unavailable. This is a bounded search,
not proof no other user-supplied artifact exists. The precise reached producer
and final dependency qualification still need disposition when this matrix row
is implemented; independent NFS and other ordinary work is not blocked by it.

Follow-up bounded filename search (16Nov2026, while shared mount confirmation
work proceeds) covered Desktop and Downloads, excluding .git/.venv/node_modules,
for storage_client/storage-client/storageclient names. It found only two
earlier checkpoint import-only sentinels and one bytecode copy under Desktop/nova.
Root read both Python files: one delegates to checkpoint_lab.ImportGuard;
the other explicitly raises Private storage_client SDK is unavailable.
They contain no implementation and must not serve as SDK evidence or an adapter.
Exact-name public web queries for storage_client+MetadataServerInfo and
storage_client+StorageTool+vhost returned no results. This remains a bounded
negative search, not proof an SDK cannot be supplied or exists nowhere else.
