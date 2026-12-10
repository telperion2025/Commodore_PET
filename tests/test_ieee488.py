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
        # controller latch step (ROM $BF00/$F1DC): NRFD low, then NDAC
        # released.  An NDAC release WITHOUT the NRFD-low latch is a
        # command-phase wiggle, not an accept (milestone 74).
        h.pb(0xFD)                       # NRFD out low (armed)
        dev.io_write(PIA2_CRA, 0x0C)
        pb = h.read_pb()
        self.assertEqual(pb & 0x80, 0x80)             # DAV released
        # second byte (controller releases NRFD again, NDAC low)
        h.pb(0xFF)
        dev.io_write(PIA2_CRA, 0x04)
        pb = h.read_pb()
        self.assertEqual(pb & 0x80, 0)
        self.assertEqual(dev.io_read(PIA2_ORA, 0), (~ord("B")) & 0xFF)
        # EOI rides the final byte (PIA1 PA bit 6, active low)
        self.assertFalse(dev.io_read(0x10, 0xFF) & 0x40)
        h.pb(0xFD)
        dev.io_write(PIA2_CRA, 0x0C)
        self.assertEqual(dev.tx_count, 2)
        # EOI released once the final byte is accepted
        self.assertTrue(dev.io_read(0x10, 0xFF) & 0x40)

    def test_command_phase_ndac_release_retracts_not_consumes(self):
        """Milestone 74 talker law: an NDAC release without the NRFD-low
        latch step (the ROM $F0D7 command-phase CRA $3C write, sent with
        ATN released between every pair of DIRECTORY reads) must take
        DAV high and hold the SAME byte -- it may not consume it, or
        the stream skews one byte per read pair."""
        dev = IEEE488Device(VirtualDrive({b"p": b"AB"}))
        h = DevHarness(dev)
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
        dev.io_write(PIA2_CRA, 0x04)
        h.pb(0xFF)
        self.assertEqual(dev.io_read(PIA2_ORA, 0), (~ord("A")) & 0xFF)
        # command-phase wiggle: NDAC released with NRFD still high
        dev.io_write(PIA2_CRA, 0x0C)
        self.assertEqual(dev.tx_count, 0)             # byte NOT consumed
        self.assertFalse(dev.dav_low)                 # DAV taken high
        # the next real handshake re-presents the SAME byte
        dev.io_write(PIA2_CRA, 0x04)
        h.pb(0xFF)
        self.assertEqual(dev.io_read(PIA2_ORA, 0), (~ord("A")) & 0xFF)
        h.pb(0xFD)
        dev.io_write(PIA2_CRA, 0x0C)
        self.assertEqual(dev.tx_count, 1)
        # and the stream continues in order
        dev.io_write(PIA2_CRA, 0x04)
        h.pb(0xFF)
        self.assertEqual(dev.io_read(PIA2_ORA, 0), (~ord("B")) & 0xFF)

    def test_bare_unlisten_holds_the_channel(self):
        """Milestone 74 channel law: a bare UNLISTEN (no preceding LISTEN
        with a fresh spec, the $F0D7 command sender's trailing byte)
        must not re-serve the file or reset the talk position."""
        dev = IEEE488Device(VirtualDrive({b"p": b"AB"}))
        h = DevHarness(dev)
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.atn_release()
        h.send_byte(ord("p"))
        h.atn_assert()
        h.send_byte(UNLISTEN)          # real serve
        h.atn_release()
        h.atn_assert()
        h.send_byte(TALK | 8)
        h.atn_release()
        dev.io_write(PIA2_CRA, 0x04)
        h.pb(0xFF)
        h.pb(0xFD)
        dev.io_write(PIA2_CRA, 0x0C)    # accept byte 0
        self.assertEqual(dev.tx_count, 1)
        # bare UNLISTEN mid-stream: channel holds
        h.atn_assert()
        h.send_byte(UNLISTEN)
        h.atn_release()
        self.assertIn("UNLISTEN (no spec; channel holds)", dev.log)
        self.assertEqual(dev.tx_count, 1)     # nothing re-served
        self.assertEqual(dev.talk_pos, 1)    # position preserved
        # the stream resumes with byte 1
        h.atn_assert()
        h.send_byte(TALK | 8)
        h.atn_release()
        dev.io_write(PIA2_CRA, 0x04)
        h.pb(0xFF)
        self.assertEqual(dev.io_read(PIA2_ORA, 0), (~ord("B")) & 0xFF)


