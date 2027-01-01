# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Boot tests for 4032/8032 (skip if ROMs absent)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")


class Test4032Boot(unittest.TestCase):
    def test_4032(self):
        from pet.rom_loader import load_pet4032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet4032_roms(ROMS)
        if res is None:
            self.skipTest("4032 ROMs not present")
        img, char = res
        bus = Bus40xx(img, char, screen_bytes=1024, ram_size=32768)
        m = Machine(bus)
        m.run(20000000)
        text = m.screen_text()
        self.assertTrue("READY" in text or "COMMODORE" in text)


class Test8032Boot(unittest.TestCase):
    def test_8032(self):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet8032_roms(ROMS)
        if res is None:
            self.skipTest("8032 ROMs not present")
        img, char = res
        bus = Bus40xx(img, char, screen_bytes=2048, ram_size=32768)
        m = Machine(bus)
        m.run(20000000)
        text = m.screen_text()
        self.assertTrue("READY" in text or "COMMODORE" in text)


if __name__ == "__main__":
    unittest.main()