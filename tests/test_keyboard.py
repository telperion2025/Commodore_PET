# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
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


class TestGhostKeys(unittest.TestCase):
    """Milestone 24: the 2001 chiclet matrix has no diodes — the ghost-key
    connectivity law (pet.keyboard.ghost_columns), verified at the bus
    level and empirically through the real ROM editor [C]."""

    def _pb(self, key_rows, row, lock_row=0xFF):
        from pet.keyboard import ghost_columns
        return ghost_columns(key_rows, row, lock_row)

    def test_single_key_reads_normally(self):
        rows = [0xFF] * 10
        rows[2] &= ~0x01            # Q pressed
        self.assertEqual(self._pb(rows, 2), 0xFE)
        self.assertEqual(self._pb(rows, 3), 0xFF)

    def test_rectangle_ghost(self):
        # three corners of a rectangle: (2,0) (2,1) (3,0) -> ghost (3,1)
        rows = [0xFF] * 10
        rows[2] &= ~0b00000011      # Q, E
        rows[3] &= ~0b00000001      # W
        # row 2 sees Q and E (both real)
        self.assertEqual(self._pb(rows, 2), 0xFF & ~0b11)
        # row 3 sees W AND the ghost R at col 1
        self.assertEqual(self._pb(rows, 3), 0xFF & ~0b11)

    def test_diagonal_pair_no_ghost(self):
        # two keys sharing neither row nor column: no conduction path
        rows = [0xFF] * 10
        rows[2] &= ~0x01
        rows[3] &= ~0x02
        self.assertEqual(self._pb(rows, 2), 0xFE)
        self.assertEqual(self._pb(rows, 3), 0xFD)

    def test_same_row_only_no_extra_columns(self):
        # two keys in one row: both read (real), nothing else
        rows = [0xFF] * 10
        rows[4] &= ~0b0101         # A, G
        self.assertEqual(self._pb(rows, 4), 0xFF & ~0b0101)
        self.assertEqual(self._pb(rows, 5), 0xFF)

    def test_transitive_chain(self):
        # chain through four rows: (2,0) (3,0) (3,2) (4,2) — scanning
        # row 4 finds col 0 low three keys away
        rows = [0xFF] * 10
        rows[2] &= ~0x01
        rows[3] &= ~0b101
        rows[4] &= ~0b100
        self.assertEqual(self._pb(rows, 4), 0xFF & ~0b101)

    def test_lock_row_masks_row8(self):
        # shift-lock forces the left SHIFT line: lock_row bit 0 low
        rows = [0xFF] * 10
        self.assertEqual(self._pb(rows, 8, lock_row=0xFE), 0xFE)
        self.assertEqual(self._pb(rows, 8, lock_row=0xFF), 0xFF)

    def test_invalid_row_released(self):
        self.assertEqual(self._pb([0xFF] * 10, 10), 0xFF)
        self.assertEqual(self._pb([0xFF] * 10, 15), 0xFF)


@unittest.skipUnless(_roms_available(), "PET 2001 ROMs not present in roms/")
class TestGhostKeysThroughEditor(unittest.TestCase):
    """Empirical ghost behaviour via the real BASIC 1 ROM scan [C]."""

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

    def test_three_corners_type_the_ghost(self):
        # Hold Q(2,0) E(2,1) W(3,0): the scan of row 3 sees the ghost
        # R(3,1) and the real ROM types E and R (the classic ghost-key
        # artifact — the third corner, W, is blocked by its ambiguous row).
        m = self._boot()
        m.press(2, 0)
        m.press(2, 1)
        m.run(60000)
        m.press(3, 0)
        m.run(200000)
        m.release(3, 0)
        m.release(2, 1)
        m.release(2, 0)
        m.run(200000)
        lines = [l for l in m.screen_text().splitlines() if l.strip()]
        typed = lines[-1].replace("READY.", "")
        self.assertIn("E", typed)
        self.assertIn("R", typed)
        self.assertNotIn("W", typed)

    def test_normal_typing_unaffected(self):
        # with the ghost law in place, ordinary single-key typing still
        # reaches the editor (the S2 gates depend on this)
        m = self._boot()
        m.type_text("PRINT 9\r", hold=60000, gap=8000)
        m.run(300000)
        self.assertIn(" 9", m.screen_text())
        self.assertIn("READY.", m.screen_text())


