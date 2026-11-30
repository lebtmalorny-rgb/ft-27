# LUN all-in-one lab implementation plan

> Execute inline using superpowers:executing-plans. No source refactor, existing-cloud reconfigure, publication or git mutation. The user selected a new AIO; routine isolated provisioning choices are already within that authorization.

**Goal:** Create a usable separate Epoxy/Rocky iSCSI test cloud and establish its baseline before candidate LUN testing.
**Architecture:** New full-clone VM189 with independent Kolla, API/provider networks confined to the guest and serial-identified Cinder disk.
**Stack:** Proxmox/QEMU, cloud-init, Rocky9.8, Kolla2025.1, LVM/iSCSI, nestedKVM.
**Spec:** `docs/superpowers/specs/2026-11-27-lun-aio-lab.md`.

## Constraints and review focus

- Existing os1/tm2/VPN and sealed2193 sources untouched; newVM only.
- Fresh SSH host identity pinned before connection; private material protected, never printed.
- No storage initialization without matching the new Cinder disk serial and empty signatures.
- Tenant/API ranges remain private to guest; deployment inventory must contain only the AIO.
- A successful ordinary attach is baseline evidence, not managed LUN/FC/HA acceptance. Missing storage_client must not be replaced by a test stub in a runtime service.

## Tasks

- [x] Create protected cloud-init identity/configuration and provision newVM; verify identity, DHCP address, OS, CPU/KVM and disk layout. Files under `lab/lun-aio-20261127/`, secrets under `.private/lun-aio-20261127/`.
- [x] Prepare guest OS, isolated API/provider interfaces, exclusively owned CinderVG; install fresh Kolla20.x and dependencies, create localhost-only config and new passwords.
- [x] Run bootstrap/prechecks/deploy/post-deploy, diagnose actual failures without altering existingcloud; save logs and image/version inventories.
- [x] Verify API/services and ordinary nested guest+iSCSI attach/I/O/detach. Preserve identifiers, uptime and storage evidence. Separately re-evaluate candidate dependency/port readiness on this compute image.
- [x] Record verified result and exact remaining blockers in delivery report/STATUS and continuation ledger; provide access instructions, explicit lab limits and safe teardown scope.
