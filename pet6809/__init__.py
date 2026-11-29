"""MC6809 CPU core for the Commodore PET emulator (SuperPET Rung E).

Bus-agnostic: memory and (memory-mapped) I/O go through the Bus object.
Written from scratch for this repo, per the Pre-1990 house doctrine.
Validation oracle (behaviour cross-check, not copied code):
https://github.com/telperion2025/Dragon32 MC6809 package.
"""
