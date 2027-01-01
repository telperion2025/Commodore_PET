# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Port-table conformance for Rung B (milestone 50).

The contract is docs/pet/port-tables.md — the curated PETdoc
(Seibert/Valta/Fachat) extraction of the PET's I/O decode law:

  I/O region $E800-$EFFF, offset = addr - $E800; chip select by
  offset bits — bit 4 PIA1, bit 5 PIA2, bit 6 VIA, bit 7 CRTC;
  PIA registers offset & 3, VIA registers offset & $0F; CRTC
  address register at bit7-set even offsets, data register at
  bit7+bit0-set offsets.

All tests run on a raw (unbooted) Bus40xx — the decode is pure
hardware law, no ROM needed.
"""

import sys
import os
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ROMS = os.path.join(os.path.dirname(__file__), "..", "roms")


def _bus():
    from pet.bus_40xx import Bus40xx
    return Bus40xx(bytes(0x7000), bytes(0x800),
                   screen_bytes=1024, ram_size=32768)


class TestChipSelectDecode(unittest.TestCase):
    """PETdoc chip-select law: bit 4/5/6/7 of the I/O offset."""

    def setUp(self):
        self.bus = _bus()

    def test_pia1_register_alias(self):
        """Offset & 3 selects the PIA register: $E811 CRA == $E81F CRA."""
        self.bus.write(0xE811, 0x2D)          # CRA at base+1
        self.assertEqual(self.bus.read(0xE811), 0x2D)
        for alias in (0xE815, 0xE819, 0xE81D):
            self.assertEqual(self.bus.read(alias), 0x2D,
                             hex(alias) + " must decode to PIA1 CRA")

    def test_pia2_register_alias(self):
        self.bus.write(0xE822, 0x5A)          # PIA2 DDRB
        self.assertEqual(self.bus.read(0xE826), 0x5A)   # offset & 3 == 2

    def test_via_register_alias(self):
        """Offset & $0F selects the VIA register: ACR at $E84B."""
        self.bus.write(0xE84B, 0xC0)          # ACR
        self.assertEqual(self.bus.read(0xE84B), 0xC0)
        # a $E85B read (offset $5B) ALSO selects PIA1 (bit 4) — the
        # overlapping-select AND law; covered in the test below

    def test_via_does_not_touch_pia(self):
        """A pure VIA write (offset bit 6 only) leaves PIA1 CRA clear."""
        self.bus.write(0xE84B, 0xFF)          # offset $4B: VIA only
        self.assertEqual(self.bus.read(0xE811), 0x00)

    def test_overlapping_select_reads_and_data(self):
        """PETdoc: overlapping selects AND their data on read.

        $E85D decodes to VIA IFR (offset $0D) AND PIA2 CRB ($01?
        offset & 3 == 1 -> CRA) AND PIA1 CRB ($0D & 3 == 1).  With
        PIA1 CRB nonzero the AND is visible.
        """
        self.bus.write(0xE813, 0x2D)          # PIA1 CRB = $2D
        ifr = self.bus.read(0xE84D)           # VIA IFR alone
        both = self.bus.read(0xE85D)          # ANDed with PIA1 CRB
        self.assertEqual(both, ifr & 0x2D)


class TestPIA1KeyboardCassette(unittest.TestCase):
    """PETdoc: PA = row select + sense lines; PB = row data active-low."""

    def setUp(self):
        self.bus = _bus()
        # CRA bit 2 = 1: PA/PB direction latches select the ports
        self.bus.write(0xE811, 0x2C)          # CRA (CA1 low, PA selected)
        self.bus.write(0xE813, 0x2C)          # CRB (PB selected)

    def test_pa_row_select_mirrors_low_nibble(self):
        self.bus.write(0xE810, 0x07)
        self.assertEqual(self.bus.read(0xE810) & 0x0F, 0x07)

    def test_pa_upper_bits_idle_high(self):
        """Diskless idle: EOI in ($40) and diag jumper ($80) float high;
        cassette sense bits high while PLAY is up."""
        self.bus.cassette_sense_1 = False
        self.bus.cassette_sense_2 = False
        self.assertEqual(self.bus.read(0xE810) & 0xF0, 0xF0)

    def test_pa_cassette_sense_pulls_low(self):
        """PLAY on device 1 pulls PA bit 4 low; device 2 pulls bit 5."""
        self.bus.cassette_sense_1 = True
        self.assertEqual(self.bus.read(0xE810) & 0x10, 0x00)
        self.assertEqual(self.bus.read(0xE810) & 0x20, 0x20)
        self.bus.cassette_sense_1 = False
        self.bus.cassette_sense_2 = True
        self.assertEqual(self.bus.read(0xE810) & 0x20, 0x00)
        self.assertEqual(self.bus.read(0xE810) & 0x10, 0x10)

    def test_pb_row_data_active_low(self):
        """Scanning row R reads the pressed columns LOW on PB."""
        rows = [0xFF] * 10
        rows[2] = 0xFF & ~0x05        # columns 0 and 2 pressed
        self.bus.set_key_matrix(rows)
        self.bus.write(0xE810, 0x02)  # select row 2
        self.assertEqual(self.bus.read(0xE812), 0xFF & ~0x05)
        # an empty row reads all-high
        self.bus.write(0xE810, 0x03)
        self.assertEqual(self.bus.read(0xE812), 0xFF)

    def test_ddr_law(self):
        """CRA/CRB bit 2 gates port vs DDR: PETdoc 6821 law."""
        self.bus.write(0xE811, 0x2C & ~0x04)   # bit2 clear -> DDR on reg 0
        self.bus.write(0xE810, 0x0F)           # DDRA
        self.assertEqual(self.bus.read(0xE810), 0x0F)


class TestVIA(unittest.TestCase):
    """PETdoc VIA law: T1/T2 counters, IFR/IER, PB bits."""

    def setUp(self):
        self.bus = _bus()

    def test_t1_latch_readback(self):
        """6522 regs 4/5 = T1 counter (hi write reloads T1C);
        regs 6/7 = latch-only, no reload (PETdoc VIA law)."""
        self.bus.write(0xE844, 0x34)          # T1C lo -> latch
        self.bus.write(0xE845, 0x12)          # T1C hi -> T1C = $1234
        self.assertEqual(self.bus.read(0xE844), 0x34)
        self.assertEqual(self.bus.read(0xE845), 0x12)
        self.assertEqual(self.bus.read(0xE846), 0x34)   # T1L lo
        self.assertEqual(self.bus.read(0xE847), 0x12)   # T1L hi
        # latch-only write (regs 6/7) must not disturb the running T1C
        self.bus.write(0xE846, 0x11)
        self.bus.write(0xE847, 0x22)
        self.assertEqual(self.bus.read(0xE847), 0x22)
        self.assertEqual(self.bus.read(0xE845), 0x12)   # T1C unchanged

    def test_t1_read_low_clears_ifr(self):
        """[C correction] reading T1C low ($E844) clears the T1 flag."""
        self.bus.via.ifr |= 0x40
        self.bus.read(0xE844)
        self.assertEqual(self.bus.via.ifr & 0x40, 0)

    def test_t2_latch_readback(self):
        self.bus.write(0xE848, 0x78)          # T2 latch lo (cassette law)
        self.bus.write(0xE849, 0x00)          # -> armed, T2C = $0078
        self.assertEqual(self.bus.read(0xE848), 0x78)

    def test_ifr_ier_law(self):
        self.bus.write(0xE84E, 0x80 | 0x40)   # enable T1 IRQ
        self.assertEqual(self.bus.read(0xE84E), 0xC0)   # set + echo
        self.bus.via.ifr |= 0x40
        self.assertTrue(self.bus.via.irq())
        self.bus.write(0xE84D, 0x40)          # clear T1 flag
        self.assertEqual(self.bus.via.ifr & 0x40, 0)

    def test_pb_sync_bit(self):
        """PB bit 5 = video sync in; other input bits read high."""
        self.bus.sync = 0
        self.assertEqual(self.bus.read(0xE840) & 0x20, 0x00)
        self.bus.sync = 1
        self.assertEqual(self.bus.read(0xE840) & 0x20, 0x20)

    def test_pb_ieee_lines_read_high(self):
        """NRFD/DAV (PB6/PB7) read HIGH when released — the bus
        terminator law [C] that keeps kernal IEEE waits moving."""
        self.assertEqual(self.bus.read(0xE840) & 0xC0, 0xC0)

    def test_pb3_is_cassette_write(self):
        """ORB bit 3 drives the cassette write line (S3 law)."""
        self.bus.write(0xE840, 0x08)
        self.assertEqual(self.bus.cassette.out_bits[-1], 1)
        self.bus.write(0xE840, 0x00)
        self.assertEqual(self.bus.cassette.out_bits[-1], 0)


class TestCRTC(unittest.TestCase):
    """PETdoc 40/80-col law: CRTC address register at bit7-set even
    offsets, data register at bit7+bit0 offsets."""

    def setUp(self):
        self.bus = _bus()

    def test_address_data_register_pair(self):
        self.bus.write(0xE880, 0x04)          # select register 4
        self.bus.write(0xE881, 0x7F)          # vertical total
        self.assertEqual(self.bus.crtc_regs[4], 0x7F)

    def test_alias_decode(self):
        """Any offset with bit 7 set (bit 0 clear) is the address
        register; bit 7+bit 0 set is the data register."""
        self.bus.write(0xE8A0, 0x00)          # offset $A0: bit7, bit0 clear
        self.bus.write(0xE8A1, 0x19)          # offset $A1: bit7+bit0
        self.assertEqual(self.bus.crtc_regs[0], 0x19)

    def test_crtc_data_read(self):
        self.bus.write(0xE880, 0x01)
        self.bus.write(0xE881, 0x26)
        # the data-register read ANDs the I/O data with the register
        v = self.bus.read(0xE881)
        self.assertEqual(v, 0x26)


class TestMemoryMap(unittest.TestCase):
    """PETdoc memory map: RAM low, screen at $8000, ROM at $9000."""

    def setUp(self):
        self.bus = _bus()

    def test_ram_and_screen(self):
        self.bus.write(0x0400, 0x99)
        self.assertEqual(self.bus.read(0x0400), 0x99)
        self.bus.write(0x8000, 0x20)
        self.assertEqual(self.bus.read(0x8000), 0x20)
        self.assertEqual(self.bus.screen[0], 0x20)

    def test_screen_is_not_mirrored_on_4032(self):
        """Unlike the 2001 (1K mirrored to $8FFF), the 4032's 1K
        screen region reads 0xFF past $83FF."""
        self.bus.write(0x8000, 0x41)
        self.assertEqual(self.bus.read(0x8400), 0xFF)

    def test_rom_region(self):
        self.bus.write(0x9000, 0x55)          # writes ignored
        self.assertEqual(self.bus.read(0x9000), 0x00)  # empty ROM image


if __name__ == "__main__":
    unittest.main()
