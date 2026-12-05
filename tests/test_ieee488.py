"""IEEE-488 virtual drive tests (S6).

Unit tests exercise the device state machine directly (no ROMs needed).
The integration test boots the real Waterloo microMonitor ROM set with the
virtual drive attached and verifies the full IEEE-488 load transaction:
LISTEN 8 + secondary + file spec, UNLISTEN, TALK 8 + secondary, and the
talker handshake delivering the file bytes. Skips if the Waterloo ROMs
are not in roms/ (see docs/pet/rom-manifest.md).

Protocol ground truth (extracted from the ROM, see docs/pet/design-spec.md
S6): data on the bus is inverted ($FF - byte); PIA2 ORB = controller data
out, PIA2 ORA pins = device data in; CRB bit3 = controller DAV strobe
(falling edge = data valid); VIA PB bit2 = ATN (0 = asserted), bit1 =
NRFD out; device lines into VIA PB: bit0 = NDAC, bit6 = NRFD, bit7 = DAV;
controller NDAC out = PIA2 CRA bit3.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")

from pet.ieee488 import IEEE488Device, VirtualDrive, LISTEN, TALK, UNLISTEN, UNTALK

VIA_PB = 0x40          # offset selecting VIA port B
PIA2_ORA, PIA2_CRA, PIA2_ORB, PIA2_CRB = 0x20, 0x21, 0x22, 0x23


class DevHarness:
    """Drives the IEEE488Device the way the 6809 monitor ROM does."""

    def __init__(self, dev):
        self.dev = dev

    def pb(self, value):
        self.dev.io_write(VIA_PB, value)

    def atn_assert(self):
        self.pb(0xFB)   # ATN out low

    def atn_release(self):
        self.pb(0xFF)

    def _dav_edge(self, assert_dav):
        # the monitor keeps CRB at $3C (bit3 set, ORB selected)
        base, strobed = 0x3C, 0x34
        self.dev.io_write(PIA2_CRB, base)      # ensure bit3 set (DAV released)
        self.dev.io_write(PIA2_CRB, strobed if assert_dav else base)

    def send_byte(self, byte):
        """Controller -> device, per the ROM's $BE6F law."""
        self.dev.io_write(PIA2_ORB, (~byte) & 0xFF)   # inverted data
        self._dav_edge(True)                          # DAV falling
        self._dav_edge(False)                         # DAV rising
        self.dev.io_write(PIA2_ORB, 0xFF)             # data lines released

    def read_pb(self):
        return self.dev.io_read(VIA_PB, 0xFF)


class TestVirtualDrive(unittest.TestCase):
    def test_lookup_parses_pet_file_spec(self):
        d = VirtualDrive({b"setup": b"\x01"})
        d.mount_file("prog", b"\x02")
        data = d.lookup(b"1:\xffsetup,PRG")
        self.assertEqual(data, b"\x01")
        self.assertEqual(d.lookup(b"0:prog,S"), b"\x02")
        self.assertIsNone(d.lookup(b"1:\xffmissing,PRG"))

    def test_unmounted_drive_has_no_files(self):
        d = VirtualDrive()
        d.unmount()
        self.assertIsNone(d.lookup(b"setup"))


class TestDeviceListener(unittest.TestCase):
    def setUp(self):
        self.dev = IEEE488Device(VirtualDrive({b"setup": b"FILEDATA"}))
        self.h = DevHarness(self.dev)

    def test_atn_presence_response(self):
        # after ATN asserts the device must pull NRFD low (presence),
        # then release it (ready for the command byte)
        self.h.atn_assert()
        pb = self.h.read_pb()
        self.assertEqual(pb & 0x40, 0)      # NRFD low
        for _ in range(300):
            pb = self.h.read_pb()
        self.assertEqual(pb & 0x40, 0x40)   # released: ready

    def test_listen_transaction(self):
        self.h.atn_assert()
        self.h.send_byte(LISTEN | 8)        # 0x28 under ATN
        self.assertTrue(self.dev.listening)
        self.h.send_byte(0xF0)              # secondary, still under ATN
        self.h.atn_release()
        for ch in b"setup":                 # name bytes with ATN released
            self.h.send_byte(ch)
        self.h.atn_assert()
        self.h.send_byte(UNLISTEN)
        self.assertFalse(self.dev.listening)
        # file spec captured, looked up, queued for the talk phase
        self.assertIn(b"setup", bytes(self.dev.name_buf))
        self.assertEqual(self.dev.talk_queue, b"FILEDATA")
        self.assertIn("LISTEN 8", self.dev.log)
        self.assertIn("UNLISTEN", self.dev.log)

    def test_command_decode_talk_untalk(self):
        self.h.atn_assert()
        self.h.send_byte(TALK | 8)
        self.assertTrue(self.dev.talking)
        self.h.send_byte(UNTALK)
        self.assertFalse(self.dev.talking)