def _roms_4032_available():
    from pet.rom_loader import load_pet4032_roms
    try:
        return load_pet4032_roms(ROMS) is not None
    except Exception:
        return False


def _roms_8032_available():
    from pet.rom_loader import load_pet8032_roms
    try:
        return load_pet8032_roms(ROMS) is not None
    except Exception:
        return False


def _roms_3032_available():
    from pet.rom_loader import load_pet3032_roms
    try:
        return load_pet3032_roms(ROMS) is not None
    except Exception:
        return False


class Test4032MatrixStructure(unittest.TestCase):
    """Milestone 47 (static): the 4032 graphics-keyboard matrix."""

    def test_every_position_defined(self):
        from pet.keyboard import MATRIX_4032
        self.assertEqual(len(MATRIX_4032), 80)
        self.assertEqual(set(MATRIX_4032),
                         {(r, c) for r in range(10) for c in range(8)})

    def test_specials_keep_chiclet_positions(self):
        """[C, petindex + empirical] HOME, CRSR, DEL, RETURN, both
        SHIFTs, STOP and REVERSE sit at their chiclet positions."""
        from pet.keyboard import MATRIX_4032
        self.assertEqual(MATRIX_4032[(0, 6)], "HOME")
        self.assertEqual(MATRIX_4032[(0, 7)], "CRSR_RIGHT")
        self.assertEqual(MATRIX_4032[(1, 6)], "CRSR_DOWN")
        self.assertEqual(MATRIX_4032[(1, 7)], "DEL")
        self.assertEqual(MATRIX_4032[(6, 5)], "RETURN")
        self.assertEqual(MATRIX_4032[(8, 0)], "SHIFT")
        self.assertEqual(MATRIX_4032[(8, 5)], "SHIFT")
        self.assertEqual(MATRIX_4032[(9, 4)], "STOP")
        self.assertEqual(MATRIX_4032[(9, 0)], "REVERSE")

    def test_keymap_covers_typing_set(self):
        from pet.keyboard import KEYMAP_4032
        for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" \
                  "!\"#$%&'()*+,-./:;<=>?@[\\]^_ ":
            self.assertIn(ch, KEYMAP_4032, ch)


