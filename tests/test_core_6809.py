# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Unit tests for the from-scratch MC6809 core (pet6809).

Semantics cross-checked against the MC6809 programming card; the Dragon32
MC6809 package (github.com/telperion2025/Dragon32) is the oracle for any
disputed case.
"""

import unittest

from pet6809.core import (CPU6809, Bus, C, V, Z, N, I, H, F, E)


def make(prog, addr=0x1000, pc=None):
    cpu = CPU6809()
    cpu.bus.ram[addr:addr + len(prog)] = bytes(prog)
    cpu.pc = pc if pc is not None else addr
    return cpu


class TestIndexed(unittest.TestCase):
    def _ea(self, pb, prog=(), **regs):
        cpu = make([0x30, pb] + list(prog))  # LEAX ,... captures EA in X
        for k, v in regs.items():
            setattr(cpu, k, v)
        cpu.step()
        return cpu.x

    def test_no_offset(self):
        self.assertEqual(self._ea(0x84, x=0x1234), 0x1234)

    def test_5bit_positive(self):
        # 4,X == 0x04 (bit7 clear, RR in bits 6-5, offset in bits 4-0)
        self.assertEqual(self._ea(0x04, x=0x2000), 0x2004)

    def test_5bit_negative(self):
        # -5,X: offset 0x1B (-16..15 range)
        self.assertEqual(self._ea(0x1B, x=0x2000), 0x2000 - 5)

    def test_5bit_range(self):
        self.assertEqual(self._ea(0x10, x=0x2000), 0x2000 - 16)
        self.assertEqual(self._ea(0x0F, x=0x2000), 0x200F)

    def test_post_inc(self):
        # LEAY ,X+ : Y = old X, X += 1
        cpu = make([0x31, 0x80])
        cpu.x = 0x1234
        cpu.step()
        self.assertEqual(cpu.y, 0x1234)
        self.assertEqual(cpu.x, 0x1235)

    def test_post_inc2(self):
        # LEAY ,X++ : Y = old X, X += 2
        cpu = make([0x31, 0x81])
        cpu.x = 0x1234
        cpu.step()
        self.assertEqual(cpu.y, 0x1234)
        self.assertEqual(cpu.x, 0x1236)

    def test_pre_dec2(self):
        # LEAX ,--X
        cpu = make([0x30, 0x83])
        cpu.x = 0x1234
        cpu.step()
        self.assertEqual(cpu.x, 0x1232)

    def test_acc_offset(self):
        # A,R postbyte 0x86
        cpu = make([0x30, 0x86])
        cpu.x = 0x2000
        cpu.a = 0xFF  # -1
        cpu.step()
        self.assertEqual(cpu.x, 0x1FFF)

    def test_8bit_offset(self):
        # n8,X postbyte 0x88
        self.assertEqual(self._ea(0x88, [0x10], x=0x2000), 0x2010)
        self.assertEqual(self._ea(0x88, [0xF6], x=0x2000), 0x1FF6)

    def test_16bit_offset(self):
        self.assertEqual(self._ea(0x89, [0x12, 0x34], x=0x2000), 0x3234)

    def test_pcr_8bit(self):
        # LEAX n8,PCR: postbyte 0x8C; pc after operand = start+3
        cpu = make([0x30, 0x8C, 0x02])
        cpu.step()
        self.assertEqual(cpu.x, cpu.pc + 2)

    def test_indirect(self):
        # [n8,X]: postbyte 0x98; pointer at X+off
        cpu = make([0x30, 0x98, 0x04])
        cpu.x = 0x2000
        cpu.bus.ram[0x2004] = 0x12
        cpu.bus.ram[0x2005] = 0x34
        cpu.step()
        self.assertEqual(cpu.x, 0x1234)

    def test_extended_indirect(self):
        # [n16]: postbyte 0x9F
        cpu = make([0x30, 0x9F, 0x30, 0x00])
        cpu.bus.ram[0x3000] = 0x40
        cpu.bus.ram[0x3001] = 0x00
        cpu.step()
        self.assertEqual(cpu.x, 0x4000)

    def test_d_offset(self):
        # D,R postbyte 0x8B (mode B)
        cpu = make([0x30, 0x8B])
        cpu.x = 0x2000
        cpu.d = 0x0102
        cpu.step()
        self.assertEqual(cpu.x, 0x2102)


class TestLoadStore(unittest.TestCase):
    def test_lda_imm(self):
        cpu = make([0x86, 0x42])
        cpu.step()
        self.assertEqual(cpu.a, 0x42)
        self.assertEqual(cpu.cc & Z, 0)

    def test_lda_imm_zero(self):
        cpu = make([0x86, 0x00])
        cpu.step()
        self.assertEqual(cpu.a, 0)
        self.assertTrue(cpu.cc & Z)

    def test_lda_dir(self):
        cpu = make([0x96, 0x30])
        cpu.dp = 0x10
        cpu.bus.ram[0x1030] = 0x99
        cpu.step()
        self.assertEqual(cpu.a, 0x99)
        self.assertTrue(cpu.cc & N)

    def test_sta_ext(self):
        cpu = make([0xB7, 0x40, 0x00])
        cpu.a = 0x5A
        cpu.step()
        self.assertEqual(cpu.bus.ram[0x4000], 0x5A)

    def test_ldd_sts(self):
        cpu = make([0xCC, 0x12, 0x34])
        cpu.step()
        self.assertEqual(cpu.d, 0x1234)
        self.assertEqual(cpu.a, 0x12)
        self.assertEqual(cpu.b, 0x34)

    def test_ldx_stx(self):
        cpu = make([0x8E, 0x12, 0x34, 0xBF, 0x50, 0x00])
        cpu.step()
        cpu.step()
        self.assertEqual(cpu.x, 0x1234)
        self.assertEqual(cpu.bus.ram[0x5000:0x5002], b"\x12\x34")

    def test_ldy_prefixed(self):
        cpu = make([0x10, 0x8E, 0xAB, 0xCD])
        cpu.step()
        self.assertEqual(cpu.y, 0xABCD)

    def test_sty_prefixed(self):
        cpu = make([0x10, 0xAF, 0x84])  # STY ,X postbyte 0x84
        cpu.y = 0xBEEF
        cpu.x = 0x2000
        cpu.step()
        self.assertEqual(cpu.bus.ram[0x2000:0x2002], b"\xBE\xEF")


class TestALU(unittest.TestCase):
    def test_adda_flags(self):
        cpu = make([0x8B, 0x01])
        cpu.a = 0xFF
        cpu.step()
        self.assertEqual(cpu.a, 0x00)
        self.assertTrue(cpu.cc & C)
        self.assertTrue(cpu.cc & Z)
        self.assertTrue(cpu.cc & H)

    def test_adda_overflow(self):
        cpu = make([0x8B, 0x01])
        cpu.a = 0x7F
        cpu.step()
        self.assertEqual(cpu.a, 0x80)
        self.assertTrue(cpu.cc & V)
        self.assertTrue(cpu.cc & N)

    def test_suba_borrow(self):
        cpu = make([0x80, 0x01])
        cpu.a = 0x00
        cpu.step()
        self.assertEqual(cpu.a, 0xFF)
        self.assertTrue(cpu.cc & C)
        self.assertTrue(cpu.cc & N)

    def test_suba_no_borrow(self):
        cpu = make([0x80, 0x01])
        cpu.a = 0x02
        cpu.step()
        self.assertEqual(cpu.a, 0x01)
        self.assertFalse(cpu.cc & C)

    def test_adcb_chain(self):
        cpu = make([0xC9, 0x01, 0x89, 0x01])
        cpu.b = 0xFF
        cpu.a = 0xFF
        cpu.cc &= ~C
        cpu.step()  # ADCB #$01 -> b=0, C set
        self.assertEqual(cpu.b, 0x00)
        self.assertTrue(cpu.cc & C)
        cpu.step()  # ADCA #$01 -> a=1
        self.assertEqual(cpu.a, 0x01)

    def test_anda_v_cleared(self):
        cpu = make([0x84, 0x0F])
        cpu.a = 0xFF
        cpu.cc |= V
        cpu.step()
        self.assertEqual(cpu.a, 0x0F)
        self.assertFalse(cpu.cc & V)

    def test_eorb(self):
        cpu = make([0xC8, 0xFF])
        cpu.b = 0x0F
        cpu.step()
        self.assertEqual(cpu.b, 0xF0)
        self.assertTrue(cpu.cc & N)

    def test_subd(self):
        cpu = make([0x83, 0x00, 0x01])
        cpu.d = 0x0000
        cpu.step()
        self.assertEqual(cpu.d, 0xFFFF)
        self.assertTrue(cpu.cc & C)

    def test_addd(self):
        cpu = make([0xC3, 0x00, 0x01])
        cpu.d = 0xFFFF
        cpu.step()
        self.assertEqual(cpu.d, 0x0000)
        self.assertTrue(cpu.cc & C)

    def test_cmpa_leaves_operand(self):
        cpu = make([0x81, 0x05])  # CMPA #$05
        cpu.a = 0x05
        cpu.step()
        self.assertEqual(cpu.a, 0x05)
        self.assertTrue(cpu.cc & Z)
        self.assertFalse(cpu.cc & C)

    def test_cmpa_dir_borrow(self):
        cpu = make([0x91, 0x30])  # CMPA $30 (DP=0)
        cpu.a = 0x02
        cpu.bus.ram[0x30] = 0x05
        cpu.step()
        self.assertEqual(cpu.a, 0x02)
        self.assertTrue(cpu.cc & C)  # 2 < 5: borrow
        self.assertFalse(cpu.cc & Z)

    def test_cmpb(self):
        cpu = make([0xC1, 0x01])  # CMPB #$01
        cpu.b = 0xFF
        cpu.step()
        self.assertEqual(cpu.b, 0xFF)
        self.assertFalse(cpu.cc & Z)
        self.assertFalse(cpu.cc & C)

    def test_cmpx(self):
        cpu = make([0x8C, 0x12, 0x34])
        cpu.x = 0x1234
        cpu.step()
        self.assertTrue(cpu.cc & Z)
        self.assertFalse(cpu.cc & C)

    def test_cmpd_prefixed(self):
        cpu = make([0x10, 0x83, 0x00, 0x05])
        cpu.d = 0x0002
        cpu.step()
        self.assertFalse(cpu.cc & Z)
        self.assertTrue(cpu.cc & C)  # borrow: 2 < 5


class TestShifts(unittest.TestCase):
    def test_asla(self):
        cpu = make([0x48])
        cpu.a = 0x81
        cpu.step()
        self.assertEqual(cpu.a, 0x02)
        self.assertTrue(cpu.cc & C)

    def test_lsrb(self):
        cpu = make([0x54])
        cpu.b = 0x03
        cpu.step()
        self.assertEqual(cpu.b, 0x01)
        self.assertTrue(cpu.cc & C)

    def test_rora(self):
        cpu = make([0x46])
        cpu.a = 0x01
        cpu.cc |= C
        cpu.step()
        self.assertEqual(cpu.a, 0x80)
        self.assertTrue(cpu.cc & C)

    def test_inca_overflow(self):
        cpu = make([0x4C])
        cpu.a = 0x7F
        cpu.step()
        self.assertEqual(cpu.a, 0x80)
        self.assertTrue(cpu.cc & V)
        self.assertTrue(cpu.cc & N)

    def test_deca(self):
        cpu = make([0x4A])
        cpu.a = 0x00
        cpu.step()
        self.assertEqual(cpu.a, 0xFF)
        self.assertTrue(cpu.cc & N)

    def test_coma_sets_c(self):
        cpu = make([0x43])
        cpu.a = 0x00
        cpu.step()
        self.assertEqual(cpu.a, 0xFF)
        self.assertTrue(cpu.cc & C)

    def test_neg_memory(self):
        cpu = make([0x70, 0x40, 0x00])  # NEG extended $4000
        cpu.bus.ram[0x4000] = 0x01
        cpu.step()
        self.assertEqual(cpu.bus.ram[0x4000], 0xFF)

    def test_clr_memory(self):
        cpu = make([0x7F, 0x40, 0x00])
        cpu.bus.ram[0x4000] = 0xAA
        cpu.step()
        self.assertEqual(cpu.bus.ram[0x4000], 0x00)
        self.assertTrue(cpu.cc & Z)
        self.assertFalse(cpu.cc & (C | V))

    def test_inc_memory(self):
        cpu = make([0x6C, 0x84])  # INC ,X
        cpu.x = 0x2000
        cpu.bus.ram[0x2000] = 0x40
        cpu.step()
        self.assertEqual(cpu.bus.ram[0x2000], 0x41)


class TestBranches(unittest.TestCase):
    def _taken(self, code, cc=0, prog=None):
        prog = prog or [0x20 | code, 0x04, 0x12, 0x12, 0x12, 0x12]
        cpu = make(prog)
        cpu.cc = cc
        cpu.step()
        return cpu.pc

    def test_bra(self):
        start = 0x1000
        self.assertEqual(self._taken(0x0), start + 2 + 4)

    def test_brn_not_taken(self):
        start = 0x1000
        self.assertEqual(self._taken(0x1), start + 2)

    def test_bne_taken(self):
        start = 0x1000
        self.assertEqual(self._taken(0x6), start + 2 + 4)  # Z clear

    def test_beq_taken(self):
        start = 0x1000
        self.assertEqual(self._taken(0x7, cc=Z), start + 2 + 4)

    def test_bcs_not_taken_when_c_clear(self):
        start = 0x1000
        self.assertEqual(self._taken(0x5), start + 2)

    def test_blt(self):
        start = 0x1000
        self.assertEqual(self._taken(0xD, cc=N), start + 2 + 4)  # N set, V clear -> LT

    def test_bge_not_taken(self):
        start = 0x1000
        self.assertEqual(self._taken(0xC, cc=N), start + 2)

    def test_bhi(self):
        start = 0x1000
        self.assertEqual(self._taken(0x2), start + 2 + 4)  # C=0, Z=0

    def test_lbra(self):
        cpu = make([0x16, 0x12, 0x34])
        cpu.step()
        self.assertEqual(cpu.pc, 0x1000 + 3 + 0x1234)

    def test_bsr_rts(self):
        cpu = make([0x8D, 0x02, 0x39, 0x12, 0x39])
        cpu.s = 0x8000
        cpu.step()  # BSR -> 0x1004
        self.assertEqual(cpu.pc, 0x1004)
        cpu.step()  # RTS
        self.assertEqual(cpu.pc, 0x1002)
        self.assertEqual(cpu.s, 0x8000)

    def test_lbsr(self):
        cpu = make([0x17, 0x00, 0x02, 0x39])
        cpu.s = 0x8000
        cpu.step()
        self.assertEqual(cpu.pc, 0x1005)

    def test_jsr_ext(self):
        cpu = make([0xBD, 0x20, 0x00])
        cpu.s = 0x8000
        cpu.step()
        self.assertEqual(cpu.pc, 0x2000)
        hi = cpu.bus.read(0x7FFE)
        lo = cpu.bus.read(0x7FFF)
        self.assertEqual((hi << 8) | lo, 0x1003)


class TestStack(unittest.TestCase):
    def test_pshs_puls_roundtrip(self):
        cpu = make([0x34, 0xFF])  # PSHS all (CC,A,B,DP,X,Y,U,PC = 12 bytes)
        cpu.s = 0x8000
        cpu.cc = 0x55
        cpu.a, cpu.b, cpu.dp = 0x11, 0x22, 0x33
        cpu.x, cpu.y, cpu.u = 0x1111, 0x2222, 0x3333
        cpu.step()
        self.assertEqual(cpu.s, 0x8000 - 12)
        # PULS all from a second program
        cpu.bus.ram[0x2000:0x2002] = bytes([0x35, 0xFF])
        cpu.cc, cpu.a, cpu.b, cpu.dp = 0, 0, 0, 0
        cpu.x = cpu.y = cpu.u = 0
        cpu.pc = 0x2000
        cpu.step()
        self.assertEqual(cpu.cc, 0x55)
        self.assertEqual((cpu.a, cpu.b, cpu.dp), (0x11, 0x22, 0x33))
        self.assertEqual((cpu.x, cpu.y, cpu.u), (0x1111, 0x2222, 0x3333))
        self.assertEqual(cpu.s, 0x8000)

    def test_pshs_layout(self):
        # push order: CC, A, B, DP, X, Y, U, PC; each word hi byte first
        cpu = make([0x34, 0xFF])
        cpu.s = 0x8010
        cpu.cc = 0x55
        cpu.a, cpu.b, cpu.dp = 0xAA, 0xBB, 0x0C
        cpu.x, cpu.y, cpu.u = 0x1122, 0x3344, 0x5566
        cpu.step()  # PC pushed = 0x1002 (after opcode + postbyte)
        ram = cpu.bus.ram
        # push order PC,U,Y,X,DP,B,A,CC: CC ends lowest at S;
        # 16-bit values are hi at the lower address (lo pushed first)
        self.assertEqual(ram[0x8004], 0x55)      # CC
        self.assertEqual(ram[0x8005], 0xAA)      # A
        self.assertEqual(ram[0x8006], 0xBB)      # B
        self.assertEqual(ram[0x8007], 0x0C)      # DP
        self.assertEqual((ram[0x8008], ram[0x8009]), (0x11, 0x22))  # X hi,lo
        self.assertEqual((ram[0x800A], ram[0x800B]), (0x33, 0x44))  # Y
        self.assertEqual((ram[0x800C], ram[0x800D]), (0x55, 0x66))  # U
        self.assertEqual((ram[0x800E], ram[0x800F]), (0x10, 0x02))  # PC hi,lo
        self.assertEqual(cpu.s, 0x8004)

    def test_pshu_pulu(self):
        cpu = make([0x36, 0x01, 0x37, 0x01])  # PSHU CC; PULU CC
        cpu.u = 0x8000
        cpu.cc = 0x5A
        cpu.step()
        self.assertEqual(cpu.u, 0x7FFF)
        self.assertEqual(cpu.bus.ram[0x7FFF], 0x5A)
        cpu.cc = 0
        cpu.step()
        self.assertEqual(cpu.cc, 0x5A)
        self.assertEqual(cpu.u, 0x8000)


class TestInherent(unittest.TestCase):
    def test_orcc_andcc(self):
        cpu = make([0x1A, 0x10])      # ORCC #$10: set I
        cpu.cc = 0x00
        cpu.step()
        self.assertTrue(cpu.cc & I)
        cpu2 = make([0x1C, 0xEF])     # ANDCC #$EF: clear I
        cpu2.cc = I | F | E
        cpu2.step()
        self.assertFalse(cpu2.cc & I)
        self.assertTrue(cpu2.cc & (F | E))
        self.assertEqual(cpu2.pc, 0x1002)

    def test_sex_negative(self):
        cpu = make([0x1D])
        cpu.a = 0x80
        cpu.step()
        self.assertEqual(cpu.d, 0x80FF)
        self.assertTrue(cpu.cc & N)

    def test_sex_positive(self):
        cpu = make([0x1D])
        cpu.a = 0x7F
        cpu.step()
        self.assertEqual(cpu.d, 0x7F00)

    def test_mul(self):
        cpu = make([0x3D])
        cpu.a, cpu.b = 0x80, 0x80
        cpu.step()
        self.assertEqual(cpu.d, 0x4000)
        self.assertFalse(cpu.cc & C)

    def test_mul_carry(self):
        cpu = make([0x3D])
        cpu.a, cpu.b = 0xFF, 0xFF
        cpu.step()
        self.assertEqual(cpu.d, 0xFE01)
        self.assertTrue(cpu.cc & C)

    def test_daa(self):
        cpu = make([0x19])
        cpu.a = 0x15  # BCD 15, valid
        cpu.step()
        self.assertEqual(cpu.a, 0x15)

    def test_daa_adjust(self):
        cpu = make([0x19])
        cpu.a = 0x1B  # after ADD produced hex digits
        cpu.cc &= ~H
        cpu.step()
        self.assertEqual(cpu.a, 0x21)

    def test_abx(self):
        cpu = make([0x3A])
        cpu.x, cpu.b = 0x1000, 0x34
        cpu.step()
        self.assertEqual(cpu.x, 0x1034)

    def test_tfr(self):
        cpu = make([0x1F, 0x12])  # TFR X,Y
        cpu.x = 0x1234
        cpu.step()
        self.assertEqual(cpu.y, 0x1234)

    def test_tfr_8_to_16_duplicated(self):
        cpu = make([0x1F, 0x91])  # TFR B,X? 0x9=B -> 1=X
        cpu.b = 0xAB
        cpu.step()
        self.assertEqual(cpu.x, 0xABAB)

    def test_exg_swap(self):
        cpu = make([0x1E, 0x12])  # EXG X,Y
        cpu.x, cpu.y = 0x1111, 0x2222
        cpu.step()
        self.assertEqual(cpu.x, 0x2222)
        self.assertEqual(cpu.y, 0x1111)

    def test_nop(self):
        cpu = make([0x12])
        cpu.step()
        self.assertEqual(cpu.pc, 0x1001)

    def test_leax_sets_z(self):
        cpu = make([0x30, 0x84])
        cpu.x = 0
        cpu.step()
        self.assertTrue(cpu.cc & Z)
        cpu2 = make([0x30, 0x84])
        cpu2.x = 0x10
        cpu2.step()
        self.assertFalse(cpu2.cc & Z)


class TestInterrupts(unittest.TestCase):
    def _vectors(self, cpu, table):
        for v, addr in table.items():
            cpu.bus.ram[v] = addr >> 8
            cpu.bus.ram[v + 1] = addr & 0xFF

    def test_reset_vector(self):
        cpu = CPU6809()
        cpu.bus.ram[0xFFFE:0x10000] = b"\x12\x34"
        cpu.reset()
        self.assertEqual(cpu.pc, 0x1234)

    def test_irq_sequence(self):
        cpu = make([0x12, 0x12])
        cpu.s = 0x8000
        cpu.a, cpu.b, cpu.dp = 0x11, 0x22, 0x33
        cpu.x, cpu.y, cpu.u = 0x4444, 0x5555, 0x6666
        self._vectors(cpu, {0xFFF8: 0x3000})
        pc0 = cpu.pc
        cpu.irq_line = True
        cpu.cc &= ~I
        cpu.step()
        self.assertEqual(cpu.pc, 0x3000)
        self.assertTrue(cpu.cc & I)
        self.assertEqual(cpu.s, 0x8000 - 12)
        # frame: PC pushed first, hi at 0x7FFE / lo at 0x7FFF; CC|E last at 0x7FF4
        hi = cpu.bus.ram[0x7FFE]
        lo = cpu.bus.ram[0x7FFF]
        self.assertEqual((hi << 8) | lo, pc0)
        self.assertTrue(cpu.bus.ram[0x7FF4] & E)          # CC with E set
        self.assertEqual(cpu.bus.ram[0x7FF5], 0x11)      # A
        self.assertEqual(cpu.bus.ram[0x7FF6], 0x22)      # B
        self.assertEqual(cpu.bus.ram[0x7FF7], 0x33)      # DP

    def test_firq_sequence(self):
        cpu = make([0x12])
        cpu.s = 0x8000
        self._vectors(cpu, {0xFFF6: 0x3000})
        cpu.firq_line = True
        cpu.cc &= ~(F | I)
        cpu.step()
        self.assertEqual(cpu.pc, 0x3000)
        self.assertEqual(cpu.s, 0x8000 - 3)  # CC + PC only
        self.assertTrue(cpu.cc & F)

    def test_irq_masked(self):
        cpu = make([0x12])
        cpu.irq_line = True
        cpu.cc |= I
        cpu.step()
        self.assertEqual(cpu.pc, 0x1001)  # NOP executed, no interrupt

    def test_rti_full(self):
        cpu = make([0x12])
        cpu.s = 0x8000
        self._vectors(cpu, {0xFFF8: 0x3000})
        pc0 = cpu.pc
        cpu.irq_line = True
        cpu.cc &= ~I
        cpu.step()
        cpu.bus.ram[0x3000] = 0x3B  # RTI
        cpu.step()
        self.assertEqual(cpu.pc, pc0)

    def test_nmi(self):
        cpu = make([0x12])
        cpu.s = 0x8000
        self._vectors(cpu, {0xFFFC: 0x4000})
        cpu._nmi_pending = True
        cpu.step()
        self.assertEqual(cpu.pc, 0x4000)

    def test_swi(self):
        cpu = make([0x3F])
        cpu.s = 0x8000
        self._vectors(cpu, {0xFFFA: 0x5000})
        cpu.step()
        self.assertEqual(cpu.pc, 0x5000)
        self.assertTrue(cpu.cc & I)

    def test_swi2_swi3(self):
        cpu = make([0x10, 0x3F])
        self._vectors(cpu, {0xFFF4: 0x6000})
        cpu.s = 0x8000
        cpu.step()
        self.assertEqual(cpu.pc, 0x6000)
        cpu2 = make([0x11, 0x3F])
        self._vectors(cpu2, {0xFFF2: 0x7000})
        cpu2.s = 0x8000
        cpu2.step()
        self.assertEqual(cpu2.pc, 0x7000)

    def test_sync_waits_then_irq(self):
        cpu = make([0x13, 0x12, 0x12])  # SYNC, NOP, NOP
        cpu.s = 0x8000
        self._vectors(cpu, {0xFFF8: 0x3000})
        cpu.cc &= ~I
        cpu.step()  # enters wait
        self.assertTrue(cpu.waiting)
        cpu.step()  # still waiting
        self.assertTrue(cpu.waiting)
        cpu.irq_line = True
        cpu.step()  # interrupt taken
        self.assertFalse(cpu.waiting)
        self.assertEqual(cpu.pc, 0x3000)

    def test_cwai(self):
        cpu = make([0x3C, 0xEF])  # CWAI #$EF: clear I mask
        self._vectors(cpu, {0xFFF8: 0x3000})
        cpu.cc |= I
        cpu.s = 0x8000
        cpu.step()
        self.assertTrue(cpu.waiting)
        self.assertFalse(cpu.cc & I)
        cpu.irq_line = True
        cpu.step()
        self.assertEqual(cpu.pc, 0x3000)


class TestProgram(unittest.TestCase):
    def test_sum_loop(self):
        # sum the five bytes at $2000 into A via ADDA ,X with a
        # memory counter, BNE loop
        prog = [
            0x8E, 0x20, 0x00,             # 1000 LDX #$2000
            0x86, 0x05,                   # 1003 LDA #$05   counter
            0x97, 0x10,                   # 1005 STA $10    (DP=0)
            0x4F,                         # 1007 CLRA
            0xAB, 0x84,                   # 1008 LOOP: ADDA ,X
            0x30, 0x89, 0x00, 0x01,       # 100A LEAX $0001,X
            0x0A, 0x10,                   # 100E DEC $10
            0x26, 0xF6,                   # 1010 BNE LOOP (from 1012 to 1008)
            0x39,                         # 1012 RTS
        ]
        cpu = make(prog)
        cpu.s = 0x8000
        cpu.bus.ram[0x2000:0x2005] = bytes([1, 2, 3, 4, 5])
        cpu.run(60)
        self.assertEqual(cpu.a, 15)

    def test_string_copy(self):
        # copy a NUL-terminated string from $2000 to $2100 with ,X++ / ,Y++
        prog = [
            0x8E, 0x20, 0x00,             # 1000 LDX #$2000
            0x10, 0x8E, 0x21, 0x00,       # 1003 LDY #$2100
            0xA6, 0x80,                   # 1007 LOOP: LDA ,X+
            0xA7, 0xA0,                   # 1009 STA ,Y+
            0x26, 0xFA,                   # 100B BNE LOOP (from 100D to 1007)
            0x39,                         # 100D RTS
        ]
        cpu = make(prog)
        cpu.s = 0x8000
        cpu.bus.ram[0x2000:0x2003] = b"AB\x00"
        cpu.run(30)
        self.assertEqual(bytes(cpu.bus.ram[0x2100:0x2103]), b"AB\x00")


if __name__ == "__main__":
    unittest.main()
