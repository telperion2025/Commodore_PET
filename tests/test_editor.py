# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""S2 milestone 29: 2001 line-editor laws, verified against the real
BASIC 1 ROM [C, empirical — every law below was observed on the booted
ROM, not assumed]:

* The cursor is the underlying cell rendered in reverse video
  ($80 | char; a blank cell shows as $A0) and blinks at its position.
* Typing OVERWRITES in place and advances the cursor — the 2001 editor
  has no insert mode (there is no INST key on the chiclet matrix).
* DEL deletes the character LEFT of the cursor and closes up the line
  (the remainder shifts left).  At column 0 it wraps to the previous
  row's last cell without touching the line.
* SHIFT reverses cursor direction: SHIFT+CRSR-RIGHT = CRSR-LEFT,
  SHIFT+CRSR-DOWN = CRSR-UP.  Plain CRSR-DOWN keeps the column.
* HOME moves the cursor to cell 0.
* Cursor movers are silent (nothing written to the screen cell).

ROM-dependent; runs only with the PET 2001 ROMs present in roms/.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")

from pet.keyboard import SHIFT_L  # noqa: E402

CRSR_RIGHT = (0, 7)
CRSR_DOWN = (1, 6)
DEL = (1, 7)
HOME = (0, 6)
RETURN = (6, 5)

HOLD = 60000
GAP = 40000


def _roms_available():
    try:
        from pet.rom_loader import load_pet2001_roms
        load_pet2001_roms(ROMS)
        return True
    except Exception:
        return False


