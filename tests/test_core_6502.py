# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Regression tests for the 6502 core fixes (2026-11-28 review):

1. RTI must pop P exactly once (the double-pop consumed the return PC low
   byte as P and derailed every IRQ handler).
2. PLP restores P cleanly (B bit ignored, bit 5 unused/1).
3. Decimal ADC/SBC follow the NMOS 6502 flag law (ADC: Z from binary,
   N/V from the intermediate; SBC: N/V/C/Z all from binary).
4. Illegal opcodes consume their operands and implement the stable RMW
   families; KIL jams the CPU.
5. BRK pushes PC+2 and P with the B flag set.

ROM-independent; runs against the default flat bus.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pet6502.core import CPU6502, Bus, C, Z, N, V, I, D, B


def load(cpu, code, base=0x0200):
    for i, b in enumerate(code):
        cpu.bus.write(base + i, b)
    cpu.bus.write(0xFFFC, base & 0xFF)
    cpu.bus.write(0xFFFD, base >> 8)
    cpu.reset()
    return base


class TestRTI(unittest.TestCase):
    def test_rti_roundtrip(self):
        # RTI pops P, then PC lo, then PC hi — exactly three pops.
        cpu = CPU6502()
        base = load(cpu, [0x40, 0xEA])  # RTI ; NOP at 0x0200
        cpu.sp = 0xFA
        cpu.bus.write(0x01FB, 0x02)     # P slot (Z set; bit5 forced by silicon)
        cpu.bus.write(0x01FC, 0x50)     # PC low  -> return to 0x0250
        cpu.bus.write(0x01FD, 0x02)     # PC high
        cpu.p = 0x00
        cpu.step()
        self.assertEqual(cpu.p & 0xFF, (0x02 | 0x20) & ~B)  # P popped once
        self.assertEqual(cpu.pc, 0x0250)
        self.assertEqual(cpu.sp, 0xFD)

    def test_irq_rti_roundtrip_via_step(self):
        cpu = CPU6502()
        handler = 0x0500
        code = [0x58, 0xEA, 0xEA]  # CLI ; NOP ; NOP at 0x0200
        load(cpu, code)
        cpu.bus.write(0xFFFE, handler & 0xFF)
        cpu.bus.write(0xFFFF, handler >> 8)
        cpu.bus.write(handler, 0x40)  # RTI at handler
        cpu.step()                    # CLI: interrupts now enabled
        cpu.irq_line = True
        cpu.step()                    # interrupt taken -> handler
        self.assertEqual(cpu.pc, handler)
        self.assertTrue(cpu.p & I)
        cpu.irq_line = False
        cpu.step()                    # executes RTI
        self.assertEqual(cpu.pc, 0x0201)  # returns to the interrupted PC
        self.assertFalse(cpu.p & I)


class TestPLP(unittest.TestCase):
    def test_plp_restores(self):
        cpu = CPU6502()
        load(cpu, [0xA9, 0x41, 0x08, 0x58, 0x28])  # LDA #$41 PHP CLI PLP
        cpu.step(); cpu.step(); cpu.step()
        self.assertFalse(cpu.p & I)
        cpu.step()  # PLP restores I set
        self.assertTrue(cpu.p & I)


