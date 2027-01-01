# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 72 (Rung E headline): boot a Waterloo language (microBASIC)
from the microMonitor's disk menu, then type and run a program through
the real keyboard matrix.  Skips if the Waterloo ROMs or the language
disk are not present.

Two laws established empirically against the real ROMs [C, m72]:

* IEEE-488 channel law: the monitor's load sequence is
  LISTEN 8 SEC $F0 <spec> UNLISTEN, TALK 8 SEC $6F (one CR-terminated
  DOS status line, "00, OK,00,00" on a hit / "62, FILE NOT FOUND,00,00"
  on a miss), then TALK 8 SEC $60 for the data phase.  Without the
  status line the language boot dies after the menu command.

* Language key law: the language's own matrix scan ($DEF3: strobe row
  via $E810, read columns via $E812) yields code = 80 - (row*8+col),
  and $DE80 maps code through the unshifted table at $DF40.  Return
  ($0D, table code 52) therefore lives at matrix position (3,4) — NOT
  at the monitor's Return position (0,6).  The monitor (6502 kernal
  scan) and the Waterloo languages use different decodes of the same
  matrix.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")
DISK = os.path.join(ROOT, "disks", "Waterloo2-Language-No6702-1.d64")

# Language-layout keys used by the acceptance program [C, empirical,
# derived from the $DF40 table and confirmed by screen echo].
LANGKEYS = {
    "1": (1, 0), "0": (1, 3), "2": (0, 0), "9": (9, 3),
    " ": (8, 2), "-": (0, 3),
    "n": (7, 2), "e": (5, 1), "w": (4, 1),
    "p": (4, 6), "r": (4, 2), "i": (4, 5), "t": (5, 2),
    "u": (5, 3), "l": (3, 5), "s": (2, 1),
    "c": (6, 1), "a": (3, 0), "h": (2, 3),
    "o": (5, 5),
    "\r": (3, 4),
}


def make_superpet_with_disk():
    from pet.rom_loader import load_superpet_roms
    from pet.bus_40xx import Bus40xx
    from pet.bus_superpet import BusSuperpet, MachineSuperpet
    from pet.ieee488 import IEEE488Device, VirtualDrive
    res = load_superpet_roms(ROMS)
    if res is None:
        return None
    if not os.path.exists(DISK):
        return None
    img, char = res
    b8032 = Bus40xx(bytearray(0x7000 * b"\xff"), char,
                    screen_bytes=2048, ram_size=32768)
    bus = BusSuperpet(b8032, img)
    drv = VirtualDrive()
    drv.mount_image(DISK)
    bus.b.ieee = IEEE488Device(drv)
    return MachineSuperpet(bus)


def boot_basic(m):
    """Menu -> 'basic' -> the language kernel loads and prints Ready."""
    m.run(700000)
    m.type_text("basic\r", hold=25000, gap=5000)
    m.run(15000000)


def type_lang(m, text, hold=40000, gap=160000):
    """Type text with the LANGUAGE key layout (see LANGKEYS)."""
    for ch in text:
        row, col = LANGKEYS[ch]
        m.press(row, col)
        m.run(hold)
        m.release(row, col)
        m.run(gap)


class TestStatusChannel(unittest.TestCase):
    """The DOS message channel (sec $6F) — device level, no ROMs."""

    def setUp(self):
        from pet.ieee488 import IEEE488Device, VirtualDrive
        from tests.test_ieee488 import DevHarness
        self.dev = IEEE488Device(VirtualDrive({b"prog": b"ABC"}))
        self.h = DevHarness(self.dev)

    def _open(self):
        from pet.ieee488 import LISTEN, UNLISTEN, TALK
        h = self.h
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.send_byte(0xF0)              # SEC $F0: open channel 0
        h.atn_release()
        for ch in b"prog":
            h.send_byte(ch)
        h.atn_assert()
        h.send_byte(UNLISTEN)
        self.assertEqual(self.dev.talk_queue, b"ABC")

    def test_status_talk_serves_line_then_file_resumes(self):
        from pet.ieee488 import TALK
        self._open()
        h = self.h
        # TALK 8 SEC $6F: the DOS message channel
        h.atn_assert()
        h.send_byte(TALK | 8)
        h.send_byte(0x6F)
        self.assertEqual(self.dev.talk_queue, b"00, OK,00,00\r")
        self.assertIn("STATUS talk", " ".join(self.dev.log))
        # TALK 8 SEC $60: back to the stashed file data
        h.send_byte(TALK | 8)
        h.send_byte(0x60)
        self.assertEqual(self.dev.talk_queue, b"ABC")
        self.assertIn("FILE talk restored", " ".join(self.dev.log))

    def test_status_line_reports_file_not_found(self):
        from pet.ieee488 import LISTEN, UNLISTEN, TALK
        h = self.h
        h.atn_assert()
        h.send_byte(LISTEN | 8)
        h.send_byte(0xF0)
        h.atn_release()
        for ch in b"missing":
            h.send_byte(ch)
        h.atn_assert()
        h.send_byte(UNLISTEN)
        h.send_byte(TALK | 8)
        h.send_byte(0x6F)
        self.assertEqual(self.dev.talk_queue, b"62, FILE NOT FOUND,00,00\r")


class TestKeymapRegression(unittest.TestCase):
    def test_business_keyboard_b_and_c(self):
        """m72: the monitor's business-keyboard 'b' and 'c' positions
        were swapped against the real scan; 'basic' must type with
        the corrected KEYMAP."""
        from pet.bus_superpet import MachineSuperpet
        self.assertEqual(MachineSuperpet.KEYMAP["b"], (6, 2))
        self.assertEqual(MachineSuperpet.KEYMAP["c"], (6, 1))

    def test_language_return_position(self):
        """The language's Return is matrix (3,4) [C, empirical]:
        code = 80 - (3*8+4) = 52, table $DF40[52] = $0D."""
        self.assertEqual(LANGKEYS["\r"], (3, 4))


@unittest.skipUnless(os.path.isdir(ROMS),
                     "Waterloo/SuperPET ROMs not present")
class TestWaterlooBasicBoot(unittest.TestCase):
    """The m72 headline: a full language boot from disk.  Slow (~1 min)."""

    def test_basic_boots_and_runs_program(self):
        m = make_superpet_with_disk()
        if m is None:
            self.skipTest("Waterloo ROMs or language disk not present")
        boot_basic(m)
        text = m.screen_text()
        self.assertIn("Waterloo microBASIC", text)
        self.assertIn("30148 bytes free", text)
        self.assertIn("Ready", text)
        # a program line, stored by number...
        type_lang(m, "10 print 90-2\r")
        m.run(800000)
        # ...listed back from program space...
        type_lang(m, "list\r")
        m.run(800000)
        self.assertIn("10 print 90-2", m.screen_text())
        # ...and executed: 90-2 = 88
        type_lang(m, "run\r")
        m.run(1500000)
        text = m.screen_text()
        self.assertIn("Executing...", text)
        self.assertIn(" 88", text)
        self.assertNotIn("Syntax Error", text)


if __name__ == "__main__":
    unittest.main()
