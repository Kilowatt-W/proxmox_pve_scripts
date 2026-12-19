# zfs-mirror

Mirrors Proxmox VE guests (VMs and containers) from one PVE host to a second,
standalone PVE host with `zfs send | zfs receive`. It shows the state in Proxmox
(tags and notes) and optionally in Home Assistant, and can shut the target host
down after the run, so the second host only runs while it is being updated.

Successor of `zfs_replicate.sh` 2.8. Pure Python 3, no extra packages; runs on the
source host and talks to the target over SSH.

## How a run works

1. Wait up to `WAIT_TIMEOUT` until the target answers on SSH and its pool is
   imported (optionally sending Wake-on-LAN). Anything else can switch it on, for
   example a smart plug in Home Assistant.
2. Per guest: optionally `fstrim` inside a running VM (`GUEST_FSTRIM`, see below), then
   snapshot `replicate-YYYYmmdd-HHMMSS` with `qm snapshot` / `pct snapshot`
   (all disks at once), then per disk an incremental stream from the newest snapshot
   that **both** sides have (same GUID). Without a common base, or with `--full`,
   a full stream.
3. After success: copy the guest config to the target (without snapshot sections,
   `onboot: 0`, tag `replica`) and delete old snapshots beyond `RETENTION` (source)
   and `REMOTE_RETENTION` (target).
4. Optionally install the target's package updates (`REMOTE_UPGRADE`, see below).
5. Shut the target down (`SHUTDOWN=always|if-woken|never`).

## Safety

- A replica that is running on the target, or that changed since its last snapshot
  (`written` > 1 MiB, e.g. after a failover), is **not** overwritten unless you pass `--force`.
- A VMID that belongs to a different machine on the target (different name, no
  `replica` tag) is left alone.
- Interrupted transfers are received with `zfs receive -s` and resumed on the next run.
- If a disk of a guest fails, its config is not copied and its snapshots stay.
- After an error or an abort the target stays on (`SHUTDOWN_ON_ERROR=no`).
- Only snapshots named `replicate-…` (and `mirror-…` from older scripts) are ever
  deleted; your own snapshots are never touched.

## Install

On the source host, from a checkout of this directory:

```
bash install.sh
```

This installs `/opt/zfs-mirror/zfs-mirror` (and a link in `/usr/local/sbin`), the
systemd units, an hourly timer that refreshes tags and notes, and the tag colors.
On first install it creates `/etc/zfs-mirror.conf`; later installs keep it and only
update `/opt/zfs-mirror/zfs-mirror.conf.example`.

Then set at least `REMOTE` and `VMIDS` in `/etc/zfs-mirror.conf`. The source host
needs root SSH access to the target with a key (`ssh root@<REMOTE>` must work
without a password). Check the plan without changing anything:

```
zfs-mirror run --dry-run
```

## Commands

```
zfs-mirror run [--vm ID]… [--full] [--force] [--shutdown always|if-woken|never] [--buffer MiB]
               [--upgrade|--no-upgrade] [--dry-run]
zfs-mirror start [same options]   # run as a background service (zfs-mirror.service)
zfs-mirror stop                   # abort the running service
zfs-mirror status                 # state as JSON
zfs-mirror refresh                # update tags and notes (timer, hourly)
zfs-mirror cleanup [--yes] [--local-only|--remote-only]   # old replicate-/mirror- snapshots
zfs-mirror setup-tags             # tag colors in the datacenter options
zfs-mirror upgrade-check [--refresh]   # the target's pending updates, installs nothing
```

`start` returns at once, so it can be called from something with a short timeout
such as a Home Assistant command.

Buffer: `BUFFER_MB` (default 256, 0 = off) or `--buffer MiB`. A reader thread fills
it from `zfs send` so reading goes on while the target briefly stalls on writes; the
peak fill is logged. On a link that is already saturated it makes no difference.

Space: `zfs-mirror status` reports per guest the provisioned size, the space used on
the source (including snapshots), the part used by snapshots and the space the
replica uses on the target, plus size, allocation, free space, fragmentation and
health of both pools.

