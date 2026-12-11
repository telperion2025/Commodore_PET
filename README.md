# Commodore PET Emulator

A from-scratch emulator of the Commodore PET family, following the whole-family ladder decided in the design spec:

- **Rung A** — PET 2001 (1977, BASIC 1, chiclet keyboard)
- **Rung B** — PET 4032 (BASIC 2, full-stroke keyboard)
- **Rung C** — PET 8032 (BASIC 4, 80-column CRTC)
- **Rung D** — PET 8096 (64K expansion board)
- **Rung E** — SuperPET / MMF 9000 (second CPU: Motorola 6809, Waterloo ROMs and languages)

Written in Python (stdlib-only core, headless conformance mode, Tkinter frontend), per the Pre-1990 Emulation Campaign doctrine: spec before code, [C]/[S]/[TBD] confidence marks, macOS/Linux targets, ROMs covered by the repo ROM policy (fingerprints in `docs/pet/rom-manifest.md`).

## Status

All 96 milestones of the S0-S7 ladder in `docs/pet/milestones.md` are ticked:

| Stage | Scope | State |
|---|---|---|
| Spec | Design specification | ✅ `docs/pet/design-spec.md` |
| S0 | Curation of reference material | ✅ `resources/pet.md`, port tables, keyboard matrices, CRTC defaults, cassette and D80 laws |
| S1 | 6502 core + real-ROM boot | ✅ Dormann functional suite + cycle suite; 2001 / 3032 / 4032 / 8032 reach `READY.` |
| S2 | Keyboard + ROM editor | ✅ chiclet / graphics / business matrices, ghost keys, `type_text`; `PRINT 9` and `10 PRINT "HELLO"`/`RUN` on 2001, 3032, 4032, 8032 |
| S3 | Cassette | ✅ pulse law captured from the ROM writer; SAVE / LOAD / VERIFY round trips; golden tape in `tests/golden/` |
| S4-S5 | Rung B (4032) / Rung C (8032) | ✅ BASIC 4 boot, CRTC 6545 register model, 80-column screen |
| S6 | IEEE-488 disk | ✅ virtual device 8 (full handshake), D64 + D80 read/write, genuine Waterloo disks served |
| S7 | Frontend + polish | ✅ headless controller, Tkinter GUI (ROM picker with md5 gate, tape deck, monitor, screenshots, snapshots) |
| Rung D | PET 8096 (64K, $FFF0 control register) | ✅ banking + peek-through verified |
| Rung E | SuperPET / MMF 9000 | ✅ MC6809 core, Waterloo microMonitor, 6702 dongle, $EFF8 CPU switching, microBASIC and microAPL boot from disk |

Open: D82 / D90 containers (no real images to verify against).

**ROMs in the repository:** the PET 2001 (BASIC 1) and SuperPET Waterloo sets are
committed under `roms/`. The 3032 / 4032 / 8032 / 8096 sets (BASIC 2 / 4) are
not; place them in `roms/` (names and md5s in `docs/pet/rom-manifest.md`) to run
those rungs. Their tests skip cleanly when the files are absent.

**Timing:** video sync (the PIA1 CB1 interrupt) is timed in CPU cycles at
1 MHz: 60 Hz on the 2001/3032, and the frame length programmed into the CRTC on
the 4032/8032 (50 Hz with the committed 50 Hz editors). The GUI paces itself to
wall-clock time.

## Layout

```
docs/pet/design-spec.md   # design spec (the ladder, stages, TBD ledger)
docs/pet/milestones.md    # the 96-milestone breakdown of S0-S7
resources/pet.md          # curated manuals / ROMs / disassemblies / disk-image references
pet6502/                   # from-scratch MOS 6502 core (bus-agnostic)
pet6809/                   # from-scratch MC6809 core (SuperPET Rung E)
pet/                       # buses, I/O chips, CRTC, cassette, IEEE-488 drive, D64/D80
ui/                        # headless controller + Tkinter frontend
roms/                      # committed development ROMs (see ROM policy)
```

## Reference oracle

[VICE](https://vice-emu.sourceforge.io/) is used as a *reference implementation to read*, never wrapped. The 6502 core is validated against the Klaus Dormann functional test suite (see `resources/pet.md`). The MC6809 core (SuperPET Rung E) is cross-checked against the MC6809 package in [telperion2025/Dragon32](https://github.com/telperion2025/Dragon32), which is used as a behavioural oracle only: it is third-party GPL code (Jens Diemer's DragonPy/MC6809, based on XRoar) and is deliberately **not** vendored here, keeping this repo's from-scratch doctrine intact.

## Copyright law

ROM and disk images follow the policy in the "ROM and disk-image policy" section below (development use; fingerprints in `docs/pet/rom-manifest.md`). Manuals and books remain link-referenced only.

## Running

- Headless: `python3 run_headless.py` boots the PET 2001 and prints the screen.
- GUI: `python3 -m ui.tk_frontend [rung] [--roms DIR]` (no rung opens the ROM picker).
- Tests: `python3 -m unittest discover -s tests` (about 8 minutes in pure Python).

## ROM and disk-image policy

The previous rule prohibiting storage of ROM and disk images (including
`.rom`, `.dsk` and similar) in this repository is **deprecated**. ROM and
disk images may now be committed and stored here. They are used **purely for
the purposes of development** of this emulator. Unless informed otherwise, all
ROM and disk images in this repository are **presumed to be abandonware**. If
you hold rights to an image and object to its presence, please open an issue
and it will be removed promptly.
