# SDD ledger — plan: docs/superpowers/plans/2026-11-27-lun-aio-lab.md

Ruling: user has selected a new AIO deployment after os1 check; proceed with isolated, reversible lab provisioning without repeating an approval round. No changes to os1 services, DBs or power state in this stage.

Ruling: managementDHCP plus preseeded SSH host key establishes trusted new identity without trusting changed os1 keys. Guest-local API/provider networks avoid allocating unverified LAN static/floating IPs or changing Proxmox bridges. Consequence: access APIs/guest through AIO SSH initially.

Ruling: first prove standard Epoxy+iSCSI baseline; a new AIO alone cannot fix the PVS storage_client dependency or prove migration/HA. Keep candidate package immutable and feature disabled until its real image qualification passes.

Pre-flight: Task1 supplies VM/IP/hostidentity to Task2; Task2 supplies localhost inventory/config/ownedVG to Task3; Task3 supplies healthy APIs to Task4. Verify all interfaces at each boundary. No subagents or git mutations used.

Task1: VM189 cloned/configured/started, DHCP192.168.10.15, MACBC:24:11:A8:24:E2. Pinned preseeded ed25519 host key matched SSH; cloud-init marker and KVM verified. Template rootPV is /dev/sda2 (adjusted bootstrap), root disk120GiB, new blank32GiB serialLUN_AIO_CINDER_189. Guest hostname initially DHCP/IP, set explicitly lun-aio-epoxy.

Ruling: rolling Rocky9 repo offered9.9; interrupted dnf at download stage before transaction, OS still9.5. Verified official9.8 vault repomdHTTP200; pin four core repos to9.8, preserve GPG verification and original repo backups. Bootstrap restarted with explicit rocky-release9.8 assertion. No9.9 packages installed.

Provisioning side effect inventory: newVM189/disks/cloud-init snippet; protected per-task identity files; /mnt/storage-big-2/snippets directory mode700 after install-d (contains existing nextcloud-186.yaml as well as owned snippet; no existing snippet contents changed). No Proxmox network/storage definitions or otherVMs changed.

OSbootstrap GREEN exit0: Rocky9.8-1.2, targetkernel5.14.0-687.66.1.el9_8 installed, root115GiB/111GiBfree, Python3.12.15 deploymentvenv, Kolla20.6.0, ansiblecore2.18.20. Verified before authorized newVMreboot to useupdatedkernel. No existinghost/service rebooted. Nextverifyreturn+kernel, runprepare-guest anddeploy.

Guest reboot verified Rocky9.8 kernel and /dev/kvm. prepare-guest completed: owned32GiB disk now /dev/sda (serial still verified), cinder-volumes VG has0LV; root is /dev/sdb. Private API/provider interfaces and hostname IPv4 resolution verified. Corrected wipefs signature query from erroneous -o TYPE to --output TYPE and separated command assignment so set-e propagates failure. Controlled failing-command test confirmed fail-closed behavior; no rerun of completed VG initialization.

Initial deploy failed before bootstrap: upstream Kolla20.6.0 requirements references deleted stable/2025.1 collection branch. Official Epoxy release and git refs agree on 2025.1-eom commit09189c7b093c285efcaea5e621054e3259b0d64b. collections.yml pins that commit; resume-deploy.sh preserves generated passwords and initial failure logs, verifies localhost-only inventory, then performs deployment stages. No change to OpenStack release or sealed candidate.

Second prerequisite failure: collection installed successfully, but bootstrap playbook parsing could not resolve sysctl. Installed Kolla pip metadata brings ansible-core only; collection declares no dependencies. Added Ansible11 bundle (core2.18 series) to supply the standard collections, retaining core2.18.20. Validate sysctl resolution before retry; previous bootstrap log preserved. No cloud services deployed at this point.

Kolla bootstrap GREEN: localhost ok37 changed18 unreachable0 failed0; prechecks now running. Added ansible11.13.0/core2.18.20, sysctl resolves. All three transferred candidate wheels hash-match original package; only copied for disposable compute-image qualification, no live installation.

Prechecks GREEN: localhost ok107 changed0 unreachable0 failed0; actual service deployment now active. Warning groups correspond to disabled services, no precheck failures.

Live network issue diagnosed from keepalived log: dummy lun-api has no MULTICAST flag by default; keepalived disabled VRRP instance and VIP remained absent. Enabled multicast on this guest-local dummy, persisted the flag in owned /usr/local/sbin/lun-aio-net and prepare-guest.sh, restarted only new AIO keepalived while deploy waits for VIP. No LAN address/interface changes.

VIP172.31.218.254/32 confirmed on lun-api after multicast correction; deployment resumed without restarting playbook. MariaDB/RabbitMQ healthy; etcd endpoint172.31.218.1:2379 healthtrue. Keystone bootstrap active. Root104GiBfree, RAM~19GiBavailable, no swap used at this point.

Compute image qualification completed on actual AIO image sha256:ae4db6ed27c39a612fa7544e0a4db1b927f42eecfff651e5ec90848d6620b222, Rocky9.8. StockNova31.3.2.dev3/Service68 PASS exit0. Candidate2193/Service83 fails exit1 on missing storage_client>=1.3 in compute.manager and LUN executor;1961 syntax files pass and pinned dependencies match. Disposable containers had no network, no capabilities, read-only root/package; live Nova unchanged. Artifacts in qualification/. First preflight was attempted before compute container existed; generic docker inspect found same-named volume. Changed to explicit docker container inspect, then reran after compute healthy. No candidate probe ran in the failed preflight. Cirros image downloaded and actualSHA256 matches official7d6355852aeb6dbcd191bcda7cd74f1536cfe5cbf8a10495a7283a8396e4b75b. Neutron bootstrap active.

Deployment COMPLETE exit0: deploy ok439 changed276 failed0 unreachable0 ignored1; post-deploy ok9 changed5 failed0. Ignored task is initial MariaDB service port liveness before first bootstrap, followed by healthy DB. Collecting real API/service evidence before smoke. Candidate remains uninstalled.

API health collected23:01MSK:35containersUp, noneunhealthy; all3Nova services and bothCinder services enabled/up; fourNeutron agents alive/up; QEMU hypervisorup on172.31.218.1; Horizon login pageHTTP200; etcdhealthy. smoke.py launched via run-smoke.sh detached, logsmoke.log/exitsmoke.exit; one-run marker prevents duplicate resource creation.

FINAL AIO baseline PASS, smoke.exit0: server8fb26397-2372-4a8c-80c8-b585e2cab32b ACTIVE; volume284ff8bf-8446-4859-98fa-ef197a07b41d available/attachments empty. Actual iSCSI172.31.218.1:3260; guestvdb serial/1GiBsize verified before8MiBwrite/read with matchingSHA256. Detach removed XML and guestdevice. GuestbootID0646bed1-d040-4513-8ab4-3790a75d302f and QEMUpid74331 unchanged, uptime22.79→62.39s.35containersup, APIs healthy, HorizonHTTP200. Evidence copied locally; verification.json checks witnesses, wheel identity, sealedarchiveSHA256, helper syntax and reportlinks. Report delivery/lun-hotplug/AIO-CHECK-2026-11-27.md and access README completed. VM189 and testguest left running, data volume detached. No candidate service installation, no managed-LUN/FC/migration/HA proof. Next original-project step: qualify a real Epoxy-compatible candidate after resolving storage_client and coordinated Nova Service68→83/schema compatibility, then managed-LUN API runtime test on this owned AIO. No automatic cleanup or further feature development in this AIO stage.