@unittest.skipUnless(_roms_available(), "PET 2001 ROMs not present in roms/")
class TestLineEditor(unittest.TestCase):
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

    # -- helpers -------------------------------------------------------
    def _key(self, m, pos, n=1):
        for _ in range(n):
            m.press(*pos)
            m.run(HOLD)
            m.release(*pos)
            m.run(GAP)

    def _shift_key(self, m, pos, n=1):
        m.press(*SHIFT_L)
        m.run(40000)
        for _ in range(n):
            m.press(*pos)
            m.run(HOLD)
            m.release(*pos)
            m.run(GAP)
        m.release(*SHIFT_L)
        m.run(GAP)

    def _cells(self, m, base, n):
        """Screen cells with the cursor's reverse-video bit masked off
        (the blink renders the cursor cell as $80|char)."""
        return [m.bus.screen[base + i] & 0x7F for i in range(n)]

    def _cursor(self, m):
        """Screen cells that toggle across blink samples = cursor cells."""
        snaps = []
        for _ in range(8):
            snaps.append(bytes(m.bus.screen))
            m.run(15000)
        changed = set()
        for a, b in zip(snaps, snaps[1:] + [bytes(m.bus.screen)]):
            for i in range(len(a)):
                if a[i] != b[i]:
                    changed.add(i)
        return sorted(changed)

    # -- laws ----------------------------------------------------------
    def test_cursor_is_reverse_video_of_cell(self):
        # blank cursor cell reads $A0 (reverse space) in its on-phase
        m = self._boot()
        m.type_text("AB", hold=HOLD, gap=GAP)
        # cursor at cell 202: toggle between 0x20 (off) and 0xA0 (on)
        vals = set()
        for _ in range(8):
            vals.add(m.bus.screen[202])
            m.run(15000)
        self.assertIn(0xA0, vals)
        self.assertIn(0x20, vals)

    def test_typing_overwrites_not_inserts(self):
        # ABCDE, cursor left 2 over D, type X -> ABXDE (E intact at col4)
        m = self._boot()
        m.type_text("ABCDE", hold=HOLD, gap=GAP)
        self._shift_key(m, CRSR_RIGHT, 2)
        m.type_text("X", hold=HOLD, gap=GAP)
        self.assertEqual(self._cells(m, 200, 5),
                         [0x01, 0x02, 0x03, 0x18, 0x05])  # A B C X E
        # nothing pushed right: col5 stays blank
        self.assertEqual(m.bus.screen[205] & 0x7F, 0x20)

    def test_del_deletes_left_and_closes_up(self):
        # ABCDE, cursor left 1 (between D and E), DEL -> ABCE
        m = self._boot()
        m.type_text("ABCDE", hold=HOLD, gap=GAP)
        self._shift_key(m, CRSR_RIGHT, 1)
        self._key(m, DEL)
        self.assertEqual(self._cells(m, 200, 5),
                         [0x01, 0x02, 0x03, 0x05, 0x20])  # A B C E _

    def test_del_at_col0_wraps_to_previous_row(self):
        m = self._boot()
        m.type_text("AB", hold=HOLD, gap=GAP)
        self._shift_key(m, CRSR_RIGHT, 2)     # cursor to col0 of row 5
        self._key(m, DEL)
        # line untouched; cursor wrapped up to row4 col39 (cell 199)
        self.assertEqual(self._cells(m, 200, 2), [0x01, 0x02])
        self.assertIn(199, self._cursor(m))

    def test_shift_crsr_right_is_left(self):
        m = self._boot()
        m.type_text("ABCDE", hold=HOLD, gap=GAP)
        self.assertEqual(self._cursor(m), [205])
        self._shift_key(m, CRSR_RIGHT, 2)
        self.assertEqual(self._cursor(m), [203])

    def test_shift_crsr_down_is_up(self):
        m = self._boot()
        m.type_text("AB", hold=HOLD, gap=GAP)   # cursor 202
        self._key(m, CRSR_DOWN)                  # row 6, same column -> 242
        self.assertEqual(self._cursor(m), [242])
        self._shift_key(m, CRSR_DOWN)            # back up
        self.assertEqual(self._cursor(m), [202])

    def test_crsr_down_keeps_column(self):
        m = self._boot()
        m.type_text("AB", hold=HOLD, gap=GAP)
        self._key(m, CRSR_DOWN)
        self.assertEqual(self._cursor(m), [242])  # 202 + 40

    def test_home_moves_cursor_to_cell_zero(self):
        m = self._boot()
        m.type_text("AB", hold=HOLD, gap=GAP)
        self._key(m, HOME)
        self.assertEqual(self._cursor(m), [0])

    def test_cursor_movers_are_silent(self):
        # moving right over existing text does not disturb it
        m = self._boot()
        m.type_text("AB", hold=HOLD, gap=GAP)
        self._shift_key(m, CRSR_RIGHT, 2)  # left to col0, then right back
        self._key(m, CRSR_RIGHT, 2)
        self.assertEqual(self._cells(m, 200, 2), [0x01, 0x02])

    def test_edited_line_executes(self):
        # end-to-end: PRIMT9 -> fix M to N by overwrite -> RETURN -> " 9"
        m = self._boot()
        m.type_text("PRIMT9", hold=HOLD, gap=GAP)
        self._shift_key(m, CRSR_RIGHT, 3)   # cursor over M (col 3)
        m.type_text("N", hold=HOLD, gap=GAP)
        self.assertEqual(self._cells(m, 200, 6),
                         [0x10, 0x12, 0x09, 0x0E, 0x14, 0x39])  # PRINT9
        self._key(m, RETURN)
        m.run(400000)
        text = m.screen_text()
        self.assertIn(" 9", text)
        self.assertIn("READY.", text)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(_roms_available(), "PET 2001 ROMs not present in roms/")
