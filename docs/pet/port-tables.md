# PET Port Tables (Stage 0 curation, in progress)

## I/O region
`0xE800-0xEFFF` (offset = addr - 0xE800). Chip select by offset bits:

| Bit | Chip |
|-----|------|
| 4   | PIA1 (6821) |
| 5   | PIA2 (6821) |
| 6   | VIA (6522) |
| 7   | CRTC (6545, 40/80-col machines) |

Registers: PIA `offset & 0x03`; VIA `offset & 0x0F`; CRTC address `offset & 0x00`, data `offset & 0x01`.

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