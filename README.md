# Commodore PET Emulator

A from-scratch emulator of the Commodore PET family, following the whole-family ladder decided in the design spec:

- **Rung A** — PET 2001 (1977, BASIC 1, chiclet keyboard)
- **Rung B** — PET 4032 (BASIC 2, full-stroke keyboard)
- **Rung C** — PET 8032 (BASIC 4, 80-column CRTC)

Written in Python (stdlib-only core, headless conformance mode, Tkinter frontend), per the Pre-1990 Emulation Campaign doctrine: spec before code, [C]/[S]/[TBD] confidence marks, macOS/Linux targets, ROMs covered by the repo ROM policy (fingerprints in `docs/pet/rom-manifest.md`).

## Status

| Stage | Scope | State |
|---|---|---|
| Spec | Design specification | ✅ `docs/pet/design-spec.md` |
| S0 | Curation of reference material | ✅ `resources/pet.md` (this commit) |
| S1 | 6502 core + real-ROM boot | ✅ 2001 / 3032 / 4032 / 8032 all reach `READY.` (roms/ supplied locally, see docs/pet/rom-manifest.md) |
| S2+ | Editor, cassette, keyboard, IEEE-488 disk, GUI | not started |
| Rung D | PET 8096 expansion board (64K, $FFF0 control register) | ✅ bus law + boot verified (tests/test_8096.py) |
| Rung E | SuperPET / MMF 9000 (6809 + Waterloo ROMs) | ✅ from-scratch MC6809 core (`pet6809/`) + 6809-space bus (`pet/bus_superpet.py`); Waterloo microMonitor ROMs boot to the "Waterloo microSystems / Select :" menu, and commands typed through the real PIA keyboard scan are echoed and dispatched (`Loading 'disk/1. ...'` → `Program not found` on the diskless machine) (`tests/test_superpet.py`, ROMs supplied locally) |

Acceptance target for S1: real ROM cold-boots to `*** COMMODORE BASIC ***` / `READY.` and `PRINT 9` answers ` 9`.

## Layout

```
docs/pet/design-spec.md   # design spec (the ladder, stages, TBD ledger)
resources/pet.md          # curated manuals / ROMs / disassemblies / disk-image references
pet6502/                  # from-scratch MOS 6502 core (bus-agnostic)
pet6809/                  # from-scratch MC6809 core (SuperPET Rung E)
roms/                     # committed development ROMs (see ROM policy)
```

## Reference oracle

[VICE](https://vice-emu.sourceforge.io/) is used as a *reference implementation to read*, never wrapped. The 6502 core is validated against the Klaus Dormann functional test suite (see `resources/pet.md`). The MC6809 core (SuperPET Rung E) is cross-checked against the MC6809 package in [telperion2025/Dragon32](https://github.com/telperion2025/Dragon32), which is used as a behavioural oracle only: it is third-party GPL code (Jens Diemer's DragonPy/MC6809, based on XRoar) and is deliberately **not** vendored here, keeping this repo's from-scratch doctrine intact.

## Copyright law

ROM and disk images follow the policy in the "ROM and disk-image policy" section below (development use; fingerprints in `docs/pet/rom-manifest.md`). Manuals and books remain link-referenced only.

## Implementation status

- S1 (PET 2001): 6502 core + bus + boot to `*** COMMODORE BASIC ***` / `READY.` (verified headless). Code in `pet/`, `pet6502/`.
- Run: `python3 run_headless.py` (PET 2001 ROM set is in `roms/`; other models' ROMs per `docs/pet/rom-manifest.md`)
- Tests: `python3 -m tests.test_boot`

## ROM and disk-image policy

The previous rule prohibiting storage of ROM and disk images (including
`.rom`, `.dsk` and similar) in this repository is **deprecated**. ROM and
disk images may now be committed and stored here. They are used **purely for
the purposes of development** of this emulator. Unless informed otherwise, all
ROM and disk images in this repository are **presumed to be abandonware**. If
you hold rights to an image and object to its presence, please open an issue
and it will be removed promptly.
