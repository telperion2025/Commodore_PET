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
    # row 1: " $ ' ) \  CRSR-DOWN  DEL
    (1, 0): '"', (1, 1): "$", (1, 2): "'", (1, 3): ")",
    (1, 4): "\\", (1, 5): None, (1, 6): "CRSR_DOWN", (1, 7): "DEL",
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