@unittest.skipUnless(_roms_4032_available(), "4032 ROMs not present in roms/")
class Test4032KeyboardEmpirical(unittest.TestCase):
    """Milestone 47: the remap verified through the real BASIC 4
    editor — hold one matrix position, read the echoed screen byte."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet4032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine2001
        img, char = load_pet4032_roms(ROMS)
        cls.bus = Bus40xx(img, char, screen_bytes=1024, ram_size=32768)
        cls.m = Machine2001(cls.bus)
        cls.m.run(20_000_000)
        assert "READY." in cls.m.screen_text(), cls.m.screen_text()[:200]
        cls.col = [0]          # cursor column within screen row 5+

    def _echo(self, pos, shift=None):
        """Press one position, return the echoed byte at the cursor."""
        if shift:
            self.m.press(*shift)
        self.m.press(*pos)
        # 60k hold / 8k gap: the proven type_text cadence.  Longer
        # holds cross the BASIC 4 editor's auto-repeat boundary and
        # double-echo [C observed at 150k].
        self.m.run(60000)
        idx = 200 + self.col[0]
        v = self.bus.screen[idx] & 0x7F
        self.m.release(*pos)
        if shift:
            self.m.release(*shift)
        self.m.run(8000)
        self.col[0] += 1
        return v

    def test_petdoc_disputed_positions(self):
        """Milestone 26: the four positions where PETdoc's 3032/4032
        graphics-matrix table disagrees with the echo law [C]."""
        # (0,4): PETdoc lists '[', the 4032 editor echoes '('
        self.assertEqual(self._echo((0, 4)), ord("("))
        # (1,4): PETdoc lists ']', the editor echoes ')'
        self.assertEqual(self._echo((1, 4)), ord(")"))
        # (1,3): PETdoc lists '|', the editor echoes '\' ($1C)
        self.assertEqual(self._echo((1, 3)), 0x1C)
        # (1,2): PETdoc lists '\', the editor echoes "'"
        self.assertEqual(self._echo((1, 2)), ord("'"))
        # shifted, the disputed punctuation keys give graphics glyphs
        self.assertEqual(self._echo((0, 4), shift=(8, 0)), 0x68)
        self.assertEqual(self._echo((1, 4), shift=(8, 0)), 0x69)
        self.assertEqual(self._echo((1, 2), shift=(8, 0)), 0x67)
        # '[' / ']' live at (9,1)/(8,2) and echo the screen set
        self.assertEqual(self._echo((9, 1)), 0x1B)
        self.assertEqual(self._echo((8, 2)), 0x1D)

    def test_printable_glyph_law(self):
        """Every printable position echoes its documented ASCII code
        (letters as the $01-$1A letter set) [C]."""
        from pet.keyboard import MATRIX_4032
        for (r, c), g in sorted(MATRIX_4032.items()):
            if g is None or len(g) != 1:
                continue
            v = self._echo((r, c))
            # A-Z and @[\]^_ live in the shifted-letter screen set
            # ($00-$1F); every other glyph echoes its ASCII code [C]
            want = ord(g) & 0x1F if g in "@[\\]^_" or "A" <= g <= "Z" \
                else ord(g)
            self.assertEqual(v, want,
                             "position (%d,%d) glyph %r" % (r, c, g))

    def test_shift_letter_law(self):
        """[C] shift+letter writes ASCII; unshifted writes the letter
        set — same law as the 2001 (milestone 25)."""
        self.assertEqual(self._echo((2, 0)), 0x11)      # Q unshifted
        self.assertEqual(self._echo((2, 0), shift=(8, 0)), 0x51)
        self.assertEqual(self._echo((3, 4), shift=(8, 0)), 0x50)  # P
        self.assertEqual(self._echo((2, 0), shift=(8, 5)), 0x51)  # R-SHIFT

    def test_shift_graphics_glyphs(self):
        """[C] shift+digit/punctuation gives distinct graphics glyphs,
        not punctuation (dedicated punctuation keys instead)."""
        self.assertEqual(self._echo((0, 0), shift=(8, 0)), 0x61)  # !
        self.assertEqual(self._echo((6, 6), shift=(8, 0)), 0x71)  # 1
        self.assertEqual(self._echo((7, 3), shift=(8, 0)), 0x6C)  # ,
        self.assertEqual(self._echo((9, 2), shift=(8, 0)), 0x60)  # space

    def test_type_text_through_editor(self):
        """type_text uses the 4032 remap: PRINT 9 evaluates on the real
        BASIC 4 editor."""
        self.m.type_text("PRINT 9\r", hold=60000, gap=8000)
        self.m.run(500000)
        text = self.m.screen_text()
        self.assertIn(" 9", text)
        self.assertIn("READY.", text)


@unittest.skipUnless(_roms_4032_available(), "4032 ROMs not present in roms/")
class Test4032BASICAcceptance(unittest.TestCase):
    """Milestone 49: PRINT 9 and 10 PRINT"HELLO"/RUN acceptance on the
    real BASIC 4 interpreter (S4 on Rung B) [C]."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet4032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine2001
        img, char = load_pet4032_roms(ROMS)
        cls.bus = Bus40xx(img, char, screen_bytes=1024, ram_size=32768)
        cls.m = Machine2001(cls.bus)
        cls.m.run(20_000_000)
        assert "READY." in cls.m.screen_text(), cls.m.screen_text()[:200]
        # one session: the program, then RUN, then immediate PRINT 9
        cls.m.type_text('10 PRINT"HELLO"\r', hold=60000, gap=8000)
        cls.m.run(200_000)
        cls.m.type_text('RUN\r', hold=60000, gap=8000)
        cls.m.run(1_000_000)
        cls.text_after_run = cls.m.screen_text()
        cls.m.type_text('PRINT 9\r', hold=60000, gap=8000)
        cls.m.run(500_000)
        cls.text_after_print = cls.m.screen_text()

    def test_run_prints_hello(self):
        """RUN executes the stored line and prints HELLO, back to READY."""
        self.assertIn('10 PRINT"HELLO"', self.text_after_run)
        self.assertIn("RUN", self.text_after_run)
        self.assertIn("HELLO", self.text_after_run)
        self.assertIn("READY.", self.text_after_run)

    def test_print_nine_evaluates(self):
        """Immediate PRINT 9 in the same session prints 9 and READY."""
        self.assertIn(" 9", self.text_after_print)
        self.assertIn("READY.", self.text_after_print)


