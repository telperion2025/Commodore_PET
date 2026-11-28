"""PET 4032/8032 bus: 32K RAM, screen RAM, ROM region 0x9000-0xFFFF, I/O at 0xE800.

Shared by Rung B (4032, 40-col, 1K screen) and Rung C (8032, 80-col, 2K screen).
The CRTC is modelled minimally (register file); screen RAM is linear.
"""

from pet.bus_2001 import Bus2001


class Bus40xx(Bus2001):
    def __init__(self, rom_image, char_rom, screen_bytes=1024, ram_size=32768,
                 key_rows=None):
        # Reuse Bus2001 init but override ram/screen sizes
        super().__init__(rom_image, char_rom, ram_size=ram_size, key_rows=key_rows)
        self.screen = bytearray(screen_bytes)
        # CRTC register file (minimal)
        self.crtc_regs = [0] * 18
        self.crtc_addr = 0

    def read(self, addr):
        addr &= 0xFFFF
        if addr < self.ram_size:
            return self.ram[addr]
        if 0x8000 <= addr < 0x8000 + len(self.screen):
            return self.screen[addr - 0x8000]
        if 0x9000 <= addr <= 0xFFFF:
            if 0xE800 <= addr <= 0xEFFF:
                # CRTC register read at bit7
                off = addr - 0xE800
                data = self._io_read(addr)
                if off & 0x80 and off & 0x01:
                    crtc = self.crtc_regs[self.crtc_addr] if self.crtc_addr < len(self.crtc_regs) else 0
                    data &= crtc
                return data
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
            off = addr - 0xE800
            if off & 0x80:
                if off & 0x01:
                    if self.crtc_addr < len(self.crtc_regs):
                        self.crtc_regs[self.crtc_addr] = value
                else:
                    self.crtc_addr = value & 0x1F
                # also route to IO for PIA/VIA if lower bits
            self._io_write(addr, value)
            return
        # ROM writes ignored
