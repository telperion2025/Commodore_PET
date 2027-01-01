# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Screenshot pipeline (milestone 81): PPM + SVG, white on green.

The screenshot renders the machine's screen CODES through the REAL
character ROM the machine booted with (bus.char_rom, 256 glyphs x 8
bytes, screen code & 0x7F selects the glyph, bit 7 = reverse video —
the same law the CRTC fetch uses).  Palette: white text (255,255,255)
on green (0,160,0) phosphor; reverse cells swap the two.
"""

# phosphor palette [S: green-screen P3 phosphor look]
FG = (255, 255, 255)
BG = (0, 160, 0)

CELL_W = 8           # the char ROM glyphs are 8x8
CELL_H = 8


def screen_grid(machine):
    """(rows, cols) of full screen CODES (bit-7 reverse flags intact),
    following machine.screen_text's CRTC/size law."""
    bus = machine.bus
    scr = bus.screen
    cols = 80 if len(scr) >= 2048 else 40
    base = 0
    crtc = getattr(bus, "crtc", None)
    if crtc is not None and crtc.display_columns:
        cols = crtc.display_columns
        base = crtc.video_start_offset() % len(scr)
    rows = []
    for r in range(25):
        rows.append([scr[(base + r * cols + c) % len(scr)] & 0xFF
                     for c in range(cols)])
    return rows, cols


def _glyph(bus, code):
    """8 row-bytes of the glyph for a screen code in the character set
    the VIA currently selects (bit 7 = reverse, applied by the caller's
    palette swap).  Same lookup as the GUI (ui/screen_render.py)."""
    from ui.screen_render import charset_index, glyph_rows
    return glyph_rows(bus.char_rom, charset_index(bus), code & 0x7F)


def render_ppm(machine, path):
    """Write the screen as an ASCII P3 PPM: real char-ROM glyphs, white
    on green, reverse cells swapped.  Returns (width, height)."""
    rows, cols = screen_grid(machine)
    w, h = cols * CELL_W, 25 * CELL_H
    lines = ["P3", "%d %d" % (w, h), "255"]
    for row in rows:
        for gy in range(8):                 # glyph pixel row
            px = []
            for code in row:
                bits = _glyph(machine.bus, code)[gy]
                fg, bg = ((BG, FG) if code & 0x80 else (FG, BG))
                for gx in range(7, -1, -1):  # MSB = leftmost pixel
                    px.extend(fg if bits & (1 << gx) else bg)
            lines.append(" ".join(str(v) for v in px))
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    return w, h


def render_svg(machine, path):
    """Write the screen as an SVG: one reverse-video rect per set cell
    plus one <text> line per non-empty screen row, white on green.
    Returns (width, height)."""
    rows, cols = screen_grid(machine)
    w, h = cols * CELL_W * 2, 25 * CELL_H * 2      # 2x for legibility
    text = machine.screen_text().splitlines()
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
           'viewBox="0 0 %d %d">' % (w, h, w, h),
           '<rect width="100%%" height="100%%" fill="rgb(%d,%d,%d)"/>' % BG]
    for r, row in enumerate(rows):
        y = r * CELL_H * 2
        for c, code in enumerate(row):
            if code & 0x80:
                out.append('<rect x="%d" y="%d" width="%d" height="%d" '
                           'fill="rgb(%d,%d,%d)"/>'
                           % (c * CELL_W * 2, y, CELL_W * 2, CELL_H * 2,
                              *FG))
        if r < len(text) and text[r].strip():
            out.append('<text x="0" y="%d" fill="rgb(%d,%d,%d)" '
                       'font-family="monospace" font-size="%d">%s</text>'
                       % (y + CELL_H * 2 - 2, *FG, CELL_H * 2 - 2,
                          _xml_escape(text[r])))
    out.append("</svg>")
    with open(path, "w") as f:
        f.write("\n".join(out))
    return w, h


def _xml_escape(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;")
             .replace(">", "&gt;"))
