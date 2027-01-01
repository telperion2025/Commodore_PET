# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""6502 CPU core for the Commodore PET emulator (whole-family ladder).

Bus-agnostic: memory and (memory-mapped) I/O go through the Bus object.
"""