def _dir_line(link, num, payload):
    """One line of the DOS "$" directory stream [C, milestone 74]:
    forward link, 16-bit line number (block count; 0 for the title),
    payload bytes, $00 terminator."""
    return link + bytes([num & 0xFF, num >> 8]) + payload + b"\x00"


def build_directory_stream(name=b"TESTDISK", entries=((b"PROG", 1),),
                           free=664, disk_id=b"RW", dos=b"2A"):
    """Synthetic "$" file in the real PET DOS format [C, milestone 74,
    empirical]: load address $0401, then a title line (link, line# 0,
    RVS-on $12, quote, 16-char padded name, quote, space, 2-char disk
    ID, space, 2-char DOS version), one 32-byte-style line per file
    (link, block count as line#, quoted name, PRG type), a free line
    (link, free block count as line#, "BLOCKS FREE." padded to the
    line), and the empty end-of-program link."""
    out = bytearray(b"\x01\x04")
    body = (b"\x12\x22" + name + b" " * (16 - len(name)) +
            b"\x22\x20" + disk_id + b"\x20" + dos)
    out += _dir_line(bytes([0x1F, 0x04]), 0, body)
    link = 0x3F
    for fname, blocks in entries:
        pad = 3 if len(fname) < 9 else 2
        payload = (b" " * pad + b'"' + fname + b'"' +
                   b" " * (6 - pad) + b"PRG" + b" " * 2)
        out += _dir_line(bytes([link, 0x04]), blocks, payload)
        link += 0x20
    out += _dir_line(bytes([link, 0x04]), free,
                     b"BLOCKS FREE." + b" " * 19)
    out += b"\x00\x00"
    return bytes(out)


class Test8032DiskCommands(unittest.TestCase):
    """Milestone 74: 6502-side device 8 wiring -- BASIC 4 LOAD and
    DIRECTORY on the booted 8032 with the IEEE-488 virtual drive
    attached [C, empirical, full-cycle].

    Kernal law captured from the ROM and the wire: LOAD opens the
    channel with LISTEN 8 + SEC $F0 + filename + UNLISTEN, then reads
    via TALK 8 + SEC $60 with EOI (PIA1 PA bit 6, active low, ROM
    $F1E4 BIT $E810) terminating the transfer.  DIRECTORY parses the
    drive's "$" stream without loading it: three byte-pairs are read
    for the title (load address, link, line# -- the third pair prints),
    then two pairs per file line (link, block count), printing each
    line number followed by the payload bytes up to the $00, one bus
    byte per TALK/UNTALK cycle.  The talker device law that makes this
    parse correctly: an NDAC release without the controller's NRFD-low
    latch step (the ROM $F0D7 command-phase CRA $3C write) retracts
    the byte instead of consuming it.
    """

    PRG = bytes([0x01, 0x04,             # load address $0401
                 0x0B, 0x04, 0x0A, 0x00,  # line 10
                 0x99, 0x22, 0x48, 0x49, 0x22, 0x00,  # PRINT"HI"
                 0x00, 0x00])            # end of program

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet8032_roms(ROMS)
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        img, char = res
        cls.dev = IEEE488Device(VirtualDrive({
            b"PROG": cls.PRG,
            b"$": build_directory_stream()}))
        cls.bus = Bus40xx(img, char, screen_bytes=2048, ram_size=32768)
        cls.bus.ieee = cls.dev
        cls.m = Machine(cls.bus)
        cls.m.run(20_000_000)
        cls.m.type_text('LOAD"PROG",8\r', hold=60000, gap=8000)
        cls.m.run(12_000_000)
        cls.load_text = cls.m.screen_text()
        cls.m.type_text("RUN\r", hold=60000, gap=8000)
        cls.m.run(4_000_000)
        cls.run_text = cls.m.screen_text()
        cls.m.type_text("DIRECTORY\r", hold=60000, gap=8000)
        cls.m.run(12_000_000)
        cls.dir_text = cls.m.screen_text()

    def test_load_from_device8(self):
        """LOAD"PROG",8: SEARCHING/LOADING, back at READY."""
        self.assertIn("SEARCHING FOR PROG", self.load_text)
        self.assertIn("LOADING", self.load_text)
        self.assertIn("READY.", self.load_text)
        # the tokenized program landed at $0401 (link, line 10,
        # PRINT"HI"); BASIC 4 pads the post-program tail with $AA
        self.assertEqual(bytes(self.bus.ram[0x0401:0x040D]),
                         self.PRG[2:14])
        self.assertEqual(self.bus.ram[0x040D], 0xAA)

    def test_loaded_program_runs(self):
        """RUN after the load prints the program's output."""
        self.assertIn("HI", self.run_text)
        self.assertIn("READY.", self.run_text)

    def test_directory_listing(self):
        """DIRECTORY prints the drive's "$" stream as a listing:
        title line, one line per file (block count as line number),
        free-blocks line -- the real PET DOS format."""
        self.assertIn(' 0 "TESTDISK        " RW 2A', self.dir_text)
        self.assertIn(' 1    "PROG"   PRG', self.dir_text)
        self.assertIn(" 664 BLOCKS FREE.", self.dir_text)
        self.assertIn("READY.", self.dir_text)

    def test_directory_stream_read_once_in_order(self):
        """The whole "$" stream was handed over exactly once (no
        channel restarts mid-listing) and the LOAD file too."""
        self.assertEqual(self.dev.tx_count,
                         len(build_directory_stream()) + len(self.PRG))


