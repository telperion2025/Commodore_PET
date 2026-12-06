# PET Port Tables (Stage 0 curation, in progress)

## I/O region
`0xE800-0xEFFF` (offset = addr - 0xE800). Chip select by offset bits:

| Bit | Chip |
|-----|------|
| 4   | PIA1 (6821) |
| 5   | PIA2 (6821) |
| 6   | VIA (6522) |
| 7   | CRTC (6545, 40/80-col machines) |

Registers: PIA `offset & 0x03`; VIA `offset & 0x0F`; CRTC address register at even offsets (bit7 set, bit0 clear), data register at odd offsets (bit7+bit0 set).

## PIA1 (keyboard / cassette / speaker)
- Port A (0xE810): lower 4 bits = selected keyboard row (m_key); bit4 cassette #1 sense; bit5 cassette #2 sense; bit6 IEEE EOI in; bit7 diagnostic jumper.
- Port B (0xE812): keyboard row data (active low).
- CRA/CRA (0xE811/0xE813): control.

## PIA2 (IEEE-488 data)
- Port A (0xE820): IEEE DIO read; Port B (0xE822): DIO write; CA2/CB2 handshake.

## VIA (6522)
- Port A (0xE841): user port outputs.
- Port B (0xE840): bit5 = video sync in; bits 6/7 = IEEE NRFD/DAV; PB3 = cassette write; PB4 = cassette #2 motor.
- Timers at 0xE844-0xE847 (T1), IFR 0xE84D, IER 0xE84E.

## Memory map (PET 2001 static)
- 0x0000-0x1FFF: RAM (4/8K)
- 0x8000-0x8FFF: screen RAM (1K mirrored)
- 0x9000-0xFFFF: ROM region (28K); I/O at 0xE800-0xEFFF
EOF
## Corrections (2026-11-28 code review)
- 6821 PIA: the CA1/CB1 interrupt **flags are bits 7 (and 6) of CRA/CRB**, not bit 1; bit 1 selects the active edge (1 = rising). Reading ORA/ORB clears the flag. The first draft wrongly used bit 1 as the flag.
- 6522 VIA: reading the T1 counter low (offset 0x04) clears the T1 interrupt flag (IFR bit 6) — required by the PET jiffy clock.
- ROM law per VICE manual: PET 2001 = BASIC 1 8K at $C000-$DFFF + editor 2K at $E000 + kernal 4K at $F000 (files `basic-1.901439-09-05-02-06.bin`, `edit-1-n.901439-03.bin`, `kernal-1.901439-04-07.bin`); 8032 BASIC 4 spans $B000-$DFFF.

## CRTC power-up programs (Stage 0 curation, milestone 54) [C]
Empirically captured 2026-12-05 (boot 20M steps, spy on the $E880/$E881 pair;
both editors push the full R0-R17 file, 36 writes). These are the effective
power-up defaults per machine (the 6545 powers up undefined; the ROM program
is the default that matters):

| Reg | Meaning | 4032 (901498-01, 40-col 50Hz) | 8032 (901474-04, 80-col 50Hz) |
|-----|---------|------|------|
| R0  | horizontal total | $31 | $3F |
| R1  | horizontal displayed | $28 (40) | $28 (40 — see the trap below) |
| R2  | hsync position | $29 | $32 |
| R3  | hsync width | $0F | $08 |
| R4  | vertical total | $31 | $20 |
| R5  | vertical total adjust | $00 | $10 |
| R6  | vertical displayed rows | $19 (25) | $19 (25) |
| R7  | vsync position | $25 | $1D |
| R8  | interlace mode | $00 | $00 |
| R9  | scanlines per character | $07 (8) | $08 (9) |
| R10/R11 | cursor start/end | $00/$00 | $00/$00 |
| R12/R13 | start address | $10/$00 ($1000) | $10/$00 ($1000) |
| R14/R15 | cursor address | $00/$00 | $00/$00 |
| R16/R17 | light pen | $00/$00 | $00/$00 |

**The 80-col trap [S, PETdoc / board curation; confirmed by the capture]:**
the 8032 achieves 80 columns with SHIFTED video address lines + an extra
latch + a doubled pixel clock — the CRTC still reports R1=40. Effective
display columns = R1 x 2 on an 8032 board.

**Chip variant [S, Fachat petindex CRTC page; 6502.org/users/andre/petindex/crtc.html]:**
Commodore introduced the MOS **6545** CRTC with the third board generation —
the "universal board" that serves both the Fat-40 (4032, 1K video RAM) and the
8032 (2K video RAM). The board muxes the CRTC's MA0-9 onto the video RAM bus
during Phi2-low, through the latch + character ROM + shift register; on the
8032 the video RAM bus is 16-bit, which is the mechanical explanation for the
40-col trap: each CRTC character position is TWO screen characters, CCLK stays
1 MHz and R1 gets 40 even for 80 columns. The 6545-1/clone question is
therefore moot for emulation: the PET-visible law (full register readback, the
captured programs, the doubled-fetch board wiring) is pinned empirically and by
the VICE/Fachat cross-check below. Cross-check [C]: the captured power-up
programs match Fachat's CRTC timing table register-for-register — 4032 text
column (R0=49/R1=40/R2=41/R3=15/R4=49/R5=0/R7=37/R9=7) and 8032 text column
(R0=63/R2=50/R3=8/R4=32/R5=16/R7=29/R9=8), i.e. the $31/$28/$29/$0F/$31/$00/
$19/$25/$07 and $3F/$28/$32/$08/$20/$10/$19/$1D/$08 captured above.

**Start-address map [C, capture]:** R12/R13 = $1000 with the window at
screen-RAM offset 0 (screen at $8000); the byte offset is
(start - $1000) x (2 on an 8032 board). One editor row = +40 raw = +40
bytes (4032) / +80 bytes (8032). Note: the 901498-01 editor soft-scrolls
(copy, observed after 30 PRINTs) rather than moving the window — the
window law still governs any program that uses it. The PET "killer poke"
is harmless in emulation (register model only, no monitor attached).
