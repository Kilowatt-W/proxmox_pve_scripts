import importlib.machinery
import importlib.util
import os
import sys
import types
import unittest

sys.modules.setdefault("fcntl", types.ModuleType("fcntl"))  # unter Windows nicht vorhanden

HERE = os.path.dirname(os.path.abspath(__file__))
loader = importlib.machinery.SourceFileLoader("zfs_mirror", os.path.join(HERE, "..", "zfs-mirror"))
spec = importlib.util.spec_from_loader("zfs_mirror", loader)
zm = importlib.util.module_from_spec(spec)
loader.exec_module(zm)

CONF_122 = """#Note
#second line
agent: 1
cores: 4
efidisk0: zfs_pool:vm-122-disk-1,efitype=4m,size=1M
ide2: local:iso/debian.iso,media=cdrom,size=600M
memory: 8192
name: web.example.com
onboot: 1
parent: replicate-20261025-112054-inc
scsi0: zfs_pool:vm-122-disk-0,discard=on,iothread=1,size=48G,ssd=1
scsi1: zfs_pool:vm-122-disk-3,discard=on,iothread=1,size=250G,ssd=1
scsi2: nfs:122/vm-122-disk-9.qcow2,replicate=0,size=1G
tags: prod;repl-ok
tpmstate0: zfs_pool:vm-122-disk-2,size=4M,version=v2.0
unused0: zfs_pool:vm-122-disk-7

[replicate-20261025-112054-inc]
scsi0: zfs_pool:vm-122-disk-0,size=48G
snaptime: 1793000000

[special:cloudinit]
ipconfig0: ip=dhcp
"""


