# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Keysym tables for the three PET keyboard matrices (milestone 78).

The GUI law (design-spec S3): tkinter sends X11 keysyms ("a", "Return",
"bracketleft"); the machine wants (row, col) matrix positions.  This
module is the pure-data bridge — no tkinter import, fully testable
headless.  The tables are BUILT from the empirically-extracted matrices
in pet/keyboard.py [C, milestones 23/27/47], so they cannot drift from
the ROM-verified law.

Shift law:
- PETs 1/2/4 echo uppercase letters unshifted (the machines have no
  lowercase in BASIC screen codes), so keysyms "a" and "A" both map to
  the letter key with NO shift [C, machine.type_text law].
- On the 2001/4032 matrices, punctuation legends like ? @ > < sit on
  their own unshifted keys [C, MATRIX_2001/MATRIX_4032].
- On the 8032 business keyboard, shifted legends (! " # $ ...) have no
  unshifted key: they map to SHIFTED_8032 positions WITH L-SHIFT
  (6,0) [C, milestone 27].
- RETURN is (6,5) on the chiclet/graphics keyboards, (3,4) on the
  business keyboard [C, milestone 27].
"""

# X11 keysym names for printable ASCII punctuation [S, X11 keysym defs]
GLYPH_TO_KEYSYM = {
    "!": "exclam", '"': "quotedbl", "#": "numbersign", "$": "dollar",
    "%": "percent", "&": "ampersand", "'": "apostrophe",
    "(": "parenleft", ")": "parenright", "*": "asterisk", "+": "plus",
    ",": "comma", "-": "minus", ".": "period", "/": "slash",
    ":": "colon", ";": "semicolon", "<": "less", "=": "equal",
    ">": "greater", "?": "question", "@": "at",
    "[": "bracketleft", "\\": "backslash", "]": "bracketright",
    "^": "asciicircum", "_": "underscore", "`": "grave",
}


def _matrix_for(rung):
    from pet.keyboard import (KEYMAP_2001, KEYMAP_4032, KEYMAP_8032,
                              SHIFTED_8032)
    if rung in ("2001",):
        return KEYMAP_2001, None, (6, 5), (8, 0)
    if rung in ("3032", "4032"):
        # The 3032 uses the same graphics matrix as the 4032
        # [C, milestone 32]; the 2001-based 3032 keeps its chiclet
        # special-key positions (RETURN (6,5), SHIFT (8,0)).
        return KEYMAP_4032, None, (6, 5), (8, 0)
    if rung in ("8032", "8096", "superpet"):
        # 8096/SuperPET use the 8032 business keyboard
        # [C, test_8096/test_superpet build on Machine law].
        return KEYMAP_8032, SHIFTED_8032, (3, 4), (6, 0)
    raise ValueError("no keyboard matrix for rung %r" % rung)


# host keysym -> (PET matrix key name, needs SHIFT)
SPECIAL_KEYSYMS = {
    "BackSpace": ("DEL", False),
    "Delete": ("DEL", False),
    "Down": ("CRSR_DOWN", False),
    "Up": ("CRSR_DOWN", True),
    "Right": ("CRSR_RIGHT", False),
    "Left": ("CRSR_RIGHT", True),
    "Home": ("HOME", False),
    "End": ("HOME", True),          # CLR: clear screen
    "Escape": ("STOP", False),
    "Tab": ("TAB", False),          # business keyboard only
}


def _special_positions(rung):
    from pet.keyboard import MATRIX_2001, MATRIX_4032, MATRIX_8032
    matrix = {"2001": MATRIX_2001, "3032": MATRIX_4032,
              "4032": MATRIX_4032}.get(rung, MATRIX_8032)
    out = {}
    for pos, name in matrix.items():
        if name and len(name) > 1 and name not in out:
            out[name] = pos
    return out


def build_keysym_table(rung):
    """keysym -> (row, col, needs_shift) for one rung."""
    base, shifted, ret_pos, shift_pos = _matrix_for(rung)
    table = {}
    for glyph, pos in base.items():
        if len(glyph) != 1:
            continue
        if glyph.isalpha():
            # PET letters echo uppercase unshifted: both keysym cases
            # hit the same key [C].
            table[glyph.lower()] = (pos[0], pos[1], False)
            table[glyph.upper()] = (pos[0], pos[1], False)
        elif glyph == " ":
            table["space"] = (pos[0], pos[1], False)
        elif glyph in GLYPH_TO_KEYSYM:
            table[GLYPH_TO_KEYSYM[glyph]] = (pos[0], pos[1], False)
        elif glyph.isdigit():
            table[glyph] = (pos[0], pos[1], False)
    if shifted:
        for glyph, pos in shifted.items():
            name = GLYPH_TO_KEYSYM.get(glyph)
            if name:
                table[name] = (pos[0], pos[1], True)
    # Editing and cursor keys, by their matrix names [C, pet/keyboard.py].
    # The PET has two cursor keys; SHIFT reverses them (up, left), and
    # SHIFT+HOME is CLR.  Escape is RUN/STOP, as in VICE.
    names = _special_positions(rung)
    for keysym, (name, shift) in SPECIAL_KEYSYMS.items():
        if name in names:
            r, c = names[name]
            table[keysym] = (r, c, shift)
    table["Return"] = (ret_pos[0], ret_pos[1], False)
    # L-SHIFT itself, for key-down/key-up parity
    table["Shift_L"] = (shift_pos[0], shift_pos[1], False)
    return table


def all_rung_tables():
    """{rung: keysym table} for every GUI rung."""
    out = {}
    for rung in ("2001", "3032", "4032", "8032", "8096", "superpet"):
        out[rung] = build_keysym_table(rung)
    return out
