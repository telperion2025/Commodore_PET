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

**Boot clear law [C, milestone 55, empirical]:** the 8032's boot
screen-clear loop is CRTC-dependent — it clears exactly the visible
window (R6=25 rows x R1 x 2 = 2000 bytes) and leaves the 48 bytes of
the 2K screen RAM beyond the window untouched: garbage pre-loaded
there survives a real boot, invisible because the CRTC never displays
it. Contrast: the 4032's clear covers its full 1K (the 24 tail bytes
beyond the 1000-byte window are cleared to $20 anyway). Pinned by
tests/test_crtc.py `TestBootClearResidue` (dirty-screen boots on both
machines).

**Start-address map [C, capture]:** R12/R13 = $1000 with the window at
screen-RAM offset 0 (screen at $8000); the byte offset is
(start - $1000) x (2 on an 8032 board). One editor row = +40 raw = +40
bytes (4032) / +80 bytes (8032). Note: the 901498-01 editor soft-scrolls
(copy, observed after 30 PRINTs) rather than moving the window — the
window law still governs any program that uses it. The PET "killer poke"
is harmless in emulation (register model only, no monitor attached).

## Cassette block law (Stage 0 curation, milestone 8) [C]

**Provenance:** captured empirically (Ace method — full-cycle trace of the
interrupt-driven tape writer, not ROM disassembly) from the booted Original
PET 2001 kernal (901447-*), milestones 35-44; re-verified on the BASIC 4
kernal (4032, milestone 48). The trace is strictly better than disassembly:
it gives the widths the ROM actually commands, the gap timings, and the
checksum behaviour, all cross-checked against the LOAD side reading its own
SAVE back. Law lives in pet/cassette.py; golden capture in tests/golden
(see MANIFEST.txt).

**Pulse law (write side, VIA T2 latch $E848/$E849 per pulse):**

| Latch | Meaning | Measured period (latch + IRQ overhead) |
| --- | --- | --- |
| $78 | leader pulse | ~172 cycles (block 1: ~54271 pulses; block 2: ~10751) |
| $60 | data-0 pulse | ~154 cycles |
| $B0 | data-1 / sync pulse | ~249 cycles |
| $0110 | byte-marker pulse (16-bit latch, 2 per unit) | ~330 cycles |
| $3400/$3410 | motor-start one-shot gap (~19616 cyc before the leader) | no line toggle |
| $3478 (4032) / $3410 (2001) | single bare-gap entry before the second leader | no line toggle |

Write line = VIA ORB ($E840) bit 3, toggled per pulse ($FC11:
LDA $E840 / EOR #$08 / STA $E840). Gap latches are armed with bare STA
$E849 writes and never toggle the line — replay must suppress the toggle or
the reader's pulse-pair parity deadlocks (milestone 39). The 2001 has no
motor relay: ORB bit 4 stays constant across a whole traced SAVE; PLAY is
mechanical. Sense = PIA1 PA ($E810) bit 4 (cassette 1) / bit 5 (cassette 2),
active LOW; the kernal wait at $F85D spins while the bit is set.

**Byte unit (40 pulses):** 2 marker pulses ($0110), one sync pair
(2 x $B0, hardcoded $FC07), then 8 data bits LSB-first of the raw buffer
byte, each bit as an equal-pulse pair ($B0 = 1 / $60 = 0) followed by its
complement pair (error-detect, $FC4D-$FC68), then a 2-pair trailer carrying
the $0265 checksum state. **$0265 checksum:** starts 0 per block; per unit
$0265 ^= parity(byte); trailer bit t = bit0 of ($0265 EOR 1); then
$0265 ^= (1-t). The trailer law spans every unit of a copy: countdown,
data and XOR units alike. **Block end:** one unit serializing $F6 = XOR of
all data bytes, then a ~160-pulse end run of $78 pulses.

**Block/copy law ($FD=2, kernal writes every block TWICE):** copy 1
serializes the 9 countdown units $89..$81 (bit 7 set, $0270 counter via
$FC7D-$FC8C), copy 2 the same as $09..$01. SAVE"PROG" (10 PRINT"HI",
BASIC 1) = header x2 (192 units each: 01, start lo/hi, end lo/hi, filename,
$20 padding) + program x2 from $0400 as a SHORT block (<192 units, raw RAM
bytes). Golden decode: filename=PROG, start=$0400, end=$040E,
data = 000b040a00992248492200000024. BASIC 4 fills the program tail with
$AA where BASIC 1 used $24.

**BASIC 2 header law [C, milestone 40, empirical]:** the kernal-2
(901465-03) SAVE header differs from BASIC 1's — start = $0401 (the
first token byte, skipping the $00 link byte at $0400) and end = $040D,
and the program block carries only the 12 bytes $0401..$040C (no link
byte, no tail; the loader restores the $00 at $0400 and the $AA filler
on LOAD, so the round trip is byte-identical). BASIC 1: $0400/$040E with
14 bytes including the link byte and a $24 tail; BASIC 4: $0400/$040E
with a $AA tail. The waveform, gap law and copy law are identical
across all three kernals. Decoder note: a real SAVE ends with the final
~160-pulse end run and NO following marker, so split_units appends the
trailing run as a final unit (the golden 2001 capture only closed its
final unit because the window caught one extra $0110 latch write).

