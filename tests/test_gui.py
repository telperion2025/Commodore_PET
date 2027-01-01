# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestones 77 (ROM picker with md5 gate) + 78 (keysym tables for all
three matrices), tested headless per the S7 GUI law: Tk only draws and
forwards; every decision lives in controller/keysym code."""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")


def _local_rungs():
    try:
        from ui.controller import verify_roms
    except ImportError:
        return []
    return [r for r in ("2001", "3032", "4032", "8032", "8096")
            if verify_roms(r, ROMS)["__ok__"]]


# ---------------------------------------------------------------------------
# Milestone 77 — ROM picker logic

class TestPickerRows(unittest.TestCase):
    def test_rows_ok_for_local_rungs(self):
        from ui.tk_frontend import picker_rows
        for rung in _local_rungs():
            rows, ok = picker_rows(rung, ROMS)
            self.assertTrue(ok, rung)
            self.assertTrue(rows)
            for name, status, md5 in rows:
                self.assertEqual(status, "ok", (rung, name))
                self.assertEqual(len(md5), 32)

    def test_rows_report_corruption(self):
        from ui.tk_frontend import picker_rows
        tmp = tempfile.mkdtemp()
        try:
            for name in os.listdir(ROMS):
                shutil.copy(os.path.join(ROMS, name), tmp)
            victim = os.path.join(tmp, "kernal-4.901465-22.bin")
            with open(victim, "ab") as f:
                f.write(b"\x00")
            rows, ok = picker_rows("8032", tmp)
            self.assertFalse(ok)
            statuses = {name: status for name, status, _ in rows}
            self.assertEqual(statuses["kernal-4.901465-22.bin"], "mismatch")
        finally:
            shutil.rmtree(tmp)

    def test_tk_guard_is_lazily_imported(self):
        """PetGui must fail with GuiUnavailable (not an import crash)
        when Tk/display is unusable — this environment has no display."""
        from ui.tk_frontend import GuiUnavailable, tkinter_available
        from ui.controller import PetController
        if tkinter_available():
            self.skipTest("display available; guard not exercisable")
        from ui.tk_frontend import PetGui
        with self.assertRaises(GuiUnavailable):
            PetGui("2001", roms_dir=ROMS,
                   controller=PetController("2001", roms_dir=ROMS))


# ---------------------------------------------------------------------------
# Milestone 78 — keysym tables

class TestKeysymTables(unittest.TestCase):
    def test_letters_map_case_insensitively_unshifted(self):
        from ui.keysyms import build_keysym_table
        for rung in ("2001", "3032", "4032", "8032"):
            t = build_keysym_table(rung)
            self.assertIn("a", t)
            self.assertIn("A", t)
            self.assertEqual(t["a"], t["A"])
            self.assertFalse(t["a"][2])

    def test_positions_match_the_empirical_matrices(self):
        """Every table entry must be the ROM-verified matrix position —
        the tables are built from pet.keyboard, they cannot drift."""
        from ui.keysyms import build_keysym_table, GLYPH_TO_KEYSYM
        from pet.keyboard import KEYMAP_2001, KEYMAP_4032, KEYMAP_8032
        for rung, base in (("2001", KEYMAP_2001), ("3032", KEYMAP_4032),
                           ("4032", KEYMAP_4032), ("8032", KEYMAP_8032)):
            t = build_keysym_table(rung)
            for glyph, pos in base.items():
                if len(glyph) != 1 or glyph.isalpha():
                    continue
                name = ("space" if glyph == " "
                        else GLYPH_TO_KEYSYM.get(glyph, glyph))
                self.assertIn(name, t, (rung, glyph))
                self.assertEqual(t[name][:2], pos, (rung, glyph))

    def test_return_and_shift_positions_per_rung(self):
        from ui.keysyms import build_keysym_table
        self.assertEqual(build_keysym_table("2001")["Return"][:2], (6, 5))
        self.assertEqual(build_keysym_table("4032")["Return"][:2], (6, 5))
        # business keyboard: RETURN (3,4), L-SHIFT (6,0) [C, m27]
        self.assertEqual(build_keysym_table("8032")["Return"][:2], (3, 4))
        self.assertEqual(build_keysym_table("8032")["Shift_L"][:2], (6, 0))
        self.assertEqual(build_keysym_table("2001")["Shift_L"][:2], (8, 0))

    def test_8032_shifted_legends_carry_shift(self):
        from ui.keysyms import build_keysym_table, GLYPH_TO_KEYSYM
        t = build_keysym_table("8032")
        for glyph in ('!', '"', '#', '$', '%', '&', "'", '(', ')',
                      '+', '*', '=', '<', '>', '?', '`'):
            name = GLYPH_TO_KEYSYM[glyph]
            self.assertIn(name, t, glyph)
            row, col, shift = t[name]
            self.assertTrue(shift, glyph)
        # unshifted legends on the same keys stay unshifted
        self.assertFalse(t["semicolon"][2])
        self.assertFalse(t["colon"][2])
        self.assertFalse(t["minus"][2])
        self.assertFalse(t["slash"][2])

    def test_all_rungs_have_tables(self):
        from ui.keysyms import all_rung_tables
        tables = all_rung_tables()
        for rung in ("2001", "3032", "4032", "8032", "8096", "superpet"):
            self.assertTrue(tables[rung], rung)
            self.assertIn("Return", tables[rung])
            self.assertIn("space", tables[rung])
            self.assertIn("a", tables[rung])


@unittest.skipUnless("2001" in _local_rungs(), "verified PET 2001 ROMs not present")
class TestKeysymEndToEnd(unittest.TestCase):
    """Keysym-driven typing must behave exactly like machine.type_text
    on the real booted ROM (2001, cheap boot)."""

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        from ui.keysyms import build_keysym_table
        cls.c = PetController("2001", roms_dir=ROMS)
        cls.c.boot(max_frames=200)
        cls.table = build_keysym_table("2001")

    def _type_keysym(self, keysym):
        row, col, needs_shift = self.table[keysym]
        srow, scol = self.table["Shift_L"][:2]
        if needs_shift:
            self.c.press(srow, scol)
        self.c.press(row, col)
        self.c.run_frames(30)              # hold = 60k steps, type_text law
        self.c.release(row, col)
        if needs_shift:
            self.c.release(srow, scol)
        self.c.run_frames(4)               # gap = 8k steps

    def test_print_9_typed_through_keysyms(self):
        for keysym in ("P", "R", "I", "N", "T", "space", "9"):
            self._type_keysym(keysym)
        before = self.c.screen_text()
        self.assertIn("PRINT 9", before)
        self._type_keysym("Return")
        fired = self.c.run_until(
            lambda c: any(line.strip() == "9" and not line.startswith("PRINT")
                         for line in c.machine.screen_text().splitlines()),
            max_frames=400)
        self.assertTrue(fired, self.c.screen_text())


if __name__ == "__main__":
    unittest.main()
