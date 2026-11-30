#!/usr/bin/env bash
set -euo pipefail
umask 077
test "$(cat /etc/lun-aio-lab-id)" = lun-aio-20261127-vm189
cd /root/lun-lab/qualification
test ! -e image-id.txt
image_id=$(docker container inspect --format '{{.Image}}' nova_compute)
[[ "$image_id" =~ ^sha256:[0-9a-f]{64}$ ]]
printf '%s\n' "$image_id" > image-id.txt
sha256sum wheels/*.whl > wheel-sha256.txt
for mode in baseline candidate; do
  args=()
  if [[ "$mode" == candidate ]]; then args=(--candidate); fi
  rc=0
  docker run --rm --network none --read-only \
    --tmpfs /tmp:rw,nosuid,nodev,size=512m \
    --cap-drop ALL --security-opt no-new-privileges --user 0 \
    --entrypoint /var/lib/kolla/venv/bin/python \
    -v /root/lun-lab/qualification:/qualification:ro \
    "$image_id" /qualification/probe-container.py "${args[@]}" \
    > "$mode.json" 2> "$mode.stderr" || rc=$?
  printf '%s\n' "$rc" > "$mode.exit"
done
docker exec nova_compute cat /etc/rocky-release > compute-os.txt
docker exec nova_compute /var/lib/kolla/venv/bin/python -m pip freeze > compute-pip-freeze.txt
printf 'QUALIFICATION_RECORDED\n'