**PTAP v1 container (pet/cassette.py, milestone 37):** magic b"PTAP",
u16 version (1), u32 pulse count N, then N x u16 T2 latch values,
little-endian — the ROM's own width command per pulse, reproducing the
waveform exactly. Golden: prog-hi.ptap, 83754 latches, sha256 (concat)
0a905faeac4dec868a84ac7772ce97274fa3e163fabf28f6fed4408b3d0b0d8d —
see tests/golden/MANIFEST.txt for the split-part layout and regeneration
recipe.

## D80/D82 container fingerprint (Stage 0 curation, milestone 9) [C/S]

**Provenance:** the 8050 law is implemented and verified empirically by the
reader (pet/d80.py, milestone 67) against the Schepers D80-D82.TXT samples
(ist.uwaterloo.ca/~schepers/formats/); the geometry and header/directory
tables below are cross-checked against that document [S]. The D82
(double-sided 8250) extension is fingerprinted [S] here; a D82 parser stays
[TBD] (no real image reachable yet, milestone 67/69-71 blocker).

**Geometry:** sector-for-sector image, 256-byte sectors. D80 (8050,
single-sided): 77 tracks, 2083 sectors, 533248 bytes. D82 (8250,
double-sided): 154 tracks (77 per side, side 2 mirrors the zone layout),
4166 sectors, 1066496 bytes. Tracks count from 1, sectors from 0. Zones
(sectors/track): 1-39 (D82 also 78-116) = 29; 40-53 (117-130) = 27;
54-64 (131-141) = 25; 65-77 (142-154) = 23. On the D82, track 78 starts at
image offset $82300 (sector 2083).

**Header block 39/0:** bytes $00-01 = T/S of the first BAM sector (38/0);
byte $02 = $43 'C' DOS format version; $06-$16 disk name, $A0-padded;
$18-$19 disk ID; $1B-$1C DOS version bytes ("2C"); rest unused.

**BAM (Block Availability Map):** track 38, interleave 3 — D80 uses 38/0
and 38/3; D82 adds 38/6 and 38/9. First data write on a blank disk starts
at 38/1 (38/0 already allocated).

**Directory:** track 39; header at 39/0, entries in sectors 39/1..39/28
(interleave 1, chain $27/$02-style T/S links, track $00 = last). Max 224
entries (28 sectors x 8 entries of 32 bytes). The law that differs from
D64: the FIRST entry of each sector starts at byte 0, and its bytes $00-01
double as the next-sector T/S link, so every entry's fields are shifted +2
versus a D64 entry — type at $02 (bit 7 = closed, bit 6 = locked; low bits 0 DEL / 1 SEQ /
2 PRG / 3 USR / 4 REL), start track/sector at $03/$04, 16-char name at
$05-$14 ($A0-stripped), file size in blocks at $1E-$1F. Entry bytes
$00-01 of slots 2-8 are zeroed. Data T/S chains read identically to D64
(link bytes stripped, final sector byte 1 = byte count).

**Emulator-side law (milestone 67 [C]):** pet/d80.py implements the D80
side of this (geometry, header, directory, chains); VirtualDrive mounts by
size sniff (533248 -> D80, 174848/175531 -> D64) and serves files through
the real IEEE-488 spec protocol (name keys are raw $A0-stripped name bytes).

## IEEE-488 BASIC 4 disk law (S6 curation, milestone 74) [C]**Provenance:** traced empirically (Ace method) on the booted 8032
(BASIC 4 kernal 901465-22) with the IEEE-488 virtual drive attached,
milestone 74 — LOAD"PROG",8 and DIRECTORY end to end, the listing
cross-checked byte-for-byte against a real PET DIRECTORY dump
(retrocomputingforum.com, thread 3244). Law lives in pet/ieee488.py;
pinned by `Test8032DiskCommands`/`TestDeviceTalker` in
tests/test_ieee488.py.

