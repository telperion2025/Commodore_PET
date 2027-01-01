# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Controller: PRG loading straight into memory, and D64/D80 images
mounted as IEEE-488 device 8 (the GUI's Load PRG / Mount disk / Save disk)."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")


def _rung_ok(rung):
    from ui.controller import verify_roms
    try:
        return verify_roms(rung, ROMS)["__ok__"]
    except Exception:
        return False


def make_prg(load, lines):
    """Tokenized BASIC program as a .prg: lines = [(number, tokens)]."""
    out = bytearray()
    addr = load
    for num, toks in lines:
        nxt = addr + 4 + len(toks) + 1
        out += bytes([nxt & 0xFF, nxt >> 8, num & 0xFF, num >> 8]) + toks + b"\0"
        addr = nxt
    out += b"\0\0"
    return bytes([load & 0xFF, load >> 8]) + bytes(out)


def PRINT(text):
    return b'\x99"' + text + b'"'


HI_PRG = make_prg(0x0401, [(10, PRINT(b"HI")), (20, PRINT(b"THERE"))])
C64_PRG = make_prg(0x0801, [(10, PRINT(b"C64 PROG"))])


def _lines(c):
    return [l for l in c.screen_text().splitlines() if l.strip()]


class _Booted:
    rung = None

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        cls.c = PetController(cls.rung, roms_dir=ROMS)
        assert cls.c.boot(max_frames=3000), cls.c.screen_text()

    def setUp(self):
        self.c.type_text("NEW\r")
        self.c.run_frames(10)

    def _run(self):
        self.c.type_text("RUN\r")
        self.c.run_frames(30)
        return _lines(self.c)


class _PrgTests(_Booted):
    def test_basic_prg_runs(self):
        start, end = self.c.load_prg(HI_PRG)
        self.assertEqual(start, 0x0401)
        self.assertEqual(end, 0x0401 + len(HI_PRG) - 2)
        self.assertEqual(self._run()[-3:], ["HI", "THERE", "READY."])

    def test_c64_basic_prg_is_relocated_and_relinked(self):
        start, end = self.c.load_prg(C64_PRG)
        self.assertEqual(start, 0x0401)
        # the first line's link now points inside the PET program
        bus = self.c._pet_bus()
        link = bus.read(0x0401) | (bus.read(0x0402) << 8)
        self.assertTrue(0x0401 < link < end, hex(link))
        self.assertEqual(self._run()[-2:], ["C64 PROG", "READY."])

    def test_machine_code_prg_goes_to_its_own_address(self):
        code = bytes([0x00, 0x18, 0xA9, 0x2A, 0x60])     # $1800: LDA #42 / RTS
        start, end = self.c.load_prg(code)
        self.assertEqual((start, end), (0x1800, 0x1803))
        bus = self.c._pet_bus()
        self.assertEqual([bus.read(0x1800 + i) for i in range(3)], [0xA9, 0x2A, 0x60])

    def test_too_large_prg_is_refused(self):
        with self.assertRaises(ValueError):
            self.c.load_prg(bytes([0x00, 0x70]) + bytes(0x2000))
        with self.assertRaises(ValueError):             # zero page / stack
            self.c.load_prg(bytes([0x00, 0x01, 0xEA]))


@unittest.skipUnless(_rung_ok("2001"), "PET 2001 ROMs not present")
class TestPrg2001(_PrgTests, unittest.TestCase):
    rung = "2001"

    def test_beyond_8k_ram_is_refused(self):
        with self.assertRaises(ValueError):
            self.c.load_prg(bytes([0x00, 0x30, 0xEA]))  # $3000 > 8K RAM

    def test_disk_refused_on_basic1(self):
        with self.assertRaises(RuntimeError):
            self.c.mount_disk("unused.d64")
        with self.assertRaises(RuntimeError):
            self.c.new_disk()


@unittest.skipUnless(_rung_ok("8032"), "PET 8032 ROMs not present")
class TestPrgAndDisk8032(_PrgTests, unittest.TestCase):
    rung = "8032"

    def _image(self):
        from pet.d64 import blank_d64, D64
        d = tempfile.mkdtemp()
        path = os.path.join(d, "test.d64")
        with open(path, "wb") as f:
            f.write(D64(blank_d64()).write_file(b"PROG", HI_PRG))
        return path

    def tearDown(self):
        self.c.unmount_disk()

    def test_mounted_disk_loads_and_runs(self):
        self.c.mount_disk(self._image())
        self.c.type_text('LOAD"PROG",8\r')
        fired = self.c.run_until(
            lambda x: _lines(x)[-1].startswith("READY")
            and "LOADING" in x.screen_text(), max_frames=600)
        self.assertTrue(fired, self.c.screen_text())
        self.assertEqual(self._run()[-3:], ["HI", "THERE", "READY."])

    def test_save_disk_writes_pet_changes(self):
        from pet.d64 import D64
        path = self._image()
        self.c.mount_disk(path)
        self.c.load_prg(make_prg(0x0401, [(10, PRINT(b"SAVED"))]))
        self.c.type_text('DSAVE"NEW"\r')
        self.c.run_until(lambda x: _lines(x)[-1].startswith("READY")
                         and "DSAVE" in x.screen_text(), max_frames=600)
        self.c.run_frames(10)
        out = os.path.join(os.path.dirname(path), "out.d64")
        self.c.save_disk(out)
        names = [e.raw_name for e in D64(open(out, "rb").read()).directory()]
        self.assertIn(b"NEW", names)
        # the original image file on disk is untouched
        names_orig = [e.raw_name for e in D64.from_file(path).directory()]
        self.assertNotIn(b"NEW", names_orig)

    def test_new_disk_formats_dsaves_and_reloads(self):
        from ui.controller import PetController
        for kind, free in (("d64", "663 BLOCKS FREE."), ("d80", "2051 BLOCKS FREE.")):
            self.c.new_disk(kind, "MY DISK", "AB")
            self.c.load_prg(make_prg(0x0401, [(10, PRINT(b"NEW DISK"))]))
            self.c.type_text('DSAVE"PROG"\r')
            self.c.run_frames(200)
            out = os.path.join(tempfile.mkdtemp(), "new." + kind)
            self.c.save_disk(out)
            c2 = PetController("8032", roms_dir=ROMS)
            c2.boot(max_frames=3000)
            c2.mount_disk(out)
            c2.type_text("DIRECTORY\r")
            c2.run_frames(200)
            listing = [l.strip() for l in _lines(c2)[-4:]]
            self.assertTrue(listing[0].startswith('0 "MY DISK'), listing)
            self.assertIn('"PROG"', listing[1])
            self.assertEqual(listing[2], free)
            c2.type_text('DLOAD"PROG"\r')
            c2.run_frames(200)
            c2.type_text("RUN\r")
            c2.run_frames(30)
            self.assertEqual(_lines(c2)[-2:], ["NEW DISK", "READY."])

    def test_unmount_and_save_without_disk(self):
        self.c.unmount_disk()
        self.assertIsNone(self.c.disk_image())
        with self.assertRaises(RuntimeError):
            self.c.save_disk(os.path.join(tempfile.mkdtemp(), "x.d64"))


if __name__ == "__main__":
    unittest.main()
