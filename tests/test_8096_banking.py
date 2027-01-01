# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 88: the banking law EXERCISED — a BASIC program drives the
64K expansion through a RAM-resident bank manager, with block select
and write-protect bits verified from BASIC.

The crash law [C, empirical 2026-12-08, traced on the booted 8096]:
POKE 65520,128 from BASIC direct mode LATCHES the register and KILLS
the machine — with bit 7 set, every $C000+ fetch (the BASIC 4
interpreter and kernal live there) reads expansion RAM instead of ROM,
execution falls into zeros/BRK and collapses; where the PC ends up is
timing-dependent, the OBSERVABLE law is the frozen screen.  The ROM-resident interpreter can therefore never
hold the bank register: bank manipulation must run from RAM below
$8000 (machine code called via SYS), exactly why real 8096 banked
software shipped RAM-resident bank managers.  PEEK(65520) reads the
ROM/expansion beneath, never the register (the m86 write-only law,
confirmed from BASIC).

The bank manager (assembled at $7000 by the mini assembler below,
loaded by the harness like a machine-code file) fills all four 16K
blocks (>32K of expansion data: 2 x 16K full + 2 x 63 pages, the $FF00
page of the $C000 window left alone because $FFF0 is the register),
checksums each block back, verifies the write-protect bits and the
screen peek-through, and leaves the results in $6000-$600A plus the
'A' it wrote to screen[0] through the peek window.  The BASIC program
then SYSes it and prints FAIL codes / BANKS OK.
"""

import os
import sys
import unittest

from tests.asm_m68 import assemble

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")


def _roms_available():
    try:
        from pet.rom_loader import load_pet8032_roms
        return load_pet8032_roms(ROMS) is not None
    except Exception:
        return False


BANK_MANAGER = """
start:
  SEI
  LDA #$AA
  STA $12
  LDA #$00
  STA $10
  LDA #$80
  STA $11
  LDA #$80
  STA $FFF0
  JSR fill
  LDA #$66
  STA $12
  LDA #$00
  STA $10
  LDA #$C0
  STA $11
  JSR fill63
  LDA #$55
  STA $12
  LDA #$00
  STA $10
  LDA #$80
  STA $11
  LDA #$84
  STA $FFF0
  JSR fill
  LDA #$33
  STA $12
  LDA #$00
  STA $10
  LDA #$C0
  STA $11
  LDA #$8C
  STA $FFF0
  JSR fill63
  LDA #$81
  STA $FFF0
  LDA #$11
  STA $9000
  LDA #$82
  STA $FFF0
  LDA #$12
  STA $D000
  LDA #$80
  STA $FFF0
  LDA #$00
  STA $10
  LDA #$80
  STA $11
  JSR chk
  LDA $13
  STA $6000
  LDA $14
  STA $6001
  LDA #$84
  STA $FFF0
  LDA #$00
  STA $10
  LDA #$80
  STA $11
  JSR chk
  LDA $13
  STA $6002
  LDA $14
  STA $6003
  LDA #$80
  STA $FFF0
  LDA #$00
  STA $10
  LDA #$C0
  STA $11
  JSR chk63
  LDA $13
  STA $6004
  LDA $14
  STA $6005
  LDA #$8C
  STA $FFF0
  LDA #$00
  STA $10
  LDA #$C0
  STA $11
  JSR chk63
  LDA $13
  STA $6006
  LDA $14
  STA $6007
  LDA #$81
  STA $FFF0
  LDA $9000
  STA $6008
  LDA #$82
  STA $FFF0
  LDA $D000
  STA $6009
  LDA #$A0
  STA $FFF0
  LDA $8000
  STA $600A
  LDA #$41
  STA $8000
  LDA #$00
  STA $FFF0
  CLI
  RTS
fill:
  LDX #$40
fp:
  LDY #$00
fb:
  LDA $12
  STA ($10),y
  INY
  BNE fb
  INC $11
  DEX
  BNE fp
  RTS
fill63:
  LDX #$3F
fp2:
  LDY #$00
fb2:
  LDA $12
  STA ($10),y
  INY
  BNE fb2
  INC $11
  DEX
  BNE fp2
  RTS
chk:
  LDA #$00
  STA $13
  STA $14
  LDX #$40
cp:
  LDY #$00
cb:
  LDA ($10),y
  CLC
  ADC $13
  STA $13
  BCC nc
  INC $14
nc:
  INY
  BNE cb
  INC $11
  DEX
  BNE cp
  RTS
chk63:
  LDA #$00
  STA $13
  STA $14
  LDX #$3F
cp2:
  LDY #$00
cb2:
  LDA ($10),y
  CLC
  ADC $13
  STA $13
  BCC nc2
  INC $14
nc2:
  INY
  BNE cb2
  INC $11
  DEX
  BNE cp2
  RTS
