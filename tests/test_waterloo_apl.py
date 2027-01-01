# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 73 (Rung E): boot a SECOND Waterloo language from disk —
microAPL v1.1 from the No6702-2 disk through the microMonitor.

The committed disk set carries exactly two language kernels, BASIC and
APL (no FORTRAN/Pascal images exist in the archive disks; the ladder's
"FORTRAN or Pascal" wording is corrected by this milestone to "a second
language" — APL is the one the real disks give us).  Both boot through
the same m72 machinery: the monitor menu, the IEEE-488 channel law (the
status line on SEC $6F is language-independent) and the m71 block-image
load through the $9000 bank window.

The m72 language key law carries over unchanged: microAPL uses the same
$DEF3 matrix scan and the same $DF40 unshifted table, so digits, space
and Return ((3,4)) sit at the same matrix positions as in microBASIC
[C, empirical: `2 2` entered on those keys evaluates to ` 2 2`].
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")
DISK = os.path.join(ROOT, "disks", "Waterloo2-Language-No6702-2.d64")

from tests.test_waterloo_basic import LANGKEYS, type_lang


def make_superpet_with_apl():
    from pet.rom_loader import load_superpet_roms
    from pet.bus_40xx import Bus40xx
    from pet.bus_superpet import BusSuperpet, MachineSuperpet
    from pet.ieee488 import IEEE488Device, VirtualDrive
    res = load_superpet_roms(ROMS)
    if res is None or not os.path.exists(DISK):
        return None
    img, char = res
    b8032 = Bus40xx(bytearray(0x7000 * b"\xff"), char,
                    screen_bytes=2048, ram_size=32768)
    bus = BusSuperpet(b8032, img)
    drv = VirtualDrive()
    drv.mount_image(DISK)
    bus.b.ieee = IEEE488Device(drv)
    return MachineSuperpet(bus)


@unittest.skipUnless(os.path.isdir(ROMS),
                     "Waterloo/SuperPET ROMs not present")
class TestWaterlooAplBoot(unittest.TestCase):
    """m73: APL boots and evaluates.  Slow (~1 min)."""

    def test_apl_boots_and_evaluates(self):
        m = make_superpet_with_apl()
        if m is None:
            self.skipTest("Waterloo ROMs or APL disk not present")
        m.run(700000)                    # boot to the Select menu
        m.type_text("apl\r", hold=25000, gap=5000)
        m.run(15000000)
        text = m.screen_text()
        self.assertIn("waterloo micro apl", text)
        self.assertIn("copyright 1982", text)
        self.assertIn("clear ws", text)
        # a vector literal evaluates: 2 2 ->  2 2
        type_lang(m, "2 2\r")
        m.run(1000000)
        lines = [l for l in m.screen_text().splitlines() if l.strip()]
        self.assertIn("2 2", lines)      # the evaluated result line


if __name__ == "__main__":
    unittest.main()