class TestDeviceWriteChannel(unittest.TestCase):
    """Milestone 75: the kernal's DSAVE wire law [C, empirical]:
    LISTEN 8 + SEC $F1 (OPEN channel 1) + name (with the '0:' drive
    prefix) + UNLISTEN; LISTEN 8 + SEC $61 (data, channel 1) + the
    load-address-prefixed file bytes + UNLISTEN; LISTEN 8 + SEC $E1
    (CLOSE channel 1) + UNLISTEN, which commits the file to the
    drive."""

    def _drive(self):
        return VirtualDrive()

    def _save_over_wire(self, dev, name_bytes, data):
        h = DevHarness(dev)
        # OPEN channel 1 with the name
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.send_byte(0xF1)
        h.atn_release()
        for ch in name_bytes:
            h.send_byte(ch)
        h.atn_assert()
        h.send_byte(UNLISTEN)
        # data phase
        h.atn_release()
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.send_byte(0x61)
        h.atn_release()
        for b in data:
            h.send_byte(b)
        h.atn_assert()
        h.send_byte(UNLISTEN)
        # CLOSE channel 1 -> commit
        h.atn_release()
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.send_byte(0xE1)
        h.atn_assert()
        h.send_byte(UNLISTEN)
        h.atn_release()
        return dev

    def test_dsave_commits_on_close(self):
        dev = IEEE488Device(self._drive())
        data = b"\x01\x04" + b"\x0b\x04\x0a\x00\x99\"HI\"\x00\x00\x00"
        self._save_over_wire(dev, b"0:PROG", data)
        self.assertEqual(dev.drive.files[b"PROG"], data)
        self.assertIn("WROTE b'PROG' (14 bytes)", dev.log)
        self.assertIn("OPEN ch1 b'PROG'", dev.log)
        # tx_count untouched: a save never talks
        self.assertEqual(dev.tx_count, 0)

    def test_close_without_open_is_harmless(self):
        # the kernal CLOSEs channel 0 after a LOAD: no write channel,
        # no commit, no crash
        dev = IEEE488Device(VirtualDrive({b"p": b"AB"}))
        h = DevHarness(dev)
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.send_byte(0xE0)
        h.atn_assert()
        h.send_byte(UNLISTEN)
        h.atn_release()
        self.assertIn("CLOSE ch0", dev.log)

    def test_load_still_serves_after_save_law(self):
        # the m74 read path (open channel 0) is unchanged by the
        # channel modes
        dev = IEEE488Device(VirtualDrive({b"p": b"AB"}))
        h = DevHarness(dev)
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.send_byte(0xF0)
        h.atn_release()
        h.send_byte(ord("p"))
        h.atn_assert()
        h.send_byte(UNLISTEN)
        h.atn_release()
        h.atn_assert()
        h.send_byte(TALK | 8)
        h.atn_release()
        dev.io_write(PIA2_CRA, 0x04)
        h.pb(0xFF)
        h.pb(0xFD)
        dev.io_write(PIA2_CRA, 0x0C)
        self.assertEqual(dev.tx_count, 1)


