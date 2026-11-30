#!/usr/bin/env bash
set -euo pipefail
umask 077
test "$(cat /etc/lun-aio-lab-id)" = lun-aio-20261127-vm189
test -c /dev/kvm
test ! -e /root/lun-lab/guest-prepared

# The only writable storage target is the new, serial-identified Cinder disk.
disk=$(lsblk -dnpo NAME,SERIAL | awk '$2 == "LUN_AIO_CINDER_189" {print $1}')
test -n "$disk"
test "$(printf '%s\n' "$disk" | wc -l)" -eq 1
test "$(blockdev --getsize64 "$disk")" -eq 34359738368
test "$(lsblk -nro TYPE "$disk" | wc -l)" -eq 1
test -z "$(lsblk -nro MOUNTPOINTS "$disk" | xargs)"
signatures=$(wipefs -n --noheadings --output TYPE "$disk")
test -z "$signatures"
if vgs cinder-volumes >/dev/null 2>&1; then
  printf 'Refusing pre-existing cinder-volumes\n' >&2
  exit 1
fi
pvcreate "$disk"
vgcreate cinder-volumes "$disk"

test -z "$(ip -4 route show | grep -E '172\.31\.(218|219)\.' || true)"
cat > /usr/local/sbin/lun-aio-net <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
ip link show lun-api >/dev/null 2>&1 || ip link add lun-api type dummy
ip addr replace 172.31.218.1/24 dev lun-api
ip link set lun-api multicast on up
ip link show lun-ext >/dev/null 2>&1 || ip link add lun-ext type veth peer name lun-access
ip addr replace 172.31.219.1/24 dev lun-access
ip link set lun-ext up
ip link set lun-access up
EOF
chmod 755 /usr/local/sbin/lun-aio-net
cat > /etc/systemd/system/lun-aio-net.service <<'EOF'
[Unit]
Description=Isolated LUN all-in-one API and provider network
After=network-online.target
Before=docker.service
Wants=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/lun-aio-net
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF
mkdir -p /etc/NetworkManager/conf.d
cat > /etc/NetworkManager/conf.d/90-lun-aio.conf <<'EOF'
[keyfile]
unmanaged-devices=interface-name:lun-api;interface-name:lun-ext;interface-name:lun-access
EOF
nmcli general reload
systemctl daemon-reload
systemctl enable --now lun-aio-net.service

python3 - <<'PY'
from pathlib import Path
p=Path('/etc/hosts')
rows=[line for line in p.read_text().splitlines() if 'lun-aio-epoxy' not in line]
rows.append('172.31.218.1 lun-aio-epoxy')
p.write_text('\n'.join(rows)+'\n')
p=Path('/etc/cloud/cloud.cfg.d/99-lun-aio-hostname.cfg')
p.write_text('manage_etc_hosts: false\n')
PY
getent hosts lun-aio-epoxy
ip -brief address show lun-api
ip -brief address show lun-access
vgs cinder-volumes
touch /root/lun-lab/guest-prepared
