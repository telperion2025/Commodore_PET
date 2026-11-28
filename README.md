# Commodore PET Emulator

Python-first emulator of the Commodore PET family (2001 → 4032 → 8032), per `docs/pet/design-spec.md`.

## Status
- S1 (PET 2001): boots real ROM to `*** COMMODORE BASIC ***` / `READY.` (verified headless).

ROMs are user-supplied and md5-verified; place them in `roms/` (see `pet/rom_loader.py`). Never committed.

## Run
```
python3 run_headless.py
python3 -m tests.test_boot
```