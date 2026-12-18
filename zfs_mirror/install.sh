#!/bin/bash
# Installs zfs-mirror on the source host. Run it from the unpacked directory.
set -euo pipefail
cd "$(dirname "$0")"

install -d -m 755 /opt/zfs-mirror /var/lib/zfs-mirror /var/log/zfs-mirror
install -m 755 zfs-mirror /opt/zfs-mirror/zfs-mirror
ln -sf /opt/zfs-mirror/zfs-mirror /usr/local/sbin/zfs-mirror
if [ ! -e /etc/zfs-mirror.conf ]; then
    install -m 644 zfs-mirror.conf /etc/zfs-mirror.conf
    echo "Config created: /etc/zfs-mirror.conf (set REMOTE and VMIDS)"
else
    install -m 644 zfs-mirror.conf /opt/zfs-mirror/zfs-mirror.conf.example
    echo "Config /etc/zfs-mirror.conf kept; template: /opt/zfs-mirror/zfs-mirror.conf.example"
fi
install -m 644 systemd/zfs-mirror.service systemd/zfs-mirror-refresh.service \
    systemd/zfs-mirror-refresh.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now zfs-mirror-refresh.timer
/opt/zfs-mirror/zfs-mirror setup-tags
echo "$(/opt/zfs-mirror/zfs-mirror --version) installed."