class TestContainerWriteAndDirectory(unittest.TestCase):
    """Milestone 75: store() through a mounted container writes the
    real image (BAM/chain/directory), and a '$' lookup synthesizes
    the DOS directory stream from the container."""

    def _mounted(self, blank, cls, size):
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(blank)
            path = f.name
        try:
            drv = VirtualDrive()
            drv.mount_image(path)   # sniffs the size
            self.assertIsInstance(drv.container, cls)
            return drv
        finally:
            os.unlink(path)

    def test_d64_store_and_dollar(self):
        from pet.d64 import D64, blank_d64
        drv = self._mounted(blank_d64(b"TESTDISK", b"RW"), D64, 174848)
        self.assertEqual(drv.container.blocks_free(), 664)
        stream = drv.lookup(b"$")
        # empty listing: load addr + title line + free line + end link
        # (30-byte title line, 36-byte free line)
        self.assertIn(b'TESTDISK', stream)
        self.assertEqual(len(stream), 70)
        data = b"\x01\x04" + b"\x0b\x04\x0a\x00\x99\"HI\"\x00\x00\x00"
        drv.store(b"PROG", data)
        self.assertEqual(drv.lookup(b"0:PROG,P"), data)
        self.assertEqual(drv.container.read_file("PROG"), data)
        self.assertEqual(drv.container.blocks_free(), 663)
        stream = drv.lookup(b"$")
        self.assertIn(b'"PROG"', stream)
        # 663 as the free-block line number (little-endian in the
        # stream, right after the link of the free line)
        self.assertIn(bytes([0x97, 0x02]) + b"BLOCKS FREE.", stream)

    def test_d80_store_and_dollar(self):
        from pet.d80 import D80, blank_d80
        drv = self._mounted(blank_d80(b"TESTDISK", b"RW"), D80, 533248)
        self.assertEqual(drv.container.blocks_free(), 2052)
        data = b"\x01\x04AB"
        drv.store(b"SUBLEN", data)
        self.assertEqual(drv.container.read_file("sublen"), data)
        e = drv.container.directory()[0]
        self.assertEqual((e.start_track, e.start_sector), (38, 1))
        stream = drv.lookup(b"$")
        self.assertIn(b"2C", stream)          # the 8050 DOS version
        self.assertIn(b'"SUBLEN"', stream)
        self.assertIn(bytes([0x03, 0x08]) + b"BLOCKS FREE.", stream)  # 2051


class TestFileNameResolution(unittest.TestCase):
    """Milestone 68: the CBM DOS file-name resolution law, against a
    real-format D64 image [C, empirical].  Wire facts traced on the
    booted 8032: the kernal UPPERCASES typed names before sending
    (LOAD"prog" puts the spec b'PROG' on the bus), passes wildcard
    bytes through verbatim (the DRIVE matches them), and sends the
    Waterloo monitor's 'disk/N. <name>' prefix form as a literal
    name -- so the drive resolves: exact, then case-insensitive,
    then '*'/'?' patterns, first match in disk order."""

    @classmethod
    def setUpClass(cls):
        from pet.d64 import D64, blank_d64
        img = blank_d64(b"TESTDISK", b"RW")
        d = D64(img)
        img = d.write_file(b"PROG", b"\x01\x04\x99\x22HI\x22\x00\x00\x00")
        img = D64(img).write_file(b"SECOND", b"\x01\x04\x99\x32\x22\x00\x00\x00")
        img = D64(img).write_file(b"Test3", b"\x01\x04\x99\x22THREE\x22\x00\x00\x00")
        cls.drv = VirtualDrive()
        cls.drv.container = D64(img)
        cls.drv._refresh_from_container()

    def test_exact_and_secondary_address_forms(self):
        drv = self.drv
        self.assertEqual(drv.lookup(b"PROG"), b"\x01\x04\x99\x22HI\x22\x00\x00\x00")
        self.assertEqual(drv.lookup(b"PROG,PRG"), drv.lookup(b"PROG"))
        self.assertEqual(drv.lookup(b"PROG,P"), drv.lookup(b"PROG"))
        self.assertEqual(drv.lookup(b"1:\xffPROG,PRG"), drv.lookup(b"PROG"))

    def test_case_insensitive_disk_names(self):
        # the kernal uppercases typed names, so a MIXED-CASE disk name
        # is only findable by the drive's case-insensitive law
        self.assertIsNotNone(self.drv.lookup(b"TEST3"))
        self.assertEqual(self.drv.lookup(b"TEST3"),
                         b"\x01\x04\x99\x22THREE\x22\x00\x00\x00")
        self.assertIsNone(self.drv.lookup(b"MISSING"))

    def test_wildcard_patterns(self):
        drv = self.drv
        # '?' one character, first match in disk order
        self.assertEqual(drv.lookup(b"PR?G"), drv.lookup(b"PROG"))
        self.assertEqual(drv.lookup(b"S?COND"), drv.lookup(b"SECOND"))
        # '*' matches any tail; bare '*' = the first file on the disk
        self.assertEqual(drv.lookup(b"SE*"), drv.lookup(b"SECOND"))
        self.assertEqual(drv.lookup(b"*"), drv.lookup(b"PROG"))
        self.assertEqual(drv.lookup(b"T*"), drv.lookup(b"Test3"))
        self.assertIsNone(drv.lookup(b"NOSUCH*"))

    def test_monitor_prefix(self):
        # the Waterloo microMonitor's 'disk/N. <name>' form (arriving
        # uppercased from a PET kernal)
        self.assertEqual(self.drv.lookup(b"disk/1. PROG"),
                         self.drv.lookup(b"PROG"))
        self.assertEqual(self.drv.lookup(b"DISK/1. PROG"),
                         self.drv.lookup(b"PROG"))