TRIM: `zfs-mirror status` also reports the TRIM state of both pools (`zpool status -t`,
`autotrim`, Debian's `org.debian:periodic-trim`). The target (TRIM, pool and replica sizes) is read
while it is online (at most every 5 minutes, every minute while a TRIM runs) and just
before it is shut down; while it is off, the last known state is shown. Note that Debian's
monthly TRIM job only trims NVMe pools unless `org.debian:periodic-trim=enable` is
set, so SATA SSD pools are often never trimmed. For a target that is usually off,
`zpool set autotrim=on <pool>` is the better choice.

Free space of the guests: space deleted inside a VM stays allocated on its zvol - and in
the replica - until the guest discards it. That needs `discard=on` on the disk and a guest
that trims; Debian and Ubuntu run `fstrim.timer` weekly, Alpine, appliances and many
others do not. With `GUEST_FSTRIM=yes` a run asks every running VM to trim through the
guest agent (`qm guest cmd <id> fstrim`) right before its snapshot, so the next transfer
already carries the freed blocks. VMs without the agent, stopped VMs and containers are
skipped; a failed trim is only logged. Freed space shows up on the pool once the older
snapshots are rotated out (`RETENTION`, `REMOTE_RETENTION`).

Updates of the target: a target that is usually off never updates itself. With
`REMOTE_UPGRADE=first-sunday` a successful run on the first Sunday of the month installs
the target's updates (`apt-get dist-upgrade`, keeping changed config files) before it is
shut down; a run also catches up when the last check is older than `UPGRADE_CATCHUP_DAYS`.
`always` updates on every run, `--upgrade` / `--no-upgrade` decide for one run. The
updates run after mirroring, so a failed update never costs a mirror. Nothing is
installed when
- apt would remove a package,
- a mirrored guest runs on the target (e.g. after a failover), or
- the target would get a package newer than the source has it. Proxmox, kernel, QEMU,
  LXC and ZFS packages the source does not have yet are held back too, so update the
  source first.

A new kernel is used from the target's next boot. The result (`ok`, `current`, `blocked`,
`skipped`, `error`) is in the `upgrade` part of `zfs-mirror status` and in the node note.

Settings: `/etc/zfs-mirror.conf` (template `zfs-mirror.conf`). Logs:
`journalctl -u zfs-mirror` and `/var/log/zfs-mirror/run-*.log`. State:
`/var/lib/zfs-mirror/status.json`.

## What you see in Proxmox

- Tags per guest on the source: `repl-ok` (green), `repl-running` (blue),
  `repl-stale` (orange, older than `STALE_DAYS`), `repl-error` (red). Replicas on the
  target carry `replica`.
- Guest notes: one line `**ZFS mirror** → <target>: …` (replaced on each run, the
  rest of the note stays).
- Node notes of the source host: a section `## ZFS mirror → <target>` with a table
  of all guests and the last run.

## Home Assistant (optional)

Generate a package and copy it to `/config/packages/`:

```
python3 ha/make_package.py --host pve-a.example.com --key /config/.ssh/id_rsa 100 101 102
```

The SSH key must be readable by Home Assistant and allowed on the source host. Then
reload `command_line` and `template` (or restart Home Assistant). Entities:

| Entity | Content |
|---|---|
| `sensor.zfs_mirror` | state (Idle, Waiting for …, Mirroring, Shutting down …, Error, Aborted), all data as attributes |
| `switch.zfs_mirror_run` | on = start a run, off = abort it |
| `sensor.zfs_mirror_progress` | percent; attributes guest, disk, rate, transferred, buffer fill |
| `sensor.zfs_mirror_speed` | current transfer rate in Mbit/s (0 when idle) |
| `sensor.zfs_mirror_last_success` | time of the last successful run |
| `sensor.zfs_mirror_vm_<id>` | last successful mirror per guest |
| `binary_sensor.zfs_mirror_problem` | error, abort or stale mirror, failed update of the target |
| `sensor.zfs_trim_source`, `sensor.zfs_trim_target` | TRIM progress of both pools in %; attributes state, autotrim, periodic trim |
| `sensor.zfs_pool_source`, `sensor.zfs_pool_target` | pool capacity in %; attributes size, allocated, free, fragmentation, health |

To power the target from Home Assistant, a script can switch on its plug and then
`switch.zfs_mirror_run`; with `SHUTDOWN=always` the target powers off after the run.

## Tests

```
python3 -m unittest discover -s tests
```
