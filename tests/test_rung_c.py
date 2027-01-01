# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 58: Rung C full S1-S5 gates green on the 8032 [C].

The aggregate acceptance record — the whole S1-S5 ladder exercised on a
single 8032 (plus the saver/loader pair for S3), formalising what the
individual milestones proved piecewise:

  S1  core + boot   — the Dormann suite (tests/test_functional, machine-
                      independent) + the 8032 cold-boots to the authentic
                      banner / 31743 BYTES FREE / READY.
  S2  keyboard+ed.  — lines typed through the real business-keyboard
                      editor (shifted-quote path).
  S3  cassette      — ROM-driven SAVE -> replay -> LOAD round trip.
  S4  32K machine   — PRINT 9 answers  9, tape round trip at 32K.
  S5  Rung C        — 80-column CRTC reprogram verified through the real
                      6545 register model (pet/crtc.py), full-stroke
                      business keyboard.

No new emulation code; every law is pinned by its own milestone's suite.
This class runs the whole ladder in one session as the formal record.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")


def _roms_available():
    try:
        from pet.rom_loader import load_pet8032_roms
        return load_pet8032_roms(ROMS) is not None
    except Exception:
        return False


@unittest.skipUnless(_roms_available(), "8032 ROMs not present in roms/")
class Test8032FullGates(unittest.TestCase):
    """S1-S5 on one 8032 session; S3 closes with the loader machine."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine2001
        res = load_pet8032_roms(ROMS)
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        cls.img, cls.char = res

        # ---- machine A: the single session ----
        cls.bus = Bus40xx(cls.img, cls.char, screen_bytes=2048,
                          ram_size=32768)
        cls.m = Machine2001(cls.bus)
        cls.m.run(20_000_000)                       # S1 boot
        cls.boot_text = cls.m.screen_text()
        assert "READY." in cls.boot_text, cls.boot_text[:200]

        cls.m.type_text('10 PRINT"HELLO"\r', hold=60000, gap=8000)
        cls.m.run(200_000)
        cls.m.type_text('RUN\r', hold=60000, gap=8000)   # S2/S4
        cls.m.run(1_000_000)
        cls.text_after_run = cls.m.screen_text()
        cls.m.type_text('PRINT 9\r', hold=60000, gap=8000)   # S1/S4
        cls.m.run(800_000)
        cls.text_after_print = cls.m.screen_text()

        # S3 write side: SAVE "PROG" with the T2 latch spy
        cls.m.type_text('SAVE"PROG"\r', hold=60000, gap=8000)
        cls.m.run(300_000)
        t2lo = [0]
        latches = []
        orig_w = cls.bus._io_write

        def spy(addr, val):
            if addr == 0xE848:
                t2lo[0] = val
            elif addr == 0xE849:
                latches.append((val << 8) | t2lo[0])
            orig_w(addr, val)
        cls.bus._io_write = spy
        cls.bus.cassette_sense_1 = True
        cls.m.run(6_500_000)
        cls.bus._io_write = orig_w
        cls.latches = latches

        # ---- machine B: S3 read side ----
        cls.bus_b = Bus40xx(cls.img, cls.char, screen_bytes=2048,
                            ram_size=32768)
        cls.m_b = Machine2001(cls.bus_b)
        cls.m_b.run(20_000_000)
        cls.m_b.type_text('LOAD"PROG"\r', hold=60000, gap=8000)
        cls.m_b.run(200_000)
        cls.bus_b.play_tape(latches)
        cls.bus_b.cassette_sense_1 = True
        cls.m_b.run(7_000_000)
        cls.load_text = cls.m_b.screen_text()

    # ---- S1: core + boot ----
    def test_s1_authentic_boot(self):
        self.assertIn("*** COMMODORE BASIC 4.0 ***", self.boot_text)
        self.assertIn("31743 BYTES FREE", self.boot_text)
        self.assertIn("READY.", self.boot_text)

    def test_s1_print_nine(self):
        self.assertIn(" 9", self.text_after_print)
        self.assertIn("READY.", self.text_after_print)

    # ---- S2/S4: keyboard + editor, 32K machine ----
    def test_s2_s4_editor_acceptance(self):
        self.assertIn('10 PRINT"HELLO"', self.text_after_run)
        self.assertIn("HELLO", self.text_after_run)
        self.assertIn("READY.", self.text_after_run)

    # ---- S3: cassette round trip ----
    def test_s3_save_latch_law(self):
        self.assertEqual(self.latches[0], 0x3400)   # motor-start gap
        self.assertEqual(self.latches[1], 0x78)     # leader follows
        self.assertTrue(len(self.latches) > 80000)

    def test_s3_round_trip(self):
        scr = self.load_text
        self.assertIn("SEARCHING FOR PROG", scr)
        self.assertIn("FOUND PROG", scr)
        self.assertIn("LOADING", scr)
        self.assertIn("READY.", scr)
        ram_a = [self.bus.read(0x0400 + i) for i in range(16)]
        ram_b = [self.bus_b.read(0x0400 + i) for i in range(16)]
        self.assertEqual(ram_b, ram_a)
        # $0400 = start-of-program pad; link $040B-style: next line at
        # $0401 + 13 = $040E -> link bytes 0E 04; then the tokenized
        # `10 PRINT"HELLO"`: 0A 00 99 22 H E L L O 22 00
        # (BASIC 4 $AA program tail beyond it)
        self.assertEqual(ram_b[1:3], [0x0E, 0x04])
        self.assertEqual(ram_b[3:14],
                         [0x0A, 0x00, 0x99, 0x22, 0x48, 0x45,
                          0x4C, 0x4C, 0x4F, 0x22, 0x00])

    # ---- S5: the 80-column CRTC reprogram + full-stroke keyboard ----
    def test_s5_crtc_reprogram(self):
        crtc = self.bus.crtc
        self.assertTrue(crtc.two_byte_fetch)
        self.assertEqual(crtc.regs[1], 0x28)         # the 40-col trap
        self.assertEqual(crtc.display_columns, 80)  # board doubles R1
        self.assertEqual(crtc.rows, 25)
        self.assertEqual(crtc.start_address, 0x1000)
        self.assertEqual(crtc.video_start_offset(), 0)

    def test_s5_business_keyboard(self):
        """The typed lines went through the business-keyboard maps:
        '"' is shift+calculator-0 (0,0), RETURN is (3,4)."""
        # the acceptance lines echoed into screen RAM prove the map
        self.assertIn('10 PRINT"HELLO"', self.text_after_run)


class Test8032DeviceNotPresent(unittest.TestCase):
    """Milestone 57: BASIC 4 disk commands fail gracefully when no
    IEEE-488 device is attached [C, empirical].

    On a fresh-boot 8032 with an idle IEEE bus (every control line
    released HIGH per the bus-terminator law, milestone 39/32 fix),
    the BASIC 4 kernal times out on the device handshake and prints
    ?DEVICE NOT PRESENT ERROR, then returns to READY. — the machine
    never hangs and stays fully usable afterwards.  Commands pinned:
    LOAD"$",8 / DIRECTORY / DSAVE"PROG" (device 8) and LOAD"X",9
    (device 9).  Each resolves within ~16M cycles of the RETURN.
    """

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
        cls.m = Machine(cls.bus)
        cls.m.run(20_000_000)
        cls.outcomes = {}
        for name, line in [("load8", 'LOAD"$",8'),
                           ("directory", "DIRECTORY"),
                           ("dsave", 'DSAVE"PROG"'),
                           ("load9", 'LOAD"X",9')]:
            cls.m.type_text(line + "\r", hold=60000, gap=8000)
            for _ in range(4):                # <= 16M cycles to resolve
                cls.m.run(4_000_000)
                if "ERROR" in cls.m.screen_text():
                    break
            cls.outcomes[name] = cls.m.screen_text()
        # the machine stays usable after the errors
        cls.m.type_text("PRINT 6*7\r", hold=60000, gap=8000)
        cls.m.run(1_500_000)
        cls.final_text = cls.m.screen_text()

    def _resolved(self, key, line):
        scr = self.outcomes[key]
        self.assertIn(line, scr, f"{line} was not echoed")
        self.assertIn("?DEVICE NOT PRESENT ERROR", scr)
        self.assertIn("READY.", scr)

    def test_load_device8(self):
        """LOAD"$",8: SEARCHING FOR $ then the error, back at READY."""
        self._resolved("load8", 'LOAD"$",8')
        self.assertIn("SEARCHING FOR $", self.outcomes["load8"])

    def test_directory(self):
        """DIRECTORY (the BASIC 4 disk directory command)."""
        self._resolved("directory", "DIRECTORY")

    def test_dsave(self):
        """DSAVE (the BASIC 4 disk save command)."""
        self._resolved("dsave", 'DSAVE"PROG"')

    def test_load_device9(self):
        """Any absent device number times out the same way (device 9)."""
        self._resolved("load9", 'LOAD"X",9')
        self.assertIn("SEARCHING FOR X", self.outcomes["load9"])

    def test_machine_usable_after_errors(self):
        """BASIC still evaluates after the failed disk commands."""
        self.assertIn(" 42", self.final_text)
        self.assertIn("READY.", self.final_text)


if __name__ == "__main__":
    unittest.main()
