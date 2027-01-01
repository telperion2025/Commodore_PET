# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""MOS 6702 protection chip ("dongle") for the SuperPET Waterloo languages.

Law [S: reverse-engineered register behaviour, cross-checked against the
badline emulator (elektronaut/badline, lib/badline/pet/superpet/dongle.rb)
and Dave E. Roberts' Visual 6702 switch-level simulation]:

The 6702 sits at $EFE0-$EFE3 in the SuperPET register block.  It is not a
conventional register file: the chip is an 8-bit LFSR-style serial engine
built from eight per-bit shift registers of different lengths (one per data
bit), plus an 8-bit input latch.

  write  the byte is latched; a 0->1 transition of D0 (the strobe bit)
         schedules one shift of the whole engine at the end of the NEXT
         bus cycle.  The emulator applies this lazily: the pending shift
         is performed on the next access (read or write) to the chip,
         which is observationally equivalent for the ROM's use pattern.
  shift  incoming = latch ^ $29 ^ $FF (a fixed feedback term); for each
         data bit, stage = (reg ^ (incoming >> bit)) & 1, then
         reg = (reg >> 1) | (stage << (length-1)) with per-bit lengths
         (6, 3, 7, 8, 1, 3, 5, 2).
  read   the result is the OR of the eight register LSBs, one per data
         bit, XOR $D6 (the Waterloo ROMs' expected output transform).
  reset  /RES clears all eight registers and sets the latch to $FF
         (so a strobe needs a priming D0-clear write first).

Acceptance [C, empirical]: with this law the genuine protection check
routines in the Waterloo language ROMs accept the chip and the protected
sp9000lang.d80 disks boot (m93).
"""


class Dongle6702:
    """Register-level 6702 model.  The bus cycle counter is taken from the
    shared PET bus (b.cycles) for provenance, but the shift is lazy: it
    fires on the next access, not on clock advance."""

    LENGTHS = (6, 3, 7, 8, 1, 3, 5, 2)   # per-bit register lengths, D0-D7

    def __init__(self, bus=None):
        self.bus = bus          # shared bus for the cycle counter
        self.reset()

    def reset(self):
        self.regs = [0] * 8    # eight per-bit shift registers
        self.latch = 0xFF     # /RES latch state [S]
        self._pending = False  # a shift is scheduled for the next access

    # ------------------------------------------------------------- engine
    def _shift(self):
        incoming = (self.latch ^ 0x29 ^ 0xFF) & 0xFF
        for bit in range(8):
            reg = self.regs[bit]
            length = self.LENGTHS[bit]
            stage = (reg ^ (incoming >> bit)) & 1
            self.regs[bit] = (reg >> 1) | (stage << (length - 1))

    def _apply_pending(self):
        if self._pending:
            self._shift()
            self._pending = False

    # ------------------------------------------------------------ access
    def read(self, reg=0):
        self._apply_pending()
        v = 0
        for bit in range(8):
            v |= (self.regs[bit] & 1) << bit
        return (v ^ 0xD6) & 0xFF

    def write(self, reg=0, value=0):
        self._apply_pending()
        value &= 0xFF
        rising = (value & 1) and not (self.latch & 1)
        self.latch = value
        if rising:
            self._pending = True