**Kernal protocol (6502 side):**
- Channel open: ATN + LISTEN 8, SEC $F0, filename bytes with ATN
  released, UNLISTEN — the UNLISTEN that terminates an actual LISTEN
  with a fresh spec triggers the file lookup and queues the bytes.
- Reads: ONE byte per ATN + TALK 8 + SEC $60 + UNTALK cycle. Transfer
  terminates on EOI: the kernal tests PIA1 PA **bit 6** ($E810, active
  low, ROM $F1E4 BIT $E810) while the last byte is still presented;
  the device asserts EOI with the final byte of the queue.
- The real read (ROM $F1C0): entry CRA $34 (NDAC out low) -> present
  byte -> NRFD-low latch step ($F1DC, VIA PB bit1) -> EOI test ->
  latch ~PIA2 ORA ($F1F1) -> accept CRA $3C ($F1F6).

**Device laws the trace forced (all [C, milestone 74]):**
- *Channel law:* the command sender at ROM $F0D7 (called from
  $F2A6/$F1B9) emits bare UNLISTENs between reads; those must NOT
  re-serve the file or reset the talk position — the channel holds.
  Only an UNLISTEN terminating a LISTEN that carried a fresh spec
  serves.
- *ATN retract:* on ATN assert a presented byte is retracted (DAV
  high, bus released) WITHOUT advancing the talk position; it is
  re-presented on the next handshake. The talker pump suspends while
  ATN is asserted.
- *Armed accept:* the controller's NRFD-low latch step arms the
  presented byte; only then does the CRA $3C NDAC release count as an
  accept. An NDAC release WITHOUT the latch — $F0D7's CRA $3C write
  with ATN released, sent between every read pair — is a command-phase
  wiggle: the talker retracts DAV and holds the SAME byte. Without
  this law the stream skews one byte per read pair and DIRECTORY
  prints payload bytes as line numbers.
- *$F0D7 writes CRA $3C with ATN released* — the "unarmed" release
  that motivates the arming law above.

**DIRECTORY "$" stream format (real PET DOS):** load address $01 $04;
title line = forward link + line# 0 + RVS-on $12 + quote + 16-char
padded disk name + quote + space + 2-char disk ID + space + 2-char
DOS version + $00; one line per file = link + block count as line# +
quoted name (padded) + type + $00; free line = link + free block
count + "BLOCKS FREE." padded + $00; empty end link $00 $00.
The kernal parses it as byte PAIRS (three pairs for the title, the
third prints; two pairs per file line) reading one bus byte per
TALK/UNTALK cycle, then payload chars to the $00 (parser
basic-4-d000 $D875-$D917, pair loop $D8A5, print $CF83).

## IEEE-488 file-name resolution law (milestone 68) [C]

**Provenance:** traced empirically (Ace method) on the booted 8032 with a
real D64 mounted (mixed-case, wildcard and suffixed names on the bus);
law lives in pet/ieee488.py (`_clean_spec_name`, `parse_spec`,
`_resolve_name`); pinned by `TestFileNameResolution`/
`Test8032NameResolution` in tests/test_ieee488.py.

- **Kernal side:** typed names are UPPERCASED before they reach the bus
  (LOAD"prog" sends `PROG`; the drive never sees mixed case).
  Wildcards pass through verbatim: `PR?G` arrives as `PR?G`, `*` as
  `*` — matching is the drive's job, not the kernal's.
  `LOAD"PROG",8,1` opens the SAME channel 0 (SEC $F0) as `,8` — the
  PET kernal ignores the secondary address on load, so no channel-1
  read support is needed. A SEC $E0 close follows a successful load.
  DSAVE syntax is `DSAVE"NAME"` (a `,8` is a syntax error). Monitor
  form `disk/1. <name>` arrives as a literal name.
- **Drive side:** clean the spec (strip N:/drive prefix, $FF/$00/$A0
  padding, `,TYPE` suffix — `,PRG` or single-letter `,P` — and the
  monitor `disk/N.` prefix), then resolve: exact key match →
  case-insensitive match → wildcard pattern (`*`→`.*`, `?`→`.`,
  IGNORECASE, pattern truncated to 16 chars, fullmatch). First match
  in dict order = disk order, so `*` loads the first file on the disk.