"""

# expected readbacks [C: 16K x pattern mod 65536; 63-page blocks miss
# the $FF00 page (the $FFF0 register lives there)]
EXP = {
    0x6000: 0,    0x6001: 128,   # block 0: 16384*$AA -> 32768
    0x6002: 0,    0x6003: 64,    # block 1: 16384*$55 -> 16384
    0x6004: 0,    0x6005: 26,    # block 2: 16128*$66 -> 6656
    0x6006: 0,    0x6007: 141,   # block 3: 16128*$33 -> 36096
    0x6008: 0xAA,                # write-protect held ($11 POKE ignored)
    0x6009: 0x66,                # write-protect held ($12 POKE ignored)
    0x600A: 0x2A,                # screen peek read: banner '*' code
}


@unittest.skipUnless(_roms_available(), "PET ROMs not present in roms/")
class Test8096BankingFromBasic(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        cls.c = PetController("8096", roms_dir=ROMS)
        cls.c.boot(max_frames=12000)

    def _type(self, text):
        self.c.type_text(text, hold=60000, gap=8000)

    def test_99_crash_law(self):
        # --- the crash law: POKE 65520,128 from direct mode kills the
        # machine (ROM fetches read expansion once bit 7 is set)
        c = self.c
        c.type_text('POKE 65520,128\r')
        c.run_frames(40)
        self.assertEqual(c.machine.bus.ctrl, 128)
        frozen = c.screen_text()
        c.type_text('PRINT 1\r')
        c.run_frames(40)
        self.assertEqual(c.screen_text(), frozen)   # no response at all

    def test_00_bank_manager_from_basic(self):
        # --- load the bank manager at $7000 (like a machine-code file)
        c = self.c
        code = assemble(BANK_MANAGER.splitlines(), 0x7000)
        self.assertLess(len(code), 0x400)
        for i, b in enumerate(code):
            c.machine.bus.write(0x7000 + i, b)
        # sanity: the assembled image is position-independent? No — RTS/
        # relative branches only; JSR targets are labels, so absolute.
        # --- the BASIC program: SYS the manager, verify from BASIC
        self._type('10 SYS 28672\r')
        self._type('20 IF PEEK(24576)<>0 OR PEEK(24577)<>128 THEN PRINT "F0"\r')
        self._type('30 IF PEEK(24578)<>0 OR PEEK(24579)<>64 THEN PRINT "F1"\r')
        self._type('40 IF PEEK(24580)<>0 OR PEEK(24581)<>26 THEN PRINT "F2"\r')
        self._type('50 IF PEEK(24582)<>0 OR PEEK(24583)<>141 THEN PRINT "F3"\r')
        self._type('60 IF PEEK(24584)<>170 OR PEEK(24585)<>102 THEN PRINT "F4"\r')
        self._type('70 IF PEEK(24586)<>42 THEN PRINT "F5"\r')
        self._type('80 IF PEEK(32768)<>65 THEN PRINT "F6"\r')
        self._type('90 PRINT "BANKS OK"\r')
        self._type('RUN\r')

        def done(x):
            lines = [l for l in x.machine.screen_text().splitlines()
                     if l.strip()]
            return (lines and lines[-1].strip().startswith("READY")
                    and "BANKS OK" in x.machine.screen_text())
        fired = c.run_until(done, max_frames=3000)
        self.assertTrue(fired, c.screen_text())
        screen = c.screen_text()
        # each FAIL code appears exactly once — in the echoed program
        # listing.  A failing check prints it a second time.
        for code in ("F0", "F1", "F2", "F3", "F4", "F5", "F6"):
            self.assertEqual(screen.count(code), 1, code)
        self.assertIn("BANKS OK\n", screen)
        # --- harness-side confirmation of the same laws
        for addr, want in EXP.items():
            self.assertEqual(c.machine.bus.read(addr), want,
                             "bank manager result $%04X" % addr)
        # screen peek-through write persisted on the REAL screen
        self.assertEqual(c.machine.bus.screen[0], 0x41)
        # the manager disabled banking on exit: BASIC still alive
        self.assertEqual(c.machine.bus.ctrl, 0)
        # >32K of expansion RAM was actually touched: every block's
        # full fill verified by its checksum
        exp_sum = bytearray(c.machine.bus.expansion)
        self.assertEqual(len(exp_sum), 0x10000)
        self.assertEqual(exp_sum[:0x4000].count(0xAA), 0x4000)
        self.assertEqual(exp_sum[0x4000:0x8000].count(0x55), 0x4000)
        self.assertEqual(exp_sum[0x8000:0xC000].count(0x66), 0x3F00)
        self.assertEqual(exp_sum[0xC000:].count(0x33), 0x3F00)


if __name__ == "__main__":
    unittest.main()
