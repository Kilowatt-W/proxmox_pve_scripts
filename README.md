# proxmox_pve_scripts
Scripts to tune and replicate Proxmox PVE hosts

# [zfs-mirror](/zfs_mirror/)

Mirrors Proxmox VE guests (VMs and LXC containers) from one host to a second,
standalone Proxmox host with ZFS send/receive: incremental from the newest common
snapshot, resumable, with the guest config copied so the replica can be started
there. Shows the state as tags and notes in Proxmox and optionally in Home
Assistant, can wait for the target to be switched on and shuts it down after the run.
Successor of `zfs_replicate.sh`, which was inspired by my colleague Patrick
(#Striker2102); the last version of it is in the git history.

# [pve-backup and pve-restore scripts ](/pve-backup/)

Two Bash scripts for backing up and selectively restoring the configuration of
a Proxmox VE host. No black magic — just the tedious legwork that otherwise
hands you grey hairs after a reinstall: networking, storage definitions,
VM/CT configs, and all that PCI-passthrough fiddling.

# [pve-backup Script to copy pve-backup Config ](/ha-pve-backup/)

A Proxmox VE vzdump hook script that backs up the host's configuration
alongside the regular VM/CT backups. On every backup job it:
*  flags Home Assistant that a PVE backup is running (optional),
*  archives the PVE configuration (/etc/pve) and the /opt directory into timestamped ZIP files,
*  copies both archives to two backup destinations (mount points),
*  enforces retention per destination (separately for PVE config and /opt),
*  writes a per-run log, and sends an optional Telegram notification with the result.