## D64/D80 write path + format corrections (milestone 75) [C/S]

**Two m66 format bugs the write path exposed [S, Schepers D64.TXT,
corrected m75]:**
- The 1541 zone table was wrong. Real law: **21 sectors for ALL of
  tracks 1-17**, then 19 (tracks 18-24), 18 (25-30), 17 (31-35) —
  35 tracks, 683 sectors, 174848 bytes (the exact size mount_image
  already sniffed). The old 20/19/18/17/16-zone table (34 tracks,
  618 sectors) could not address real images at all.
- The D64 directory "+2 shift" applies ONLY to entry 1. Entries sit
  at $02 (entry 1), then $20, $40, ..., $E0 — entry 1's tail
  overlaps entry 2's unused first two bytes. The m66 reader used
  2+i*32 for every entry; entries 2-8 of any real disk misread.

**Kernal DSAVE wire law (BASIC 4, device 8) [C, empirical, m75]:**
LISTEN 8 + SEC $F1 (OPEN channel 1) + name bytes with ATN released
(the name carries the `0:` drive prefix, e.g. `0:PROG`) + UNLISTEN;
then LISTEN 8 + SEC $61 (data channel 1) + the load-address-prefixed
file bytes + UNLISTEN; then LISTEN 8 + SEC $E1 (CLOSE channel 1) +
UNLISTEN. The CLOSE is what commits the file to the drive (data is
buffered per channel until then). LOAD is the channel-0 form of the
same law (OPEN $F0, read $60); the kernal CLOSEs channel 0 after a
load, which is a harmless no-op on the device.

**Write law (pet/d64.py, pet/d80.py, m75):**
- BAM bookkeeping: D64 4-byte entries on 18/0 (count + 3 bitmap
  bytes, MSB-first, 1 = free), whole directory track used at format
  (canonical 664 blocks free); D80 5-byte entries (count + 4 bitmap
  bytes), 38/0 covers tracks 1-50, 38/3 covers 51-77, whole track 39
  used (2052 free on a blank 8050).
