# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""PET 2001 chiclet keyboard matrix — milestone 23.

Empirically captured from the real BASIC 1 ROM editor (boot fresh, hold
one matrix position, read the echoed byte at the cursor; cross-checked
against the documented PET scan matrix at
https://6502.org/users/andre/petindex/keyboards.html [C]).

Scan law [C]: PIA1 ORA low nibble selects the row (0-9); PIA1 PB bits
0-7 are the columns, active LOW (pressed key pulls its bit to 0).

Glyph law [C, verified against the ROM]:
* Unshifted letters write the *shifted-letter* screen set ($00-$1F);
  holding SHIFT writes the ASCII set ($40-$5F).  Both render as
  uppercase — BASIC 1 is an uppercase-only machine.
* Digits and punctuation are unshifted; the $A0-padded cursor cell is
  untouched by silent keys (cursor movers, modifiers).
"""

# (row, col) -> unshifted glyph as written to screen RAM, or a special name.
# Row = PIA1 ORA low nibble; col = PB bit.
MATRIX_2001 = {
    # row 0: ! # % & ( _   HOME  CRSR-RIGHT
    (0, 0): "!", (0, 1): "#", (0, 2): "%", (0, 3): "&",
    (0, 4): "(", (0, 5): "_", (0, 6): "HOME", (0, 7): "CRSR_RIGHT",
    # row 1: " $ ' \ )  CRSR-DOWN  DEL   [C, re-verified on the BASIC 1
    # ROM 2026-12-11: (1,3) echoes '\', (1,4) echoes ')'; were swapped]
    (1, 0): '"', (1, 1): "$", (1, 2): "'", (1, 3): "\\",
    (1, 4): ")", (1, 5): None, (1, 6): "CRSR_DOWN", (1, 7): "DEL",
    # row 2: Q E T U O ^ 7 9
    (2, 0): "Q", (2, 1): "E", (2, 2): "T", (2, 3): "U",
    (2, 4): "O", (2, 5): "^", (2, 6): "7", (2, 7): "9",
    # row 3: W R Y I P  8 /
    (3, 0): "W", (3, 1): "R", (3, 2): "Y", (3, 3): "I",
    (3, 4): "P", (3, 5): None, (3, 6): "8", (3, 7): "/",
    # row 4: A D G J L  4 6
    (4, 0): "A", (4, 1): "D", (4, 2): "G", (4, 3): "J",
    (4, 4): "L", (4, 5): None, (4, 6): "4", (4, 7): "6",
    # row 5: S F H K :  5 *
    (5, 0): "S", (5, 1): "F", (5, 2): "H", (5, 3): "K",
    (5, 4): ":", (5, 5): None, (5, 6): "5", (5, 7): "*",
    # row 6: Z C B M ;  RETURN 1 3
    (6, 0): "Z", (6, 1): "C", (6, 2): "B", (6, 3): "M",
    (6, 4): ";", (6, 5): "RETURN", (6, 6): "1", (6, 7): "3",
    # row 7: X V N , ?  2 +
    (7, 0): "X", (7, 1): "V", (7, 2): "N", (7, 3): ",",
    (7, 4): "?", (7, 5): None, (7, 6): "2", (7, 7): "+",
    # row 8: L-SHIFT @ ] > R-SHIFT 0 -
    (8, 0): "SHIFT", (8, 1): "@", (8, 2): "]", (8, 3): None,
    (8, 4): ">", (8, 5): "SHIFT", (8, 6): "0", (8, 7): "-",
    # row 9: REV [ SPACE < STOP  . =
    (9, 0): "REVERSE", (9, 1): "[", (9, 2): " ", (9, 3): "<",
    (9, 4): "STOP", (9, 5): None, (9, 6): ".", (9, 7): "=",
}

# Reverse lookup for typing: glyph -> (row, col).
KEYMAP_2001 = {}
for _pos, _g in MATRIX_2001.items():
    if _g is not None and _g not in KEYMAP_2001 and len(_g) == 1:
        KEYMAP_2001[_g] = _pos

SHIFT_L = (8, 0)
SHIFT_R = (8, 5)
RETURN = (6, 5)


def ghost_columns(key_rows, row, lock_row=0xFF):
    """PB byte (active-low) the ROM sees when it scans `row`.

    Ghost-key law [C]: the 2001 chiclet matrix has NO diodes — a pressed
    key is a bare contact between its row line and its column line, and
    the unselected row lines are plain wires.  Holding three corners of
    a rectangle, e.g. (r1,c1), (r1,c2), (r2,c1), lets the scan of row r2
    find a conduction path r2 -> (r2,c1) -> r1 -> (r1,c2) -> c2, so the
    ghost key (r2,c2) reads as pressed too.  More generally, a column
    reads low iff it is connected to the scanned row through any chain
    of pressed keys (bipartite connectivity).

    `key_rows` is the per-row active-low mask array the bus maintains
    (bit 0 = pressed).  `lock_row` masks row 8 (both SHIFT keys live
    there and the hardware shift-lock ANDs the line).
    """
    if not 0 <= row <= 9:
        return 0xFF
    # pressed bits, active-high, for the graph.  Row 8 is ANDed with
    # lock_row on the way out (active-low), so a 0 bit there forces the
    # key line low = pressed: pressed = ~key_rows[8] | ~lock_row.
    pressed = [~m & 0xFF for m in key_rows]
    pressed[8] = (~key_rows[8] | ~lock_row) & 0xFF
    cols = 0
    seen_rows = {row}
    frontier = [row]
    while frontier:
        r = frontier.pop()
        for c in range(8):
            if pressed[r] & (1 << c) and not (cols & (1 << c)):
                cols |= 1 << c
                for r2 in range(10):
                    if r2 not in seen_rows and pressed[r2] & (1 << c):
                        seen_rows.add(r2)
                        frontier.append(r2)
    return 0xFF & ~cols


# ---------------------------------------------------------------------------
# PET 4032 "graphics" keyboard — milestone 47.
#
# The graphics keyboard is a direct descendant of the chiclet and uses the
# SAME scan law (PIA1 PA low nibble = row 0-9, PB bits = columns, active
# low) and mostly the same physical positions for the special keys
# (HOME, cursor keys, DEL, RETURN, both SHIFTs, STOP, REVERSE all sit at
# their chiclet positions).  Verified empirically against the real BASIC 4
# editor (boot 4032, hold one position, read the echoed screen byte) and
# cross-checked against the petindex decoding table [C].
#
# Glyph law [C, verified through the ROM]:
# * Unshifted LETTERS write the shifted-letter screen set $01-$1A
#   (rendering uppercase), shift+letter writes ASCII $41-$5A — the same
#   law as the 2001 (milestone 25).
# * Digits and punctuation echo their ASCII codes directly
#   ($21-$3F, $40 "@", $5B "[", $5C "\", $5D "]", $5E "^", $5F "_").
# * Shift+digit and shift+punctuation keys produce the PET graphics
#   glyphs ($60-$7F), each key a distinct glyph (shift+! = $61,
#   shift+1 = $71, shift+, = $6C, shift+space = $60) — the graphics
#   keyboard has dedicated punctuation keys, NOT shifted digits.
# ---------------------------------------------------------------------------

MATRIX_4032 = {
    # row 0: CRSR-RIGHT HOME _ ( & % # !
    (0, 7): "CRSR_RIGHT", (0, 6): "HOME", (0, 5): "_", (0, 4): "(",
    (0, 3): "&", (0, 2): "%", (0, 1): "#", (0, 0): "!",
    # row 1: DEL CRSR-DOWN  ) \ ' $ "
    (1, 7): "DEL", (1, 6): "CRSR_DOWN", (1, 5): None, (1, 4): ")",
    (1, 3): "\\", (1, 2): "'", (1, 1): "$", (1, 0): '"',
    # row 2: 9 7 ^ O U T E Q
    (2, 7): "9", (2, 6): "7", (2, 5): "^", (2, 4): "O",
    (2, 3): "U", (2, 2): "T", (2, 1): "E", (2, 0): "Q",
    # row 3: / 8  P I Y R W
    (3, 7): "/", (3, 6): "8", (3, 5): None, (3, 4): "P",
    (3, 3): "I", (3, 2): "Y", (3, 1): "R", (3, 0): "W",
    # row 4: 6 4  L J G D A
    (4, 7): "6", (4, 6): "4", (4, 5): None, (4, 4): "L",
    (4, 3): "J", (4, 2): "G", (4, 1): "D", (4, 0): "A",
    # row 5: * 5  : K H F S
    (5, 7): "*", (5, 6): "5", (5, 5): None, (5, 4): ":",
    (5, 3): "K", (5, 2): "H", (5, 1): "F", (5, 0): "S",
    # row 6: 3 1 RETURN ; M B C Z
    (6, 7): "3", (6, 6): "1", (6, 5): "RETURN", (6, 4): ";",
    (6, 3): "M", (6, 2): "B", (6, 1): "C", (6, 0): "Z",
    # row 7: + 2  ? , N V X
    (7, 7): "+", (7, 6): "2", (7, 5): None, (7, 4): "?",
    (7, 3): ",", (7, 2): "N", (7, 1): "V", (7, 0): "X",
    # row 8: - 0 R-SHIFT >  ] @ L-SHIFT
    (8, 7): "-", (8, 6): "0", (8, 5): "SHIFT", (8, 4): ">",
    (8, 3): None, (8, 2): "]", (8, 1): "@", (8, 0): "SHIFT",
    # row 9: = .  STOP < SPACE [ REVERSE
    (9, 7): "=", (9, 6): ".", (9, 5): None, (9, 4): "STOP",
    (9, 3): "<", (9, 2): " ", (9, 1): "[", (9, 0): "REVERSE",
}

KEYMAP_4032 = {}
for _pos, _g in MATRIX_4032.items():
    if _g is not None and _g not in KEYMAP_4032 and len(_g) == 1:
        KEYMAP_4032[_g] = _pos

# The special keys keep their chiclet positions on the graphics
# keyboard [C, petindex + empirical]: SHIFT (8,0)/(8,5), RETURN (6,5),
# HOME (0,6), STOP (9,4), REVERSE (9,0), DEL (1,7), CRSR (0,7)/(1,6).

# ---------------------------------------------------------------------------
# PET 8032 business keyboard (milestone 27) [C, empirical extraction]
#
# Extracted by holding EVERY (row, col) position on the booted 8032
# (editor edit-4-80-b-50Hz.901474-04) and diffing the screen — the ROM
# echo is ground truth.  PETdoc's two business-matrix tables disagree
# with each other and with the ROM at several positions; the empirical
# map below wins.
#
# Echo laws on the boot (uppercase-mode) editor [C]:
#   * unshifted letters echo the shifted-letter screen set $01-$1A;
#     shift+letter echoes ASCII $41-$5A (same rendering)
#   * @ [ \ ] ^ and the <-arrow key echo $00/$1B-$1F BOTH ways
#   * ; : - , . / echo ASCII unshifted and + * = < > ? shifted
#   * shift+space echoes $60 (`)
#   * the digits sit in the calculator block (1 4 7 0 / 2 5 8 / 3 6 9)
#     plus a duplicated numeric keypad (KP_* positions)
# Specials [C]: SHIFT (6,0)/(6,6) — both hide the cursor while held;
# RETURN (3,4) — NOT the chiclet (6,5) position; DEL (4,7) backspaces;
# TAB (4,0) jumps the cursor to the row end; CRSR-DOWN (5,4);
# CRSR-RIGHT (0,5); HOME (8,4) — cursor to screen 0, rendering
# reverse-video over the character at the cell; RVS (8,0) toggles
# reverse video; REPEAT (7,6) auto-repeats the second key held;
# STOP (9,4); ESC (2,0) — inert alone in the boot editor.
# (6,5) advances the screen one row (scroll) with the cursor left at
# the input home [C observed; PETdoc's {25}, physical key TBD].
# The remaining seven positions are inert in the boot editor [C];
# PETdoc labels them {04},{05},{06},{14},{15},{16},{21} [TBD].
# ---------------------------------------------------------------------------

MATRIX_8032 = {
    # row 0: 2 5 8 - KP8 RIGHT (inert) (inert)
    (0, 7): None, (0, 6): None, (0, 5): "CRSR_RIGHT", (0, 4): "8",
    (0, 3): "-", (0, 2): "8", (0, 1): "5", (0, 0): "2",
    # row 1: 1 4 7 0 KP7 ^ (inert) KP9
    (1, 7): "9", (1, 6): None, (1, 5): "^", (1, 4): "7",
    (1, 3): "0", (1, 2): "7", (1, 1): "4", (1, 0): "1",
    # row 2: ESC S F H ] K ; KP5
    (2, 7): "5", (2, 6): ";", (2, 5): "K", (2, 4): "]",
    (2, 3): "H", (2, 2): "F", (2, 1): "S", (2, 0): "ESC",
    # row 3: A D G J RETURN L @ KP6
    (3, 7): "6", (3, 6): "@", (3, 5): "L", (3, 4): "RETURN",
    (3, 3): "J", (3, 2): "G", (3, 1): "D", (3, 0): "A",
    # row 4: TAB W R Y \ I P DEL
    (4, 7): "DEL", (4, 6): "P", (4, 5): "I", (4, 4): "\\",
    (4, 3): "Y", (4, 2): "R", (4, 1): "W", (4, 0): "TAB",
    # row 5: Q E T U DOWN O [ KP4
    (5, 7): "4", (5, 6): "[", (5, 5): "O", (5, 4): "CRSR_DOWN",
    (5, 3): "U", (5, 2): "T", (5, 1): "E", (5, 0): "Q",
    # row 6: SHIFT C B . KPDOT SCROLL SHIFT KP3
    (6, 7): "3", (6, 6): "SHIFT", (6, 5): "SCROLL", (6, 4): ".",
    (6, 3): ".", (6, 2): "B", (6, 1): "C", (6, 0): "SHIFT",
    # row 7: Z V N , KP0 (inert) REPEAT KP2
    (7, 7): "2", (7, 6): "REPEAT", (7, 5): None, (7, 4): "0",
    (7, 3): ",", (7, 2): "N", (7, 1): "V", (7, 0): "Z",
    # row 8: RVS X SPACE M HOME (inert) / KP1
    (8, 7): "1", (8, 6): "/", (8, 5): None, (8, 4): "HOME",
    (8, 3): "M", (8, 2): " ", (8, 1): "X", (8, 0): "RVS",
    # row 9: <- 3 6 9 STOP : (inert) (inert)
    (9, 7): None, (9, 6): None, (9, 5): ":", (9, 4): "STOP",
    (9, 3): "9", (9, 2): "6", (9, 1): "3", (9, 0): "\\x1f",
}

KEYMAP_8032 = {}
for _pos, _g in MATRIX_8032.items():
    if _g is not None and _g not in KEYMAP_8032 and len(_g) == 1:
        KEYMAP_8032[_g] = _pos

# Shifted legends that have no unshifted key on the business keyboard
# [C, milestone 27: hold SHIFT_L (6,0) + key on the booted 8032 and
# read the echo].  shift+digit = ! " # $ % & ' ( ) on the calculator
# block (the numeric keypad digits do NOT shift — they are pure
# digits); shift+; : - , . / = + * = < > ?; shift+space = ` ($60).
SHIFTED_8032 = {
    "!": (1, 0), '"': (0, 0), "#": (9, 1), "$": (1, 1),
    "%": (0, 1), "&": (9, 2), "'": (1, 2), "(": (0, 2),
    ")": (9, 3), "+": (2, 6), "*": (9, 5), "=": (0, 3),
    "<": (7, 3), ">": (6, 3), "?": (8, 6), "`": (8, 2),
}
