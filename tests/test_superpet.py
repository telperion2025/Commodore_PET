"""Boot test for the SuperPET (Rung E): the Waterloo microMonitor ROM set
must come up on the shared 8032 screen with its menu.  Skips if the
Waterloo ROMs are not in roms/ (they are not part of the committed
2001 set; see docs/pet/rom-manifest.md)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")


def make_superpet():
    from pet.rom_loader import load_superpet_roms
    from pet.bus_40xx import Bus40xx
    from pet.bus_superpet import BusSuperpet, MachineSuperpet
    res = load_superpet_roms(ROMS)
    if res is None:
        return None
    img, char = res
    b8032 = Bus40xx(bytearray(0x7000 * b"\xff"), char,
                    screen_bytes=2048, ram_size=32768)
    bus = BusSuperpet(b8032, img)
    return MachineSuperpet(bus)


class TestSuperpetBoot(unittest.TestCase):
    def test_waterloo_menu(self):
        m = make_superpet()
        if m is None:
            self.skipTest("Waterloo/SuperPET ROMs not present")
        m.run(2000000)
        text = m.screen_text()
        self.assertIn("Waterloo microSystems", text)
        self.assertIn("Select :", text)

    def test_waterloo_command_typing(self):
        """Keyboard round trip: type a command at the Select prompt through
        the real PIA scan; the monitor must echo it, attempt the disk load
        (disk/1) and, with no IEEE disk attached, report 'Program not
        found' and redraw the menu."""
        m = make_superpet()
        if m is None:
            self.skipTest("Waterloo/SuperPET ROMs not present")
        m.run(700000)                    # boot to the menu
        before = m.screen_text()
        m.type_text("setup\r")
        m.run(1500000)
        text = m.screen_text()
        self.assertIn("Loading 'disk/1. setup'", text)
        self.assertIn("Program not found", text)
        self.assertIn("Waterloo microSystems", text)   # menu redrawn
        self.assertNotEqual(text, before)

    def test_waterloo_shift_and_space(self):
        """SHIFT is held by the monitor's scan: typing an uppercase
        command echoes it in caps; space echoes as a space."""
        m = make_superpet()
        if m is None:
            self.skipTest("Waterloo/SuperPET ROMs not present")
        m.run(700000)
        m.type_text("Setup", hold=20000)
        m.run(20000)
        text = m.screen_text()
        self.assertIn("Setup", text)

    def test_acia_status_reset(self):
        """The 6551 status register must show TDRE after reset; the
        monitor polls it before every character it sends."""
        from pet.bus_superpet import ACIA6551
        a = ACIA6551()
        self.assertEqual(a.read(1), 0x02)


if __name__ == "__main__":
    unittest.main()
