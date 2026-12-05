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

    row\col  0        1        2        3        4        5        6        7
    0        !        #        %        &        (        _        HOME     CRSR-R
    1        "        $        '        )        \        (none)   CRSR-D   DEL
    2        Q        E        T        U        O        ^        7        9
    3        W        R        Y        I        P        (none)   8        /
    4        A        D        G        J        L        (none)   4        6
    5        S        F        H        K        :        (none)   5        *
    6        Z        C        B        M        ;        RETURN   1        3
    7        X        V        N        ,        ?        (none)   2        +
    8        L-SHIFT  @        ]        (none)   >        R-SHIFT  0        -
    9        REVERSE  [        SPACE    <        STOP     (none)   .        =

Divergence vs the graphics board [C]: the chiclet places `)` at (1,3)
and `\` at (1,4) — the graphics keyboard has them the other way
round (`\` at (1,3), `)` at (1,4); see the table below). Every other
glyph and special position is shared. SPACE at (9,2) is the only
position whose legend is a space (the empty glyph).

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

## PET 8032 business-keyboard matrix [C]

`pet.keyboard.MATRIX_8032` (milestone 27). Empirically extracted by
holding EVERY (row, col) position on the booted 8032 (editor
`edit-4-80-b-50Hz.901474-04`) and diffing the screen. PETdoc's two
business-matrix tables disagree with each other and with the ROM at
several positions; the ROM echo wins.

    row\col  0        1        2        3        4        5        6        7
    0        2        5        8        -        8(KP)    CRSR-R   (inert)  (inert)
    1        1        4        7        0        7(KP)    ^        (inert)  9(KP)
    2        ESC      S        F        H        ]        K        ;        5(KP)
    3        A        D        G        J        RETURN   L        @        6(KP)
    4        TAB      W        R        Y        \        I        P        DEL
    5        Q        E        T        U        CRSR-D   O        [        4(KP)
    6        SHIFT    C        B        .        .(KP)    SCROLL   SHIFT    3(KP)
    7        Z        V        N        ,        0(KP)    (inert)  REPEAT   2(KP)
    8        RVS      X        SPACE    M        HOME     (inert)  /        1(KP)
    9        <-       3        6        9        STOP     :        (inert)  (inert)

The digits live in a calculator block (1 4 7 0 / 2 5 8 / 3 6 9)
duplicated on a pure numeric keypad (KP, marked; the keypad digits do
not shift). RETURN is at (3,4) — NOT the chiclet (6,5) position.

Echo laws on the boot (uppercase-mode) business editor [C]:

- unshifted letters echo the screen set $01-$1A; shift+letter ASCII
  $41-$5A (same rendering);
- @ [ \ ] ^ and the `<-` key echo $00/$1B-$1F BOTH ways (unlike the
  4032, where shift gives ASCII);
- ; : - , . / echo ASCII, and shift gives + * = < > ?;
- shift+calculator digits = `! " # $ % & ' ( )` (SHIFTED_8032);
- shift+space echoes $60.

Specials [C]: both SHIFTs (6,0)/(6,6) hide the cursor while held;
DEL (4,7) backspaces; TAB (4,0) jumps to the row end; HOME (8,4)
moves the cursor to screen 0 rendering reverse-video over the cell
character; RVS (8,0) toggles reverse video; REPEAT (7,6)
auto-repeats a second held key; ESC (2,0) and STOP (9,4) are inert
at READY. (6,5) advances the screen one row (scroll) leaving the
cursor at the input home [C observed; PETdoc's {25}, physical key
TBD]. The remaining seven positions are inert in the boot editor
[PETdoc labels {04},{05},{06},{14},{15},{16},{21}, TBD].