class Test8032NameResolution(unittest.TestCase):
    """Milestone 68 acceptance: the name-resolution law end to end
    through the real BASIC 4 kernal on the booted 8032, against a
    real-format D64 — lowercase typed names (the kernal uppercases
    them on the bus), wildcards ('?' and the classic bare '*'), and
    a mixed-case disk name [C, empirical, full-cycle]."""

    PROG = bytes([0x01, 0x04,             # load address $0401
                 0x0B, 0x04, 0x0A, 0x00,  # line 10
                 0x99, 0x22, 0x48, 0x49, 0x22, 0x00,  # PRINT"HI"
                 0x00, 0x00])
    SECOND = bytes([0x01, 0x04,
                    0x08, 0x04, 0x0A, 0x00,
                    0x99, 0x32, 0x00,           # PRINT"2" (0x32 = "2")
                    0x00, 0x00])
    TEST3 = bytes([0x01, 0x04,
                   0x0E, 0x04, 0x0A, 0x00,
                   0x99, 0x22, 0x54, 0x48, 0x52, 0x45, 0x45, 0x22, 0x00,
                   0x00, 0x00])

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        from pet.d64 import D64, blank_d64
        res = load_pet8032_roms(ROMS)
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        rom_img, char = res
        d = D64(blank_d64(b"TESTDISK", b"RW"))
        disk_img = d.write_file(b"PROG", cls.PROG)
        disk_img = D64(disk_img).write_file(b"SECOND", cls.SECOND)
        disk_img = D64(disk_img).write_file(b"Test3", cls.TEST3)
        drv = VirtualDrive()
        drv.container = D64(disk_img)
        drv._refresh_from_container()
        cls.dev = IEEE488Device(drv)
        cls.bus = Bus40xx(rom_img, char, screen_bytes=2048, ram_size=32768)
        cls.bus.ieee = cls.dev
        cls.m = Machine(cls.bus)
        cls.m.run(20_000_000)

        def do(cmd, cycles=14_000_000):
            cls.m.type_text(cmd + "\r", hold=60000, gap=8000)
            cls.m.run(cycles)
            return cls.m.screen_text()

        cls.lower_text = do('LOAD"prog",8')     # typed lowercase
        cls.m.type_text("RUN\r", hold=60000, gap=8000)
        cls.m.run(3_000_000)
        cls.lower_run = cls.m.screen_text()
        do("NEW\r", 1_000_000)
        cls.wild_text = do('LOAD"PR?G",8')
        cls.m.type_text("RUN\r", hold=60000, gap=8000)
        cls.m.run(3_000_000)
        cls.wild_run = cls.m.screen_text()
        do("NEW\r", 1_000_000)
        cls.star_text = do('LOAD"*",8')
        cls.m.type_text("RUN\r", hold=60000, gap=8000)
        cls.m.run(3_000_000)
        cls.star_run = cls.m.screen_text()
        do("NEW\r", 1_000_000)
        cls.mixed_text = do('LOAD"TEST3",8')
        cls.m.type_text("RUN\r", hold=60000, gap=8000)
        cls.m.run(3_000_000)
        cls.mixed_run = cls.m.screen_text()

    def test_lowercase_typed_name_loads(self):
        """LOAD"prog" (typed lowercase) — the kernal uppercases the
        spec on the bus and the file loads."""
        self.assertIn("SEARCHING FOR PROG", self.lower_text)
        self.assertIn("LOADING", self.lower_text)
        self.assertIn("READY.", self.lower_text)
        self.assertIn("HI", self.lower_run)

    def test_question_mark_wildcard(self):
        """LOAD"PR?G" — the '?' pattern resolves to PROG."""
        self.assertIn("SEARCHING FOR PR?G", self.wild_text)
        self.assertIn("LOADING", self.wild_text)
        self.assertIn("HI", self.wild_run)

    def test_star_loads_first_file(self):
        """LOAD"*" — the classic load-the-first-file: PROG."""
        self.assertIn("SEARCHING FOR *", self.star_text)
        self.assertIn("LOADING", self.star_text)
        self.assertIn("HI", self.star_run)

    def test_mixed_case_disk_name(self):
        """LOAD"TEST3" finds the mixed-case disk name Test3 (the
        drive-side case-insensitive law; the kernal always sends
        uppercase)."""
        self.assertIn("SEARCHING FOR TEST3", self.mixed_text)
        self.assertIn("LOADING", self.mixed_text)
        self.assertIn("THREE", self.mixed_run)