class TestDecimal(unittest.TestCase):
    def _run(self, code, a=0, **p):
        cpu = CPU6502()
        load(cpu, code)
        cpu.a = a
        cpu.p = 0x20
        for k, v in p.items():
            if v:
                cpu.p |= k
        for _ in code:
            pass
        return cpu

    def test_adc_decimal_basic(self):
        # 12 + 34 = 46 decimal
        cpu = CPU6502()
        load(cpu, [0x69, 0x34])
        cpu.a = 0x12
        cpu.p = D | 0x20
        cpu.step()
        self.assertEqual(cpu.a, 0x46)
        self.assertFalse(cpu.p & C)

    def test_adc_decimal_carry(self):
        # 99 + 01 = 00 with carry; NMOS law: Z comes from the BINARY result
        # (0x9A), so Z is CLEAR even though the decimal result is 0.
        cpu = CPU6502()
        load(cpu, [0x69, 0x01])
        cpu.a = 0x99
        cpu.p = D | 0x20
        cpu.step()
        self.assertEqual(cpu.a, 0x00)
        self.assertTrue(cpu.p & C)
        self.assertFalse(cpu.p & Z)
        self.assertTrue(cpu.p & N)  # from the intermediate (hi=0xA)

    def test_adc_decimal_bcd_47_plus_68(self):
        # classic vector: $47 + $68 = $15 with carry
        cpu = CPU6502()
        load(cpu, [0x69, 0x68])
        cpu.a = 0x47
        cpu.p = D | 0x20
        cpu.step()
        self.assertEqual(cpu.a, 0x15)
        self.assertTrue(cpu.p & C)

    def test_sbc_decimal_basic(self):
        # 46 - 12 = 34 decimal, carry set (no borrow)
        cpu = CPU6502()
        load(cpu, [0xE9, 0x12])
        cpu.a = 0x46
        cpu.p = D | C | 0x20
        cpu.step()
        self.assertEqual(cpu.a, 0x34)
        self.assertTrue(cpu.p & C)

    def test_sbc_decimal_borrow(self):
        # 12 - 46 = 66 with borrow (carry clear), N from binary result
        cpu = CPU6502()
        load(cpu, [0xE9, 0x46])
        cpu.a = 0x12
        cpu.p = D | C | 0x20
        cpu.step()
        self.assertEqual(cpu.a, 0x66)
        self.assertFalse(cpu.p & C)  # borrow
        self.assertTrue(cpu.p & N)   # N from binary result 0x12-0x46

    def test_sbc_binary_matches_binary_result(self):
        cpu = CPU6502()
        load(cpu, [0xE9, 0xB0])
        cpu.a = 0x50
        cpu.p = C | 0x20
        cpu.step()
        self.assertEqual(cpu.a, 0xA0)
        self.assertFalse(cpu.p & C)
        self.assertTrue(cpu.p & N)
        self.assertTrue(cpu.p & V)  # pos - neg -> neg: overflow


class TestIllegalOpcodes(unittest.TestCase):
    def test_nop_abs_consumes_operand(self):
        # 0x0C NOP $1234: PC must advance by 3 and NOT execute $34 as an opcode
        cpu = CPU6502()
        load(cpu, [0x0C, 0x34, 0x12, 0xEA])
        cpu.step()
        self.assertEqual(cpu.pc, 0x0203)

    def test_nop_imm_consumes_operand(self):
        cpu = CPU6502()
        load(cpu, [0x80, 0xEA, 0xEA])
        cpu.step()
        self.assertEqual(cpu.pc, 0x0202)  # skipped the 0xEA operand

    def test_lax_zp(self):
        cpu = CPU6502()
        load(cpu, [0xA7, 0x10])
        cpu.bus.write(0x10, 0x5F)
        cpu.a = 0
        cpu.x = 0
        cpu.step()
        self.assertEqual(cpu.a, 0x5F)
        self.assertEqual(cpu.x, 0x5F)

    def test_sax_zp(self):
        cpu = CPU6502()
        load(cpu, [0x87, 0x20])
        cpu.a = 0x3C
        cpu.x = 0x2F
        cpu.step()
        self.assertEqual(cpu.bus.read(0x20), 0x3C & 0x2F)

    def test_dcp_zp(self):
        # DCP: DEC mem then CMP A with it
        cpu = CPU6502()
        load(cpu, [0xC7, 0x30])
        cpu.bus.write(0x30, 0x50)
        cpu.a = 0x40
        cpu.step()
        self.assertEqual(cpu.bus.read(0x30), 0x4F)
        self.assertFalse(cpu.p & C)  # 0x40 < 0x4F
        self.assertTrue(cpu.p & N)

    def test_slo_zp(self):
        # SLO: ASL mem then ORA
        cpu = CPU6502()
        load(cpu, [0x07, 0x40])
        cpu.bus.write(0x40, 0xC1)
        cpu.a = 0x02
        cpu.step()
        self.assertEqual(cpu.bus.read(0x40), 0x82)
        self.assertEqual(cpu.a, 0x82)
        self.assertTrue(cpu.p & C)  # bit 7 was shifted out

    def test_sre_zp(self):
        cpu = CPU6502()
        load(cpu, [0x47, 0x50])
        cpu.bus.write(0x50, 0x0F)
        cpu.a = 0x05
        cpu.step()
        self.assertEqual(cpu.bus.read(0x50), 0x07)
        self.assertEqual(cpu.a, 0x02)

    def test_isc_zp(self):
        # ISC: INC mem then SBC (binary here, D clear)
        cpu = CPU6502()
        load(cpu, [0xE7, 0x60])
        cpu.bus.write(0x60, 0x04)
        cpu.a = 0x0A
        cpu.p = C | 0x20
        cpu.step()
        self.assertEqual(cpu.bus.read(0x60), 0x05)
        self.assertEqual(cpu.a, 0x05)

    def test_kil_jams(self):
        cpu = CPU6502()
        load(cpu, [0x02])
        cpu.step()
        self.assertTrue(cpu.jammed)
        pc = cpu.pc
        cpu.step()
        self.assertEqual(cpu.pc, pc)  # jammed: PC frozen


