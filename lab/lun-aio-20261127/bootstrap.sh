#!/usr/bin/env bash
set -euo pipefail
umask 077
test "$(cat /etc/lun-aio-lab-id)" = lun-aio-20261127-vm189
test "$(hostname -s)" = lun-aio-epoxy
test -c /dev/kvm
mkdir -p /root/lun-lab/logs
exec 9>/root/lun-lab/bootstrap.lock
flock -n 9
trap 'rc=$?; printf "%s\n" "$rc" > /root/lun-lab/bootstrap.exit' EXIT

python3 /root/lun-lab/pin-rocky98.py
dnf -y upgrade
test "$(rpm -q --qf '%{VERSION}' rocky-release)" = 9.8
dnf -y install python3.12 python3.12-devel python3.12-pip python3-libselinux \
  gcc libffi-devel openssl-devel git lvm2 jq rsync cloud-utils-growpart

# Only expand this new lab VM's root PV after checking the expected topology.
root_source=$(findmnt -n -o SOURCE /)
root_pv=$(pvs --noheadings -o pv_name | xargs)
if [[ "$root_source" == /dev/mapper/* && "$root_pv" == /dev/sda2 ]]; then
  if ! growpart /dev/sda 2; then
    test "$(lsblk -bnro SIZE /dev/sda2)" -gt 110000000000
  fi
  pvresize /dev/sda2
  if [[ "$(vgs --noheadings --units b --nosuffix -o vg_free | xargs | cut -d. -f1)" -gt 1073741824 ]]; then
    lvextend -r -l +100%FREE "$root_source"
  fi
fi
df -h /

python3.12 -m venv /opt/lun-kolla-venv
/opt/lun-kolla-venv/bin/pip install --upgrade pip
/opt/lun-kolla-venv/bin/pip install 'kolla-ansible>=20,<21' 'ansible>=11,<12' python-openstackclient
/opt/lun-kolla-venv/bin/kolla-ansible --version
/opt/lun-kolla-venv/bin/ansible --version
/opt/lun-kolla-venv/bin/pip freeze > /root/lun-lab/deployment-requirements.txt
printf 'BOOTSTRAP_COMPLETE\n'
