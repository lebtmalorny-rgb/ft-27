#!/usr/bin/env bash
set -euo pipefail
umask 077
test "$(cat /etc/lun-aio-lab-id)" = lun-aio-20261127-vm189
test -e /root/lun-lab/guest-prepared
exec 9>/root/lun-lab/deploy.lock
flock -n 9
trap 'rc=$?; printf "%s\n" "$rc" > /root/lun-lab/deploy.exit' EXIT
export PATH=/opt/lun-kolla-venv/bin:$PATH
export ANSIBLE_NOCOLOR=1
export ANSIBLE_FORCE_COLOR=0
cd /root/lun-lab
mkdir -p /etc/kolla/config
test ! -e /etc/kolla/passwords.yml
cp /opt/lun-kolla-venv/share/kolla-ansible/etc_examples/kolla/passwords.yml /etc/kolla/passwords.yml
chmod 600 /etc/kolla/passwords.yml
cp /root/lun-lab/globals.yml /etc/kolla/globals.yml
cp /opt/lun-kolla-venv/share/kolla-ansible/ansible/inventory/all-in-one /root/lun-lab/all-in-one
kolla-genpwd
# The stable/2025.1 collection branch was retired; use verified Epoxy EOM.
ansible-galaxy collection install -r /root/lun-lab/collections.yml

# Generated all-in-one inventory must target localhost exclusively.
ansible-inventory -i all-in-one --list > /root/lun-lab/inventory.json
python - <<'PY'
import json
from pathlib import Path
data=json.loads(Path('/root/lun-lab/inventory.json').read_text())
assert set(data['_meta']['hostvars']) == {'localhost'}, data['_meta']['hostvars'].keys()
PY
for action in bootstrap-servers prechecks deploy post-deploy; do
  printf 'BEGIN_KOLLA_%s\n' "$action"
  kolla-ansible "$action" -i all-in-one --configdir /etc/kolla > "/root/lun-lab/logs/$action.log" 2>&1
  printf 'END_KOLLA_%s\n' "$action"
done
printf 'DEPLOY_COMPLETE\n'
