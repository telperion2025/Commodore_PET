# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 94: CPU switching through the $EFF8 system latch.

Laws [S: badline superpet.rb/board.rb after Levak PET-Interfaces.txt,
Fachat's SuperPET page, Commodore 324037 schematic]:

* $EFF8-$EFFB writes are GATED by the bank latch $EFFC bit 7
  (gate open = 1)
* syslatch bit 0 = CPU select (1 = 6502, 0 = 6809; SW2 on the MMF
  9000 board hard-wires the 6502 select to the program position)
* syslatch bit 1 = dynamic-RAM write-protect (served by BusSuperpet)
* syslatch bit 3 pulls the PIA1 PA7 diagnostic sense low
* the incoming CPU starts from RESET, the other freezes
* the PET IRQ line reaches both CPUs

Acceptance [C, empirical]: the real gate works end to end — the
Waterloo menu (6809) hands the bus to the genuine BASIC 4 kernal
(6502), which boots "COMMODORE BASIC 4.0 / BYTES FREE", and a poked
6502 blob hands the bus back so the Waterloo menu reboots from the
6809 RESET vector.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")

from pet.bus_40xx import Bus40xx
from pet.bus_superpet import BusSuperpet, MachineSuperpet


def make_bus(rom8032=None, waterloo=None):
    b8032 = Bus40xx(rom8032 if rom8032 is not None
                    else bytearray(0x7000 * b"\xff"),
                    bytearray(2048), screen_bytes=2048, ram_size=32768)
    bus = BusSuperpet(b8032, waterloo if waterloo is not None
                      else bytearray(0x10000))
    return bus


class TestSystemLatchLaws(unittest.TestCase):
    """The $EFF8 gate and $EFFC bank latch, unit level."""

    def setUp(self):
        self.bus = make_bus()

    def test_syslatch_write_gated_by_bank_latch(self):
        """/RES leaves the gate shut: $EFF8 writes are ignored."""
        self.bus.write(0xEFF8, 0x01)
        self.assertEqual(self.bus.syslatch, 0)
        self.assertFalse(self.bus.b.diag_low)

    def test_syslatch_write_passes_when_gate_open(self):
        """$EFFC bit 7 opens the gate; D3 pulls the diagnostic sense."""
        self.bus.write(0xEFFC, 0x80)      # bank 0 + gate open
        self.bus.write(0xEFF8, 0x09)      # D0 CPU select + D3 diag
        self.assertEqual(self.bus.syslatch, 0x09)
        self.assertTrue(self.bus.b.diag_low)
        # diag sense reads back on PIA1 PA7 (bit 7 low)
        pa = self.bus.b._pia1_pa_r()
        self.assertEqual(pa & 0x80, 0)
        self.bus.write(0xEFF8, 0x01)      # D3 released
        self.assertFalse(self.bus.b.diag_low)
        self.assertEqual(self.bus.b._pia1_pa_r() & 0x80, 0x80)

    def test_bank_latch_keeps_raw_byte(self):
        """$EFFC stores the raw byte (gate bit 7) and bank (bits 0-3)."""
        self.bus.write(0xEFFC, 0x83)
        self.assertEqual(self.bus.bank_latch, 0x83)
        self.assertEqual(self.bus.bank, 0x03)


class TestCpuSwitchRoundTrip(unittest.TestCase):
    """Synthetic round trip: 6809 driver hands the bus to a 6502
    driver, which hands it back; the 6809 comes up from RESET each
    time (counted via an INC marker in mainboard RAM)."""

    def test_round_trip(self):
        waterloo = bytearray(0x10000)
        rom8032 = bytearray(0x7000)

        # 6809 driver at $F000 (Waterloo image, big-endian vector at
        # $FFFE -> $F000):
        #   INC $6000        (reset counter)
        #   LDA #$80 STA $EFFC   (gate open)
        #   LDA #$01 STA $EFF8   (select 6502)
        #   BRA *            (freeze until the switch)
        d6809 = bytes([
            0x7C, 0x60, 0x00,
            0x86, 0x80, 0xB7, 0xEF, 0xFC,
            0x86, 0x01, 0xB7, 0xEF, 0xF8,
            0x20, 0xFE,
        ])
        waterloo[0xF000:0xF000 + len(d6809)] = d6809
        waterloo[0xFFFE:0x10000] = b"\xF0\x00"

        # 6502 driver at $F000 (8032 ROM image, vector $FFFC -> $F000):
        #   LDA #$AA STA $4000   (marker: the 6502 ran)
        #   LDA #$5A STA $4001
        #   LDA #$80 STA $EFFC   (gate stays open)
        #   LDA #$00 STA $EFF8   (select 6809)
        #   JMP $F000           (never reached: the switch fires first)
        d6502 = bytes([
            0xA9, 0xAA, 0x8D, 0x00, 0x40,
            0xA9, 0x5A, 0x8D, 0x01, 0x40,
            0xA9, 0x80, 0x8D, 0xFC, 0xEF,
            0xA9, 0x00, 0x8D, 0xF8, 0xEF,
            0x4C, 0x00, 0xF0,
        ])
        off = 0xF000 - 0x9000
        rom8032[off:off + len(d6502)] = d6502
        rom8032[0x6FFC:0x6FFE] = b"\x00\xF0"   # $FFFC vector

        bus = make_bus(rom8032, waterloo)
        m = MachineSuperpet(bus)
        m.run(40000)     # several ping-pong legs

        # the 6502 ran and wrote its markers
        self.assertEqual(bus.ram[0x4000], 0xAA)
        self.assertEqual(bus.ram[0x4001], 0x5A)
        # the 6809 rebooted from RESET at least once more (INC marker)
        self.assertGreaterEqual(bus.ram[0x6000], 2)
        # the switch is back on the 6809 side at the end of the run
        # (the last leg hands over to the 6502 only on its next write;
        # count parity is not asserted, just the round trip itself)


@unittest.skipUnless(os.path.isdir(ROMS), "Waterloo/8032 ROMs not present")
class TestRealCpuSwitch(unittest.TestCase):
    """The real gate: Waterloo menu (6809) -> genuine BASIC 4 kernal
    (6502) -> back to the Waterloo menu.  ~7s."""

    def _cbm_screen_text(self, m):
        """PET screen-code decode for the 6502 kernal's output
        (the SuperPET's own screen_text is ASCII-ordered and does not
        apply while the 6502 side drives the screen)."""
        rows = []
        scr = m.bus.screen
        for r in range(25):
            line = []
            for c in range(80):
                code = scr[r * 80 + c] & 0x7F
                if 0x20 <= code < 0x60:
                    line.append(chr(code))
                elif code < 0x20:
                    line.append(chr(code + 64))
                else:
                    line.append(" ")
            rows.append(''.join(line).rstrip())
        return '\n'.join(rows)

    def test_waterloo_to_basic4_and_back(self):
        from pet.rom_loader import load_superpet_roms, load_pet8032_roms
        res = load_superpet_roms(ROMS)
        if res is None:
            self.skipTest("Waterloo ROMs not present")
        img, char = res
        res8032 = load_pet8032_roms(ROMS)
        if res8032 is None:
            self.skipTest("8032 ROMs not present")
        rom8032, _ = res8032

        b8032 = Bus40xx(rom8032, char, screen_bytes=2048, ram_size=32768)
        bus = BusSuperpet(b8032, img)
        m = MachineSuperpet(bus)

        # 1) the Waterloo monitor menu (6809) is up
        m.run(700000)
        text = m.screen_text()
        self.assertIn("WATERLOO", text.upper())

        # 2) a poked 6809 blob opens the gate and selects the 6502
        d = bytes([
            0x86, 0x80, 0xB7, 0xEF, 0xFC,    # LDA #$80 STA $EFFC
            0x86, 0x01, 0xB7, 0xEF, 0xF8,    # LDA #$01 STA $EFF8
            0x20, 0xFE,                     # BRA *
        ])
        bus.ram[0x6000:0x6000 + len(d)] = d
        m.cpu.pc = 0x6000
        m.run(20000000)     # BASIC 4 kernal boots from the 6502 RESET

        cbm = self._cbm_screen_text(m)
        self.assertIn("COMMODORE BASIC 4.0", cbm)
        self.assertIn("BYTES FREE", cbm)

        # 3) a poked 6502 blob hands the bus back to the 6809
        d = bytes([
            0xA9, 0x80, 0x8D, 0xFC, 0xEF,    # LDA #$80 STA $EFFC
            0xA9, 0x00, 0x8D, 0xF8, 0xEF,    # LDA #$00 STA $EFF8
            0x4C, 0x00, 0x60,               # JMP $6000
        ])
        bus.ram[0x6000:0x6000 + len(d)] = d
        m.cpu6502.pc = 0x6000
        m.run(2000000)

        # the 6809 reboots from RESET: the Waterloo menu returns
        text = m.screen_text()
        self.assertIn("WATERLOO", text.upper())


if __name__ == "__main__":
    unittest.main()
