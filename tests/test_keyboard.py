"""S2 acceptance: the 2001 chiclet matrix drives the real ROM editor.

Milestones 23 (matrix in pet/keyboard.py), 25 (shift law), 28
(type_text) and the S1/S2 gates: 22 (`PRINT 9` via the ROM editor) and
31 (`10 PRINT "HELLO"` / RUN on the 2001)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")


def _roms_available():
    try:
        from pet.rom_loader import load_pet2001_roms
        load_pet2001_roms(ROMS)
        return True
    except Exception:
        return False


class TestMatrix2001(unittest.TestCase):
    """Matrix law unit tests (ROM-independent)."""

    def test_every_position_defined(self):
        from pet.keyboard import MATRIX_2001
        self.assertEqual(len(MATRIX_2001), 80)
        # rows 0-9, cols 0-7, all present
        self.assertEqual(set(MATRIX_2001),
                         {(r, c) for r in range(10) for c in range(8)})

    def test_keymap_covers_typing_set(self):
        from pet.keyboard import KEYMAP_2001
        for ch in "QWERTYUIOPASDFGHJKLZXCVBNM0123456789 ,.:-+=()\"'*":
            self.assertIn(ch, KEYMAP_2001, ch)
        # specials live in the matrix, not the char map
        from pet.keyboard import MATRIX_2001, SHIFT_L, RETURN
        self.assertEqual(MATRIX_2001[SHIFT_L], "SHIFT")
        self.assertEqual(MATRIX_2001[RETURN], "RETURN")


@unittest.skipUnless(_roms_available(), "PET 2001 ROMs not present in roms/")
class TestTypeThroughEditor(unittest.TestCase):
    def _boot(self):
        from pet.rom_loader import load_pet2001_roms
        from pet.bus_2001 import Bus2001
        from pet.machine import Machine2001
        img, char = load_pet2001_roms(ROMS)
        bus = Bus2001(img, char)
        m = Machine2001(bus)
        m.run(200000)
        self.assertIn("READY.", m.screen_text())
        return m

    def test_echo_single_key(self):
        # holding 'P' (3,4) unshifted writes the shifted-letter code 0x10
        m = self._boot()
        m.press(3, 4)
        m.run(60000)
        self.assertEqual(m.bus.screen[200], 0x10)
        m.release(3, 4)

    def test_shift_law(self):
        # milestone 25: shift+letter writes the ASCII set (0x40-0x5F),
        # unshifted writes the shifted-letter set (0x00-0x1F)
        from pet.keyboard import SHIFT_L, SHIFT_R
        for shift in (SHIFT_L, SHIFT_R):
            m = self._boot()
            m.press(*shift)
            m.press(3, 4)          # P
            m.run(60000)
            self.assertEqual(m.bus.screen[200], 0x50)
            m.release(3, 4)
            m.release(*shift)

    def test_print_9_gate(self):
        # milestone 22: the S1 acceptance gate, via the ROM editor
        m = self._boot()
        m.type_text("PRINT 9\r", hold=60000, gap=8000)
        m.run(300000)
        text = m.screen_text()
        self.assertIn(" 9", text)
        self.assertIn("READY.", text)

    def test_hello_run(self):
        # milestone 31: full S2 acceptance on the 2001
        m = self._boot()
        m.type_text('10 PRINT "HELLO"\r', hold=60000, gap=8000)
        m.run(200000)
        m.type_text("RUN\r", hold=60000, gap=8000)
        m.run(600000)
        text = m.screen_text()
        self.assertIn("HELLO", text)
        self.assertIn("READY.", text)


if __name__ == "__main__":
    unittest.main()