class PureTests(unittest.TestCase):
    def test_parse_disks_qemu(self):
        disks, errors = zm.parse_disks("qemu", zm.config_main(CONF_122), {"zfs_pool": "zfs_pool"})
        self.assertEqual(errors, [])
        self.assertEqual([d for _, d in disks], [
            "zfs_pool/vm-122-disk-1", "zfs_pool/vm-122-disk-0",
            "zfs_pool/vm-122-disk-3", "zfs_pool/vm-122-disk-2"])

    def test_parse_disks_non_zfs_is_error(self):
        lines = ["scsi0: local-lvm:vm-1-disk-0,size=8G"]
        disks, errors = zm.parse_disks("qemu", lines, {"zfs_pool": "zfs_pool"})
        self.assertEqual(disks, [])
        self.assertEqual(len(errors), 1)

    def test_parse_disks_lxc(self):
        lines = ["rootfs: zfs_pool:subvol-555-disk-0,size=8G", "mp0: /mnt/data,mp=/data",
                 "mp1: zfs_pool:subvol-555-disk-1,mp=/srv,size=4G", "hostname: auth"]
        disks, errors = zm.parse_disks("lxc", lines, {"zfs_pool": "zfs_pool"})
        self.assertEqual([d for _, d in disks], ["zfs_pool/subvol-555-disk-0", "zfs_pool/subvol-555-disk-1"])

    def test_sections(self):
        self.assertEqual(zm.config_sections(CONF_122), ["replicate-20261025-112054-inc"])

    def test_replica_config(self):
        out = zm.replica_config(CONF_122)
        self.assertNotIn("[replicate", out)
        self.assertNotIn("parent:", out)
        self.assertNotIn("special:cloudinit", out)
        self.assertIn("onboot: 0\n", out)
        self.assertNotIn("onboot: 1", out)
        self.assertIn("tags: prod;replica\n", out)
        self.assertTrue(out.startswith("#Note\n#second line\n"))
        self.assertTrue(out.endswith("unused0: zfs_pool:vm-122-disk-7\n"))

    def test_replica_config_adds_missing(self):
        out = zm.replica_config("name: x\ncores: 1\n")
        self.assertIn("onboot: 0", out)
        self.assertIn("tags: replica", out)

    def test_update_note(self):
        line1 = zm.NOTE_MARKER + " → pve-b: ✅ OK"
        line2 = zm.NOTE_MARKER + " → pve-b: ❌ error"
        self.assertEqual(zm.update_note("", line1), line1)
        d = zm.update_note("My note\nmore", line1)
        self.assertEqual(d, "My note\nmore\n\n" + line1)
        self.assertEqual(zm.update_note(d, line2), "My note\nmore\n\n" + line2)

    def test_update_note_replaces_legacy_line(self):
        old = "My note\n\n**ZFS-Spiegelung** → pve-b: ✅ OK · zuletzt erfolgreich 18.12.2026 19:44"
        new = zm.NOTE_MARKER + " → pve-b: ✅ OK"
        self.assertEqual(zm.update_note(old, new), "My note\n\n" + new)

    def test_update_node_section(self):
        sec1 = zm.NODE_HEADING + " → pve-b\n\nA\n\n" + zm.NODE_END + " 3</sub>"
        sec2 = zm.NODE_HEADING + " → pve-b\n\nB\n\n" + zm.NODE_END + " 3</sub>"
        d = zm.update_node_section("https://example\n", sec1)
        self.assertEqual(d, "https://example\n\n" + sec1)
        d2 = zm.update_node_section(d + "\n\nAfter", sec2)
        self.assertEqual(d2, "https://example\n\nAfter\n\n" + sec2)

    def test_update_node_section_replaces_legacy(self):
        old = "https://example\n\n## ZFS-Spiegelung → pve-b\n\nalt\n\n" + zm.NODE_END + " 3.1.0</sub>"
        sec = zm.NODE_HEADING + " → pve-b\n\nnew\n\n" + zm.NODE_END + " 3.2.0</sub>"
        self.assertEqual(zm.update_node_section(old, sec), "https://example\n\n" + sec)

    def test_merge_tag_style(self):
        new, changed = zm.merge_tag_style("")
        self.assertTrue(changed)
        self.assertTrue(new.startswith("color-map=repl-ok:2e7d32:ffffff;"))
        new2, changed2 = zm.merge_tag_style("shape=dense,color-map=prod:ff0000;repl-ok:000000")
        self.assertTrue(changed2)
        self.assertTrue(new2.startswith("shape=dense,color-map=prod:ff0000;repl-ok:000000;"))
        _, changed3 = zm.merge_tag_style(new2)
        self.assertFalse(changed3)

    def test_vm_state(self):
        self.assertEqual(zm.vm_state({}, 8), "none")
        self.assertEqual(zm.vm_state({"result": "error", "last_success": zm.now_iso()}, 8), "error")
        self.assertEqual(zm.vm_state({"result": "ok", "last_success": zm.now_iso()}, 8), "ok")
        self.assertEqual(zm.vm_state({"result": "ok", "last_success": "2020-01-01T00:00:00+01:00"}, 8), "stale")

    def test_fmt(self):
        self.assertEqual(zm.fmt_bytes(1536), "1.5 KiB")
        self.assertEqual(zm.fmt_dur(3725), "1:02:05")
        self.assertEqual(zm.remote_dataset({"LOCAL_POOL": "a", "REMOTE_POOL": "b"}, "a/vm-1"), "b/vm-1")


    def test_parse_trim(self):
        st = """\tzfs_pool        ONLINE 0 0 0
\t  mirror-0      ONLINE 0 0 0
\t    ata-A       ONLINE 0 0 0  (21% trimmed, started at Fri Dec 18 19:55:03 2026)
\t    ata-B       ONLINE 0 0 0  (9% trimmed, suspended, started at Fri Dec 18 19:55:03 2026)
\t    ata-C       ONLINE 0 0 0  (100% trimmed, completed at Sat Dec 19 02:00:00 2026)
\t    ata-D       ONLINE 0 0 0  (untrimmed)
"""
        d = zm.parse_trim(st)
        self.assertEqual([x["state"] for x in d], ["trimming", "suspended", "completed", "untrimmed"])
        self.assertEqual([x["percent"] for x in d], [21, 9, 100, 0])
        self.assertEqual(d[2]["completed"], "Sat Dec 19 02:00:00 2026")
        s1 = zm.summarize_trim(d[:2])
        self.assertEqual((s1["state"], s1["percent"]), ("trimming", 9))
        s2 = zm.summarize_trim([d[2]])
        self.assertEqual((s2["state"], s2["percent"], s2["completed"]), ("completed", 100, "Sat Dec 19 02:00:00 2026"))
        self.assertEqual(zm.summarize_trim([])["state"], "unknown")

    def test_parse_volumes(self):
        txt = ("zfs_pool\t-\t0\t100\t50\t0\n"
               "zfs_pool/vm-100-disk-0\t1000\t-\t700\t600\t100\n"
               "zfs_pool/subvol-200-disk-0\t-\t8000\t300\t300\t0\n")
        v = zm.parse_volumes(txt)
        self.assertEqual(v["zfs_pool/vm-100-disk-0"],
                         {"provisioned": 1000, "used": 700, "referenced": 600, "snapshots": 100})
        self.assertEqual(v["zfs_pool/subvol-200-disk-0"]["provisioned"], 8000)
        self.assertEqual(v["zfs_pool"]["provisioned"], 0)

    def test_byte_buffer_order_and_limit(self):
        import threading
        buf = zm.ByteBuffer(64 * 1024)
        chunks = [bytes([i % 256]) * (1000 + i * 37 % 9000) for i in range(2000)]
        got = []

        def producer():
            for c in chunks:
                buf.put(c)
            buf.put(b"", force=True)

        t = threading.Thread(target=producer)
        t.start()
        while True:
            c = buf.get()
            if not c:
                break
            got.append(c)
        t.join()
        self.assertEqual(got, chunks)
        self.assertLessEqual(buf.peak, 64 * 1024 + 10000)

    def test_byte_buffer_close_releases_writer(self):
        import threading
        buf = zm.ByteBuffer(10)
        buf.put(b"x" * 20)
        res = []
        t = threading.Thread(target=lambda: res.append(buf.put(b"y")))
        t.start()
        buf.close()
        t.join(timeout=2)
        self.assertFalse(t.is_alive())
        self.assertEqual(res, [False])

    def test_deb_cmp(self):
        cases = [
            ("1.0", "1.0", 0), ("1.0", "1.0-0", 0), ("1.0-1", "1.0-2", -1), ("2.4.4-pve1", "2.4.4-pve2", -1),
            ("1.0~rc1", "1.0", -1), ("1.0", "1.0+deb13u1", -1), ("1:0.9", "2.0", 1), ("9.3.1", "9.3.10", -1),
            ("7.0.14-33", "7.0.14-4", 1), ("1.2a", "1.2", 1), ("1.2~", "1.2~~", 1), ("10", "9", 1),
        ]
        for a, b, want in cases:
            self.assertEqual(zm.deb_cmp(a, b), want, (a, b))
            self.assertEqual(zm.deb_cmp(b, a), -want, (b, a))

    def test_parse_apt_sim(self):
        text = """NOTE: This is only a simulation!
Inst pve-manager [9.3.1] (9.3.2 Proxmox:9.3/trixie [amd64]) []
Inst proxmox-kernel-7.0.15-1-pve-signed (7.0.15-1 Proxmox:9.3/trixie [amd64])
Inst libc6:amd64 [2.41-12] (2.41-12+deb13u1 Debian-Security:13/stable-security [amd64])
Remv foo [1.0]
Conf pve-manager (9.3.2 Proxmox:9.3/trixie [amd64])
"""
        inst, remv = zm.parse_apt_sim(text)
        self.assertEqual(inst, [("pve-manager", "9.3.1", "9.3.2"),
                                ("proxmox-kernel-7.0.15-1-pve-signed", None, "7.0.15-1"),
                                ("libc6", "2.41-12", "2.41-12+deb13u1")])
        self.assertEqual(remv, ["foo"])

    def test_upgrade_blockers(self):
        src = {"pve-manager": "9.3.2", "libc6": "2.41-12", "tailscale": "1.0"}
        inst = [("pve-manager", "9.3.1", "9.3.2"), ("libc6", "2.41-11", "2.41-12+deb13u1"),
                ("proxmox-kernel-7.0.15-1-pve-signed", None, "7.0.15-1"), ("htop", "3.3", "3.4")]
        b = zm.upgrade_blockers(inst, src)
        self.assertEqual(len(b), 2)
        self.assertTrue(b[0].startswith("libc6 "))
        self.assertTrue(b[1].startswith("proxmox-kernel-"))

    def test_upgrade_due(self):
        import argparse
        import datetime as dt
        tz = dt.timezone.utc
        first_sun = dt.datetime(2027, 1, 3, 2, 0, tzinfo=tz)
        second_sun = dt.datetime(2027, 1, 10, 2, 0, tzinfo=tz)
        monday = dt.datetime(2027, 1, 4, 0, 30, tzinfo=tz)
        none = argparse.Namespace(upgrade=None)
        cfg = dict(zm.DEFAULTS, REMOTE_UPGRADE="first-sunday")
        self.assertTrue(zm.upgrade_due(cfg, none, None, first_sun)[0])
        self.assertFalse(zm.upgrade_due(cfg, none, None, second_sun)[0])
        self.assertFalse(zm.upgrade_due(cfg, none, {"checked": "2027-01-03T03:00:00+00:00"}, monday)[0])
        self.assertTrue(zm.upgrade_due(cfg, none, {"checked": "2026-11-01T03:00:00+00:00"}, monday)[0])
        self.assertFalse(zm.upgrade_due(cfg, argparse.Namespace(upgrade=False), None, first_sun)[0])
        self.assertFalse(zm.upgrade_due(dict(zm.DEFAULTS), none, None, first_sun)[0])
        self.assertTrue(zm.upgrade_due(dict(zm.DEFAULTS), argparse.Namespace(upgrade=True), None, monday)[0])


    def test_agent_enabled(self):
        self.assertTrue(zm.agent_enabled(["name: a", "agent: 1"]))
        self.assertTrue(zm.agent_enabled(["agent: 1,freeze-fs=0,fstrim_cloned_disks=1"]))
        self.assertTrue(zm.agent_enabled(["agent: enabled=1,type=virtio"]))
        self.assertFalse(zm.agent_enabled(["agent: 0"]))
        self.assertFalse(zm.agent_enabled(["agent: enabled=0,fstrim_cloned_disks=1"]))
        self.assertFalse(zm.agent_enabled(["name: a"]))

    def test_parse_fstrim(self):
        out = '{"paths": [{"minimum": 0, "path": "/boot", "trimmed": 252242944},' \
              ' {"minimum": 0, "path": "/", "trimmed": 51246870528},' \
              ' {"path": "/mnt/x", "error": "Permission denied"},' \
              ' {"path": "/snap/a", "error": "trim not supported"}, {"path": "/snap/b", "error": "trim not supported"}]}'
        total, errors = zm.parse_fstrim(out)
        self.assertEqual(total, 252242944 + 51246870528)
        self.assertEqual(errors, ["/mnt/x: Permission denied", "2 path(s) without TRIM support"])


if __name__ == "__main__":
    unittest.main()