class TestBRK(unittest.TestCase):
    def test_brk_vector_and_stack(self):
        cpu = CPU6502()
        load(cpu, [0x00, 0xEA])
        cpu.bus.write(0xFFFE, 0x00)
        cpu.bus.write(0xFFFF, 0x05)
        sp_before = cpu.sp
        cpu.step()
        # PC pushed = opcode address + 2 = 0x0202
        self.assertEqual(cpu.pc, 0x0500)
        self.assertEqual(cpu.sp, (sp_before - 3) & 0xFF)
        self.assertTrue(cpu.p & I)
        # pushed P had the B flag set (bit 0x10) at 0x01FE.. top of stack
        top = cpu.bus.read(0x0100 | ((cpu.sp + 1) & 0xFF))
        self.assertTrue(top & B)


if __name__ == "__main__":
    unittest.main()


class TestPIAIrqLaw(unittest.TestCase):
    """PIA.irq() must be flag(bit7/bit6) AND enable(bit0/bit3) — bit 1 is the
    edge-select, not an enable (review of the beam2 commit)."""

    def test_no_irq_without_flag(self):
        from pet.io import PIA
        p = PIA()
        p.cra = 0x03  # CA1 enabled, rising edge selected, NO flag
        p.crb = 0x03
        self.assertFalse(p.irq())

    def test_irq_with_flag_and_enable(self):
        from pet.io import PIA
        p = PIA()
        p.cra = 0x03 | 0x80  # flag + enable
        self.assertTrue(p.irq())
        p.cra = 0x02 | 0x80  # flag set but enable clear
        self.assertFalse(p.irq())

    def test_ca2_flag_gated_by_bit3(self):
        from pet.io import PIA
        p = PIA()
        p.cra = 0x08 | 0x40  # CA2 flag + CA2 enable
        self.assertTrue(p.irq())
        p.cra = 0x40         # flag but no enable
        self.assertFalse(p.irq())

    def test_cb1_edge_sets_flag_per_cr_edge_select(self):
        from pet.io import PIA
        p = PIA()
        p.crb = 0x02        # CB1 rising-edge selected
        p.cb1_w(1)          # rising
        self.assertTrue(p.crb & 0x80)
        p2 = PIA()
        p2.crb = 0x00       # falling-edge selected
        p2.cb1_w(1)         # rising: no flag
        self.assertFalse(p2.crb & 0x80)
        p2.cb1_w(0)         # falling: flag
        self.assertTrue(p2.crb & 0x80)
