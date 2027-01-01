# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 95: the SuperPET's $9xxx banked RAM EXERCISED — a 64K RAM
test running on the real 6809 core through the real bank register, with
the write-only register laws pinned bus-level (ROM-independent: the
Waterloo set is absent, so the test pokes its own 6809 program into
mainboard RAM and jumps to it — the m88 RAM-resident-manager
discipline applied to the 6809 side).

Laws pinned [S, per André Fachat's SuperPET page, which derives them
from the schematics; exercised here]:

- $9000-$9FFF is a 16-bank window into 64K dynamic RAM; the bank
  register at $EFFC-$EFFD (write-only, bits 0-3) selects the 4K bank,
  and banks are fully isolated (a 16-pattern fill/verify proves it);
- $EFFE-$EFFF bit 0 switches $9xxx between the optional 4K ROM socket
  (1; with no socket fitted: reads $FF, writes ignored) and the dynamic
  RAM (0), cleared on /RES;
- the system latch $EFF8-$EFFB bit D1 write-protects the dynamic RAM
  (writes to $9xxx are dropped, reads unaffected) — enforced in the bus
  as of this milestone, previously a documented-but-unenforced law;
- /RES clears the bank register, the $9xxx select and the system latch.

The 6809 blob (hand-assembled, two-pass emitter with labels) fills all
16 banks with the bank-number pattern through the window, verifies
every byte, then exercises the D1 write-protect and the $EFFE ROM/RAM
select, leaving results at $4000-$4006:

  $4000  overall pass (1)
  $4001  banks verified (16)
  $4002  D1 write-protect law pass (1)
  $4003  $EFFE ROM/RAM select law pass (1)
  $4004  failing bank (diagnostics, 0 on pass)
  $4005  actual byte at failure
  $4006  expected byte at failure
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BASE = 0x6000


def _bus():
    from pet.bus_40xx import Bus40xx
    from pet.bus_superpet import BusSuperpet
    b8032 = Bus40xx(bytearray(0x7000 * b"\xff"), bytearray(0x800),
                    screen_bytes=2048, ram_size=32768)
    return BusSuperpet(b8032, bytearray(0x10000 * b"\xff"))


# ----------------------------------------------------------- 6809 emitter
def _emit(prog):
    """Two-pass emit at BASE.  Items: ('name',) labels, byte lists,
    ('bne'/'beq', 'lab') relative branches, and ('jmp', 'lab') for a
    JMP extended whose target is patched in pass 2."""
    labels, size, pc = {}, {}, BASE
    for item in prog:                                   # pass 1: addresses
        if isinstance(item, tuple) and len(item) == 1:
            labels[item[0]] = pc
            continue
        n = 2 if isinstance(item[0], str) else len(item)
        size[id(item)] = n
        pc += n
    out, pc = bytearray(), BASE
    for item in prog:                                   # pass 2: bytes
        if isinstance(item, tuple) and len(item) == 1:
            continue
        if isinstance(item[0], str):
            if item[0] == "jmp":                        # JMP extended
                t = labels[item[1]]
                out.append(0x7E)
                out.append((t >> 8) & 0xFF)
                out.append(t & 0xFF)
            else:                                       # BNE / BEQ
                out.append(0x26 if item[0] == "bne" else 0x27)
                rel = labels[item[1]] - (pc + 2)
                assert -128 <= rel <= 127, (item, rel)
                out.append(rel & 0xFF)
        else:
            out.extend(item)
        pc += size[id(item)]
    return bytes(out), labels