class Test8032DiskSave(unittest.TestCase):
    """Milestone 75 acceptance: DSAVE to disk from BASIC 4 on the
    booted 8032 with a blank D64 mounted — the full write round trip
    through the real kernal [C, empirical, full-cycle]."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        from pet.d64 import D64, blank_d64
        res = load_pet8032_roms(ROMS)
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        img, char = res
        cls.dev = IEEE488Device(VirtualDrive())
        cls.dev.drive.container = D64(blank_d64(b"TESTDISK", b"RW"))
        cls.dev.drive._refresh_from_container()
        cls.bus = Bus40xx(img, char, screen_bytes=2048, ram_size=32768)
        cls.bus.ieee = cls.dev
        cls.m = Machine(cls.bus)
        cls.m.run(20_000_000)
        cls.m.type_text('10 PRINT"HI"\r', hold=60000, gap=8000)
        cls.m.run(2_000_000)
        cls.m.type_text('DSAVE"PROG"\r', hold=60000, gap=8000)
        cls.m.run(20_000_000)
        cls.save_text = cls.m.screen_text()
        cls.saved_image = cls.dev.drive.container.image
        cls.m.type_text("NEW\r", hold=60000, gap=8000)
        cls.m.run(1_000_000)
        cls.m.type_text('LOAD"PROG",8\r', hold=60000, gap=8000)
        cls.m.run(12_000_000)
        cls.load_text = cls.m.screen_text()
        cls.m.type_text("RUN\r", hold=60000, gap=8000)
        cls.m.run(4_000_000)
        cls.run_text = cls.m.screen_text()
        cls.m.type_text("DIRECTORY\r", hold=60000, gap=8000)
        cls.m.run(16_000_000)
        cls.dir_text = cls.m.screen_text()

    def test_dsave_writes_the_disk(self):
        """DSAVE returns cleanly and the file is IN THE IMAGE: a fresh
        D64 over the saved bytes lists PROG with the right payload."""
        from pet.d64 import D64
        self.assertIn("DSAVE\"PROG\"", self.save_text)
        self.assertIn("READY.", self.save_text)
        d = D64(self.saved_image)
        entries = d.directory()
        self.assertEqual([e.name for e in entries], ["PROG"])
        self.assertEqual(entries[0].ftype, "PRG")
        self.assertTrue(entries[0].closed)
        self.assertEqual(entries[0].size_sectors, 1)
        self.assertEqual(d.read_file("PROG"),
                         b"\x01\x04" + b"\x0b\x04\x0a\x00"
                         b"\x99\"HI\"\x00\x00\x00")
        self.assertEqual(d.blocks_free(), 663)

    def test_saved_file_loads_and_runs(self):
        """NEW + LOAD"PROG",8 + RUN: the save round-trips through the
        kernal — the loaded program runs and prints its output."""
        self.assertIn("SEARCHING FOR PROG", self.load_text)
        self.assertIn("LOADING", self.load_text)
        self.assertIn("READY.", self.load_text)
        self.assertIn("HI", self.run_text)

    def test_directory_lists_the_saved_file(self):
        """DIRECTORY synthesizes the '$' stream from the container:
        title, the PROG line, and the decremented free count."""
        self.assertIn(' 0 "TESTDISK        " RW 2A', self.dir_text)
        self.assertIn(' 1    "PROG"   PRG', self.dir_text)
        self.assertIn(" 663 BLOCKS FREE.", self.dir_text)
        self.assertIn("READY.", self.dir_text)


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




WATERLOO_D64 = os.path.join(ROOT, "disks", "Waterloo-Language-1.d64")


@unittest.skipUnless(os.path.exists(WATERLOO_D64),
                     "Waterloo-Language-1.d64 not present in disks/ (m69)")
class TestWaterlooRealDisk(unittest.TestCase):
    """Milestone 70: genuine Waterloo bytes through the IEEE-488 handshake.

    The real v1 language disk (zimmers Waterloo-Language-1.d64, disk title
    'LANGUAGES/1 OF 3', m69 manifest md5 1c6272fd48527312fb32ca38932871c0)
    mounted through the real D64 parser.  Two genuine laws:

    - the monitor's boot request 'setup' is NOT on the language disk (the
      real disk answers FILE NOT PRESENT; 'setup' lives on the Waterloo
      system disk, which the archive does not carry) — the miss path is
      itself the authentic answer [C, empirical: directory = LOADER only];
    - the disk's genuine first (and only) file LOADER (1293 bytes, load
      address $0070) is served through the FULL talker handshake,
      byte-for-byte, from the real container.

    The SuperPET/6809 full-cycle variant (real microMonitor typing
    'loader' with this disk mounted) stays with the Waterloo-ROM tests.
    """

    @classmethod
    def setUpClass(cls):
        from pet.d64 import D64
        cls.disk = D64.from_file(WATERLOO_D64)
        cls.loader = cls.disk.read_file("LOADER")
        cls.drive = VirtualDrive()
        cls.drive.mount_image(WATERLOO_D64)
        cls.dev = IEEE488Device(cls.drive)
        cls.h = DevHarness(cls.dev)

    def test_real_disk_identity(self):
        self.assertEqual(self.disk.disk_name(), "LANGUAGES/1 OF 3")
        entries = self.disk.directory()
        self.assertEqual([e.name for e in entries], ["LOADER"])
        self.assertEqual(len(self.loader), 1293)
        # genuine load address in the file header: $0070
        self.assertEqual(self.loader[:2], b"\x70\x00")

    def test_monitor_specs_against_the_real_disk(self):
        # the microMonitor's genuine spec forms (m68 law) on real bytes
        self.assertEqual(self.drive.lookup(b"1:\xffloader,PRG"), self.loader)
        self.assertEqual(self.drive.lookup(b"\x00LOADER\x00"), self.loader)
        self.assertEqual(self.drive.lookup(b"1:\xffload*,PRG"), self.loader)
        self.assertEqual(self.drive.lookup(b"loader"), self.loader)
        # the miss law: the monitor's 'setup' is not on this disk
        self.assertIsNone(self.drive.lookup(b"1:\xffsetup,PRG"))
        self.assertIsNone(self.drive.lookup(b"setup"))

    def test_genuine_loader_served_through_full_handshake(self):
        """Every one of the 1293 genuine bytes crosses the talker
        handshake (DAV/NRFD/NDAC per byte, EOI on the final byte)."""
        h, dev = self.h, self.dev
        # LISTEN phase carries the genuine monitor spec
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.send_byte(0xF0)                     # secondary: channel 0
        h.atn_release()
        for ch in b"1:\xffloader,PRG":        # spec bytes with ATN released
            h.send_byte(ch)
        h.atn_assert()
        h.send_byte(UNLISTEN)
        h.atn_release()
        self.assertEqual(dev.talk_queue, self.loader)
        # TALK phase: accept every byte with the ROM latch law
        h.atn_assert()
        h.send_byte(TALK | 8)
        h.send_byte(0x60)                     # secondary: read channel
        h.atn_release()
        dev.io_write(PIA2_CRA, 0x04)           # NDAC asserted (bit3 low)
        h.pb(0xFF)                             # NRFD out released
        received = bytearray()
        n = len(self.loader)
        for i in range(n):
            pb = h.read_pb()
            self.assertEqual(pb & 0x80, 0, "DAV low: byte %d valid" % i)
            received.append((~dev.io_read(PIA2_ORA, 0)) & 0xFF)
            # EOI rides the final byte only (PIA1 PA bit 6, active low)
            eoi = dev.io_read(0x10, 0xFF) & 0x40
            self.assertEqual(eoi, 0 if i == n - 1 else 0x40,
                             "EOI law at byte %d" % i)
            # accept: NRFD-low latch step, then NDAC released
            h.pb(0xFD)
            dev.io_write(PIA2_CRA, 0x0C)
            if i < n - 1:
                # re-arm for the next byte
                h.pb(0xFF)
                dev.io_write(PIA2_CRA, 0x04)
        self.assertEqual(bytes(received), self.loader)
        self.assertEqual(dev.tx_count, n)
        # EOI released once the final byte is accepted
        self.assertTrue(dev.io_read(0x10, 0xFF) & 0x40)


@unittest.skipUnless(os.path.exists(WATERLOO_D64),
                     "Waterloo-Language-1.d64 not present in disks/ (m69)")
class TestWaterlooDirectoryOn8032(unittest.TestCase):
    """Milestone 70, machine leg: the REAL disk's directory served
    through the booted 8032 (BASIC 4 DIRECTORY -> kernal '
    IEEE talker -> screen).  The genuine title and the genuine LOADER
    line cross the real handshake without any synthetic content."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet8032_roms(ROMS)
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        rom_img, char = res
        drv = VirtualDrive()
        drv.mount_image(WATERLOO_D64)
        cls.dev = IEEE488Device(drv)
        cls.bus = Bus40xx(rom_img, char, screen_bytes=2048, ram_size=32768)
        cls.bus.ieee = cls.dev
        cls.m = Machine(cls.bus)
        cls.m.run(20_000_000)
        cls.m.type_text("DIRECTORY\r", hold=60000, gap=8000)
        cls.m.run(16_000_000)

    def test_directory_lists_the_real_waterloo_disk(self):
        text = self.m.screen_text()
        # the genuine disk title and its one genuine file
        self.assertIn("LANGUAGES/1 OF 3", text)
        self.assertIn("LOADER", text)
        self.assertIn("READY.", text)
        # the transaction ran over the bus: full DIRECTORY talk cycles
        self.assertIn("TALK 8", self.dev.log)
        self.assertTrue(any(e.startswith("SPEC") for e in self.dev.log))
        # the genuine one-file ' title line + LOADER line +
        # blocks-free = 94 bytes on the real disk [C, empirical]
        self.assertEqual(self.dev.tx_count, 94)
        self.assertIn("BLOCKS FREE", text)


