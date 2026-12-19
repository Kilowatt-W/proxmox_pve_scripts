"""Generate a Home Assistant package for zfs-mirror.

Usage:  python3 ha/make_package.py --host pve-a.example.com [--key /config/.ssh/id_rsa]
                [--user root] [--entity sensor.zfs_mirror] [--out ha/zfs_mirror.yaml] 100 101 102

Copy the package to /config/packages/, then reload command_line and template
(or restart Home Assistant). --entity is the entity ID of the status sensor; keep
the default for a new install.
"""
import argparse
import os

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--host", required=True, help="source host that runs zfs-mirror")
ap.add_argument("--key", default="/config/.ssh/id_rsa", help="SSH private key inside Home Assistant")
ap.add_argument("--user", default="root")
ap.add_argument("--entity", default="sensor.zfs_mirror", help="entity ID of the status sensor")
ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "zfs_mirror.yaml"))
ap.add_argument("vmids", nargs="+", help="IDs of the mirrored guests")
a = ap.parse_args()

SSH = f"ssh -i {a.key} -o StrictHostKeyChecking=no -o ConnectTimeout=10 {a.user}@{a.host}"
S = a.entity
RUN = f"(state_attr('{S}', 'run') or {{}})"

out = f"""# zfs-mirror – Home Assistant package
# generated with: make_package.py --host {a.host} --key {a.key} --entity {S} {' '.join(a.vmids)}
# The state comes over SSH from the source host (zfs-mirror status). The switch
# starts a run (on) or aborts it (off).

command_line:
  - sensor:
      name: ZFS mirror
      unique_id: zfs_mirror_status
      icon: mdi:database-sync
      command: "{SSH} /opt/zfs-mirror/zfs-mirror status"
      command_timeout: 30
      scan_interval: 30
      value_template: "{{{{ value_json.state }}}}"
      json_attributes:
        - code
        - message
        - running
        - run
        - last_result
        - last_success
        - last_finished
        - remote
        - vms
        - stale_vms
        - failed_vms
        - problem
        - trim
        - pools
        - upgrade
        - version
  - switch:
      name: ZFS mirror run
      unique_id: zfs_mirror_run
      icon: mdi:database-sync
      command_on: "{SSH} /opt/zfs-mirror/zfs-mirror start"
      command_off: "{SSH} /opt/zfs-mirror/zfs-mirror stop"
      command_state: "{SSH} 'systemctl is-active zfs-mirror.service || true'"
      value_template: "{{{{ value in ['active', 'activating'] }}}}"
      command_timeout: 30
      scan_interval: 30

template:
  - sensor:
      - name: ZFS mirror last success
        unique_id: zfs_mirror_last_success
        device_class: timestamp
        icon: mdi:database-check
        state: "{{{{ state_attr('{S}', 'last_success') }}}}"
        availability: "{{{{ state_attr('{S}', 'last_success') is not none }}}}"
      - name: ZFS mirror progress
        unique_id: zfs_mirror_progress
        unit_of_measurement: "%"
        icon: mdi:progress-upload
        state: "{{{{ {RUN}.get('percent', 0) }}}}"
        availability: "{{{{ state_attr('{S}', 'run') is not none }}}}"
        attributes:
          guest: "{{{{ {RUN}.get('vm') }}}}"
          disk: "{{{{ {RUN}.get('disk') }}}}"
          rate_mib_s: "{{{{ (({RUN}.get('rate') or 0) / 1048576) | round(1) }}}}"
          transferred_gib: "{{{{ (({RUN}.get('bytes_done') or 0) / 1073741824) | round(2) }}}}"
          estimated_gib: "{{{{ (({RUN}.get('bytes_total') or 0) / 1073741824) | round(2) }}}}"
          buffer_mib: "{{{{ (({RUN}.get('buffered') or 0) / 1048576) | round(0) }}}}"
      - name: ZFS mirror speed
        unique_id: zfs_mirror_rate
        device_class: data_rate
        state_class: measurement
        unit_of_measurement: "Mbit/s"
        icon: mdi:speedometer
        state: >-
          {{% if is_state_attr('{S}', 'code', 'running') %}}
            {{{{ (({RUN}.get('rate') or 0) * 8 / 1000000) | round(1) }}}}
          {{% else %}}0{{% endif %}}
        availability: "{{{{ has_value('{S}') }}}}"
"""
for vmid in a.vmids:
    v = f"((state_attr('{S}', 'vms') or {{}}).get('{vmid}') or {{}})"
    out += f"""      - name: ZFS mirror VM {vmid}
        unique_id: zfs_mirror_vm_{vmid}
        device_class: timestamp
        icon: mdi:server
        state: "{{{{ {v}.get('last_success') }}}}"
        availability: "{{{{ {v}.get('last_success') is not none }}}}"
        attributes:
          guest: "{{{{ {v}.get('name') }}}}"
          state: "{{{{ {v}.get('state') }}}}"
          error: "{{{{ {v}.get('error') }}}}"
          kind: "{{{{ {v}.get('kind') }}}}"
          size_gib: "{{{{ (({v}.get('bytes') or 0) / 1073741824) | round(2) }}}}"
          duration_s: "{{{{ {v}.get('seconds') }}}}"
          age_h: "{{{{ {v}.get('age_hours') }}}}"
          provisioned_gib: "{{{{ ((({v}.get('size') or {{}}).get('provisioned') or 0) / 1073741824) | round(1) }}}}"
          used_gib: "{{{{ ((({v}.get('size') or {{}}).get('used') or 0) / 1073741824) | round(1) }}}}"
          snapshots_gib: "{{{{ ((({v}.get('size') or {{}}).get('snapshots') or 0) / 1073741824) | round(1) }}}}"
          target_used_gib: "{{{{ (((({v}.get('size') or {{}}).get('remote_used')) or 0) / 1073741824) | round(1) }}}}"
"""
for side, label in (("local", "source"), ("remote", "target")):
    t = f"((state_attr('{S}', 'trim') or {{}}).get('{side}') or {{}})"
    out += f"""      - name: ZFS TRIM {label}
        unique_id: zfs_mirror_trim_{side}
        unit_of_measurement: "%"
        icon: mdi:harddisk
        state: "{{{{ {t}.get('percent') }}}}"
        availability: "{{{{ {t}.get('percent') is not none }}}}"
        attributes:
          host: "{{{{ {t}.get('host') }}}}"
          state: "{{{{ {t}.get('state') }}}}"
          started: "{{{{ {t}.get('started') }}}}"
          completed: "{{{{ {t}.get('completed') }}}}"
          autotrim: "{{{{ {t}.get('autotrim') }}}}"
          periodic: "{{{{ {t}.get('periodic') }}}}"
          checked: "{{{{ {t}.get('checked') }}}}"
          online: "{{{{ {t}.get('online') }}}}"
"""
for side, label in (("local", "source"), ("remote", "target")):
    pl = f"((state_attr('{S}', 'pools') or {{}}).get('{side}') or {{}})"
    out += f"""      - name: ZFS pool {label}
        unique_id: zfs_mirror_pool_{side}
        unit_of_measurement: "%"
        state_class: measurement
        icon: mdi:database
        state: "{{{{ {pl}.get('cap') }}}}"
        availability: "{{{{ {pl}.get('cap') is not none }}}}"
        attributes:
          host: "{{{{ {pl}.get('host') }}}}"
          pool: "{{{{ {pl}.get('pool') }}}}"
          size_gib: "{{{{ (({pl}.get('size') or 0) / 1073741824) | round(0) }}}}"
          alloc_gib: "{{{{ (({pl}.get('alloc') or 0) / 1073741824) | round(0) }}}}"
          free_gib: "{{{{ (({pl}.get('free') or 0) / 1073741824) | round(0) }}}}"
          fragmentation: "{{{{ {pl}.get('frag') }}}}"
          health: "{{{{ {pl}.get('health') }}}}"
          checked: "{{{{ {pl}.get('checked') }}}}"
"""
out += f"""  - binary_sensor:
      - name: ZFS mirror problem
        unique_id: zfs_mirror_problem
        device_class: problem
        icon: mdi:database-alert
        state: "{{{{ state_attr('{S}', 'problem') | default(false, true) }}}}"
        attributes:
          stale: "{{{{ state_attr('{S}', 'stale_vms') }}}}"
          failed: "{{{{ state_attr('{S}', 'failed_vms') }}}}"
          message: "{{{{ state_attr('{S}', 'message') }}}}"
"""
with open(a.out, "w", encoding="utf-8", newline="\n") as f:
    f.write(out)
print(f"{a.out} written")