class TestScreenEditor(unittest.TestCase):
    """S2 milestone 30: screen-editor laws — SHIFT+HOME clear, bottom
    scroll, corner wrap — verified against the booted ROM [C, empirical]."""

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

    def _key(self, m, pos, n=1):
        for _ in range(n):
            m.press(*pos)
            m.run(HOLD)
            m.release(*pos)
            m.run(GAP)

    def _shift_key(self, m, pos, n=1):
        m.press(*SHIFT_L)
        m.run(40000)
        for _ in range(n):
            m.press(*pos)
            m.run(HOLD)
            m.release(*pos)
            m.run(GAP)
        m.release(*SHIFT_L)
        m.run(GAP)

    def _cursor(self, m):
        snaps = []
        for _ in range(8):
            snaps.append(bytes(m.bus.screen))
            m.run(15000)
        changed = set()
        for a, b in zip(snaps, snaps[1:] + [bytes(m.bus.screen)]):
            for i in range(len(a)):
                if a[i] != b[i]:
                    changed.add(i)
        return sorted(changed)

    def test_shift_home_clears_screen(self):
        # SHIFT+HOME clears the screen and homes the cursor at cell 0;
        # the banner and READY. are gone
        m = self._boot()
        self.assertEqual(m.bus.screen[0] & 0x7F, 0x2A)   # banner '*'
        self._shift_key(m, HOME)
        self.assertEqual(self._cursor(m), [0])
        for i in range(1024):
            if i != 0:
                self.assertEqual(m.bus.screen[i] & 0x7F, 0x20, hex(i))
        # and the machine stays usable after the clear
        m.type_text("PRINT 9\r", hold=HOLD, gap=GAP)
        m.run(300000)
        self.assertIn(" 9", m.screen_text())
        self.assertIn("READY.", m.screen_text())

    def test_down_at_bottom_scrolls_up(self):
        # cursor at the bottom row, one more CRSR-DOWN scrolls the screen
        # up one row; the cursor keeps its row AND column
        m = self._boot()
        m.type_text("ABC", hold=HOLD, gap=GAP)           # cursor (5,3)
        self._key(m, CRSR_DOWN, 19)                       # to row 24
        self.assertEqual(self._cursor(m), [963])
        self._key(m, CRSR_DOWN, 1)                        # scroll
        self.assertEqual(self._cursor(m), [963])          # still (24,3)
        # banner scrolled off: row 0 now blank, row 1 = old row 2
        self.assertEqual(m.bus.screen[0] & 0x7F, 0x20)
        lines = m.screen_text().splitlines()
        self.assertTrue(lines[1].strip().startswith("7167"))

    def test_typing_at_bottom_right_scrolls(self):
        # writing a char in the bottom-right cell scrolls the screen up;
        # the cursor lands at the bottom row, column 0
        m = self._boot()
        self._key(m, CRSR_DOWN, 19)
        self._key(m, CRSR_RIGHT, 39)
        m.type_text("Z", hold=HOLD, gap=GAP)
        self.assertEqual(m.bus.screen[0] & 0x7F, 0x20)   # banner gone
        self.assertEqual(self._cursor(m), [960])         # (24,0)

    def test_crsr_right_wraps_rows(self):
        # CRSR_RIGHT past the end of a row wraps to the next row, col 0
        m = self._boot()
        self._key(m, HOME)                # (0,0) on the banner row
        self._key(m, CRSR_RIGHT, 37)      # (0,37)
        self.assertEqual(self._cursor(m), [37])
        self._key(m, CRSR_RIGHT, 3)       # (1,0)
        self.assertEqual(self._cursor(m), [40])

    def test_shift_down_at_top_is_noop(self):
        # the 2001 editor scrolls UP only: SHIFT+CRSR-DOWN (up) at row 0
        # neither moves the cursor nor scrolls the screen down
        m = self._boot()
        self._key(m, HOME)
        m.run(100000)
        before = bytes(m.bus.screen)
        self._shift_key(m, CRSR_DOWN)
        m.run(100000)
        after = bytes(m.bus.screen)
        diff = [i for i in range(1024)
                if (before[i] & 0x7F) != (after[i] & 0x7F)]
        self.assertEqual(diff, [])
        self.assertEqual(self._cursor(m), [0])
