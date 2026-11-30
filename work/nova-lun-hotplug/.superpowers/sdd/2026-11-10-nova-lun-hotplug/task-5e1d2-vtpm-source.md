# Reached ordinary vTPM source seams

Root read the actual local candidate's unchanged lifecycle/crypto helpers.
This note narrows later ordinary TPM work; it is not a new implementation or
runtime qualification and does not change the approved resource requirements.

- `driver._hard_reboot` assembles guest XML before `_create_guest_with_network`
  and explicitly expects an existing `vtpm_secret_uuid` (around4501–4602).
- `_add_vtpm_device` (7397–7416) refuses missing/empty protected
  `system_metadata.vtpm_secret_uuid` while assembling that XML. Thus the later
  `ensure_vtpm_secret` remote-create branch is not a normal repair path for a
  missing UUID during start/HARD. Do not import spawn-only key creation.
- `LibvirtConfigGuestVTPM` (config1155–1179) seals model/version, backend emulator
  and encryption secret UUID. The UUID is the protected key-manager reference,
  not an arbitrary caller/native-generated substitute.
- `crypto.ensure_vtpm_secret` (171–223) returns `secret.id` and encoded contents
  after key-manager get when metadata UUID is present; its commented-out ID
  equality assertion is not a check. Any bounded producer must explicitly bind
  returned identity to the protected requested UUID. Missing managed object is
  a real failure, not authority to manufacture a replacement key.
- `driver._create_guest` (8790–8832) fetches the key, calls compound
  `Host.create_secret`, defines the guest, powers CPU, launches, then calls
  secret.undefine in finally. That composite helper is not an owned single leaf.
- `Host.create_secret` (1089–1131) generates private=yes/ephemeral=yes usage=vtpm
  with usage ID instance UUID and explicit key UUID, then secretDefineXML and
  setValue separately in native code. The ordinary producer must preserve that
  intent while following the already-required separate-effect and UNKNOWN
  rules, rather than copying unbounded finally cleanup.

Existing approved matrix still requires same-owner persistent TPM state retention,
separate native intent/effects, immutable guest template, no key/value/hash in
journal/RPC/logs, and no replay or undefine after unsettled native invocation.
Actual source proposal/implementation/tests and selected libvirt/swtpm native
qualification remain pending. No key-manager/native TPM call was executed here.

## Root existing-secret decision source after410

Concrete producer is released at END task brief. Exact same-owner private
ephemeral vtpm identity may be retained, followed by its own explicit current
protected-key setValue; it is not evidence of this operation's prior creation.
No redefine of a retained secret and no volume getValue/initialized shortcut.
Libvirt10 virsecretobj.c323-398 holds the list lock and rejects same UUID with
different usage ID, or same usage with different UUID. It provides no historical
generation. Both UUID/usage lookups plus full public XML identity are required;
external identical-identity replacement remains outside this observation proof.

Exact local primary source copies:
- /tmp/lun-libvirt-10-virsecretobj.c SHA256 301ff82edd093c0f925b0121464655823fe52e22c3de76ad862596b661cb2b45
- /tmp/lun-libvirt-10-secret_driver.c SHA256 d9b6f7dd843a978e76a4bed6e38092be6bc6d68ee91e75a4e11d7b4b6c59b60f
URLs: https://github.com/libvirt/libvirt/blob/v10.0.0/src/conf/virsecretobj.c
and https://github.com/libvirt/libvirt/blob/v10.0.0/src/secret/secret_driver.c .
These are tagged source evidence, not installed-runtime or native-test evidence.
