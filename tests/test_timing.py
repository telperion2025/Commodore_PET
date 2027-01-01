# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Video-sync timing: the interrupt cadence follows bus cycles, not
instruction count, so the jiffy clock runs at the real frame rate."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")


def _roms_available():
    from pet.rom_loader import load_pet2001_roms
    try:
        return load_pet2001_roms(ROMS) is not None
    except Exception:
        return False


class TestCrtcFrameCycles(unittest.TestCase):
    def _crtc(self, regs, two_byte=False):
        from pet.crtc import CRTC6545
        c = CRTC6545(two_byte_fetch=two_byte)
        for i, v in enumerate(regs):
            c.select(i)
            c.write(v)
        return c

    def test_unprogrammed_is_zero(self):
        from pet.crtc import CRTC6545
        self.assertEqual(CRTC6545().frame_cycles(), 0)

    def test_4032_power_up_program_is_50hz(self):
        # captured power-up program (pet/crtc.py docstring)
        c = self._crtc([0x31, 0x28, 0x29, 0x0F, 0x31, 0x00, 0x19, 0x25,
                        0x00, 0x07])
        self.assertEqual(c.frame_cycles(), 20000)

    def test_8032_power_up_program_is_50hz(self):
        c = self._crtc([0x3F, 0x28, 0x32, 0x08, 0x20, 0x10, 0x19, 0x1D,
                        0x00, 0x08], two_byte=True)
        self.assertEqual(c.frame_cycles(), 20032)


@unittest.skipUnless(_roms_available(), "PET 2001 ROMs not present in roms/")
class TestJiffyRate2001(unittest.TestCase):
    def test_jiffy_clock_runs_at_60hz(self):
        from pet.rom_loader import load_pet2001_roms
        from pet.bus_2001 import Bus2001
        from pet.machine import Machine2001
        img, char = load_pet2001_roms(ROMS)
        bus = Bus2001(img, char)
        m = Machine2001(bus)
        m.run(400_000)                       # past boot, idling at READY.

        def jiffies():                       # BASIC 1 jiffy clock $0200-$0202
            return (bus.read(0x200) << 16) | (bus.read(0x201) << 8) | bus.read(0x202)

        c0, j0 = bus.cycles, jiffies()
        m.run(600_000)
        hz = (jiffies() - j0) / ((bus.cycles - c0) / 1e6)
        self.assertAlmostEqual(hz, 60.0, delta=1.0)


if __name__ == "__main__":
    unittest.main()
