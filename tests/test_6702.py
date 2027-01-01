# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 93: the MOS 6702 protection chip (dongle) law.

The 6702 sits at $EFE0-$EFE3 in the SuperPET register block.  Register
law [S: reverse-engineered behaviour, cross-checked against badline's
dongle.rb and Dave E. Roberts' Visual 6702 switch-level simulation]:

* eight per-bit shift registers, lengths (6,3,7,8,1,3,5,2) for D0-D7
* write latches the byte; a 0->1 transition of D0 schedules one shift
  of the engine at the end of the NEXT bus cycle (emulated lazily:
  the pending shift fires on the next access to the chip)
* shift: incoming = latch ^ $29 ^ $FF; per bit,
  stage = (reg ^ (incoming >> bit)) & 1;
  reg = (reg >> 1) | (stage << (length-1))
* read: OR of the register LSBs, one per data bit, XOR $D6
* reset: registers 0, latch $FF (so the first strobe needs a priming
  D0-clear write first)

Acceptance [C, empirical]: the genuine protection checks in the
Waterloo language ROMs accept this model and the PROTECTED sp9000lang.d80
disks boot (both gate tests below).
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")
DISK = os.path.join(ROOT, "disks", "sp9000lang.d80")

from pet.dongle import Dongle6702


class TestDongle6702Law(unittest.TestCase):
    """Device-level register law, no ROMs needed."""

    def setUp(self):
        self.d = Dongle6702()

    def test_reset_state(self):
        """/RES: registers 0, latch $FF."""
        self.assertEqual(self.d.regs, [0] * 8)
        self.assertEqual(self.d.latch, 0xFF)
        self.assertFalse(self.d._pending)

    def test_reset_read_is_d6(self):
        """All-zero registers read back as 0 ^ $D6."""
        self.assertEqual(self.d.read(), 0xD6)

    def test_read_transform(self):
        """Read = OR of per-bit register LSBs, XOR $D6."""
        self.d.regs = [1, 0, 1, 0, 1, 0, 1, 0]   # LSBs of D0,D2,D4,D6
        v = (1 << 0) | (1 << 2) | (1 << 4) | (1 << 6)
        self.assertEqual(self.d.read(), (v ^ 0xD6) & 0xFF)

    def test_write_latches_without_strobe(self):
        """A write with D0 unchanged (1 -> 1) latches but does not
        schedule a shift."""
        self.d.write(0, 0x03)
        self.assertEqual(self.d.latch, 0x03)
        self.assertFalse(self.d._pending)
        self.assertEqual(self.d.regs, [0] * 8)

    def test_rising_edge_schedules_lazy_shift(self):
        """D0 0->1 schedules the shift; it fires on the NEXT access."""
        # after RES the latch is $FF: D0 already set, so a rising edge
        # needs a priming D0-clear write first [C, test-harness lesson]
        self.d.write(0, 0x00)      # prime: D0 cleared, no edge
        self.assertFalse(self.d._pending)
        self.d.write(0, 0x01)      # 0->1: rising edge
        self.assertTrue(self.d._pending)
        self.assertEqual(self.d.regs, [0] * 8)   # lazy: not yet applied
        self.d.read()                            # next access applies it
        self.assertFalse(self.d._pending)
        self.assertNotEqual(self.d.regs, [0] * 8)

    def test_falling_edge_does_not_shift(self):
        """D0 1->0 latches only."""
        self.d.write(0, 0x01)
        self.d.write(0, 0x00)
        self.assertFalse(self.d._pending)
        self.assertEqual(self.d.regs, [0] * 8)

    def test_shift_matches_reference(self):
        """A strobe sequence matches an independent inline model of
        the published law."""
        lengths = (6, 3, 7, 8, 1, 3, 5, 2)
        ref_regs = [0] * 8
        ref_latch = 0xFF

        def ref_shift():
            incoming = ref_latch ^ 0x29 ^ 0xFF
            for bit in range(8):
                stage = (ref_regs[bit] ^ (incoming >> bit)) & 1
                ref_regs[bit] = (ref_regs[bit] >> 1) | \
                                (stage << (lengths[bit] - 1))

        for value in (0x00, 0x01, 0x5A, 0x01, 0xFF, 0x00, 0x01, 0xC3,
                      0x00, 0x01):
            rising = (value & 1) and not (ref_latch & 1)
            ref_latch = value
            self.d.write(0, value)
            if rising:
                ref_shift()
                self.d.read()      # apply the lazy shift
        self.assertEqual(self.d.regs, ref_regs)
        self.assertEqual(self.d.latch, ref_latch)
        self.assertEqual(self.d.read(),
                         sum((ref_regs[b] & 1) << b for b in range(8))
                         ^ 0xD6)


@unittest.skipUnless(os.path.isdir(ROMS) and os.path.exists(DISK),
                     "Waterloo ROMs or protected disk not present")
class TestProtectedBootGates(unittest.TestCase):
    """The m93 acceptance: the PROTECTED sp9000lang.d80 disks boot
    through the genuine 6702 check routines.  Slow (~1 min each)."""

    def _make(self):
        from pet.rom_loader import load_superpet_roms
        from pet.bus_40xx import Bus40xx
        from pet.bus_superpet import BusSuperpet, MachineSuperpet
        from pet.ieee488 import IEEE488Device, VirtualDrive
        res = load_superpet_roms(ROMS)
        if res is None:
            self.skipTest("Waterloo ROMs not present")
        img, char = res
        b8032 = Bus40xx(bytearray(0x7000 * b"\xff"), char,
                        screen_bytes=2048, ram_size=32768)
        bus = BusSuperpet(b8032, img)
        drv = VirtualDrive()
        drv.mount_image(DISK)
        bus.b.ieee = IEEE488Device(drv)
        return MachineSuperpet(bus)

    def _type_lang(self, m, text, hold=40000, gap=160000):
        from tests.test_waterloo_basic import LANGKEYS
        for ch in text:
            row, col = LANGKEYS[ch]
            m.press(row, col)
            m.run(hold)
            m.release(row, col)
            m.run(gap)

    def test_protected_basic_boots_and_runs(self):
        m = self._make()
        m.run(700000)
        m.type_text("basic\r", hold=25000, gap=5000)
        m.run(15000000)
        text = m.screen_text()
        self.assertIn("Waterloo microBASIC", text)
        self.assertIn("Version 1.0", text)
        self.assertIn("30150 bytes free", text)
        self.assertIn("Ready", text)
        self._type_lang(m, "10 print 90-2\r")
        m.run(800000)
        self._type_lang(m, "run\r")
        m.run(1500000)
        text = m.screen_text()
        self.assertIn(" 88", text)
        self.assertNotIn("Syntax Error", text)

    def test_protected_apl_boots_and_evaluates(self):
        m = self._make()
        m.run(700000)
        m.type_text("apl\r", hold=25000, gap=5000)
        m.run(15000000)
        text = m.screen_text()
        self.assertIn("WATERLOO MICRO APL", text.upper())
        self._type_lang(m, "2 2\r")
        m.run(1500000)
        self.assertIn(" 2 2", m.screen_text())


if __name__ == "__main__":
    unittest.main()