RAM_TEST = [
    ("start",),
    [0xC6, 0x00],                    # LDB #$00        (bank counter)
    ("fillloop",),
    [0xF7, 0xEF, 0xFC],              #   STB $EFFC     select bank
    [0x1F, 0x98],                    #   TFR B,A       pattern = bank
    [0x8E, 0x90, 0x00],              #   LDX #$9000
    ("fillin",),
    [0xA7, 0x80],                    #   STA ,X+
    [0x8C, 0xA0, 0x00],              #   CMPX #$A000
    ("bne", "fillin"),
    [0x5C],                          #   INCB
    [0xC1, 0x10],                    #   CMPB #$10
    ("bne", "fillloop"),
    # ---- verify every byte of every bank through the window
    [0xC6, 0x00],                    # LDB #$00
    ("vfyloop",),
    [0xF7, 0xEF, 0xFC],              #   STB $EFFC
    [0xF7, 0x3F, 0x00],              #   STB $3F00     expected byte
    [0x8E, 0x90, 0x00],              #   LDX #$9000
    ("vfyin",),
    [0xA6, 0x80],                    #   LDA ,X+
    [0xB1, 0x3F, 0x00],              #   CMPA $3F00
    ("bne", "fail"),
    [0x8C, 0xA0, 0x00],              #   CMPX #$A000
    ("bne", "vfyin"),
    [0x5C],                          #   INCB
    [0xC1, 0x10],                    #   CMPB #$10
    ("bne", "vfyloop"),
    [0x86, 0x10],                    # LDA #$10
    [0xB7, 0x40, 0x01],              # STA $4001       banks verified
    # ---- system latch D1: dynamic-RAM write-protect
    # [m94] the syslatch gate must be open (bank latch bit 7) for the
    # $EFF8 write below: bank 0 + gate = $80
    [0xC6, 0x80],                    # LDB #$80        bank 0 + gate open
    [0xF7, 0xEF, 0xFC],              # STB $EFFC
    [0x86, 0x02],                    # LDA #$02
    [0xB7, 0xEF, 0xF8],              # STA $EFF8       D1 protect on
    [0x86, 0xAA],                    # LDA #$AA
    [0xB7, 0x90, 0x00],              # STA $9000       must be dropped
    [0xB6, 0x90, 0x00],              # LDA $9000
    [0x81, 0x00],                    # CMPA #$00       bank 0 pattern
    ("bne", "fail"),
    [0x86, 0x00],                    # LDA #$00
    [0xB7, 0xEF, 0xF8],              # STA $EFF8       protect off
    [0x86, 0xAA],                    # LDA #$AA
    [0xB7, 0x90, 0x00],              # STA $9000       must land
    [0xB6, 0x90, 0x00],              # LDA $9000
    [0x81, 0xAA],                    # CMPA #$AA
    ("bne", "fail"),
    [0x86, 0x01],                    # LDA #$01
    [0xB7, 0x40, 0x02],              # STA $4002       D1 law pass
    # ---- $EFFE: ROM socket (1) vs dynamic RAM (0)
    [0x86, 0x01],                    # LDA #$01
    [0xB7, 0xEF, 0xFE],              # STA $EFFE       socket selected
    [0xB6, 0x90, 0x00],              # LDA $9000       no socket: $FF
    [0x81, 0xFF],                    # CMPA #$FF
    ("bne", "fail"),
    [0x86, 0x55],                    # LDA #$55
    [0xB7, 0x90, 0x00],              # STA $9000       socket: ignored
    [0x86, 0x00],                    # LDA #$00
    [0xB7, 0xEF, 0xFE],              # STA $EFFE       back to RAM
    [0xB6, 0x90, 0x00],              # LDA $9000
    [0x81, 0xAA],                    # CMPA #$AA       phase-2 byte intact
    ("bne", "fail"),
    [0x86, 0x01],                    # LDA #$01
    [0xB7, 0x40, 0x03],              # STA $4003       select law pass
    [0x86, 0x01],                    # LDA #$01
    [0xB7, 0x40, 0x00],              # STA $4000       overall pass
    ("done",),
    ("jmp", "done"),
    ("fail",),
    [0xB7, 0x40, 0x05],              # STA $4005       actual byte
    [0xB6, 0x3F, 0x00],              # LDA $3F00       expected byte
    [0xB7, 0x40, 0x06],              # STA $4006
    [0x4F],                          # CLRA
    [0xB7, 0x40, 0x00],              # STA $4000       overall fail
    [0xF7, 0x40, 0x04],              # STB $4004       failing bank
    ("done2",),
    ("jmp", "done2"),
]


