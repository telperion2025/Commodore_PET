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