class TestDeviceTalker(unittest.TestCase):
    def test_talker_handshake(self):
        dev = IEEE488Device(VirtualDrive({b"p": b"AB"}))
        h = DevHarness(dev)
        # open the file first: LISTEN 8, name, UNLISTEN queues the bytes
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.atn_release()
        h.send_byte(ord("p"))
        h.atn_assert()
        h.send_byte(UNLISTEN)
        h.atn_release()
        h.atn_assert()
        h.send_byte(TALK | 8)
        h.atn_release()
        # controller receive start: NDAC out low, NRFD out high
        dev.io_write(PIA2_CRA, 0x04)      # NDAC asserted (bit3 low)
        h.pb(0xFF)                       # NRFD out released
        # device puts inverted 'A' on the pins and asserts DAV
        pb = h.read_pb()
        self.assertEqual(pb & 0x80, 0)               # DAV low
        self.assertEqual(dev.io_read(PIA2_ORA, 0), (~ord("A")) & 0xFF)
        # controller latched: NDAC released
        dev.io_write(PIA2_CRA, 0x0C)
        pb = h.read_pb()
        self.assertEqual(pb & 0x80, 0x80)             # DAV released
        # second byte
        dev.io_write(PIA2_CRA, 0x04)
        pb = h.read_pb()
        self.assertEqual(pb & 0x80, 0)
        self.assertEqual(dev.io_read(PIA2_ORA, 0), (~ord("B")) & 0xFF)
        dev.io_write(PIA2_CRA, 0x0C)
        self.assertEqual(dev.tx_count, 2)


class TestSuperpetIeeeLoad(unittest.TestCase):
    def test_monitor_loads_file_from_virtual_drive(self):
        """Full-transaction test against the real Waterloo ROM: the
        monitor must drive the IEEE bus through the complete load command
        sequence and read every byte of the served file back over the
        talker handshake."""
        from pet.rom_loader import load_superpet_roms
        from pet.bus_40xx import Bus40xx
        from pet.bus_superpet import BusSuperpet, MachineSuperpet
        res = load_superpet_roms(ROMS)
        if res is None:
            self.skipTest("Waterloo/SuperPET ROMs not present")
        img, char = res
        b8032 = Bus40xx(bytearray(0x7000 * b"\xff"), char,
                        screen_bytes=2048, ram_size=32768)
        payload = bytes(range(0x20, 0x60))
        dev = IEEE488Device(VirtualDrive({"setup": payload}))
        b8032.ieee = dev
        bus = BusSuperpet(b8032, img)
        m = MachineSuperpet(bus)
        m.run(700000)                    # boot to the Select menu
        m.type_text("setup\r", hold=25000, gap=5000)
        m.run(1500000)
        text = m.screen_text()
        # the monitor ran the IEEE transaction against our drive
        self.assertIn("Loading 'disk/1. setup'", text)
        self.assertIn("LISTEN 8", dev.log)
        self.assertIn("TALK 8", dev.log)
        self.assertIn("UNLISTEN", dev.log)
        self.assertTrue(any(e.startswith("SPEC") and "setup" in e
                           for e in dev.log))
        # every byte of the file was handed over the talker handshake
        self.assertEqual(dev.tx_count, len(payload))

    def test_diskless_boot_unchanged_without_device(self):
        """No attached device must keep the historical diskless path."""
        from pet.rom_loader import load_superpet_roms
        from pet.bus_40xx import Bus40xx
        from pet.bus_superpet import BusSuperpet, MachineSuperpet
        res = load_superpet_roms(ROMS)
        if res is None:
            self.skipTest("Waterloo/SuperPET ROMs not present")
        img, char = res
        b8032 = Bus40xx(bytearray(0x7000 * b"\xff"), char,
                        screen_bytes=2048, ram_size=32768)
        self.assertIsNone(b8032.ieee)   # default: diskless
        bus = BusSuperpet(b8032, img)
        m = MachineSuperpet(bus)
        m.run(700000)
        m.type_text("setup\r", hold=25000, gap=5000)
        m.run(1500000)
        self.assertIn("Program not found", m.screen_text())


class TestContainerMount(unittest.TestCase):
    """VirtualDrive serving files from synthetic D64/D80 containers."""

    def test_mount_d64_lookup(self):
        from tests.test_d64 import build_d64
        payload = b"\x40\x00" + b"waterloo load" * 10
        img = build_d64([("setup", payload), ("basic", b"\x00\x28abc")])
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".d64", delete=False) as f:
            f.write(img)
            path = f.name
        try:
            drv = VirtualDrive()
            # synthetic builder makes a short image; mount by name,
            # mount_image sniffs the real 174848-byte size instead
            disk = drv.mount_d64(path)
            self.assertEqual(disk.disk_name(), "LANGUAGE ONE")
            # the monitor's actual IEEE spec: drive prefix, \xff pad, ,TYPE
            self.assertEqual(drv.lookup(b"1:\xffsetup,PRG"), payload)
            self.assertEqual(drv.lookup(b"\x00setup\x00"), payload)
            self.assertIsNone(drv.lookup(b"1:\xffnosuch,PRG"))
        finally:
            os.unlink(path)

    def test_mount_d80_lookup(self):
        from tests.test_d80 import empty_image, put_sector, add_dir_entry
        from pet.d80 import _sector_offset
        img = empty_image()
        add_dir_entry(img, True, 0x02, (2, 0), "setup", 1)
        add_dir_entry(img, False, 0x01, (3, 0), "data", 1)
        put_sector(img, 2, 0, b"\x00\x40" + bytes(range(64)))
        put_sector(img, 3, 0, b"\x00\x03abc")
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".d80", delete=False) as f:
            f.write(bytes(img))
            path = f.name
        try:
            drv = VirtualDrive()
            drv.mount_image(path)   # sniffs 533248 -> D80
            self.assertEqual(len(drv.files), 2)
            self.assertIn(b"setup", drv.files)
            self.assertEqual(drv.lookup(b"1:\xffsetup,PRG"),
                             bytes(range(64)))
            self.assertEqual(drv.lookup(b"0:data,SEQ"), b"abc")
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
