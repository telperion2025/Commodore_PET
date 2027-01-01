# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""PET 4032/8032 bus: 32K RAM, screen RAM, ROM region 0x9000-0xFFFF, I/O at 0xE800.

Shared by Rung B (4032, 40-col, 1K screen) and Rung C (8032, 80-col, 2K screen).
The CRTC is the real 6545 register model (pet/crtc.py, milestone 53); screen
RAM is linear.  On the 8032 (2K screen) the CRTC is constructed with
two_byte_fetch=True — the PETdoc 80-col board law (shifted video address
lines: the CRTC still reports 40 columns, the board fetches two bytes per
position).
"""

from pet.bus_2001 import Bus2001
from pet.crtc import CRTC6545


class Bus40xx(Bus2001):
    def __init__(self, rom_image, char_rom, screen_bytes=1024, ram_size=32768,
                 key_rows=None):
        # Reuse Bus2001 init but override ram/screen sizes
        super().__init__(rom_image, char_rom, ram_size=ram_size, key_rows=key_rows)
        self.screen = bytearray(screen_bytes)
        # CRTC: real 6545 model; the 8032 board doubles the bytes fetched
        # per CRTC position (2K screen = 80-col wiring)
        self.crtc = CRTC6545(two_byte_fetch=(screen_bytes >= 2048))
        # backward-compatible views (tests/test_ports.py pins these)
        self.crtc_regs = self.crtc.regs
        self.crtc_addr = 0

    def _crtc_addr_set(self, value):
        self.crtc.select(value)
        self.crtc_addr = self.crtc.addr


    def _io_region_read(self, addr):
        """The $E800-$EFFF I/O region: PIA/VIA via _io_read, CRTC
        register read masked in at $E880+ odd offsets (bit7 + bit0)."""
        off = addr - 0xE800
        data = self._io_read(addr)
        if off & 0x80 and off & 0x01:
            data &= self.crtc.read()
        return data

    def _io_region_write(self, addr, value):
        """$E800-$EFFF: CRTC address/data register at bit7 (odd = data,
        even = address select), PIA/VIA via _io_write."""
        off = addr - 0xE800
        if off & 0x80:
            if off & 0x01:
                self.crtc.write(value)
            else:
                self._crtc_addr_set(value)
        self._io_write(addr, value)

    def read(self, addr):
        addr &= 0xFFFF
        if addr < self.ram_size:
            return self.ram[addr]
        if 0x8000 <= addr < 0x8000 + len(self.screen):
            return self.screen[addr - 0x8000]
        if 0x9000 <= addr <= 0xFFFF:
            if 0xE800 <= addr <= 0xEFFF:
                return self._io_region_read(addr)
            return self.rom[addr - 0x9000]
        return 0xFF

    def write(self, addr, value):
        addr &= 0xFFFF
        value &= 0xFF
        if addr < self.ram_size:
            self.ram[addr] = value
            return
        if 0x8000 <= addr < 0x8000 + len(self.screen):
            self.screen[addr - 0x8000] = value
            return
        if 0xE800 <= addr <= 0xEFFF:
            self._io_region_write(addr, value)
            return
        # ROM writes ignored
