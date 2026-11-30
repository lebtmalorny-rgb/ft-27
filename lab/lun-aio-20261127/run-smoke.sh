#!/usr/bin/env bash
set -euo pipefail
umask 077
test "$(cat /etc/lun-aio-lab-id)" = lun-aio-20261127-vm189
test "$(cat /root/lun-lab/resume-deploy.exit)" = 0
test ! -e /root/lun-lab/smoke.started
trap 'rc=$?; printf "%s\n" "$rc" > /root/lun-lab/smoke.exit' EXIT
export PATH=/opt/lun-kolla-venv/bin:$PATH
source /etc/kolla/admin-openrc.sh
python /root/lun-lab/smoke.py