if __name__ == "__main__":
    unittest.main()
 stream ->
    IEEE talker -> screen).  The genuine title and the genuine LOADER
    line cross the real handshake without any synthetic content."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet8032_roms(ROMS)
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        rom_img, char = res
        drv = VirtualDrive()
        drv.mount_image(WATERLOO_D64)
        cls.dev = IEEE488Device(drv)
        cls.bus = Bus40xx(rom_img, char, screen_bytes=2048, ram_size=32768)
        cls.bus.ieee = cls.dev
        cls.m = Machine(cls.bus)
        cls.m.run(20_000_000)
        cls.m.type_text("DIRECTORY\r", hold=60000, gap=8000)
        cls.m.run(16_000_000)

    def test_directory_lists_the_real_waterloo_disk(self):
        text = self.m.screen_text()
        # the genuine disk title and its one genuine file
        self.assertIn("LANGUAGES/1 OF 3", text)
        self.assertIn("LOADER", text)
        self.assertIn("READY.", text)
        # the transaction ran over the bus: full DIRECTORY talk cycles
        self.assertIn("TALK 8", self.dev.log)
        self.assertTrue(any(e.startswith("SPEC") for e in self.dev.log))
        # the genuine one-file '
    unittest.main()
 stream: title line + LOADER line +
        # blocks-free = 94 bytes on the real disk [C, empirical]
        self.assertEqual(self.dev.tx_count, 94)
        self.assertIn("BLOCKS FREE", text)