if __name__ == "__main__":
    unittest.main()


class Test8032MatrixStructure(unittest.TestCase):
    """Milestone 27: the business-keyboard matrix structure [C]."""

    def test_every_position_defined(self):
        from pet.keyboard import MATRIX_8032
        self.assertEqual(len(MATRIX_8032), 80)
        for r in range(10):
            for c in range(8):
                self.assertIn((r, c), MATRIX_8032)

    def test_specials(self):
        from pet.keyboard import MATRIX_8032
        want = {"RETURN": (3, 4), "SHIFT": (6, 0), "ESC": (2, 0),
                "TAB": (4, 0), "DEL": (4, 7), "RVS": (8, 0),
                "HOME": (8, 4), "REPEAT": (7, 6), "STOP": (9, 4),
                "CRSR_DOWN": (5, 4), "CRSR_RIGHT": (0, 5)}
        for name, pos in want.items():
            self.assertEqual(MATRIX_8032[pos], name, name)

    def test_both_shifts(self):
        from pet.keyboard import MATRIX_8032
        self.assertEqual(MATRIX_8032[(6, 0)], "SHIFT")
        self.assertEqual(MATRIX_8032[(6, 6)], "SHIFT")

    def test_keymap_covers_business_typing_set(self):
        """Letters, digits, business punctuation and space all type."""
        from pet.keyboard import KEYMAP_8032, SHIFTED_8032
        for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ;:,./-@[]\\^":
            self.assertIn(ch, KEYMAP_8032, ch)
        for ch in '!"#$%&\'()+*=< >?':
            ch = ch.strip()
        for ch in "!\"#$%&'()+*=<=" + "?":
            self.assertIn(ch, SHIFTED_8032, ch)