class TestSuperpetBankedRamBus(unittest.TestCase):
    """The write-only register laws, bus-level (ROM-independent)."""

    def test_sixteen_banks_isolated(self):
        bus = _bus()
        for bank in range(16):
            bus.write(0xEFFC, bank)            # bank select (write-only)
            for off in range(0, 0x1000, 0x400):
                bus.write(0x9000 + off, 0xA0 + bank)
        for bank in range(16):
            bus.write(0xEFFC, bank)
            for off in range(0, 0x1000, 0x400):
                self.assertEqual(bus.read(0x9000 + off), 0xA0 + bank)

    def test_full_64k_through_the_window(self):
        bus = _bus()
        for bank in range(16):
            bus.write(0xEFFC, bank)
            for off in range(0x1000):
                bus.write(0x9000 + off, (bank * 7 + off) & 0xFF)
        for bank in range(16):
            bus.write(0xEFFC, bank)
            for off in range(0x1000):
                want = (bank * 7 + off) & 0xFF
                self.assertEqual(bus.ram64[(bank << 12) | off], want)
                self.assertEqual(bus.read(0x9000 + off), want)

    def test_registers_write_only(self):
        bus = _bus()
        bus.write(0xEFFC, 5)
        bus.write(0xEFFE, 1)
        bus.write(0xEFF8, 2)
        for a in (0xEFF8, 0xEFFC, 0xEFFD, 0xEFFE, 0xEFFF):
            self.assertEqual(bus.read(a), 0xFF)

    def test_select9_rom_socket(self):
        bus = _bus()
        bus.write(0xEFFC, 0)
        bus.write(0x9000, 0x77)
        bus.write(0xEFFE, 1)                   # ROM socket selected
        self.assertEqual(bus.read(0x9000), 0xFF)   # no socket fitted
        bus.write(0x9000, 0x55)               # writes to socket ignored
        bus.write(0xEFFE, 0)                   # back to RAM
        self.assertEqual(bus.read(0x9000), 0x77)   # RAM intact

    def test_syslatch_d1_write_protect(self):
        bus = _bus()
        bus.write(0xEFFC, 0x83)               # bank 3 + syslatch gate open
        bus.write(0x9800, 0x11)
        bus.write(0xEFF8, 0x02)                # D1: dynamic-RAM protect
        bus.write(0x9800, 0x99)                # must be dropped
        self.assertEqual(bus.read(0x9800), 0x11)
        self.assertEqual(bus.ram64[(3 << 12) | 0x800], 0x11)
        bus.write(0xEFF8, 0x00)                # protect off
        bus.write(0x9800, 0x99)
        self.assertEqual(bus.read(0x9800), 0x99)

    def test_reset_clears_registers(self):
        bus = _bus()
        bus.write(0xEFFC, 0x87)               # bank 7 + gate open
        bus.write(0xEFFE, 1)
        bus.write(0xEFF8, 0x02)
        self.assertEqual(bus.syslatch, 0x02)   # really latched pre-reset
        bus.reset()                            # /RES
        self.assertEqual(bus.bank, 0)
        self.assertEqual(bus.bank_latch, 0)
        self.assertEqual(bus.select9, 0)
        self.assertEqual(bus.syslatch, 0)
        self.assertEqual(bus.read(0x9000), bus.ram64[0])   # bank 0 window


class TestSuperpet64kRamTest(unittest.TestCase):
    """The 64K RAM test itself, running on the real 6809 core."""

    def test_64k_ram_test_under_bank_register(self):
        bus = _bus()
        code, labels = _emit(RAM_TEST)
        self.assertLess(len(code), 0x100)
        for i, b in enumerate(code):
            bus.write(BASE + i, b)
        from pet6809.core import CPU6809
        cpu = CPU6809(bus)
        cpu.reset()
        cpu.pc = BASE
        parked = (labels["done"], labels["done2"])
        for _ in range(2000000):
            cpu.step()
            if cpu.pc in parked:
                break
        # parked on the done loop (not the fail loop)
        self.assertEqual(cpu.pc, labels["done"])
        # overall pass + the three law markers
        self.assertEqual(bus.read(0x4000), 0x01,
                         "64K RAM test failed (bank %s, actual %s, "
                         "expected %s)" % (bus.read(0x4004),
                                           bus.read(0x4005),
                                           bus.read(0x4006)))
        self.assertEqual(bus.read(0x4001), 0x10)   # 16 banks verified
        self.assertEqual(bus.read(0x4002), 0x01)   # D1 protect law
        self.assertEqual(bus.read(0x4003), 0x01)   # $EFFE select law
        self.assertEqual(bus.read(0x4004), 0x00)   # no failure recorded
        # the whole 64K holds the bank-number patterns, except bank 0
        # offset 0 ($9000) which the D1/select phases left at $AA
        for bank in range(16):
            for off in range(0x1000):
                want = 0xAA if (bank == 0 and off == 0) else bank
                self.assertEqual(bus.ram64[(bank << 12) | off], want,
                                 "bank %d offset %03X" % (bank, off))
        # the 6809 left the window at bank 0 with RAM selected
        self.assertEqual(bus.bank, 0)
        self.assertEqual(bus.select9, 0)


if __name__ == "__main__":
    unittest.main()
