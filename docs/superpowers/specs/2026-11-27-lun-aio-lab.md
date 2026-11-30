# Isolated all-in-one lab for original LUN hotplug acceptance

User asks to deploy an all-in-one test environment after the main os1 failed readiness. This authorizes a new disposable lab, not recovery or replacement of os1. The existing implementation and immutable package2193 stay unchanged during baseline deployment.

One new Proxmox VM189 `lun-aio-epoxy` on192.168.10.7, full clone of Rocky template124,8vCPU/24GiB,120GiB root and separate32GiB Cinder disk identified by fixed serial. CPUhost with nestedKVM. Upgrade/verify Rocky9.8. Fresh Kolla2025.1 deployment on the new VM with independent passwords, databases and LVM/iSCSI; no mounts or credentials from other clouds.

Management uses DHCP on vmbr0, discovered through Proxmox agent. Preseed a newly generated SSH host key via owned cloud-init and pin that exact identity; never disable checking or reuse changed os1 trust. Local private material is protected under `.private/lun-aio-20261127`, ignored by git, not in reports.

Operator choice: retain normal HAProxy/Keepalived with a guest-local dummy API interface172.31.218.1/24 and VIP172.31.218.254. Guest-local veth pair provides isolated external network172.31.219.0/24, accessed from the AIO host for guest I/O checks. Tenant subnet10.219.0.0/24. No provider bridge, VLAN, host networking or guest floating addresses are added to the existing LAN. Check these networks are unused within the new VM before creating them. Kolla inventory is localhost-only. No HA/fencing agents enabled.

Approaches: main os1 recovery has independent database and SSH trust problems and was superseded by the user's AIO request. Cloning an installed control node risks retaining cluster identities/secrets. A new OS-template clone with fresh all-in-one Kolla is selected by the assistant as the bounded implementation of the user's chosen AIO approach.

Acceptance: host identity, OS, nested KVM and exclusively owned blank Cinder disk verified; Kolla prechecks/deploy/post-deploy succeed; Nova/Cinder/Neutron services up; new test instance runs; new iSCSI volume attaches, performs bounded guest I/O and detaches while guest uptime/QEMU identity remains. This first establishes standard OpenStack baseline. Candidate2193 remains separately blocked by vendor storage_client and requires real dependency/port qualification, no unit stub or silent package edits. Managed LUN/scsi-controller test is subsequent evidence, not implied by ordinary virtio-disk attachment. FC, migration and HA cannot be accepted on a single-host lab.

No other VM is stopped/resized, no existing storage is wiped. Formatting applies only to the new disk on VM189 after serial/size/signature checks. Failures preserve logs and resources for diagnosis; no automatic teardown or destruction. Record all installed versions and image identities and provide access/reproduction/cleanup instructions.

References: https://docs.openstack.org/kolla-ansible/2025.1/user/quickstart.html and https://docs.openstack.org/kolla-ansible/2025.1/reference/storage/cinder-guide.html . Context7 lookup failed; official versioned documentation and installed Kolla source were used instead.
