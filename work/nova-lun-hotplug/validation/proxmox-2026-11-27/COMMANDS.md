# Reproduction and scope

The selected main os1 VMs were started with `qm start 148`, `qm start 143`, `qm start 128`, `qm start 149`, then `qm start 107` on the pinned SSH Proxmox host192.168.10.7. All remain running. These commands change VM power state; they are historical evidence, not a prerequisite to repeat blindly.

Three original candidate wheels and the two scripts in this directory were copied by rsync to ctrl01 at `/var/tmp/lun-hotplug-2193-check-20261127/`. No cloud credentials were transferred.

Both probes were executed on ctrl01 (192.168.10.70) using the same installed image:

```sh
docker run --rm --network none --read-only \
  --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  --cap-drop ALL --security-opt no-new-privileges --user 0 \
  --entrypoint /var/lib/kolla/venv/bin/python \
  -v /var/tmp/lun-hotplug-2193-check-20261127:/qualification:ro \
  sha256:8b94aed7f7ed2c2a2b79f74b78802c3ef6ec23e0ed48b8f3b48dcd4f5168fef9 \
  /qualification/probe-container.py
```

The second invocation appended `--candidate`. Baseline exit0; candidate exit1 with missing `storage_client`. Candidate files were extracted solely in disposable container `/tmp`; neither command installed code into a live service. `inspect-services.py` collected redacted host health/configuration/log data on the same controller. SHA256 of transferred wheels and unchanged live Nova version are recorded in `remote-wheel-checksums.json`.

Read-only Galera diagnostics on ctrl02 and ctrl03 used Docker state/health, `/var/lib/docker/volumes/mariadb/_data/grastate.dat` and recent WSREP primary/view log messages. No bootstrap, SQL mutation or schema upgrade occurred. `curl -fsSL --max-time 10 http://192.168.10.90:8774/` returned exit22/HTTP503.

Direct SSH used `BatchMode=yes`, `ConnectTimeout=8`, `StrictHostKeyChecking=yes`. Compute host keys did not match existing local trust. Proxmox `qm guest exec <VMID> -- cat /etc/ssh/ssh_host_ed25519_key.pub` was refused because guest-exec is disabled. No global known_hosts edits, disabled strict checking or alternative bypass were used.

Local evidence check2213 verifies probe results, controller failures, unchanged1957 source hashes, sealed archive and wheel hashes, report links and final VM states. It does not perform or claim attach/I/O/detach acceptance.
