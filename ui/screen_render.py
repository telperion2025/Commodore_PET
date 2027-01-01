# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Bitmap screen rendering through the machine's real character ROM.

Toolkit-independent: the Tk frontend (ui/tk_frontend.py) and the
screenshot pipeline (ui/screenshots.py) both draw from here, so the
pixels can be tested without a display.

Display law (PET 2001 / 3032 / 4032 / 8032 / 8096):
- the screen holds 25 rows of 40 or 80 screen CODES, one byte per cell
  (layout and CRTC start offset: screen_grid);
- code bits 0-6 pick one of 128 glyphs, 8 bytes each, MSB = leftmost
  pixel; bit 7 is reverse video (the editor's blinking cursor is just
  this bit toggled in screen RAM, so the cursor needs no special case);
- the character ROM holds two sets of 128 glyphs: graphics/uppercase
  (first 1K) and lowercase/business (second 1K).  The VIA's CA2 output
  selects the set: PCR ($E84C) CA2 control = 111 (manual high, POKE
  59468,14) gives the second set, anything else (POKE 59468,12, the
  power-up state) the first.

SuperPET: its 4K character ROM is ASCII-ordered and the Waterloo monitor
writes plain ASCII; only its first two sets are drawn (the APL set
switch is not modelled).
"""

CELL = 8                      # glyphs are 8 x 8 pixels
ROWS = 25

# Phosphor colours (screen, background) as #rrggbb.
PALETTES = {
    "white": ("#e6edf2", "#000000"),   # PET 2001 (white phosphor)
    "green": ("#41ff6b", "#000000"),   # 30xx / 40xx / 80xx / SuperPET
}


def palette_for(rung):
    return PALETTES["white" if rung == "2001" else "green"]


def pet_bus(machine):
    """The PET (6502-side) bus: the SuperPET wraps its 8032 bus."""
    bus = machine.bus
    return getattr(bus, "b", bus)


def charset_index(bus):
    """0 = graphics/uppercase set, 1 = lowercase/business set."""
    via = getattr(bus, "via", None)
    pcr = getattr(via, "pcr", 0)
    return 1 if (pcr & 0x0E) == 0x0E else 0


def screen_grid(machine):
    """(cols, codes): the 25 x cols screen codes as one flat list, read
    the way the video hardware fetches them (CRTC start offset and width
    when the board has a CRTC)."""
    bus = pet_bus(machine)
    scr = bus.screen
    n = len(scr)
    cols = 80 if n >= 2048 else 40
    base = 0
    crtc = getattr(bus, "crtc", None)
    if crtc is not None and crtc.display_columns:
        cols = crtc.display_columns
        base = crtc.video_start_offset() % n
    return cols, [scr[(base + i) % n] & 0xFF for i in range(ROWS * cols)]


def glyph_rows(char_rom, charset, code):
    """The 8 pixel rows (ints, MSB = left) shown for a screen code in a
    character set, reverse video applied."""
    off = charset * 1024 + (code & 0x7F) * CELL
    rows = [char_rom[off + i] if off + i < len(char_rom) else 0
            for i in range(CELL)]
    if code & 0x80:
        rows = [r ^ 0xFF for r in rows]
    return rows


def tk_photo_data(rows, fg, bg):
    """A glyph as Tk PhotoImage.put() data: one {...} group per pixel
    row, one colour per pixel."""
    return " ".join("{" + " ".join(fg if r & (0x80 >> x) else bg
                                   for x in range(CELL)) + "}"
                    for r in rows)


def _rgb(hexcolour):
    return bytes(int(hexcolour[i:i + 2], 16) for i in (1, 3, 5))


def render_rgb(machine, palette=None, rung=None):
    """The whole screen as packed RGB bytes at 1 pixel per glyph pixel.
    Returns (width, height, data)."""
    fg, bg = palette or palette_for(rung)
    fg, bg = _rgb(fg), _rgb(bg)
    bus = pet_bus(machine)
    cols, codes = screen_grid(machine)
    cs = charset_index(bus)
    rom = bus.char_rom
    cache = {}
    out = bytearray()
    for r in range(ROWS):
        line = codes[r * cols:(r + 1) * cols]
        glyphs = []
        for code in line:
            g = cache.get(code)
            if g is None:
                g = cache[code] = glyph_rows(rom, cs, code)
            glyphs.append(g)
        for y in range(CELL):
            for g in glyphs:
                bits = g[y]
                for x in range(CELL):
                    out += fg if bits & (0x80 >> x) else bg
    return cols * CELL, ROWS * CELL, bytes(out)


def write_ppm(path, width, height, rgb):
    """Binary P6 PPM (any image viewer or converter reads it)."""
    with open(path, "wb") as f:
        f.write(b"P6\n%d %d\n255\n" % (width, height))
        f.write(rgb)


class ScreenDiff:
    """Tracks what is on screen so a frontend redraws only changed cells.

    update(machine) returns (layout_changed, changes): layout_changed is
    True when the column count or character set changed (or on the first
    call) and every cell must be redrawn; changes lists (cell_index,
    glyph_key) for the cells whose glyph differs from last time.  A
    glyph_key is (charset, code), the cache key for a drawn glyph.
    """

    def __init__(self):
        self.cols = None
        self.charset = None
        self.codes = None

    def update(self, machine):
        bus = pet_bus(machine)
        cols, codes = screen_grid(machine)
        cs = charset_index(bus)
        layout = cols != self.cols or cs != self.charset or self.codes is None
        if layout:
            changes = [(i, (cs, c)) for i, c in enumerate(codes)]
        else:
            old = self.codes
            changes = [(i, (cs, c)) for i, c in enumerate(codes)
                       if c != old[i]]
        self.cols, self.charset, self.codes = cols, cs, codes
        return layout, changes
