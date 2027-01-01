# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 89: the I/O and screen peek-through bits verified UNDER
BANKING on the booted 8096 — the same RAM-resident-manager discipline as
milestone 88 (the ROM-resident interpreter can never hold the bank
register; the manager runs from $7000 via SYS, SEI first, CLI only
after ctrl=0).

The peek manager below drives every peek law through the windows while
the expansion is enabled and leaves its evidence in $6000-$6007:

  $6000  the banner '*' ($2A) READ through the screen peek window
  $6001  readback of a byte written to $8800 — the screen peek covers
         $8000-$87FF only (2K screen), so $8800 is expansion RAM
  $6002  PIA1 $E810 READ through the I/O peek window
  $6003  CRTC R14 READ back through the window (after writing $2A)
  $6004  a second R14 read — stable, the cursor-hi register is not ticking
  $6005  VIA IER READ through the window (the initial state, saved)
  $6006  IER after SET bit 6 through the window ($6005 | $40)
  $6007  IER after CLEAR bit 6 through the window (must equal $6005)

plus the two write-through-peek bytes that end up on the REAL screen:
'B' then 'C' at screen[0] — the second written WITH the write-protect
bit set, because peek regions are not write-protected.  The BASIC
program SYSes the manager and PEEK-verifies everything, printing FAIL
codes or PEEK OK.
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


PEEK_MANAGER = """
start:
  SEI
  ; --- screen peek: read the banner, write through the window
  LDA #$A0
  STA $FFF0
  LDA $8000
  STA $6000
  LDA #$42
  STA $8000
  ; --- the boundary: $8800 is NOT screen (peek is $8000-$87FF only)
  LDA #$99
  STA $8800
  LDA $8800
  STA $6001
  ; --- I/O peek: PIA1 read through the window
  LDA #$C0
  STA $FFF0
  LDA $E810
  STA $6002
  ; --- I/O peek reaches the CRTC registers too
  LDA #$0E
  STA $E880
  LDA #$2A
  STA $E881
  LDA $E881
  STA $6003
  LDA $E881
  STA $6004
  ; --- I/O peek reaches the VIA (save / set / clear / restore IER)
  LDA $E84E
  STA $6005
  LDA #$C0
  STA $E84E
  LDA $E84E
  STA $6006
  LDA #$40
  STA $E84E
  LDA $E84E
  STA $6007
  ; --- peek regions are NOT write-protected: 'C' to screen[0]
  ;     with the $8000-window protect bit set
  LDA #$A1
  STA $FFF0
  LDA #$43
  STA $8000
  ; --- banking off, interrupts back, machine alive
  LDA #$00
  STA $FFF0
  CLI
  RTS
"""

# $6000 banner, $6001 boundary, $6002 PIA1, $6003/$6004 CRTC R14 x2,
# $6005/$6006/$6007 IER save/set/restore
EXP = {
    0x6000: 0x2A,     # the '*' banner byte read through the peek
    0x6001: 0x99,     # $8800 is expansion, not screen
    0x6003: 0x2A,     # CRTC R14 written and read through the window
    0x6004: 0x2A,     # stable on a second read
}


@unittest.skipUnless(_roms_available(), "PET ROMs not present in roms/")
class Test8096PeekFromBasic(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        cls.c = PetController("8096", roms_dir=ROMS)
        cls.c.boot(max_frames=12000)

    def _type(self, text):
        self.c.type_text(text, hold=60000, gap=8000)

    def test_00_peek_manager_from_basic(self):
        c = self.c
        code = assemble(PEEK_MANAGER.splitlines(), 0x7000)
        self.assertLess(len(code), 0x100)
        for i, b in enumerate(code):
            c.machine.bus.write(0x7000 + i, b)
        self._type('10 SYS 28672\r')
        self._type('20 IF PEEK(24576)<>42 THEN PRINT "F0"\r')
        self._type('30 IF PEEK(24577)<>153 THEN PRINT "F1"\r')
        self._type('40 IF PEEK(24579)<>42 OR PEEK(24580)<>42 THEN PRINT "F2"\r')
        self._type('50 IF PEEK(24581)<>PEEK(24583) THEN PRINT "F3"\r')
        self._type('60 IF (PEEK(24582) AND 64)<>64 THEN PRINT "F4"\r')
        self._type('70 IF PEEK(32768)<>67 THEN PRINT "F5"\r')
        self._type('80 PRINT "PEEK OK"\r')
        self._type('RUN\r')

        def done(x):
            lines = [l for l in x.machine.screen_text().splitlines()
                     if l.strip()]
            return (lines and lines[-1].strip().startswith("READY")
                    and "PEEK OK" in x.machine.screen_text())
        fired = c.run_until(done, max_frames=3000)
        self.assertTrue(fired, c.screen_text())
        screen = c.screen_text()
        for code_ in ("F0", "F1", "F2", "F3", "F4", "F5"):
            self.assertEqual(screen.count(code_), 1, code_)
        self.assertIn("PEEK OK\n", screen)
        # --- harness-side confirmation of the same laws
        for addr, want in EXP.items():
            self.assertEqual(c.machine.bus.read(addr), want,
                             "peek result $%04X" % addr)
        # PIA1 $E810 read through the window == the live register now
        self.assertEqual(c.machine.bus.read(0x6002),
                         c.machine.bus.read(0xE810))
        # the 'C' went through the peek WITH the protect bit set:
        # screen[0] is the real, visible screen byte
        self.assertEqual(c.machine.bus.screen[0], 0x43)
        # IER bit 6 was set through the window, then restored
        self.assertEqual(c.machine.bus.read(0x6006),
                         c.machine.bus.read(0x6005) | 0x40)
        self.assertEqual(c.machine.bus.read(0x6005),
                         c.machine.bus.read(0x6007))
        # banking off, machine alive at READY
        self.assertEqual(c.machine.bus.ctrl, 0)


if __name__ == "__main__":
    unittest.main()
