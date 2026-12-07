
# Commodore PET Emulator — Design Specification

**Repo:** https://github.com/telperion2025/Commodore_PET (empty; first commit = this spec at `docs/pet/design-spec.md`)
**Date drafted:** 2026-11-28 · **Doctrine:** Pre-1990 Emulation Campaign (Python-first ladder, own emulator not a wrapper)
**House conventions:** spec before code · [C]/[S]/[TBD] confidence marks · macOS/Linux targets · md5-verified ROMs (fingerprints in the manifest; committing binaries is per the repo's ROM policy) · stdlib-only core + headless conformance mode · staged delivery with acceptance gates

## 1. Scope and family-graining decision

**Whole-family ladder, exactly the Model I → Model III pattern:** one repo, one emulator, three machine layers sharing the same 6502 core and bus skeleton.

| Rung | Machine | Year | Key deltas |
|---|---|---|---|
| A | **PET 2001** (incl. 2001-N / "dynamic RAM" retrofit) | 1977 | 4/8K RAM, chiclet keyboard, BASIC 1, 1K screen RAM, discrete-ish I/O, no CRTC-programmable modes |
| B | **PET 4032** | 1980 | 32K, full-stroke keyboard, BASIC 2, reworked VIA/PIA I/O board, universal-graphics option out of scope initially |
| C | **PET 8032** | 1980-81 | BASIC 4, 80-column CRTC mode, 12" monitor; the software-rich target |
| D | **PET 8096** | 1981 | 8032 + 64K expansion board; write-only control register at $FFF0 (bit7 enable, bit6 I/O peek-through $E800-$EFFF, bit5 screen peek-through $8000-$8FFF, bits3/2 16K-block select for the $C000/$8000 windows, bits1/0 write-protect) [C per Fachat 8x96 page]. Boot law verified: the ROM never enables banking at power-up, so 8096 boots as an exact 8032 |
| E | **SuperPET / MMF 9000** | 1981 | 8032 + Waterloo boards: second 6809 CPU, 6551 ACIA, 64K RAM in the $9xxx space (bank reg in $EFE0-$EFFF), Waterloo ROM set. 6502-mode boot is a stock 8032; the 6809 core is its own stage (in-house 68000/68008 experience from the QL applies). **MC6809 core implemented** (`pet6809/core.py`): full documented instruction set, both prefix pages, complete indexed-postbyte grammar, interrupt sequences; **Waterloo ROM boot verified** via lockstep validation against the Dragon32 oracle |

Family facts marked per-machine where they diverge; anything common is stated once. The 2001-N retrofit and the 8296 remain deferred (the 8296's redesigned board and user-jumper ROM switching share the 8096 banking law and can follow it).

## 2. Hardware inventory

### 2.1 CPU — MOS 6502 [S]
- Clock [S, RESOLVED S0/milestone 10]: exactly **1.000 MHz** — the PET takes its timing from a single master quartz (nominal 16 MHz; an 8 MHz variant exists on some boards) divided down, with the 6502 at 1/16 (or 1/8) = 1 MHz exactly. Unlike the C64's TV-line-derived 1.0227 MHz, the PET's CPU clock is a clean division, not a video leftover; the emulator models the cycle, not the quartz.
- **From-scratch, table-driven core in the TRS-80 z80 style**: documented opcodes first, then the undocumented "illegal" opcodes — PET software, like all 6502-era code, leans on them.
- Validation oracle: **Klaus Dormann 6502 functional test suite** (public domain, the ZEXDOC analogue) plus the 6502 decimal-mode and cycle-count suites; run headless with checkpoints because full passes take hours in pure Python.
- Confirmed house lesson applied from day one: 16-bit load/store helpers must write both bytes through the 8-bit bus (the `LD (nn),HL` TRS-80/Ace bug class).

### 2.1b CPU — Motorola MC6809 (Rung E, SuperPET) [C core / S bus]
- From-scratch, table-driven core in `pet6809/core.py`, same doctrine as the 6502 core: bus-agnostic, stdlib-only, headless-testable. Full documented instruction set: both prefix pages ($10/$11), long branches, EXG/TFR with the width-conversion law (8→16 duplicates the byte, 16→8 keeps the low byte), PSHS/PULS/PSHU/PULU, LEA, CWAI/SYNC wait states, SWI/SWI2/SWI3, IRQ/FIRQ/NMI sequences (full 12-byte frame with E, 3-byte FIRQ frame), MUL/DAA/SEX/ABX.
- Indexed postbyte grammar [C], validated against the Dragon32 oracle tests: bit7=0 → 5-bit signed offset (bits 4-0) against RR (bits 6-5); bit7=1 → RR (bits 6-5), indirect (bit 4), mode (bits 3-0): 0 ,R+ · 1 ,R++ · 2 ,-R · 3 ,--R · 4 ,R · 5 B,R · 6 A,R · 7 illegal · 8 n8,R · 9 n16,R · A illegal · B D,R · C n8,PCR · D n16,PCR · E illegal · F [n16] extended indirect.
- Validation oracle: the MC6809 package in telperion2025/Dragon32 (behavioural cross-check only; it is third-party GPL code, Jens Diemer's DragonPy/MC6809 based on XRoar, and is deliberately not vendored into this repo). The 6809 functional-test-suite gate (the Dormann-suite analogue) is an open Rung E item tracked as milestone 96, out of S0 scope.
- Cycle counts: approximate, from the programming card; not a bus-accurate model (same law as the 6502 core). Exacting them is milestone 96, an open Rung E item.
- Rung E status [C, boot verified]: `pet/bus_superpet.py` implements the 6809's 64K map per Andre Fachat's SuperPET page (shared 8032 RAM/screen/IO, $9xxx banked 64K RAM with the write-only bank register at $EFFC/$9xxx-select at $EFFE, Waterloo ROM $A000-$FFFF, 6551 ACIA at $EFF0, 6702 dongle stub at $EFE0). The Waterloo microMonitor ROM set boots to its "Waterloo microSystems / Select :" menu with the in-house core (`tests/test_superpet.py`, skips when the ROMs are absent). The full boot was first achieved under the Dragon32 oracle core on the same bus, then lockstep-instruction comparison (PC, X, Y, U, S, D, DP, CC per instruction) closed the last core bugs: 16-bit stack law (HIGH byte at the lower address: push lo first, pull hi first — BSR/JSR/interrupt frames, PSHS/PULS), TST leaves C untouched (6809 law, unlike the 6800), ASL/ROL V = N(result) xor C(new), and the missing ANDCC/ORCC/CMPA/CMPB columns.
- Remaining for Rung E (open milestones, not S0 curation gaps): 6702 dongle law (milestone 93, evidence-blocked — No6702 disk variants are the workaround), CPU switching via the $EFF8 system latch (milestone 94, blocked on a driver program), cycle counts (milestone 96), a full key matrix (shift/uppercase, space, keypad) — the verified unshifted set in `MachineSuperpet.KEYMAP` suffices for the monitor's command line.
- Keyboard round trip [C, 2026-11-29]: the Waterloo monitor reads the keyboard through the stock 8032 PIA1 scan (row select on $E810, data on $E812); `MachineSuperpet.type_text()` presses matrix keys and the monitor echoes them and accepts commands. Every menu selection is dispatched as a disk load from `disk/1.` (the Waterloo systems live on diskette); with no IEEE disk the monitor prints `Program not found` and redraws the menu — the honest diskless-SuperPET behaviour. This required one bus law fix in `bus_2001.py`: the IEEE-488 control lines on VIA port B must read HIGH when released (bus terminators, per IEEE-488/PETdoc); a low hung the monitor's NDAC wait at $C160 forever.

### 2.2 Video — MOS 6545 CRTC [S]
- Character cell display, screen RAM on the CPU bus, character generator ROM (2K, with PET's lower/upper-case + graphics glyph set).
- The 2001's and the 4032/8032's CRTC variants and register sets differ; exact chip (6545-1 vs clones) and default register power-up values are S0 curation items — RESOLVED (milestones 53/54/7): MOS 6545 on the universal board, power-up register programs captured empirically and curated in `docs/pet/port-tables.md`.
- 8032: the CRTC is reprogrammed by BASIC 4 for 80×25; the emulator must implement programmable registers rather than a fixed mode.
- Rendering: 1-bit framebuffer, PPM/SVG screenshot pipeline identical to the Ace project's white-on-green law.

### 2.3 I/O chips [S, RESOLVED S0 — curated in docs/pet/port-tables.md]
- 6520 PIA(s): keyboard scan (2001 chiclet; later full-stroke) and other parallel lines.
- 6522 VIA(s): Datasette cassette, IEEE-488 handshake, timers. The 4032/8032 have a different VIA/PIA allocation than the 2001 — per-machine port tables are a Stage 0/S1 deliverable (`docs/pet/port-tables.md`, TRS-80 style).
- IEEE-488 interface: primary external bus for the 2040/4040 disk drives. Emulated devices behind a bus abstraction: tape first, then disk. D80 container law RESOLVED [C] (milestone 67, curated milestone 9; pet/d80.py verified against the Schepers samples and served through the real spec). D82 parser and D90 remain open S6 items (milestones 69-71, 74/75).

### 2.4 Cassette — Datasette [S]
- PET tape format: leader, sync, block structure with checksums; BASIC 2/4 header conventions. Exact pulse law RESOLVED [C] (milestones 35-44, the Ace-method capture of the ROM's own write routine; curated in docs/pet/port-tables.md as milestone 8; PTAP container + golden tape in tests/golden).

### 2.5 Memory maps [S, RESOLVED — regions verified by real-ROM boot on every rung (2001/3032/4032/8032/8096/SuperPET)]
- Common skeleton: low RAM from 0x0000 up, screen/char window in the 0x8000 region, BASIC + Editor ROMs, kernal at the top. The 2001's map (4/8K, screen/char interleave at 0x8000) differs materially from the 4032/8032 (32K contiguous, relocated screen base); S1 implements one `Bus` subclass per rung.

## 3. Architecture (Python, stdlib-only core)

```
pet6502/core.py        # 6502 CPU core, bus-agnostic (the reusable family asset)
pet/bus_2001.py        # Rung A memory map + PIA/VIA wiring
pet/bus_40xx.py        # Rung B/C bus (shared; CRTC config differs)
pet/crtc.py            # 6545 model with programmable registers
pet/keyboard.py        # per-machine key matrices + ghost-key law
pet/cassette.py        # Datasette codec (empirical pulse capture, Ace method)
pet/ieee488.py         # bus abstraction + virtual tape/disk devices
pet/machine.py         # frame scheduler (T-state ledger, interrupt cadence)
ui/tk_frontend.py      # Tkinter GUI (ROM verify, tape mount, monitor window, screenshots)
run_headless.py        # user-supplied ROM, md5-gate, conformance mode
```

Same proven GUI law as the Ace/TRS-80 frontends: headless-testable controller, keysym table, tape mounts and auto-plays on loader entry, Monitor window classifying idle loops.

## 4. Stages and acceptance gates

- **S0 — Curation.** ROM set identification + md5s (BASIC 1, 2, 4 + char ROMs; md5-fingerprinted), per-machine port tables, keyboard matrices, tape format, CRTC register defaults. Deliverables: `resources/pet.md`, `docs/pet/port-tables.md`. Exit: no [TBD] left in this spec.
- **S1 — Core + Rung A boot.** 6502 core passes the Dormann suite; 2001 memory map + video; **accept: real ROM cold-boots to `*** COMMODORE BASIC ***` / `READY.` and `PRINT 9` answers ` 9`.**
- **S2 — Keyboard + Editor.** Type lines through the real ROM editor (chiclet matrix, ghost keys, SHIFT/commodore-key case law). Accept: `10 PRINT "HELLO"` / `RUN`.
- **S3 — Cassette.** ROM-driven SAVE → decode → LOAD round trip (empirical pulse law).
- **S4 — Rung B (4032).** BASIC 2 boots; acceptance: boot, `PRINT 9`, tape round trip at 32K; VIA/PIA port remap verified.
- **S5 — Rung C (8032).** BASIC 4 boots, 80-column CRTC reprogram, keyboard with the full-stroke layout.
- **S6 — IEEE-488 disk.** Virtual drive (device 8) implemented from scratch in `pet/ieee488.py` (`IEEE488Device` + `VirtualDrive` name->bytes directory), wired into the bus via `bus.ieee` (None = historical diskless path). Protocol ground truth, decoded from the real Waterloo microMonitor ROM by single-stepping [C, 2026-11-29]:
  - **Data is inverted on the bus**: controller out = PIA2 ORB ($E822) written as `$FF-byte` (send routine $BE6F: `SUBB 1,S`); device in = PIA2 ORA pins ($E820), received by the ROM as `SUBB $E820` at $BF63 (0xF0 = SUBB extended — not an LDB!). 
  - **Controller DAV out** = PIA2 CB2 = CRB bit3 ($E823; falling edge = data valid, rising = release; CRB held at $3C/$34). **Controller NDAC out** = PIA2 CA2 = CRA bit3. **Controller NRFD out** = VIA PB bit1; **ATN out** = VIA PB bit2 (low = asserted).
  - **Device lines in** (VIA PB): bit0 = NDAC, bit6 = NRFD, bit7 = DAV (active-low).
  - **Presence law**: after ATN assert the controller requires NDAC or NRFD LOW ($BE86: `LDB $E840; ANDB #$41; SUBD #$0041; BEQ` -> "Device not present" + error flag 3 in the device descriptor at [$0002]); then waits NRFD high before DAV, NDAC high after DAV, per byte.
  - **Observed load transaction** (`disk/1. setup` + Return): ATN, LISTEN 8 ($28), sec $F0 under ATN; ATN up; name bytes `1:` $FF `setup` `,PRG`; ATN, UNLISTEN ($3F); ATN, TALK 8 ($48), sec $6F; ATN up; then byte reads via receive primitive $BF00 (wait DAV low, NRFD low, latch ~$E820, NDAC high, wait DAV high).
  - **Dispatch services are empty on a diskless machine**: the Waterloo ROM delegates device IO to resident services (dispatcher $E76B, flags at $0580+svc, vectors $05C0+svc — no ROM code ever writes these; they are installed by the disk-loaded runtime). The ROM's own hardware fallback in $BE6F/$BF00 carries the full protocol, so the virtual drive works without the runtime.
  - Verified end to end: with `setup` served as 64 bytes, the monitor completes the whole LISTEN/UNLISTEN/TALK transaction and reads all 64 bytes back over the handshake (tests/test_ieee488.py, 8 tests).
  - [TBD] Waterloo file image format: the monitor consumed the 64 bytes but did not run them (read halted after 23 bytes with a header-less payload, then re-issued an empty-name load). Real Waterloo disk images exist (zimmers `pub/cbm/pet/`: `Waterloo-Language-1.d64.gz`, `Waterloo-Tutorial.d64.gz`, `Waterloo-Development.d64.gz`, `SuperPET_WCS_wCOBOL-97009.d80.gz` — CBM DOS D64/D80 formats); next milestone is a D64/D80 container parser so the drive can serve the genuine `setup` file and boot a Waterloo language.
- **S7 — Frontend + polish.** Tkinter GUI (ROM picker per rung, tape mount/record, monitor, screenshots, state snapshots), cross-run determinism, golden boot logs.

## 5. Open TBD ledger

1. Exact 2001 I/O chip set and port allocation (PIA/VIA count and addresses) — S0.
2. CRTC chip variant + power-up register values per model — S0.
3. 6502 illegal-opcode coverage level required for real PET ROMs — observed empirically at S1.
4. PET cassette block law (pulse widths, checksum, header) — S0/S3, ROM capture.
5. IEEE-488 device emulation scope and disk container format — S6.
6. ROM md5s and lawful sourcing for BASIC 1/2/4 — S0, user-supplied.
7. 2001-N / "Upgrade" ROM compatibility switch — deferred, decide after Rung A boots.

## 6. Risks & mitigations

- **6502 illegal opcodes** destabilising real-ROM boot: the TRS-80 `PRINT 9` lesson says classify core bugs early; run the Dormann suite before the first boot attempt.
- **Python speed** at 1 MHz 6502 ≈ ~1M instr/s territory (proven fine for Z80 at 2 MHz; PET should be easier).
- **IEEE-488 complexity**: tape-first ordering keeps the ladder bootable before the disk stage.

## 7. Status

Spec drafted 2026-11-28, awaiting Andrew's review. Next action: commit this spec to the empty repo as the first commit, then open S0 curation.