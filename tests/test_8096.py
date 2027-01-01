# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Boot test for the PET 8096 (8032 + 64K expansion board)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")


def _roms_available():
    try:
        from pet.rom_loader import load_pet8032_roms
        return load_pet8032_roms(ROMS) is not None
    except Exception:
        return False


class Test8096Banking(unittest.TestCase):
    """Bus-level banking law, ROM-independent."""

    def _bus(self):
        from pet.bus_8096 import Bus8096
        return Bus8096(bytearray(0x7000), bytearray(0x800))

    def test_disabled_is_8032(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x00)
        # with expansion disabled, $C000 reads the (zero-filled) ROM image
        self.assertEqual(bus.read(0xC000), 0x00)
        # and the expansion RAM is untouched by ordinary writes
        bus.write(0x9000, 0x5A)
        self.assertEqual(bus.expansion[0x1000], 0x00)

    def test_enable_maps_block0(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80)   # enable, blocks 0/2
        bus.write(0x9000, 0x5A)  # $8000-$BFFF window -> block 0
        self.assertEqual(bus.read(0x9000), 0x5A)
        bus.write(0xD000, 0xA7)   # $C000-$FFFF window -> block 2
        self.assertEqual(bus.read(0xD000), 0xA7)

    def test_block_select_bits(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80 | 0x04 | 0x08)  # windows -> block 1 and block 3
        bus.write(0x9000, 0x11)  # block 1
        bus.write(0xD000, 0x22)  # block 3
        bus.write(0xFFF0, 0x80)  # windows -> block 0 / block 2
        self.assertEqual(bus.read(0x9000), 0x00)
        self.assertEqual(bus.read(0xD000), 0x00)
        bus.write(0xFFF0, 0x80 | 0x04 | 0x08)
        self.assertEqual(bus.read(0x9000), 0x11)
        self.assertEqual(bus.read(0xD000), 0x22)

    def test_write_protect_bits(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80 | 0x01 | 0x02)  # enable + protect both windows
        bus.write(0x9000, 0x77)
        self.assertEqual(bus.read(0x9000), 0x00)   # protected: no effect
        bus.write(0xD000, 0x88)
        self.assertEqual(bus.read(0xD000), 0x00)   # protected

    def test_screen_peek_through(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80 | 0x20)  # enable + screen peek-through
        bus.write(0x8000, 0x41)
        self.assertEqual(bus.read(0x8000), 0x41)
        self.assertEqual(bus.screen[0], 0x41)      # wrote the real screen
        # and the expansion RAM beneath is untouched
        bus.write(0xFFF0, 0x80)
        self.assertEqual(bus.read(0x8000), 0x00)

    def test_io_peek_through(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80 | 0x40)  # enable + I/O peek-through
        # VIA IER register at $E84E must be reachable through the expansion
        bus.write(0xE84E, 0x80 | 0x40)  # set IER bit 6 (T1 enable)
        self.assertEqual(bus.via.ier & 0x40, 0x40)

    def test_fff0_write_only(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80)
        # reading $FFF0 falls through to the expansion RAM, not the register
        self.assertEqual(bus.read(0xFFF0), 0x00)


