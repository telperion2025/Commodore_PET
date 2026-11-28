# Commodore PET Emulator

A from-scratch emulator of the Commodore PET family, following the whole-family ladder decided in the design spec:

- **Rung A** — PET 2001 (1977, BASIC 1, chiclet keyboard)
- **Rung B** — PET 4032 (BASIC 2, full-stroke keyboard)
- **Rung C** — PET 8032 (BASIC 4, 80-column CRTC)

Written in Python (stdlib-only core, headless conformance mode, Tkinter frontend), per the Pre-1990 Emulation Campaign doctrine: spec before code, [C]/[S]/[TBD] confidence marks, macOS/Linux targets, user-supplied md5-verified ROMs (never committed to this repo).

## Status

| Stage | Scope | State |
|---|---|---|
| Spec | Design specification | ✅ `docs/pet/design-spec.md` |
| S0 | Curation of reference material | ✅ `resources/pet.md` (this commit) |
| S1 | 6502 core + PET 2001 boot | not started |
| S2+ | Editor, cassette, 4032, 8032, IEEE-488 disk, GUI | not started |

Acceptance target for S1: real ROM cold-boots to `*** COMMODORE BASIC ***` / `READY.` and `PRINT 9` answers ` 9`.

## Layout

```
docs/pet/design-spec.md   # design spec (the ladder, stages, TBD ledger)
resources/pet.md          # curated manuals / ROMs / disassemblies / disk-image references
```

## Reference oracle

[VICE](https://vice-emu.sourceforge.io/) is used as a *reference implementation to read*, never wrapped. The 6502 core is validated against the Klaus Dormann functional test suite (see `resources/pet.md`).

## Copyright law

No ROM, manual, or copyrighted book is committed to this repo. All such material is user-supplied locally and referenced by link only.