@unittest.skipUnless(_roms_8032_available(), "8032 ROMs not present in roms/")
class Test8032KeyboardEmpirical(unittest.TestCase):
    """Milestone 27: the business matrix verified on the booted 8032
    (editor edit-4-80-b-50Hz.901474-04) — hold positions, read echoes."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine2001
        img, char = load_pet8032_roms(ROMS)
        cls.bus = Bus40xx(img, char, screen_bytes=2048, ram_size=32768)
        cls.m = Machine2001(cls.bus)
        cls.m.run(20_000_000)
        assert "READY." in cls.m.screen_text(), cls.m.screen_text()[:200]

    def _cursor(self, poll=400000):
        """The editor hides the cursor while a modifier (shift/repeat)
        is held and redraws it a few frames after release — poll."""
        ran = 0
        while ran < poll:
            for i in range(len(self.bus.screen)):
                if (self.bus.screen[i] & 0x80) and \
                   (self.bus.screen[i] & 0x7F) == 0x20:
                    return i
            self.m.run(20000)
            ran += 20000
        self.fail("cursor lost")

    def _echo(self, pos, shift=False):
        c0 = self._cursor()
        if shift:
            self.m.press(6, 0)
            self.m.run(60000)
        self.m.press(*pos)
        self.m.run(60000)
        v = self.bus.screen[c0] & 0x7F
        self.m.release(*pos)
        if shift:
            self.m.release(6, 0)
        self.m.run(8000)
        return v

    def test_printable_glyph_law(self):
        """Every business-keyboard printable position echoes its
        documented code: letters the screen set, rest ASCII [C]."""
        from pet.keyboard import MATRIX_8032
        checked = 0
        for (r, c), g in sorted(MATRIX_8032.items()):
            if g is None or len(g) != 1:
                continue
            v = self._echo((r, c))
            # letters AND the @[\]^ and <-arrow keys echo the
            # shifted-letter screen set [C]; every other glyph its
            # ASCII code
            want = (ord(g) & 0x1F) if ("A" <= g <= "Z" or
                                        g in "@[\\]^" or
                                        g == "\x1f") else ord(g)
            self.assertEqual(v, want,
                             "position (%d,%d) glyph %r" % (r, c, g))
            checked += 1
        self.assertGreater(checked, 40)

    def test_shift_letter_law(self):
        """[C] shift+letter = ASCII $41-$5A; unshifted the screen set."""
        self.assertEqual(self._echo((3, 0)), 0x01)          # A
        self.assertEqual(self._echo((3, 0), shift=True), 0x41)
        self.assertEqual(self._echo((2, 1), shift=True), 0x53)  # S

    def test_shifted_digit_law(self):
        """[C] shift+calculator digits = ! \" # $ % & ' ( ) ."""
        for pos, want in [((1, 0), ord("!")), ((0, 0), ord('"')),
                          ((9, 1), ord("#")), ((1, 1), ord("$")),
                          ((0, 1), ord("%")), ((9, 2), ord("&")),
                          ((1, 2), ord("'")), ((0, 2), ord("(")),
                          ((9, 3), ord(")"))]:
            self.assertEqual(self._echo(pos, shift=True), want)

    def test_shifted_punctuation_law(self):
        """[C] shift+; : - , . / space = + * = < > ? `."""
        for pos, want in [((2, 6), ord("+")), ((9, 5), ord("*")),
                          ((0, 3), ord("=")), ((7, 3), ord("<")),
                          ((6, 3), ord(">")), ((8, 6), ord("?")),
                          ((8, 2), 0x60)]:
            self.assertEqual(self._echo(pos, shift=True), want)

    def test_type_text_acceptance(self):
        """type_text drives the business keyboard end to end: the
        shifted quote works and PRINT\"HELLO\"/RUN evaluates [C]."""
        # submit whatever the echo tests left on the input line first
        self.m.press(3, 4)          # RETURN
        self.m.run(200000)
        self.m.release(3, 4)
        self.m.run(200000)
        self.m.type_text('PRINT 9\r', hold=60000, gap=8000)
        self.m.run(800000)
        text = self.m.screen_text()
        self.assertIn(" 9", text)
        self.assertIn("READY.", text)
        self.m.type_text('10 PRINT"HELLO"\r', hold=60000, gap=8000)
        self.m.run(200000)
        self.m.type_text('RUN\r', hold=60000, gap=8000)
        self.m.run(1000000)
        text = self.m.screen_text()
        self.assertIn("HELLO", text)
        self.assertIn("READY.", text)


