# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 53: the real 6545 CRTC register model (pet/crtc.py).

Two tiers:
  - ROM-free model tests: the captured power-up programs (see the
    module docstring of pet/crtc.py for the [C] boot captures) drive
    the model and pin the geometry + start-address laws, and a
    reprogram changes the derived geometry (the "programmable, not
    fixed mode" requirement).
  - ROM boot tests: the real editors push the captured register
    programs through $E880/$E881 on both machines.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")

# [C] captured power-up programs (boot 20M steps, spy on the CRTC pair)
PROGRAM_4032 = [0x31, 0x28, 0x29, 0x0F, 0x31, 0x00, 0x19, 0x25,
                0x00, 0x07, 0x00, 0x00, 0x10, 0x00, 0x00, 0x00,
                0x00, 0x00]
PROGRAM_8032 = [0x3F, 0x28, 0x32, 0x08, 0x20, 0x10, 0x19, 0x1D,
                0x00, 0x08, 0x00, 0x00, 0x10, 0x00, 0x00, 0x00,
                0x00, 0x00]


def _program(model, regs):
    for r, v in enumerate(regs):
        model.select(r)
        model.write(v)


class TestCRTCModel(unittest.TestCase):
    """ROM-free: the register model + the PET board laws."""

    def setUp(self):
        from pet.crtc import CRTC6545
        self.m40 = CRTC6545(two_byte_fetch=False)
        self.m80 = CRTC6545(two_byte_fetch=True)

    def test_register_pair_readback(self):
        m = self.m40
        m.select(4)
        m.write(0x7F)
        self.assertEqual(m.read(), 0x7F)
        m.select(0)
        self.assertEqual(m.read(), 0x00)      # untouched register reads 0

    def test_4032_program_geometry(self):
        _program(self.m40, PROGRAM_4032)
        self.assertEqual(self.m40.horizontal_total, 0x31)
        self.assertEqual(self.m40.columns, 40)
        self.assertEqual(self.m40.display_columns, 40)   # no doubled fetch
        self.assertEqual(self.m40.rows, 25)
        self.assertEqual(self.m40.scanlines_per_char, 8)  # R9=$07 + 1
        self.assertEqual(self.m40.start_address, 0x1000)
        self.assertEqual(self.m40.video_start_offset(), 0)  # window at RAM 0
        self.assertEqual(self.m40.display_bytes(), 1000)

    def test_8032_program_the_40_column_trap(self):
        """The 8032 board law: R1 stays 40; the display is 80 wide."""
        _program(self.m80, PROGRAM_8032)
        self.assertEqual(self.m80.columns, 40)             # the trap [C/PETdoc]
        self.assertEqual(self.m80.display_columns, 80)    # shifted address lines
        self.assertEqual(self.m80.rows, 25)
        self.assertEqual(self.m80.scanlines_per_char, 9)  # R9=$08 + 1
        self.assertEqual(self.m80.start_address, 0x1000)
        self.assertEqual(self.m80.video_start_offset(), 0)
        self.assertEqual(self.m80.display_bytes(), 2000)

    def test_reprogram_is_honoured(self):
        """A program change changes the derived geometry (programmable,
        not fixed mode) — including a 40->80-style widening on a
        two-byte-fetch board and a start-address move."""
        _program(self.m80, PROGRAM_8032)
        self.m80.select(1)
        self.m80.write(0x32)                # 50 raw positions
        self.assertEqual(self.m80.display_columns, 100)   # x2 fetch
        # start-address scroll by one editor row: += R1 raw positions
        _program(self.m80, PROGRAM_8032)
        self.m80.select(12)
        self.m80.write(0x10)
        self.m80.select(13)
        self.m80.write(0x28)                # +40 raw -> +80 bytes
        self.assertEqual(self.m80.video_start_offset(), 80)
        # 4032: same raw move is +40 bytes (one 40-col row)
        _program(self.m40, PROGRAM_4032)
        self.m40.select(13)
        self.m40.write(0x28)
        self.assertEqual(self.m40.video_start_offset(), 40)

    def test_cursor_address_law(self):
        _program(self.m80, PROGRAM_8032)
        self.m80.select(14)
        self.m80.write(0x10)
        self.m80.select(15)
        self.m80.write(0x28)
        self.assertEqual(self.m80.cursor_offset(), 80)     # scaled x2

    def test_killer_poke_is_harmless(self):
        """Hostile register writes only touch the register file."""
        _program(self.m40, PROGRAM_4032)
        for r, v in [(0, 0xFF), (2, 0xFF), (3, 0x0F)]:
            self.m40.select(r)
            self.m40.write(v)
        self.assertEqual(self.m40.columns, 40)             # model survives
        self.assertEqual(self.m40.regs[0], 0xFF)

    def test_write_masks(self):
        m = self.m40
        m.select(3)                         # R3 is 4-bit
        m.write(0xFF)
        self.assertEqual(m.read(), 0x0F)
        m.select(9)                         # R9 is 5-bit
        m.write(0xFF)
        self.assertEqual(m.read(), 0x1F)
        m.select(31)                        # > R17: ignored
        m.write(0xFF)


class TestCRTCBootProgram(unittest.TestCase):
    """ROM boots: the real editors push the captured programs [C]."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet4032_roms, load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine2001
        res40 = load_pet4032_roms(ROMS)
        res80 = load_pet8032_roms(ROMS)
        if res40 is None or res80 is None:
            raise unittest.SkipTest("4032/8032 ROMs not present")
        img40, ch40 = res40
        cls.bus40 = Bus40xx(img40, ch40, screen_bytes=1024, ram_size=32768)
        cls.m40 = Machine2001(cls.bus40)
        cls.m40.run(20_000_000)
        img80, ch80 = res80
        cls.bus80 = Bus40xx(img80, ch80, screen_bytes=2048, ram_size=32768)
        cls.m80 = Machine2001(cls.bus80)
        cls.m80.run(20_000_000)

    def test_4032_power_up_program(self):
        self.assertEqual(self.bus40.crtc.regs, PROGRAM_4032)
        self.assertEqual(self.bus40.crtc.display_columns, 40)
        self.assertEqual(self.bus40.crtc.rows, 25)

    def test_8032_power_up_program(self):
        self.assertEqual(self.bus80.crtc.regs, PROGRAM_8032)
        self.assertEqual(self.bus80.crtc.columns, 40)          # the trap
        self.assertEqual(self.bus80.crtc.display_columns, 80)
        self.assertEqual(self.bus80.crtc.rows, 25)

    def test_two_byte_fetch_wiring(self):
        self.assertFalse(self.bus40.crtc.two_byte_fetch)
        self.assertTrue(self.bus80.crtc.two_byte_fetch)

    def test_screen_window_follows_start_address(self):
        """screen_text reads through the CRTC window: moving R12/R13 by
        one raw row shifts the text by one display row (40/80 bytes)."""
        # 4032: write 3 marker lines, then move the window down 40 bytes
        scr = self.bus40.screen
        scr[0:5] = b"AAAA@"
        scr[40:45] = b"BBBB@"
        before = self.m40.screen_text().split("\n")[0]
        self.assertTrue(before.startswith("AAAA"))
        self.bus40.write(0xE880, 12)
        self.bus40.write(0xE881, 0x10)
        self.bus40.write(0xE880, 13)
        self.bus40.write(0xE881, 0x28)          # +40 raw = one 40-col row
        after = self.m40.screen_text().split("\n")[0]
        self.assertTrue(after.startswith("BBBB"), after[:20])
        # restore the program
        self.bus40.write(0xE880, 13)
        self.bus40.write(0xE881, 0x00)


class TestBootClearResidue(unittest.TestCase):
    """Milestone 55: the boot screen-clear loop and its residue rows
    [C, empirical].  The 8032's clear loop is CRTC-dependent: it
    clears exactly the visible window — R6 rows x R1 x 2
    two-byte-fetch columns = 2000 bytes — and leaves the 48 bytes of
    the 2K screen RAM beyond the window untouched (invisible garbage
    survives a real boot).  The 4032's clear covers its full 1K
    (window 1000 bytes; the 24 tail bytes are cleared to $20 even
    though they lie outside the window).
    """

    DIRT = 0xE5   # inverse-video @: printable garbage, never written
                  # by a normal boot

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet8032_roms(ROMS)
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        img, char = res
        cls.bus = Bus40xx(img, char, screen_bytes=2048, ram_size=32768)
        for i in range(len(cls.bus.screen)):
            cls.bus.screen[i] = cls.DIRT
        cls.m = Machine(cls.bus)
        cls.m.run(20_000_000)

    def test_8032_clear_covers_exactly_the_crtc_window(self):
        """Every window byte is cleared: no DIRT survives in
        [0, rows x R1 x 2)."""
        crtc = self.bus.crtc
        rows = crtc.regs[6]              # R6 = displayed rows (25)
        cols = crtc.regs[1] * 2          # the 40-col trap
        window = rows * cols
        self.assertEqual(window, 2000)
        self.assertEqual(crtc.display_bytes(), 2000)
        dirt = [i for i in range(window) if self.bus.screen[i] == self.DIRT]
        self.assertEqual(dirt, [], "window not fully cleared")

    def test_8032_residue_rows_survive_boot(self):
        """The 48 bytes beyond the window stay dirty: the clear loop
        is CRTC-dependent and never touches RAM outside the window."""
        res = [i for i in range(2000, 2048)
               if self.bus.screen[i] == self.DIRT]
        self.assertEqual(res, list(range(2000, 2048)),
                         "residue was unexpectedly cleared")
        # and the residue is invisible: screen_text never shows it
        self.assertNotIn("\xe5", self.m.screen_text())

    def test_8032_boot_unaffected(self):
        """The dirty pre-boot screen does not disturb a normal boot."""
        txt = self.m.screen_text()
        self.assertIn("*** COMMODORE BASIC 4.0 ***", txt)
        self.assertIn("READY.", txt)

    def test_4032_clear_covers_full_1k(self):
        """Contrast [C]: the 4032 clear loop covers the whole 1K
        screen (1024 bytes) — its 24 tail bytes beyond the 1000-byte
        window are cleared to $20, unlike the 8032's residue."""
        from pet.rom_loader import load_pet4032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        img, char = load_pet4032_roms(ROMS)
        if img is None:
            raise unittest.SkipTest("4032 ROMs not present")
        bus = Bus40xx(img, char, screen_bytes=1024, ram_size=32768)
        for i in range(len(bus.screen)):
            bus.screen[i] = self.DIRT
        m = Machine(bus)
        m.run(20_000_000)
        dirt = [i for i in range(1024) if bus.screen[i] == self.DIRT]
        self.assertEqual(dirt, [], "4032 clear left residue")
        self.assertIn("READY.", m.screen_text())


if __name__ == "__main__":
    unittest.main()
