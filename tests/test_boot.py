# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""S1 acceptance: PET 2001 cold-boots to READY."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")


def _roms_available():
    try:
        from pet.rom_loader import load_pet2001_roms
        load_pet2001_roms(ROMS)
        return True
    except Exception:
        return False


@unittest.skipUnless(_roms_available(), "PET 2001 ROMs not present in roms/")
class TestPet2001Boot(unittest.TestCase):
    def test_cold_boot(self):
        from pet.rom_loader import load_pet2001_roms
        from pet.bus_2001 import Bus2001
        from pet.machine import Machine2001

        img, char = load_pet2001_roms(ROMS)
        bus = Bus2001(img, char)
        m = Machine2001(bus)
        m.run(200000)
        text = m.screen_text()
        self.assertIn("*** COMMODORE BASIC ***", text)
        self.assertIn("READY.", text)


if __name__ == "__main__":
    unittest.main()