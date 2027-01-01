# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""GUI keyboard path: host keysyms -> KeyQueue -> PET matrix, with the
real editor ROMs reading the keys.  Everything is pushed in one burst,
as a fast typist or a paste delivers it."""

import os
import sys
import types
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


class _KeysTest:
    rung = None

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        from ui.keysyms import build_keysym_table
        cls.c = PetController(cls.rung, roms_dir=ROMS)
        assert cls.c.boot(max_frames=3000)
        cls.table = build_keysym_table(cls.rung)

    def setUp(self):
        from ui.keyqueue import KeyQueue
        self.q = KeyQueue(self.c, self.table["Shift_L"][:2])
        self._keys(["Return"])          # fresh line

    def _keys(self, keysyms):
        """Feed keysyms exactly as the GUI does (modifiers dropped), then
        run frames until the queue drains."""
        from ui.tk_frontend import PetGui
        for k in keysyms:
            if k in PetGui.MODIFIERS:
                continue
            self.q.push(*self.table[k])
        while self.q.busy():
            self.q.step()
            self.c.run_frames(1, record=False)
        self.c.run_frames(10, record=False)

    def _line(self):
        lines = [l.rstrip() for l in self.c.screen_text().splitlines()
                 if l.strip()]
        return lines[-1] if lines else ""

    def _printables(self):
        from ui.keysyms import GLYPH_TO_KEYSYM
        name_to_glyph = {v: k for k, v in GLYPH_TO_KEYSYM.items()}
        glyphs = []
        for ks in self.table:
            if len(ks) == 1 and (ks.isdigit() or ks.isupper()):
                glyphs.append(ks)
            elif ks in name_to_glyph and name_to_glyph[ks] not in '"`':
                # '"' toggles quote mode; '`' (8032 shift+space) shows as a
                # graphics glyph that screen_text renders as '·' 
                glyphs.append(name_to_glyph[ks])
        return sorted(set(glyphs))

    def test_every_printable_key_in_one_burst(self):
        from ui.keysyms import GLYPH_TO_KEYSYM
        glyphs = self._printables()
        self.assertGreater(len(glyphs), 40)
        keysyms = [GLYPH_TO_KEYSYM.get(g, g) for g in glyphs]
        self._keys(keysyms)
        # the typed line wraps on a 40-column screen: read every row it uses
        cols = 80 if self.rung == "8032" else 40
        rows = [l.rstrip() for l in self.c.screen_text().splitlines()]
        rows = [l for l in rows if l.strip()]
        n = -(-len(glyphs) // cols)
        typed = "".join(r.ljust(cols) for r in rows[-n:]).rstrip()
        self.assertEqual(typed.upper(), "".join(glyphs).upper())
        self._keys(["Return"])

    def test_host_shift_is_ignored_and_backspace_deletes(self):
        # the host sends Shift_L before '(' (shift+9 on a Mac); the PET
        # must still get the plain '(' key on its own matrix position
        self._keys(["A", "Shift_L", "parenleft", "B", "BackSpace"])
        self.assertEqual(self._line().upper(), "A(")
        self._keys(["Return"])

    def test_cursor_keys_move_the_editor_cursor(self):
        self._keys(["X", "Y", "Left", "Left", "Z"])   # Z overwrites X
        self.assertEqual(self._line().upper(), "ZY")
        self._keys(["Return"])


@unittest.skipUnless(_rung_ok("2001"), "PET 2001 ROMs not present")
class TestKeys2001(_KeysTest, unittest.TestCase):
    rung = "2001"


@unittest.skipUnless(_rung_ok("4032"), "PET 4032 ROMs not present")
class TestKeys4032(_KeysTest, unittest.TestCase):
    rung = "4032"


@unittest.skipUnless(_rung_ok("8032"), "PET 8032 ROMs not present")
class TestKeys8032(_KeysTest, unittest.TestCase):
    rung = "8032"


class TestEventTranslation(unittest.TestCase):
    """PetGui._keysym_for: the typed character wins over the keysym."""

    def _gui(self, rung):
        from ui.keysyms import build_keysym_table
        from ui.tk_frontend import PetGui
        g = PetGui.__new__(PetGui)          # no window needed
        g.keysym_table = build_keysym_table(rung)
        return g

    def _ev(self, keysym, char=""):
        return types.SimpleNamespace(keysym=keysym, char=char)

    def test_char_wins_over_keysym(self):
        g = self._gui("2001")
        # a synthetic event: key code 0 ('a') carrying the character '('
        self.assertEqual(g._keysym_for(self._ev("a", "(")), "parenleft")
        self.assertEqual(g._keysym_for(self._ev("a", "P")), "P")
        self.assertEqual(g._keysym_for(self._ev("space", " ")), "space")
        self.assertEqual(g._keysym_for(self._ev("9", "(")), "parenleft")

    def test_non_printing_keys_use_keysym(self):
        g = self._gui("2001")
        self.assertEqual(g._keysym_for(self._ev("Return", "\r")), "Return")
        self.assertEqual(g._keysym_for(self._ev("BackSpace", "\x08")), "BackSpace")
        self.assertEqual(g._keysym_for(self._ev("Left", "")), "Left")

    def test_modifiers_and_unmapped_are_dropped(self):
        g = self._gui("2001")
        self.assertIsNone(g._keysym_for(self._ev("Shift_L", "")))
        self.assertIsNone(g._keysym_for(self._ev("Meta_L", "")))
        self.assertIsNone(g._keysym_for(self._ev("braceleft", "{")))  # no '{' key
        self.assertIsNone(g._keysym_for(self._ev("F5", "")))


class TestQueueTiming(unittest.TestCase):
    def test_one_key_at_a_time_with_shift_around_it(self):
        from ui.keyqueue import KeyQueue
        log = []
        ctl = types.SimpleNamespace(press=lambda r, c: log.append(("dn", r, c)),
                                    release=lambda r, c: log.append(("up", r, c)))
        q = KeyQueue(ctl, (8, 0))
        q.push(1, 1)
        q.push(2, 2, True)
        frames = []
        while q.busy():
            n = len(log)
            q.step()
            frames.append(log[n:])
        events = [e for f in frames for e in f]
        self.assertEqual(events, [("dn", 1, 1), ("up", 1, 1),
                                  ("dn", 8, 0), ("dn", 2, 2), ("up", 2, 2),
                                  ("up", 8, 0)])
        # never two matrix edges in the same frame
        self.assertTrue(all(len(f) <= 1 for f in frames))
        # key 2 waits for key 1's gap; SHIFT leads and trails by LEAD frames
        idx = {e: i for i, f in enumerate(frames) for e in f}
        self.assertEqual(idx[("up", 1, 1)] - idx[("dn", 1, 1)], KeyQueue.HOLD + 1)
        self.assertEqual(idx[("dn", 2, 2)] - idx[("dn", 8, 0)], KeyQueue.LEAD + 1)
        self.assertEqual(idx[("up", 8, 0)] - idx[("up", 2, 2)], KeyQueue.LEAD + 1)

    def test_clear_releases_held_keys(self):
        from ui.keyqueue import KeyQueue
        down = set()
        ctl = types.SimpleNamespace(press=lambda r, c: down.add((r, c)),
                                    release=lambda r, c: down.discard((r, c)))
        q = KeyQueue(ctl, (8, 0))
        q.push(2, 2, True)
        for _ in range(KeyQueue.LEAD + 2):
            q.step()
        self.assertEqual(down, {(8, 0), (2, 2)})
        q.clear()
        self.assertEqual(down, set())
        self.assertFalse(q.busy())


if __name__ == "__main__":
    unittest.main()