if __name__ == "__main__":
    unittest.main()
 stream: title line + LOADER line +
        # blocks-free = 94 bytes on the real disk [C, empirical]
        self.assertEqual(self.dev.tx_count, 94)
        self.assertIn("BLOCKS FREE", text)


if __name__ == "__main__":
    unittest.main()
 stream ->
    IEEE talker -> screen).  The genuine title and the genuine LOADER
    line cross the real handshake without any synthetic content."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet8032_roms(ROMS)
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        rom_img, char = res
        drv = VirtualDrive()
        drv.mount_image(WATERLOO_D64)
        cls.dev = IEEE488Device(drv)
        cls.bus = Bus40xx(rom_img, char, screen_bytes=2048, ram_size=32768)
        cls.bus.ieee = cls.dev
        cls.m = Machine(cls.bus)
        cls.m.run(20_000_000)
        cls.m.type_text("DIRECTORY\r", hold=60000, gap=8000)
        cls.m.run(16_000_000)

    def test_directory_lists_the_real_waterloo_disk(self):
        text = self.m.screen_text()
        # the genuine disk title and its one genuine file
        self.assertIn("LANGUAGES/1 OF 3", text)
        self.assertIn("LOADER", text)
        self.assertIn("READY.", text)
        # the transaction ran over the bus: full DIRECTORY talk cycles
        self.assertIn("TALK 8", self.dev.log)
        self.assertTrue(any(e.startswith("SPEC") for e in self.dev.log))
        # the genuine one-file '
    unittest.main()
 stream: title line + LOADER line +
        # blocks-free = 94 bytes on the real disk [C, empirical]
        self.assertEqual(self.dev.tx_count, 94)
        self.assertIn("BLOCKS FREE", text)


if __name__ == "__main__":
    unittest.main()
