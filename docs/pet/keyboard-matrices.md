# PET Keyboard Matrices (S0 curation)

The physical matrix law: 10 rows x 8 columns, row select on PIA1 PA
($E810, bits 0-3 decoded 4-to-10), column data on PIA1 PB ($E812,
active low). No diodes: the ghost-key law (milestone 24) applies to
every PET matrix. Position notation (row, col) with col = PB bit.

The glyphs below are the characters the **editor ROM** produces for
each position; the physical switch layout is shared across editor
variants, but the character set a position produces depends on the
editor ROM in the machine.

## PET 2001 chiclet matrix [C]

`pet.keyboard.MATRIX_2001` (milestones 21-25): verified by boot,
scan and echo on the BASIC 1 editor. Unshifted letters write the
shifted-letter screen set $00-$1F; shift+letters ASCII $40-$5F.

## PET 3032/4032 graphics-keyboard matrix [C]

`pet.keyboard.MATRIX_4032` (milestones 26/47). Empirically verified
position-by-position on the 4032 (BASIC 4, editor
`edit-4-40-n-50Hz.901498-01`): hold each matrix position on the
booted editor and read the echoed screen byte.

    row\col  0        1        2        3        4        5        6        7
    0        !        #        %        &        (        _        HOME     CRSR-R
    1        "        $        '        \        )        (none)   CRSR-D   DEL
    2        Q        E        T        U        O        ^        7        9
    3        W        R        Y        I        P        (none)   8        /
    4        A        D        G        J        L        (none)   4        6
    5        S        F        H        K        :        (none)   5        *
    6        Z        C        B        M        ;        RETURN   1        3
    7        X        V        N        ,        ?        (none)   2        +
    8        L-SHIFT  @        ]        (none)   >        R-SHIFT  0        -
    9        REVERSE  [        SPACE    <        STOP     (none)   .        =

Echo laws on the BASIC 4 editor [C, milestone 47]:

- unshifted letters echo the shifted-letter screen set $01-$1A;
  shift+letter echoes ASCII $41-$5A (the 2001 milestone-25 law);
- @ [ ] ^ _ echo $00/$1B-$1F unshifted and ASCII shifted;
- digits and punctuation echo their ASCII codes;
- shift+digit and shift+punctuation produce PET graphics glyphs
  $60-$7F, each key a distinct glyph (shift+! = $61, shift+1 = $71,
  shift+, = $6C, shift+space = $60, shift+( = $68, shift+) = $69).

### PETdoc cross-check [C, milestone 26]

The PETdoc (Seibert/Valta/Fachat) "PET 3032,4032 Keyboard Matrix --
Graphics Keyboard" table agrees with every letter, digit, special-key
and punctuation position **except four**:

| position | ours (echo-verified) | PETdoc table |
|---|---|---|
| (0,4) | `(` (shift = gfx $68) | `[` |
| (1,4) | `)` (shift = gfx $69) | `]` |
| (1,3) | `\` (echo $1C; shift = ASCII `\`) | `\|` |
| (1,2) | `'` (shift = gfx $67) | `\` |

PETdoc's `[` and `]` positions ((9,1) and (8,2) here) are listed as
blank/dots in its table. Resolution: the ROM echo is ground truth for
the 4032 editor (901498-01); PETdoc's legends most likely describe a
different editor ROM's mapping (the 3032 runs `edit-2-n.901447-24`,
not locally verified [TBD]) — or the plain-text table's column
alignment is corrupt in the source copy. The matrix positions
themselves (which switch sits where) are not in dispute.

## PET 8032 business-keyboard matrix [TBD]

Milestone 27: 10x10 (or 10x8 + keypad rows) with keypad + repeat
keys; the unshifted letter set is already verified via the Waterloo
monitor on the SuperPET (which boots through the 8032 editor).