class Test8096PeekThrough(unittest.TestCase):
    """Milestone 89: the I/O and screen peek-through bits, bus-level.

    Laws pinned [C, per André Fachat's 8x96 table]:
    - bit 5 (screen peek) covers $8000-$87FF only — the 8096 screen is
      2K, so $8800-$8FFF stays expansion RAM even with the bit set;
    - bit 6 (I/O peek) reaches the SAME $E800-$EFFF decode as the
      unbanked path: PIA1/PIA2/VIA AND the CRTC address/data registers
      (through the window banked software can drive the display);
    - peek regions are NOT write-protected (bits 0/1 protect the
      expansion RAM beneath, not the devices peeked through);
    - the $FFF0 register write always wins, even with block 3 mapped
      at the $C000 window (the register sits at a window address).
    """

    def _bus(self):
        from pet.bus_8096 import Bus8096
        return Bus8096(bytearray(0x7000), bytearray(0x800))

    def test_io_peek_read_matches_unbanked(self):
        bus = self._bus()
        probes = [0xE810, 0xE812, 0xE814, 0xE840, 0xE84C, 0xE84E,
                  0xE880, 0xE881, 0xE882, 0xE883, 0xE8C0, 0xE8FF]
        unbanked = {}
        for a in probes:
            unbanked[a] = bus.read(a)
        bus.write(0xFFF0, 0x80 | 0x40)          # enable + I/O peek
        for a in probes:
            self.assertEqual(bus.read(a), unbanked[a],
                             "peek read diverges at $%04X" % a)

    def test_io_peek_reaches_crtc_registers(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80 | 0x40)
        bus.write(0xE880, 14)                    # select CRTC R14 (cursor hi)
        bus.write(0xE881, 0x2A)                 # write through the window
        bus.write(0xE880, 15)                    # select R15
        self.assertEqual(bus.read(0xE881), 0x00)  # fresh R15
        bus.write(0xE880, 14)
        self.assertEqual(bus.read(0xE881), 0x2A)  # R14 read back
        self.assertEqual(bus.crtc.regs[14], 0x2A)

    def test_io_peek_boundaries(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80)                  # banking, no peek
        bus.write(0xE7FF, 0x11)
        bus.write(0xF000, 0x22)
        bus.write(0xFFF0, 0x80 | 0x40)           # peek on
        # just below and just above the window: still expansion
        self.assertEqual(bus.read(0xE7FF), 0x11)
        self.assertEqual(bus.read(0xF000), 0x22)

    def test_screen_peek_boundary_8800(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80 | 0x20)           # screen peek
        bus.write(0x87FF, 0x55)
        self.assertEqual(bus.screen[0x7FF], 0x55)   # last screen byte
        bus.write(0x8800, 0x66)
        self.assertEqual(bus.expansion[0x800], 0x66)  # expansion, not screen
        self.assertEqual(bus.screen[0x000:0x800].count(0x66), 0)

    def test_peek_regions_not_write_protected(self):
        bus = self._bus()
        # screen peek + protect the $8000 window: the peek still writes
        bus.write(0xFFF0, 0x80 | 0x20 | 0x01)
        bus.write(0x8000, 0x77)
        self.assertEqual(bus.screen[0], 0x77)
        self.assertEqual(bus.expansion[0], 0x00)   # RAM beneath untouched
        # and the NON-peek part of the same window IS protected
        bus.write(0x8800, 0x88)
        self.assertEqual(bus.expansion[0x800], 0x00)
        # I/O peek + protect the $C000 window (which contains $E800-$EFFF)
        bus.write(0xFFF0, 0x80 | 0x40 | 0x02)
        bus.write(0xE84E, 0x80 | 0x40)             # VIA IER still writable
        self.assertEqual(bus.via.ier & 0x40, 0x40)
        bus.write(0xD000, 0x99)                    # non-peek: protected
        self.assertEqual(bus.read(0xD000), 0x00)

    def test_both_peeks_together(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80 | 0x20 | 0x40)
        bus.write(0x8000, 0x41)                   # screen through the window
        self.assertEqual(bus.screen[0], 0x41)
        bus.write(0xE880, 15)                     # CRTC through the window
        self.assertEqual(bus.crtc.addr, 15)
        self.assertEqual(bus.read(0x8000), 0x41)  # screen peek read intact

    def test_fff0_write_wins_over_block3(self):
        bus = self._bus()
        bus.write(0xFFF0, 0x80 | 0x08)            # block 3 at the $C000 window
        # $FFF0 sits in the window; the register write must win
        bus.write(0xFFF0, 0x80)
        self.assertEqual(bus.ctrl, 0x80)
        self.assertEqual(bus.expansion[3 * 0x4000 + 0x3FF0], 0x00)
        # and reads of $FFF0 see the expansion RAM beneath, never the register
        self.assertEqual(bus.read(0xFFF0), 0x00)


@unittest.skipUnless(_roms_available(), "PET ROMs not present in roms/")
class Test8096Boot(unittest.TestCase):
    def test_boot(self):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_8096 import Bus8096
        from pet.machine import Machine
        img, char = load_pet8032_roms(ROMS)
        bus = Bus8096(img, char)
        m = Machine(bus)
        m.run(20000000)
        text = m.screen_text()
        self.assertIn("*** COMMODORE BASIC 4.0 ***", text)
        self.assertIn("READY.", text)
        self.assertEqual(bus.ctrl, 0)  # ROM never enables banking at boot


if __name__ == "__main__":
    unittest.main()
