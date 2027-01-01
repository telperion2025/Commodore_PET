# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 21: 6502 cycle-count suite.

Base cycle counts for all 256 opcodes are measured behaviorally on the flat
RAM bus and compared against `tests/6502_cycles.json` — a curated NMOS table
derived from the masswerk.at 6502 instruction-set data (via
xoofx/Asm6502 src/Asm6502.CodeGen/6502.json), with NMOS overrides at the
65C02-flavoured positions ($12/$32/$52/$72/$92/$D2/$F2 = JAM, $7C = NOP abs,X,
$89 = NOP #imm) [C].

Beyond base counts, this suite pins the cycle laws the 2001 timing depends
on [C]:
- branches: 2 not-taken / 3 taken / 4 taken across a page boundary;
- read-class indexed ops (abs,X / abs,Y / (ind),Y incl. LAX $B3) take +1 on
  a page cross;
- stores and RMW abs,X ops (STA $9D, INC $FE etc.) are fixed-cycle — no
  conditional penalty;
- fixed counts: JSR 6, RTS 6, BRK 7, IRQ/NMI 7, JMP abs 3, JMP (ind) 5.

ROM-independent.
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pet6502.core import CPU6502, Bus, N, Z, V, C, I

# operand byte counts by addressing mode
OPERANDS = {
    "Implied": 0, "Accumulator": 0, "Immediate": 1,
    "ZeroPage": 1, "ZeroPageX": 1, "ZeroPageY": 1,
    "Absolute": 2, "AbsoluteX": 2, "AbsoluteY": 2,
    "Indirect": 2, "IndirectX": 1, "IndirectY": 1, "Relative": 1,
}

# flags to force each branch NOT taken at base (reset leaves N/Z/V/C clear)
NOT_TAKEN = {
    0x10: N, 0x50: V, 0x90: C, 0xD0: Z,   # BPL/BVC/BCC/BNE taken when clear
}


def _load_table():
    path = os.path.join(ROOT, "tests", "6502_cycles.json")
    with open(path) as fh:
        # strip the '#' header comment lines before the JSON body
        lines = [ln for ln in fh if not ln.lstrip().startswith("#")]
    return json.loads("".join(lines))


def measure(code, flags=0, x=0, y=0):
    """Load `code` at $0200, reset, return the cycle count of one step."""
    cpu = CPU6502()
    for i, b in enumerate(code):
        cpu.bus.write(0x0200 + i, b)
    cpu.bus.write(0xFFFC, 0x00)
    cpu.bus.write(0xFFFD, 0x02)
    cpu.reset()
    cpu.irq_line = False
    cpu.x, cpu.y = x, y
    if flags:
        cpu.p |= flags
    return cpu.step()


class TestBaseCycles(unittest.TestCase):
    """Every opcode's base cycle count matches the curated NMOS table."""

    def test_all_256_opcodes(self):
        table = _load_table()
        self.assertEqual(len(table), 256)
        mismatches = []
        for key, ent in sorted(table.items()):
            code = int(key, 16)
            n_ops = OPERANDS.get(ent["mode"])
            if n_ops is None:
                self.fail("unknown mode in table: %s" % ent["mode"])
            cyc = measure([code] + [0x00] * n_ops,
                          flags=NOT_TAKEN.get(code, 0))
            if cyc != ent["cycles"]:
                mismatches.append("%s %s %s: got %d want %d" %
                                  (key, ent["name"], ent["mode"],
                                   cyc, ent["cycles"]))
        self.assertEqual(mismatches, [], "\n".join(mismatches))


class TestBranchCycles(unittest.TestCase):
    def test_bne_three_laws(self):
        # $D0 $00 with Z set: not taken -> 2
        self.assertEqual(measure([0xD0, 0x00], flags=Z), 2)
        # Z clear, same page target ($0202) -> 3
        self.assertEqual(measure([0xD0, 0x00]), 3)
        # Z clear, offset crossing back a page ($0202 -> $01F2) -> 4
        self.assertEqual(measure([0xD0, 0xF0]), 4)

    def test_beq_taken(self):
        self.assertEqual(measure([0xF0, 0x00], flags=Z), 3)


class TestPageCrossPenalties(unittest.TestCase):
    def test_lda_abs_x(self):
        # LDA $0300,X: X=0 -> $0300 (4); X=$40 -> $0340 same page (4)
        self.assertEqual(measure([0xBD, 0x00, 0x03], x=0x00), 4)
        self.assertEqual(measure([0xBD, 0x00, 0x03], x=0x40), 4)
        # X=$FF -> $03FF; next byte crosses into $04xx -> 5
        self.assertEqual(measure([0xBD, 0xFF, 0x03], x=0x01), 5)

    def test_lda_abs_y(self):
        self.assertEqual(measure([0xB9, 0x00, 0x03], y=0x00), 4)
        self.assertEqual(measure([0xB9, 0xFF, 0x03], y=0x01), 5)

    def test_lda_ind_y(self):
        # pointer at $0030 = $0230; Y=$40 -> $0270, no cross -> 5
        cpu_setup = [0xB1, 0x30]
        cyc = None
        cpu = CPU6502()
        for i, b in enumerate(cpu_setup):
            cpu.bus.write(0x0200 + i, b)
        cpu.bus.write(0x0030, 0x30)
        cpu.bus.write(0x0031, 0x02)
        cpu.bus.write(0xFFFC, 0x00)
        cpu.bus.write(0xFFFD, 0x02)
        cpu.reset()
        cpu.irq_line = False
        cpu.y = 0x40
        cyc = cpu.step()
        self.assertEqual(cyc, 5)  # $0230+$40 = $0270, still page $02
        # pointer $0230 + Y=$E0 -> $0410 crosses -> 6
        cpu2 = CPU6502()
        for i, b in enumerate(cpu_setup):
            cpu2.bus.write(0x0200 + i, b)
        cpu2.bus.write(0x0030, 0x30)
        cpu2.bus.write(0x0031, 0x02)
        cpu2.bus.write(0xFFFC, 0x00)
        cpu2.bus.write(0xFFFD, 0x02)
        cpu2.reset()
        cpu2.irq_line = False
        cpu2.y = 0xE0
        self.assertEqual(cpu2.step(), 6)

    def test_lax_ind_y(self):
        # LAX $B3 (ind),Y: base 5, +1 on cross (regression: rmw_family closure
        # used to give LAX the SLO cycle law)
        cpu = CPU6502()
        for i, b in enumerate([0xB3, 0x30]):
            cpu.bus.write(0x0200 + i, b)
        cpu.bus.write(0x0030, 0x30)
        cpu.bus.write(0x0031, 0x02)
        cpu.bus.write(0xFFFC, 0x00)
        cpu.bus.write(0xFFFD, 0x02)
        cpu.reset()
        cpu.irq_line = False
        cpu.y = 0x00
        self.assertEqual(cpu.step(), 5)
        cpu2 = CPU6502()
        for i, b in enumerate([0xB3, 0x30]):
            cpu2.bus.write(0x0200 + i, b)
        cpu2.bus.write(0x0030, 0x30)
        cpu2.bus.write(0x0031, 0x02)
        cpu2.bus.write(0xFFFC, 0x00)
        cpu2.bus.write(0xFFFD, 0x02)
        cpu2.reset()
        cpu2.irq_line = False
        cpu2.y = 0xE0
        self.assertEqual(cpu2.step(), 6)

    def test_store_fixed_cycle(self):
        # STA abs,X is 5 whether or not the address crosses a page
        self.assertEqual(measure([0x9D, 0x00, 0x03], x=0x00), 5)
        self.assertEqual(measure([0x9D, 0xFF, 0x03], x=0x01), 5)

    def test_rmw_fixed_cycle(self):
        # INC abs,X is 7 regardless of page cross
        self.assertEqual(measure([0xFE, 0x00, 0x03], x=0x00), 7)
        self.assertEqual(measure([0xFE, 0xFF, 0x03], x=0x01), 7)


class TestFixedCycles(unittest.TestCase):
    def test_jsr(self):
        self.assertEqual(measure([0x20, 0x00, 0x04]), 6)

    def test_rts(self):
        cpu = CPU6502()
        for i, b in enumerate([0x60]):
            cpu.bus.write(0x0200 + i, b)
        cpu.bus.write(0xFFFC, 0x00)
        cpu.bus.write(0xFFFD, 0x02)
        cpu.reset()
        cpu.irq_line = False
        cpu.sp = 0xFD
        cpu.bus.write(0x01FE, 0x50)
        cpu.bus.write(0x01FF, 0x02)
        cpu.irq_line = False
        self.assertEqual(cpu.step(), 6)

    def test_brk(self):
        self.assertEqual(measure([0x00, 0xEA]), 7)

    def test_jmp_abs(self):
        self.assertEqual(measure([0x4C, 0x00, 0x04]), 3)

    def test_jmp_ind(self):
        self.assertEqual(measure([0x6C, 0x00, 0x04]), 5)

    def test_irq_and_nmi_seven(self):
        for nmi in (False, True):
            cpu = CPU6502()
            cpu.bus.write(0xFFFC, 0x00)
            cpu.bus.write(0xFFFD, 0x02)
            cpu.bus.write(0xFFFE, 0x00)
            cpu.bus.write(0xFFFF, 0x05)
            cpu.reset()
            cpu.irq_line = False
            if nmi:
                cpu._nmi_pending = True
            else:
                cpu.irq_line = True
                cpu.p &= ~I
            self.assertEqual(cpu.step(), 7)


if __name__ == "__main__":
    unittest.main()
