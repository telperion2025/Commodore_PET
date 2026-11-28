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
