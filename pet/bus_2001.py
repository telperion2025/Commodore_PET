"""PET 2001 (static board) bus: 8K RAM, 1K screen RAM (mirrored), ROM region
0x9000-0xFFFF (28K), memory-mapped I/O at 0xE800-0xEFFF (PIA1/PIA2/VIA)."""

from pet6502.core import Bus
from pet.io import PIA, VIA
from pet.cassette import Cassette


class Bus2001(Bus):
    def __init__(self, rom_image, char_rom, ram_size=8192, key_rows=None):
        # ram: allocate 32K? Keep simple: 8K at 0x0000; reads outside RAM return 0xFF
        self.ram_size = ram_size
        self.ram = bytearray(ram_size)
        self.rom = bytearray(rom_image)  # expected 0x7000
        if len(self.rom) < 0x7000:
            self.rom += bytearray(0x7000 - len(self.rom))
        self.char_rom = bytearray(char_rom)
        if len(self.char_rom) < 0x800:
            self.char_rom += bytearray(0x800 - len(self.char_rom))
        self.screen = bytearray(0x400)  # 1K
        self.key_rows = key_rows if key_rows is not None else [0xFF] * 10
        self.lock_row = 0xFF

        self.cassette = Cassette()
        self.pia1 = PIA(readpa=self._pia1_pa_r, readpb=self._pia1_pb_r,
                        writepa=self._pia1_pa_w)
        self.pia2 = PIA()
        self.via = VIA(readpb=self._via_pb_r)

        # IEEE-488 virtual drive (S6); None keeps diskless behaviour
        self.ieee = None

        # sync flag for VIA pb bit5
        self.sync = 0

        # ---- cassette (S3) ----
        # Cassette sense lines on PIA1 PA (milestones 35/36): the
        # kernal sense wait at $F85D does BIT $E810 (mask $10 device 1 /
        # $20 device 2) and spins while the bit is SET — PLAY pressed
        # pulls the line LOW [C, empirical: with the bit hardwired high
        # the wait never exits].  Device 1 = PA bit 4, device 2 = PA bit 5.
        self.cassette_sense_1 = False
        self.cassette_sense_2 = False

    # ---- keyboard matrix helpers ----
    def set_key_matrix(self, rows):
        self.key_rows = list(rows)

    def _pia1_pa_r(self):
        # lower 4 bits = selected row (m_key), plus diag/eoi, cassette sense bit4
        m_key = self.pia1.ora & 0x0F
        # upper nibble: cassette sense (bit4/5), EOI (bit6), diag (bit7) all
        # neutral/high for a diskless machine, EXCEPT the cassette
        # sense bits: PLAY pressed on device 1/2 pulls PA bit 4/5 low.
        v = m_key | 0xF0
        if self.cassette_sense_1:
            v &= ~0x10
        if self.cassette_sense_2:
            v &= ~0x20
        return v

    def _pia1_pa_w(self, val):
        self.pia1.ora = val & 0xFF
        # speaker bit ignored

    def _pia1_pb_r(self):
        # Ghost-key law (milestone 24): no diodes in the 2001 matrix —
        # scan row `key` through the pressed-key graph [C].
        from pet.keyboard import ghost_columns
        key = self.pia1.ora & 0x0F
        return ghost_columns(self.key_rows, key, self.lock_row)

    def _via_pb_r(self):
        # VIA port B: bit 5 is the video sync flag; the remaining input
        # bits are IEEE-488 control lines.  On a diskless machine those
        # lines are released and float HIGH through the bus terminators
        # [C, per the IEEE-488 spec / PETdoc; a low here made the Waterloo
        # monitor's NDAC wait at $C160 hang forever].  Bits the ROM drives
        # as outputs are masked back in by the VIA (orb & ddrb).
        data = 0xFF & ~0x20
        data |= (self.sync & 1) << 5
        # IEEE not implemented -> 0
        return data & 0xFF

    # ---- memory ----
    def read(self, addr):
        addr &= 0xFFFF
        if addr < self.ram_size:
            return self.ram[addr]
        if 0x8000 <= addr <= 0x8FFF:
            return self.screen[addr & 0x3FF]
        if 0x9000 <= addr <= 0xFFFF:
            if 0xE800 <= addr <= 0xEFFF:
                return self._io_read(addr)
            return self.rom[addr - 0x9000]
        return 0xFF

    def write(self, addr, value):
        addr &= 0xFFFF
        value &= 0xFF
        if addr < self.ram_size:
            self.ram[addr] = value
            return
        if 0x8000 <= addr <= 0x8FFF:
            self.screen[addr & 0x3FF] = value
            return
        if 0xE800 <= addr <= 0xEFFF:
            self._io_write(addr, value)
            return
        # ROM writes ignored

    def _io_read(self, addr):
        offset = addr - 0xE800
        data = 0xFF
        if offset & 0x10:
            data &= self.pia1.read(offset & 0x03)
        if offset & 0x20:
            data &= self.pia2.read(offset & 0x03)
        if offset & 0x40:
            data &= self.via.read(offset & 0x0F)
        if self.ieee is not None:
            data = self.ieee.io_read(offset, data)
        return data & 0xFF

    def _io_write(self, addr, value):
        offset = addr - 0xE800
        if offset & 0x10:
            self.pia1.write(offset & 0x03, value)
        if offset & 0x20:
            self.pia2.write(offset & 0x03, value)
        if offset & 0x40:
            self.via.write(offset & 0x0F, value)
            # VIA PB3 = cassette write; PB4 = cassette-2 motor line.
            # [C, milestone 36] Across a full captured SAVE the ROM
            # writes ORB 41513 times and PB4 is constant 1 — the 2001
            # has no motor relay and the kernal never drives it (the
            # user presses PLAY & RECORD mechanically); PB5 toggling in
            # the log is the video-sync input read back by the
            # LDA $E840 / EOR #$08 / STA $E840 read-modify-write.
            if (offset & 0x0F) == 0:
                self.cassette.write((value >> 3) & 1)
                self.cassette.motor_w((value >> 4) & 1)
        if self.ieee is not None:
            self.ieee.io_write(offset, value)

    def tick(self, cycles):
        self.via.tick(cycles)
        # interrupt line handled by machine
