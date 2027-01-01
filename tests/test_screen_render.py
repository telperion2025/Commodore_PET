# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Bitmap screen: glyphs from the real character ROM, reverse video,
VIA-selected character set, cell diffing, and the Tk canvas glue
(driven through a stand-in tkinter, so no display is needed)."""

import os
import re
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")

from ui import screen_render as sr  # noqa: E402


def _rung_ok(rung):
    from ui.controller import verify_roms
    try:
        return verify_roms(rung, ROMS)["__ok__"]
    except Exception:
        return False


class TestGlyphs(unittest.TestCase):
    ROM = bytes(range(256)) * 8          # 2K: byte value = offset & 0xFF

    def test_glyph_offset_and_charset(self):
        self.assertEqual(sr.glyph_rows(self.ROM, 0, 1), list(range(8, 16)))
        # second set starts 1K in
        self.assertEqual(sr.glyph_rows(self.ROM, 1, 1),
                         [(1024 + 8 + i) & 0xFF for i in range(8)])

    def test_reverse_bit_inverts(self):
        plain = sr.glyph_rows(self.ROM, 0, 0x05)
        rev = sr.glyph_rows(self.ROM, 0, 0x85)
        self.assertEqual(rev, [r ^ 0xFF for r in plain])

    def test_short_rom_pads_with_blank(self):
        self.assertEqual(sr.glyph_rows(b"\xff" * 8, 1, 0), [0] * 8)

    def test_charset_follows_via_ca2(self):
        bus = types.SimpleNamespace(via=types.SimpleNamespace(pcr=12))
        self.assertEqual(sr.charset_index(bus), 0)      # POKE 59468,12
        bus.via.pcr = 14
        self.assertEqual(sr.charset_index(bus), 1)      # POKE 59468,14
        bus.via.pcr = 0
        self.assertEqual(sr.charset_index(bus), 0)      # power-up

    def test_tk_photo_data_shape(self):
        data = sr.tk_photo_data([0x80, 0, 0, 0, 0, 0, 0, 0x01], "#fff", "#000")
        groups = re.findall(r"\{([^}]*)\}", data)
        self.assertEqual(len(groups), 8)
        self.assertEqual(groups[0].split()[0], "#fff")
        self.assertEqual(groups[0].split()[1], "#000")
        self.assertEqual(groups[7].split()[-1], "#fff")
        self.assertTrue(all(len(g.split()) == 8 for g in groups))


@unittest.skipUnless(_rung_ok("2001"), "PET 2001 ROMs not present")
class TestRender2001(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        cls.c = PetController("2001", roms_dir=ROMS)
        cls.c.boot(max_frames=300)

    def test_render_size_and_colours(self):
        w, h, rgb = sr.render_rgb(self.c.machine, rung="2001")
        self.assertEqual((w, h), (320, 200))
        self.assertEqual(len(rgb), w * h * 3)
        fg = bytes.fromhex(sr.PALETTES["white"][0][1:])
        bg = bytes.fromhex(sr.PALETTES["white"][1][1:])
        pixels = {rgb[i:i + 3] for i in range(0, len(rgb), 3)}
        self.assertEqual(pixels, {fg, bg})

    def test_render_matches_char_rom(self):
        # row 0 shows "*** COMMODORE BASIC ***": cell 0 is '*'
        w, h, rgb = sr.render_rgb(self.c.machine, rung="2001")
        cols, codes = sr.screen_grid(self.c.machine)
        bus = sr.pet_bus(self.c.machine)
        want = sr.glyph_rows(bus.char_rom, 0, codes[0])
        fg = bytes.fromhex(sr.PALETTES["white"][0][1:])
        for y in range(8):
            row = 0
            for x in range(8):
                off = (y * w + x) * 3
                if rgb[off:off + 3] == fg:
                    row |= 0x80 >> x
            self.assertEqual(row, want[y], "pixel row %d" % y)
        self.assertNotEqual(want, [0] * 8)

    def test_right_paren_types_on_chiclet_keyboard(self):
        # regression: (1,3) and (1,4) were swapped, ')' typed as '\'
        self.c.type_text("PRINT(1)\r")
        self.c.run_frames(20)
        lines = [l for l in self.c.screen_text().splitlines() if l.strip()]
        self.assertEqual(lines[-3:], ["PRINT(1)", " 1", "READY."])


@unittest.skipUnless(_rung_ok("8032"), "PET 8032 ROMs not present")
class TestRender8032Charset(unittest.TestCase):
    def test_boots_lowercase_and_switches_to_graphics_set(self):
        # the 8032's business editor starts in text (lowercase) mode
        from ui.controller import PetController
        c = PetController("8032", roms_dir=ROMS)
        c.boot(max_frames=3000)
        bus = sr.pet_bus(c.machine)
        self.assertEqual(sr.charset_index(bus), 1)
        diff = sr.ScreenDiff()
        diff.update(c.machine)
        c.type_text("POKE59468,12\r")
        c.run_frames(10)
        self.assertEqual(bus.via.pcr, 12)          # the VIA keeps the PCR
        self.assertEqual(bus.read(0xE84C), 12)
        self.assertEqual(sr.charset_index(bus), 0)
        layout, changes = diff.update(c.machine)
        self.assertTrue(layout)                     # whole screen redrawn
        self.assertEqual(len(changes), 25 * 80)
        self.assertTrue(all(k[0] == 0 for _, k in changes))


@unittest.skipUnless(_rung_ok("4032"), "PET 4032 ROMs not present")
class TestRender4032Charset(unittest.TestCase):
    def test_boots_graphics_set_and_poke_selects_lowercase(self):
        from ui.controller import PetController
        c = PetController("4032", roms_dir=ROMS)
        c.boot(max_frames=3000)
        bus = sr.pet_bus(c.machine)
        self.assertEqual(sr.charset_index(bus), 0)
        c.type_text("POKE59468,14\r")
        c.run_frames(10)
        self.assertEqual(sr.charset_index(bus), 1)


class TestScreenDiff(unittest.TestCase):
    def _machine(self, cols=40):
        screen = bytearray(b"\x20" * (25 * cols))
        bus = types.SimpleNamespace(screen=screen, via=types.SimpleNamespace(pcr=0),
                                    char_rom=bytes(2048))
        return types.SimpleNamespace(bus=bus)

    def test_first_update_draws_everything_then_only_changes(self):
        m = self._machine()
        d = sr.ScreenDiff()
        layout, ch = d.update(m)
        self.assertTrue(layout)
        self.assertEqual(len(ch), 1000)
        layout, ch = d.update(m)
        self.assertEqual((layout, ch), (False, []))
        m.bus.screen[41] = 0x81
        layout, ch = d.update(m)
        self.assertEqual((layout, ch), (False, [(41, (0, 0x81))]))


# -- stand-in tkinter: records what the frontend asks Tk to do -------------
class _Widget:
    def __init__(self, *a, **kw):
        self.kw = dict(kw)

    def pack(self, **kw):
        pass

    def config(self, **kw):
        self.kw.update(kw)

    configure = config

    def bind(self, *a):
        pass

    def focus_set(self):
        pass


class _Tk(_Widget):
    def title(self, *a):
        pass

    def after(self, ms, fn):
        self.pending = fn

    def mainloop(self):
        pass


class _Canvas(_Widget):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.items = {}
        self.updates = 0

    def delete(self, tag):
        self.items.clear()

    def create_image(self, x, y, anchor=None, image=None):
        iid = len(self.items) + 1
        self.items[iid] = {"x": x, "y": y, "image": image}
        return iid

    def itemconfigure(self, iid, image=None):
        self.items[iid]["image"] = image
        self.updates += 1


class _PhotoImage:
    def __init__(self, width=0, height=0):
        self.width, self.height, self.data = width, height, None

    def put(self, data):
        rows = re.findall(r"\{([^}]*)\}", data)
        assert len(rows) == self.height, data
        assert all(len(r.split()) == self.width for r in rows), data
        self.data = data

    def zoom(self, x, y=None):
        z = _PhotoImage(self.width * x, self.height * (y or x))
        z.data = self.data
        return z


def _fake_tkinter():
    mod = types.ModuleType("tkinter")
    mod.Tk, mod.Frame, mod.Button, mod.Label = _Tk, _Widget, _Widget, _Widget
    mod.Canvas, mod.PhotoImage = _Canvas, _PhotoImage
    return mod


@unittest.skipUnless(_rung_ok("2001"), "PET 2001 ROMs not present")
class TestTkCanvasGlue(unittest.TestCase):
    def test_build_draws_every_cell_then_only_changes(self):
        from ui.controller import PetController
        saved = sys.modules.get("tkinter")
        sys.modules["tkinter"] = _fake_tkinter()
        try:
            import importlib
            import ui.tk_frontend as tkf
            importlib.reload(tkf)
            c = PetController("2001", roms_dir=ROMS)
            gui = tkf.PetGui("2001", controller=c, boot_frames=300)
        finally:
            if saved is not None:
                sys.modules["tkinter"] = saved
            else:
                sys.modules.pop("tkinter", None)
        cv = gui.canvas
        self.assertEqual(len(cv.items), 1000)
        self.assertEqual(cv.kw["width"], 640)       # 40 cols at 2x
        self.assertEqual(cv.kw["height"], 400)
        self.assertTrue(all(it["image"] is not None for it in cv.items.values()))
        # identical cells share one cached glyph image
        self.assertLess(len(gui._glyphs), 64)
        before = cv.updates
        gui._refresh()                              # nothing changed
        self.assertEqual(cv.updates, before)
        gui._tick()                                 # cursor blink etc.
        self.assertLess(cv.updates - before, 1000)  # partial redraw only


if __name__ == "__main__":
    unittest.main()
