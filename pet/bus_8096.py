# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""PET 8096: an 8032 plus the 64K expansion board.

Memory-mapping law [C, verified 2026-11-29 against André Fachat's 8x96 page
(6502.org/users/andre/petindex/8x96.html), which reproduces the 8296
supplement to the 8032 manual]:

The 64K expansion RAM is organised as four 16K blocks. A WRITE-ONLY control
register at $FFF0 maps them:

  bit 7  expansion enable (0 on power-up; 0 = exact 8032 behaviour)
  bit 6  I/O peek-through $E800-$EFFF
  bit 5  screen peek-through $8000-$8FFF
  bit 4  reserved
  bit 3  $C000-$FFFF window -> block 3 (1) or block 2 (0)
  bit 2  $8000-$BFFF window -> block 1 (1) or block 0 (0)
  bit 1  write-protect $C000-$FFFF (expansion RAM only)
  bit 0  write-protect $8000-$BFFF (expansion RAM only)

Peek-through regions are NOT write-protected when peeking; the $FFF0 register
write itself always takes precedence over the expansion RAM beneath it.
"""

from pet.bus_40xx import Bus40xx


class Bus8096(Bus40xx):
    def __init__(self, rom_image, char_rom, key_rows=None):
        super().__init__(rom_image, char_rom, screen_bytes=2048,
                         ram_size=32768, key_rows=key_rows)
        self.expansion = bytearray(0x10000)  # 4 x 16K blocks
        self.ctrl = 0

    def _exp_index(self, addr):
        if addr >= 0xC000:
            block = 3 if (self.ctrl & 0x08) else 2
            off = addr - 0xC000
        else:
            block = 1 if (self.ctrl & 0x04) else 0
            off = addr - 0x8000
        return block * 0x4000 + off

    def read(self, addr):
        addr &= 0xFFFF
        if (self.ctrl & 0x80) and addr >= 0x8000:
            # screen peek-through (addr >= 0x8000 guaranteed by the outer test)
            if (self.ctrl & 0x20) and (addr - 0x8000) < len(self.screen):
                return self.screen[addr - 0x8000]
            # I/O peek-through: the SAME decode as the unbanked path
            # (PIA/VIA AND the CRTC registers — milestone 89)
            if (self.ctrl & 0x40) and 0xE800 <= addr <= 0xEFFF:
                return self._io_region_read(addr)
            return self.expansion[self._exp_index(addr)]
        return super().read(addr)

    def write(self, addr, value):
        addr &= 0xFFFF
        value &= 0xFF
        # the control register write wins over everything
        if addr == 0xFFF0:
            self.ctrl = value
            return
        if (self.ctrl & 0x80) and addr >= 0x8000:
            # screen peek-through: screen always writable
            if (self.ctrl & 0x20) and (addr - 0x8000) < len(self.screen):
                self.screen[addr - 0x8000] = value
                return
            # I/O peek-through: I/O always writable (same decode)
            if (self.ctrl & 0x40) and 0xE800 <= addr <= 0xEFFF:
                self._io_region_write(addr, value)
                return
            # write-protection of the expansion RAM windows
            if addr >= 0xC000:
                if self.ctrl & 0x02:
                    return
            else:
                if self.ctrl & 0x01:
                    return
            self.expansion[self._exp_index(addr)] = value
            return
        super().write(addr, value)
