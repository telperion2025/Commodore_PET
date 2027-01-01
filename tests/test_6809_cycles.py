# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""m96: 6809 cycle counts pinned against an external oracle.

Oracle: the XRoar-derived MC6809 opcode table shipped in the MC6809data
package (telperion2025/Dragon32, components/MC6809data CSV), GPL,
consulted not vendored [S]. tests/6809_cycles.json is a JSON rendering of
that table: one entry per opcode/address-mode, {mode, cycles, bytes,
mnemonic}. The CSV excludes the +1 prefix fetch cycle for $10/$11
prefixed opcodes; our core adds that cycle separately in step(), so
stored table cycles must equal the CSV values and executed cycles equal
CSV+1 for prefixed opcodes [C].

Known divergences from the Motorola datasheet, resolved in favour of the
measured/XRoar counts: TFR 7 (datasheet 6), EXG 8 (datasheet 6), SWI 19,
SWI2/SWI3 20, CWAI 21 (stack-push accounting). LBRN ($1020) has no row in
the oracle table and is exempt from the sweep. Indexed-mode postbyte
cycle adjustments (,R+ / 8-bit / 16-bit / indirect offsets) remain a
documented approximation [TBD, Tier-2].
"""

import json
import os
import unittest

from pet6809.core import CPU6809

HERE = os.path.dirname(os.path.abspath(__file__))
ORACLE = json.load(open(os.path.join(HERE, "6809_cycles.json")))


class RamBus:
    """Flat 64K RAM bus with zero fill."""

    def read(self, a, m=0):
        return self._m[a & 0xFFFF]

    def write(self, a, v, m=0):
        self._m[a & 0xFFFF] = v & 0xFF

    def __init__(self):
        self._m = [0] * 0x10000


def _opcode_sweep_entries():
    """Yield (key, ref) for every opcode our core dispatches that the
    oracle covers."""
    t = CPU6809()._table
    for k in sorted(t):
        kk = "%04X" % k
        if kk in ORACLE:
            yield k, kk, t[k], ORACLE[kk]


class Test6809CycleTable(unittest.TestCase):
    def test_00_table_matches_oracle(self):
        """Every dispatched opcode's stored cycle count equals the
        XRoar-derived oracle value."""
        checked = 0
        for k, kk, entry, ref in _opcode_sweep_entries():
            self.assertEqual(entry[3], ref["cycles"],
                             "%s %s: ours %d ref %d" %
                             (kk, ref["mnemonic"], entry[3], ref["cycles"]))
            checked += 1
        self.assertEqual(checked, 268)  # 269 dispatched, LBRN exempt

    def test_10_lbrn_exempt(self):
        """LBRN ($1020) is dispatched (long branch never) but has no
        oracle row; documented exemption."""
        t = CPU6809()._table
        self.assertIn(0x1020, t)
        self.assertNotIn("1020", ORACLE)


class Test6809ExecutedCycles(unittest.TestCase):
    """Representative per-mode execution cycle counts: run single
    instructions on a RAM bus and compare consumed cycles against the
    oracle (prefix cycle included for $10/$11 opcodes)."""

    def _run(self, code, org=0x1000):
        cpu = CPU6809()
        cpu.bus = RamBus()
        cpu.pc = org
        for i, b in enumerate(code):
            cpu.bus.write(org + i, b)
        cpu.cycles = 0
        cpu.step()
        return cpu

    def _check(self, code, key):
        cpu = self._run(code)
        ref = ORACLE[key]
        # 16-bit table keys are prefixed opcodes: +1 prefix fetch cycle
        exp = ref["cycles"] + (1 if int(key, 16) > 0xFF else 0)
        self.assertEqual(cpu.cycles, exp,
                         "%s %s: executed %d expected %d" %
                         (key, ref["mnemonic"], cpu.cycles, exp))

    def test_00_representative_modes(self):
        # immediate / direct / indexed / extended byte ops
        self._check([0x86, 0x5A], "0086")            # LDA imm 2
        self._check([0x96, 0x20], "0096")            # LDA dir 4
        self._check([0xA6, 0x84], "00A6")           # LDA idx 4
        self._check([0xB6, 0x30, 0x00], "00B6")      # LDA ext 5
        self._check([0xB7, 0x30, 0x00], "00B7")      # STA ext 5
        self._check([0x90, 0x20], "0090")            # SUBA dir 4
        self._check([0xB0, 0x30, 0x00], "00B0")      # SUBA ext 5
        # 16-bit loads
        self._check([0xDC, 0x20], "00DC")            # LDD dir 5
        self._check([0xFC, 0x30, 0x00], "00FC")      # LDD ext 6
        self._check([0x10, 0xBE, 0x30, 0x00], "10BE")  # LDY ext 7 (+prefix)
        self._check([0xDD, 0x20], "00DD")            # STD dir 5
        self._check([0xFD, 0x30, 0x00], "00FD")      # STD ext 6
        # ALU 16
        self._check([0x83, 0x11, 0x22], "0083")     # SUBD imm 4
        self._check([0xA3, 0x84], "00A3")           # SUBD idx 6
        self._check([0xAC, 0x84], "00AC")           # CMPX idx 6
        self._check([0x10, 0x83, 0x11, 0x22], "1083")  # CMPD imm 5+1
        # inherent / control
        self._check([0x1E, 0x89], "001E")           # EXG 8
        self._check([0x1F, 0x01], "001F")           # TFR 7
        self._check([0x3D], "003D")                 # MUL 11
        self._check([0x39], "0039")                 # RTS 5
        self._check([0x7E, 0x30, 0x00], "007E")     # JMP ext 3
        self._check([0x0D, 0x20], "000D")           # TST dir 6
        self._check([0x7D, 0x30, 0x00], "007D")     # TST ext 7

    def test_20_interrupt_cycles(self):
        """SWI family: full stack-push accounting per oracle."""
        cpu = CPU6809()
        cpu.bus = RamBus()
        for a in (0xFFFA, 0xFFF4, 0xFFF2):
            cpu.bus.write(a, 0x30)
            cpu.bus.write(a + 1, 0x00)
        cpu.pc = 0x1000
        cpu.cycles = 0
        cpu.bus.write(0x1000, 0x3F)                 # SWI
        cpu.step()
        self.assertEqual(cpu.cycles, ORACLE["003F"]["cycles"])   # 19
        cpu.pc = 0x1000
        cpu.cycles = 0
        cpu.bus.write(0x1000, 0x10)
        cpu.bus.write(0x1001, 0x3F)                 # SWI2
        cpu.step()
        self.assertEqual(cpu.cycles, ORACLE["103F"]["cycles"] + 1)  # 21
        cpu.pc = 0x1000
        cpu.cycles = 0
        cpu.bus.write(0x1000, 0x11)
        cpu.bus.write(0x1001, 0x3F)                 # SWI3
        cpu.step()
        self.assertEqual(cpu.cycles, ORACLE["113F"]["cycles"] + 1)  # 21


if __name__ == "__main__":
    unittest.main()