@unittest.skipUnless(_roms_8032_available(), "8032 ROMs not present in roms/")
class Test8032BASICAcceptance(unittest.TestCase):
    """Milestone 33: the same S4 acceptance gate as milestone 49,
    run on the 8032 (BASIC 4, business keyboard, 80-col editor) [C]."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine2001
        img, char = load_pet8032_roms(ROMS)
        cls.bus = Bus40xx(img, char, screen_bytes=2048, ram_size=32768)
        cls.m = Machine2001(cls.bus)
        cls.m.run(20_000_000)
        assert "READY." in cls.m.screen_text(), cls.m.screen_text()[:200]
        cls.m.type_text('10 PRINT"HELLO"\r', hold=60000, gap=8000)
        cls.m.run(200_000)
        cls.m.type_text('RUN\r', hold=60000, gap=8000)
        cls.m.run(1_000_000)
        cls.text_after_run = cls.m.screen_text()
        cls.m.type_text('PRINT 9\r', hold=60000, gap=8000)
        cls.m.run(800_000)
        cls.text_after_print = cls.m.screen_text()

    def test_run_prints_hello(self):
        """RUN executes the stored line and prints HELLO, back to READY."""
        self.assertIn('10 PRINT"HELLO"', self.text_after_run)
        self.assertIn("RUN", self.text_after_run)
        self.assertIn("HELLO", self.text_after_run)
        self.assertIn("READY.", self.text_after_run)

    def test_print_nine_evaluates(self):
        """Immediate PRINT 9 in the same session prints 9 and READY."""
        self.assertIn(" 9", self.text_after_print)
        self.assertIn("READY.", self.text_after_print)


@unittest.skipUnless(_roms_3032_available(), "3032 ROMs not present in roms/")
class Test3032BASICAcceptance(unittest.TestCase):
    """Milestone 32: the same S4 acceptance gate (milestone 49/33) run
    on the 3032 — BASIC 2, no CRTC, 32K, the edit-2-n.901447-24 editor
    with the graphics keyboard (matrix verified identical to the 4032
    empirically, incl. the four PETdoc-disputed positions) [C]."""

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet3032_roms
        from pet.bus_2001 import Bus2001
        from pet.machine import Machine2001
        img, char = load_pet3032_roms(ROMS)
        cls.bus = Bus2001(img, char, ram_size=32768)
        cls.m = Machine2001(cls.bus)
        cls.m.run(20_000_000)
        cls.boot_text = cls.m.screen_text()
        assert "READY." in cls.boot_text, cls.boot_text[:200]
        cls.m.type_text('10 PRINT"HELLO"\r', hold=60000, gap=8000)
        cls.m.run(200_000)
        cls.m.type_text('RUN\r', hold=60000, gap=8000)
        cls.m.run(1_000_000)
        cls.text_after_run = cls.m.screen_text()
        cls.m.type_text('PRINT 9\r', hold=60000, gap=8000)
        cls.m.run(500_000)
        cls.text_after_print = cls.m.screen_text()

    def test_authentic_banner(self):
        """The BASIC 2 power-up banner with the authentic 31743 free."""
        self.assertIn("### COMMODORE BASIC ###", self.boot_text)
        self.assertIn("31743 BYTES FREE", self.boot_text)

    def test_run_prints_hello(self):
        """RUN executes the stored line and prints HELLO, back to READY."""
        self.assertIn('10 PRINT"HELLO"', self.text_after_run)
        self.assertIn("RUN", self.text_after_run)
        self.assertIn("HELLO", self.text_after_run)
        self.assertIn("READY.", self.text_after_run)

    def test_print_nine_evaluates(self):
        """Immediate PRINT 9 in the same session prints 9 and READY."""
        self.assertIn(" 9", self.text_after_print)
        self.assertIn("READY.", self.text_after_print)


@unittest.skipUnless(_roms_8032_available(), "8032 ROMs not present in roms/")
class Test8032KeyboardAcceptance(unittest.TestCase):
    """Milestone 56: business-keyboard acceptance on the 8032 [C].

    The matrix itself was extracted empirically (milestone 27), the
    BASIC gate ran through it (milestone 33) and the typed LOAD round
    tripped (milestone 41); this is the formal acceptance record for
    the keyboard itself: lines that exercise the SHIFTED map (keys
    with no unshifted legend) and the calculator block type and
    evaluate on the real editor.  No new emulation code.
    """

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine2001
        img, char = load_pet8032_roms(ROMS)
        cls.bus = Bus40xx(img, char, screen_bytes=2048, ram_size=32768)
        cls.m = Machine2001(cls.bus)
        cls.m.run(20_000_000)
        assert "READY." in cls.m.screen_text(), cls.m.screen_text()[:200]
        # '?' has no unshifted key: SHIFT (6,0) + '/' (8,6) through the
        # SHIFTED_8032 map, and BASIC evaluates ? as PRINT
        cls.m.type_text('? "HELLO"\r', hold=60000, gap=8000)
        cls.m.run(400_000)
        cls.text_after_q = cls.m.screen_text()
        # '*' likewise is shift+';' (9,5); arithmetic through the
        # calculator-block digits evaluates
        cls.m.type_text('PRINT 6*7\r', hold=60000, gap=8000)
        cls.m.run(400_000)
        cls.text_after_mul = cls.m.screen_text()

    def test_shifted_question_prints(self):
        """Shift+/ types '?' and BASIC prints HELLO for it."""
        self.assertIn('? "HELLO"', self.text_after_q)
        self.assertIn("HELLO", self.text_after_q)
        self.assertIn("READY.", self.text_after_q)

    def test_shifted_star_evaluates(self):
        """Shift+; types '*'; PRINT 6*7 prints 42."""
        self.assertIn("PRINT 6*7", self.text_after_mul)
        self.assertIn(" 42", self.text_after_mul)
        self.assertIn("READY.", self.text_after_mul)


class TestMatrixCrossLayout(unittest.TestCase):
    """Milestone 34: cross-layout key-matrix invariants — the three
    PET layouts side by side (all ROM-independent unit tests)."""

    MATRICES = ("MATRIX_2001", "MATRIX_4032", "MATRIX_8032")

    def _mat(self, name):
        import pet.keyboard as kb
        return getattr(kb, name)

    def test_all_layouts_10x8_complete(self):
        grid = {(r, c) for r in range(10) for c in range(8)}
        for name in self.MATRICES:
            m = self._mat(name)
            self.assertEqual(len(m), 80, name)
            self.assertEqual(set(m), grid, name)

    def test_shared_special_laws(self):
        """Specials the three layouts agree on [C]: STOP (9,4),
        REVERSE/RVS at (9,0)/(8,0)-per-layout, one SHIFT at the
        left of the spacebar row."""
        for name in self.MATRICES:
            m = self._mat(name)
            self.assertEqual(m[(9, 4)], "STOP", name)
            # every layout has at least two SHIFT entries
            shifts = [pos for pos, g in m.items() if g == "SHIFT"]
            self.assertEqual(len(shifts), 2, (name, shifts))
            # every layout has exactly one RETURN
            rets = [pos for pos, g in m.items() if g == "RETURN"]
            self.assertEqual(len(rets), 1, (name, rets))

    def test_specials_diverge_as_documented(self):
        """[C] RETURN (6,5) on chiclet+graphics but (3,4) on the
        business keyboard; SHIFT (8,0)/(8,5) vs (6,0)/(6,6)."""
        self.assertEqual(self._mat("MATRIX_2001")[(6, 5)], "RETURN")
        self.assertEqual(self._mat("MATRIX_4032")[(6, 5)], "RETURN")
        self.assertEqual(self._mat("MATRIX_8032")[(3, 4)], "RETURN")
        self.assertEqual(self._mat("MATRIX_2001")[(8, 0)], "SHIFT")
        self.assertEqual(self._mat("MATRIX_2001")[(8, 5)], "SHIFT")
        self.assertEqual(self._mat("MATRIX_4032")[(8, 0)], "SHIFT")
        self.assertEqual(self._mat("MATRIX_4032")[(8, 5)], "SHIFT")
        self.assertEqual(self._mat("MATRIX_8032")[(6, 0)], "SHIFT")
        self.assertEqual(self._mat("MATRIX_8032")[(6, 6)], "SHIFT")

    def test_every_layout_types_the_full_ascii_uppercase_set(self):
        """Letters, digits and space are typeable on every layout,
        either unshifted or via the shifted map [C]."""
        import pet.keyboard as kb
        combos = [(kb.KEYMAP_2001, None),
                  (kb.KEYMAP_4032, None),
                  (kb.KEYMAP_8032, kb.SHIFTED_8032)]
        for keymap, shifted in combos:
            for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ":
                self.assertTrue(ch in keymap or
                                (shifted and ch in shifted),
                                "%r not typeable" % ch)

    def test_no_duplicate_glyph_labels(self):
        """A printable glyph labels at most one position per layout
        (the keymap first-wins law never fires).  The 8032's
        calculator-block digits are the documented exception: the
        numeric keypad duplicates 0-9 and '.' [C, milestone 27]."""
        allowed_dup = set("0123456789.")
        for name in self.MATRICES:
            m = self._mat(name)
            seen = {}
            for pos, g in sorted(m.items()):
                if g is None or len(g) != 1 or g == " ":
                    continue
                if g in seen:
                    if name == "MATRIX_8032" and g in allowed_dup:
                        continue
                self.assertNotIn(g, seen, (name, pos, g, seen.get(g)))
                seen[g] = pos


class TestKeymapSelection(unittest.TestCase):
    """Milestone 34: Machine.type_text picks the right keymap, RETURN
    and SHIFT positions per machine (ROM-independent)."""

    def _machine(self, bus):
        from pet.machine import Machine2001
        return Machine2001(bus)

    def test_2001_chiclet(self):
        from pet.bus_2001 import Bus2001
        from pet.keyboard import KEYMAP_2001
        m = self._machine(Bus2001(bytes(0x7000), bytes(0x800)))
        self.assertIs(m._keymap(), KEYMAP_2001)
        self.assertEqual(m._return_pos(), (6, 5))
        self.assertEqual(m._shift_pos(), (8, 0))
        self.assertIsNone(m._shifted_keymap())

    def test_4032_graphics(self):
        from pet.bus_40xx import Bus40xx
        from pet.keyboard import KEYMAP_4032
        m = self._machine(Bus40xx(bytes(0x7000), bytes(0x800),
                                  screen_bytes=1024, ram_size=32768))
        self.assertIs(m._keymap(), KEYMAP_4032)
        self.assertEqual(m._return_pos(), (6, 5))
        self.assertEqual(m._shift_pos(), (8, 0))
        self.assertIsNone(m._shifted_keymap())

    def test_3032_graphics(self):
        """Milestone 32: a 32K Bus2001 (the 3032) picks the graphics
        keymap; RETURN/SHIFT stay at the graphics positions; no shifted
        map (the gate types unshifted only)."""
        from pet.bus_2001 import Bus2001
        from pet.keyboard import KEYMAP_4032
        m = self._machine(Bus2001(bytes(0x7000), bytes(0x800),
                                  ram_size=32768))
        self.assertIs(m._keymap(), KEYMAP_4032)
        self.assertEqual(m._return_pos(), (6, 5))
        self.assertEqual(m._shift_pos(), (8, 0))
        self.assertIsNone(m._shifted_keymap())

    def test_8032_business(self):
        from pet.bus_40xx import Bus40xx
        from pet.keyboard import KEYMAP_8032, SHIFTED_8032
        m = self._machine(Bus40xx(bytes(0x7000), bytes(0x800),
                                  screen_bytes=2048, ram_size=32768))
        self.assertIs(m._keymap(), KEYMAP_8032)
        self.assertIs(m._shifted_keymap(), SHIFTED_8032)
        self.assertEqual(m._return_pos(), (3, 4))
        self.assertEqual(m._shift_pos(), (6, 0))
