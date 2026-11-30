## Task 4: Public API and client

**Files:** schemas/volumes.py, volumes.py, API version history/max, routes.py, new operation controller/schema/policy, compute/api.py adapters, CLI tools and API/unit tests.
**Interfaces:** PVS microversion 2.108 accepts `device_type=lun` and omitted/scsi bus only, rejects delete_on_termination true. Existing POST 200/DELETE202 return operation header and Location. GET operation is side-effect free, project+instance authorization and sanitization; attachment GET/list include type/bus/latest operation. Idempotency key UUID replay even after completion; changed request conflict. Delete chooses managed LUN path from stored topology regardless microversion. CLI extension uses normal endpoints with preserved key and `--wait`; no fallback disk. Request quota/policy/volume owner check before journal; old compute rejected.
- [ ] Tests first for versions/bus/flags, old disk/cdrom behavior, headers, history after detach, crossproject and crossinstance lookup, repeated key conflict and safe oldversion detach.
- [ ] Implement controller/schema/routes/policy/views and compute API; use returned operation in HTTP response without synchronous physical waits.
- [ ] Provide installable OSC plugin or clearly packaged CLI wrapping existing add/remove volume contracts and operation polling; tests with HTTP transport doubles, no real cloud access.
- [ ] Run relevant API/policy/client tests and commit.

