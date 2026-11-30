#!/usr/bin/env bash
set -euo pipefail
umask 077
test "$(cat /etc/lun-aio-lab-id)" = lun-aio-20261127-vm189
test -e /root/lun-lab/guest-prepared
test -s /etc/kolla/passwords.yml
exec 9>/root/lun-lab/deploy.lock
flock -n 9
trap 'rc=$?; printf "%s\n" "$rc" > /root/lun-lab/resume-deploy.exit' EXIT
export PATH=/opt/lun-kolla-venv/bin:$PATH
export ANSIBLE_NOCOLOR=1 ANSIBLE_FORCE_COLOR=0
cd /root/lun-lab
ansible-galaxy collection install -r collections.yml
ansible-galaxy collection list > collections-installed.txt
ansible-inventory -i all-in-one --list > inventory.json
python - <<'PY'
import json
from pathlib import Path
data = json.loads(Path('inventory.json').read_text())
assert set(data['_meta']['hostvars']) == {'localhost'}
PY
for action in bootstrap-servers prechecks deploy post-deploy; do
  test ! -e "logs/$action.log"
  printf 'BEGIN_KOLLA_%s\n' "$action"
  kolla-ansible "$action" -i all-in-one --configdir /etc/kolla > "logs/$action.log" 2>&1
  printf 'END_KOLLA_%s\n' "$action"
done
printf 'DEPLOY_COMPLETE\n'