- Data chains: first-fit from the BAM. D64 scans tracks 1-17 then
  19-35; D80 starts at 38/1 (the documented blank-disk law "first
  data write on a blank disk starts at 38/1"), skipping the BAM
  sectors, then tracks 40-77 and 1-37. Allocation ORDER is an
  emulator choice; the formats are law.
- Save-in-place: writing a name that exists frees the old chain and
  reuses the same directory slot (SAVE@ semantics).
- blank_d64()/blank_d80(): formatted-blank factories (D64 dir chain
  18/1..18/18 pre-built, 144 entries; D80 dir chain 39/1..39/28,
  224 entries — the format limit; header links 39/0 -> 38/0 -> 38/3
  -> 39/1 on the D80).
- DIRECTORY after a save: a container-mounted VirtualDrive
  synthesizes the "$" stream (m74 format) from the container's
  directory + BAM free count; disk name/ID/DOS bytes come from the
  image header (D64 "2A", D80 "2C").

## S7 controller law: idle loops, boot timing, loader signature (milestones 76-85) [C]

**Provenance:** traced empirically 2026-12-08 by booting each rung on its
real ROMs through the headless controller (ui/controller.py) and
sampling the CPU PC every 10 steps.

**Idle-loop windows (the monitor's IDLE_LOOPS, milestone 80):**
- 2001 (BASIC 1): editor key-scan loop $E297-$E29D (~76% of samples
  at READY); jiffy IRQ handler $E6F9-$E712.
- 3032 (BASIC 2): editor loop $E29D-$E2A1; jiffy handler
  $E698-$E6BA.
- 4032 (BASIC 4): editor loop $E0BF-$E0C3.
- 8032 (BASIC 4, 80-col): editor loop $E0BF-$E0C3; jiffy handler
  $E4D7-$E4FC. 8096/SuperPET share the 8032 layout.
- Interrupt cadence on the 2001 at READY: the frame ledger alternates
  1/25 IRQ-active steps per 2000-step frame (period-2 jiffy loop).

**Real boot timing (milestone 84):** READY. is reached in ~108k steps
(2001), ~392k (3032), ~574k (4032), ~622k (8032/8096) — 0.19-0.92 s in
pure Python. The 20M-step fixed runs in the older boot tests overshoot
the actual boot by an order of magnitude.

**Tape loader-entry signature (milestone 79):** BASIC 1 prints
"PRESS PLAY ON TAPE #1" and waits on the cassette sense line BEFORE
printing "SEARCHING FOR" — the searching message only appears once the
sense line is asserted (the auto-play law attaches the tape at the
PRESS PLAY prompt).

**READY-prompt law:** the editor leaves the cursor line empty, so a
FRESH READY. is the last non-empty screen line; a bare substring test
fires on the stale boot prompt.

## 8096 banking law: the RAM-resident bank manager (milestone 88) [C]

**Provenance:** exercised empirically 2026-12-08 on the booted 8096 by
POKEing/PEEKing $FFF0 from BASIC and by running a RAM-resident machine-
code bank manager SYSed from a BASIC program (tests/asm_m68.py +
tests/test_8096_banking.py).

**Crash law:** writing bit 7 from BASIC direct mode latches the
register and kills the machine — every $C000+ fetch (BASIC 4
interpreter, kernal) then reads expansion RAM, execution collapses
into zeros/BRK and the screen freezes (typing produces nothing; where
the PC parks is timing-dependent).  PEEK(65520) returns 170 ($AA), the
ROM byte beneath the register — the write-only law seen from BASIC.

**Manager law:** the ROM-resident interpreter can never hold the bank
register; bank managers must be RAM-resident below $8000 (called via
SYS) and must SEI first — a jiffy IRQ serviced while $C000+ is banked
crashes the machine the same way (CLI only after ctrl=0).

**Exercise numbers [C]:** four 16K blocks filled and checksummed
>32K of expansion data; the two $C000-window blocks cover 63 pages
each ($C000-$FEFF) because the $FFF0 register lives in the $FF00 page.
Write-protect: POKEs under ctrl $81/$82 do not stick (readback keeps
the filled pattern).  Screen peek-through: the banner '*' ($2A) reads
back through the $8000 window and 'A' written through it lands on the
real screen.  Block sums mod 65536: 16384*$AA -> 32768,
16384*$55 -> 16384, 16128*$66 -> 6656, 16128*$33 -> 36096.

## 8096 peek-through law: screen and I/O under banking (milestone 89) [C]

**Provenance:** pinned bus-level and exercised empirically 2026-12-08 on
the booted 8096 (Test8096PeekThrough in tests/test_8096.py +
Test8096PeekFromBasic in tests/test_8096_peek.py, the m88
RAM-resident-manager discipline).

**Screen peek (bit 5):** covers $8000-$87FF only — the 8096 screen is
2K, so $8800-$8FFF stays expansion RAM even with the bit set (Fachat's
8x96 table says "$8000-$8FFF"; the 2K screen is the real boundary).
Reads and writes through the peek hit the real, visible screen.

**I/O peek (bit 6):** reaches the SAME $E800-$EFFF decode as the
unbanked path — PIA1/PIA2/VIA AND the CRTC address/data registers
($E880 = address select, $E881 = register data; R14/R15 read back).
Milestone 89 found the peek path bypassing the CRTC decode (it called
_io_read/_io_write directly); the decode is now shared
(Bus40xx._io_region_read/_io_region_write), so banked software can
drive the display through the window.

**Write-protect law:** peek regions are NOT write-protected — bits 0/1
protect the expansion RAM beneath, not the devices peeked through
(ctrl $A1/$C2: writes through the peek land, ordinary window writes
are blocked).  The $FFF0 register write always wins, even with block 3
mapped at the $C000 window where $FFF0 sits; reads of $FFF0 always
see the expansion RAM beneath, never the register.

## SuperPET $9xxx banked RAM law (milestone 95) [S/C]

**Provenance:** the write-only register laws per André Fachat's
SuperPET page (schematics-derived); exercised on the real 6809 core
ROM-independently (tests/test_superpet_banking.py pokes its own 6809
RAM-test blob at $6000 and runs it through the real bus).

- **$9000-$9FFF:** 16 x 4K bank window into 64K dynamic RAM; the bank
  register at $EFFC-$EFFD (write-only, bits 0-3, reads $FF) selects
  the bank; banks fully isolated (16-pattern fill/verify on the core).
- **$EFFE-$EFFF bit 0:** 1 = optional 4K ROM socket at $9xxx (with no
  socket fitted: reads $FF, writes ignored), 0 = dynamic RAM.
- **System latch $EFF8-$EFFB bit D1:** dynamic-RAM write-protect —
  writes to $9xxx are dropped, reads unaffected (enforced as of m95;
  previously documented but not enforced).
- **/RES:** clears bank select, the $9xxx select and the system latch
  (BusSuperpet.reset(), called by MachineSuperpet).
- **6809 hand-assembly lesson:** TFR postbyte register codes are
  D=0, X=1, Y=2, U=3, S=4, PC=5, A=$8, B=$9 — TFR B,A = $1F $98.

## 6809 cycle-count law (milestone 96) [S/C]

**Provenance:** the XRoar-derived MC6809 opcode table (MC6809data
package, telperion2025/Dragon32, GPL, consulted not vendored), rendered
as tests/6809_cycles.json; every dispatched opcode of pet6809/core.py
(269) is pinned against it, 85 counts corrected.

- **Direct mode is not cheap:** byte ALU/loads direct are 4 cycles and
  extended 5 (the core had 3/4); 16-bit loads are direct 5 / extended 6
  (LDY/LDS 6/7); 16-bit stores extended 6 (STY/STS 7).
- **Indexed:** SUBD/CMPX/ADDD indexed are 6 (the core had 7); the
  prefixed CMPU/CMPS/CMPD/CMPY family is +1 over the unprefixed CMPX
  everywhere. Postbyte cycle adjustments (,R+ / 8-bit / 16-bit /
  indirect offsets) remain [TBD, Tier-2].
- **Control transfers:** JMP extended is 3 (the core overcounted 4);
  TST/CLR extended 7; TFR 7, EXG 8 (datasheet says 6 for both — the
  measured/XRoar counts win, documented discrepancy [S]).
- **Interrupts:** SWI 19, SWI2/SWI3 20, CWAI 21 — full stack-push
  accounting (the core had 7/8/4, datasheet-naive).
- **Prefix cycle:** the oracle excludes the $10/$11 prefix fetch, which
  step() adds separately: stored table cycles equal the CSV values and
  executed cycles equal CSV+1 for prefixed opcodes.
- **LBRN ($1020):** dispatched but absent from the oracle table —
  documented exemption.
- **Hand-assembly lessons (the functional-gate build):** LBxx take
  RELATIVE offsets, not absolute targets; CMP/CMPD destroy the carry
  of a prior operation (check carry before comparing values); BRN
  falls through — a BRN-skips-poison pattern must be built from a
  taken LBRA, not from a branch the CPU never takes.
## Waterloo file-image block format (S6, milestone 71) [C/S]

**Provenance:** decoded empirically from the genuine m69 disks
(sp9000lang.d80, sp9000tut.d80, the v1 and v2 language d64s) — every
program file on them parses under this law — and cross-checked [S]
against the badline SuperPET emulator (elektronaut/badline, PR #819,
spec/badline/pet/superpet/waterloo_traps_spec.rb), whose synthetic
menu-loaded program uses exactly this layout through the real
microMonitor. Law lives in pet/waterloo.py; pinned by
tests/test_waterloo_format.py.

**What the microMonitor expects after the IEEE-488 read (the m65
mystery closed):** NOT a flat payload — a block-format file image, a
sequence of records each with a 6-byte header:

- bytes 0-1: load address, BIG-ENDIAN. The m70 note read the LOADER
  header 70 00 as $0070; the endian law corrects it to $7000.
- bytes 2-3: byte count of the block's data, BIG-ENDIAN.
- byte 4: flag. $00 = flat load at the stated address (LOADER, the
  one flat file, at $7000). $01 = load through the 4K bank window at
  $9000.
- byte 5: bank number (0..15) for flag-$01 blocks — the SuperPET's 64K
  board is 16 banks of 4K, one at a time at $9000 through the bank
  latch at $EFFC [S, badline README]. The d80 kernels are one 4096-byte
  block per bank, sequential banks 0,1,2,...; the v2 (No6702) disks
  split each bank into two records, the second continuing the first
  (addr += count), both carrying the same bank number.
- bytes 6..: the data (count bytes).

**Terminator:** the end block 00 00 00 00 02 00 ends the load. Genuine
files then carry 0-2 further bytes (LOADER: 01, EDIT: ff, COBOL: 0d 34,
v2 BASIC: 0d 06, v2 APL: 0d 35); semantics [TBD] — badline's synthetic
file ends at the end block with none and the loader completes, so they
are tolerated, not required.

**Non-images:** the APL workspace files (apl.* with headers 0a 82 /
00 36) and text files are NOT block images; pet/waterloo.py's sniff
is_block_image rejects them.
