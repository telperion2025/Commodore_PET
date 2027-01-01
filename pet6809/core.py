# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Motorola MC6809 CPU core (bus-agnostic).

From-scratch implementation for the SuperPET Rung E (MMU + Waterloo 6809
boards).  Covers the full documented 6809 instruction set: all addressing
modes (inherent, immediate, direct, indexed with the full postbyte grammar,
extended), both prefix pages (0x10/0x11), long branches, EXG/TFR, stack
push/pull, CWAI/SYNC, SWI/SWI2/SWI3 and the interrupt sequences.

Confidence marks per house convention:
  [C] implemented and unit-tested here
  [S] semantics believed correct, cross-check vs. the Dragon32 MC6809
      oracle (github.com/telperion2025/Dragon32) before Rung E acceptance
  [TBD] approximated (cycle counts are approximate, as in the 6502 core)
"""

from dataclasses import dataclass, field


# ---------------------------------------------------------------- CC register
C = 0x01  # carry / borrow
V = 0x02  # overflow
Z = 0x04  # zero
N = 0x08  # negative
I = 0x10  # IRQ mask
H = 0x20  # half carry
F = 0x40  # FIRQ mask
E = 0x80  # entire state pushed


@dataclass
class Bus:
    """Default flat 64K RAM bus.  Rung E replaces read/write for the
    SuperPET 6809 memory map (banked RAM, Waterloo ROMs, 6551 ACIA)."""

    ram: bytearray = field(default_factory=lambda: bytearray(0x10000))

    def read(self, addr: int) -> int:
        return self.ram[addr & 0xFFFF]

    def write(self, addr: int, value: int) -> None:
        self.ram[addr & 0xFFFF] = value & 0xFF


# 16-bit indexable registers, selected by bits 6-5 of an indexed postbyte.
_IDX_REGS = ("x", "y", "u", "s")

# EXG/TFR register codes: 0-7 are 16-bit, 8-F are 8-bit.
_EXG_NAMES = {0x0: "d", 0x1: "x", 0x2: "y", 0x3: "u", 0x4: "s", 0x5: "pc",
              0x8: "a", 0x9: "b", 0xA: "cc", 0xB: "dp"}

# Push/pull postbyte bits, low bit pushed first.
_PUSH_ORDER = ("cc", "a", "b", "dp", "x", "y", "_sp", "pc")


def _s5(v):
    return v - 0x20 if v & 0x10 else v


def _s8(v):
    return v - 0x100 if v & 0x80 else v


def _s16(v):
    return v - 0x10000 if v & 0x8000 else v


class CPU6809:
    def __init__(self, bus=None):
        self.bus = bus if bus is not None else Bus()
        self.cc = I | F | E
        self.a = 0
        self.b = 0
        self.dp = 0
        self.x = 0
        self.y = 0
        self.u = 0
        self.s = 0
        self.pc = 0
        # interrupt lines
        self.irq_line = False
        self.firq_line = False
        self.nmi_line = False
        self._nmi_pending = False
        # CWAI/SYNC wait state: step() is a no-op until an interrupt arrives [C]
        self.waiting = False
        self.cycles = 0
        self._table = self._build()
        self.reset()

    # ------------------------------------------------------------ properties
    @property
    def d(self):
        return (self.a << 8) | self.b

    @d.setter
    def d(self, v):
        self.a = (v >> 8) & 0xFF
        self.b = v & 0xFF

    # ------------------------------------------------------------ flag helpers
    def _set_nz(self, v):
        self.cc &= ~(N | Z)
        if (v & 0xFF) == 0:
            self.cc |= Z
        if v & 0x80:
            self.cc |= N

    def _set_nz16(self, v):
        self.cc &= ~(N | Z)
        if (v & 0xFFFF) == 0:
            self.cc |= Z
        if v & 0x8000:
            self.cc |= N

    def _setc(self, c):
        if c:
            self.cc |= C
        else:
            self.cc &= ~C

    def _setv(self, v):
        if v:
            self.cc |= V
        else:
            self.cc &= ~V

    # ---------------------------------------------------------- memory helpers
    def _fetch(self):
        v = self.bus.read(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def _fetch16(self):
        hi = self._fetch()
        lo = self._fetch()
        return (hi << 8) | lo

    def _push(self, v):
        # 6809 stack law: PREdecrement, then write (S points at the last
        # pushed byte; the next free location is S+1) [C, confirmed against
        # the Dragon32 oracle after the Waterloo ROM's JSR [,S] derailed]
        self.s = (self.s - 1) & 0xFFFF
        self.bus.write(self.s, v & 0xFF)

    def _pop(self):
        v = self.bus.read(self.s)
        self.s = (self.s + 1) & 0xFFFF
        return v

    def _rd(self, ea, size):
        if size == 2:
            return (self.bus.read(ea) << 8) | self.bus.read((ea + 1) & 0xFFFF)
        return self.bus.read(ea)

    def _wr(self, ea, v, size):
        if size == 2:
            self.bus.write(ea, (v >> 8) & 0xFF)
            self.bus.write((ea + 1) & 0xFFFF, v & 0xFF)
        else:
            self.bus.write(ea, v & 0xFF)

    # ------------------------------------------------------ effective address
    def _ea_direct(self):
        return (self.dp << 8) | self._fetch()

    def _ea_extended(self):
        return self._fetch16()

    def _ea_indexed(self):
        """Full indexed postbyte grammar [C].

        bit7 == 0: RR (bits 6-5) + 5-bit signed offset (bits 4-0)
        bit7 == 1: RR (bits 6-5), indirect (bit 4), mode (bits 3-0):
            0 ,R+    1 ,R++   2 ,-R    3 ,--R   4 ,R
            5 B,R    6 A,R    7 illegal
            8 n8,R   9 n16,R  A illegal  B D,R
            C n8,PCR D n16,PCR  E illegal F [n16] ext-indirect
        """
        pb = self._fetch()
        if not (pb & 0x80):
            r = getattr(self, _IDX_REGS[(pb >> 5) & 3])
            return (r + _s5(pb & 0x1F)) & 0xFFFF
        rr = (pb >> 5) & 3
        indirect = bool(pb & 0x10)
        mode = pb & 0x0F
        reg = _IDX_REGS[rr]
        if mode == 0x0:                        # ,R+
            ea = getattr(self, reg)
            setattr(self, reg, (ea + 1) & 0xFFFF)
        elif mode == 0x1:                      # ,R++
            ea = getattr(self, reg)
            setattr(self, reg, (ea + 2) & 0xFFFF)
        elif mode == 0x2:                      # ,-R
            ea = (getattr(self, reg) - 1) & 0xFFFF
            setattr(self, reg, ea)
        elif mode == 0x3:                      # ,--R
            ea = (getattr(self, reg) - 2) & 0xFFFF
            setattr(self, reg, ea)
        elif mode == 0x4:                      # ,R
            ea = getattr(self, reg)
        elif mode == 0x5:                      # B,R
            ea = (getattr(self, reg) + _s8(self.b)) & 0xFFFF
        elif mode == 0x6:                      # A,R
            ea = (getattr(self, reg) + _s8(self.a)) & 0xFFFF
        elif mode == 0x7:
            raise ValueError("illegal indexed postbyte 0x%02x" % pb)
        elif mode == 0x8:                      # n8,R
            ea = (getattr(self, reg) + _s8(self._fetch())) & 0xFFFF
        elif mode == 0x9:                      # n16,R
            ea = (getattr(self, reg) + _s16(self._fetch16())) & 0xFFFF
        elif mode == 0xA:
            raise ValueError("illegal indexed postbyte 0x%02x" % pb)
        elif mode == 0xB:                      # D,R
            ea = (getattr(self, reg) + self.d) & 0xFFFF
        elif mode == 0xC:                      # n8,PCR
            off = _s8(self._fetch())            # fetch first: PC must point
            ea = (self.pc + off) & 0xFFFF       # past the operand byte
        elif mode == 0xD:                      # n16,PCR
            off = _s16(self._fetch16())
            ea = (self.pc + off) & 0xFFFF
        elif mode == 0xE:
            raise ValueError("illegal indexed postbyte 0x%02x" % pb)
        else:                                 # 0xF: [n16] extended indirect
            ea = self._fetch16()
        if indirect:
            hi = self.bus.read(ea)
            lo = self.bus.read((ea + 1) & 0xFFFF)
            ea = (hi << 8) | lo
        return ea

    # ------------------------------------------------------------- arithmetic
    def _add8(self, r, m):
        res = (r + m) & 0xFF
        if ((r & 0xF) + (m & 0xF)) > 0xF:
            self.cc |= H
        else:
            self.cc &= ~H
        self._setc(r + m > 0xFF)
        self._setv((~(r ^ m) & (r ^ res) & 0x80) != 0)
        self._set_nz(res)
        return res

    def _adc8(self, r, m):
        cy = 1 if self.cc & C else 0
        res = (r + m + cy) & 0xFF
        if ((r & 0xF) + (m & 0xF) + cy) > 0xF:
            self.cc |= H
        else:
            self.cc &= ~H
        self._setc(r + m + cy > 0xFF)
        self._setv((~(r ^ m) & (r ^ res) & 0x80) != 0)
        self._set_nz(res)
        return res

    def _sub8(self, r, m):
        res = (r - m) & 0xFF
        self._setc(m > r)
        self._setv(((r ^ m) & (r ^ res) & 0x80) != 0)
        self._set_nz(res)
        return res

    def _sbc8(self, r, m):
        bw = 1 if self.cc & C else 0
        res = (r - m - bw) & 0xFF
        self._setc(m + bw > r)
        self._setv(((r ^ m) & (r ^ res) & 0x80) != 0)
        self._set_nz(res)
        return res

    def _add16(self, r, m):
        res = (r + m) & 0xFFFF
        self._setc(r + m > 0xFFFF)
        self._setv((~(r ^ m) & (r ^ res) & 0x8000) != 0)
        self._set_nz16(res)
        return res

    def _sub16(self, r, m):
        res = (r - m) & 0xFFFF
        self._setc(m > r)
        self._setv(((r ^ m) & (r ^ res) & 0x8000) != 0)
        self._set_nz16(res)
        return res

    def _logic_nz(self, res, size=1):
        self._setv(False)
        if size == 2:
            self._set_nz16(res)
        else:
            self._set_nz(res)

    # ---------------------------------------------------------- shifts etc.
    def _asl(self, v):
        self._setc(v & 0x80)
        res = (v << 1) & 0xFF
        # V = N(result) xor C(new): sign change from bit 7 into carry
        self._setv((res & 0x80) != (v & 0x80))
        self._set_nz(res)
        return res

    def _rol(self, v):
        cy = 1 if self.cc & C else 0
        self._setc(v & 0x80)
        res = ((v << 1) | cy) & 0xFF
        self._setv((res & 0x80) != (v & 0x80))
        self._set_nz(res)
        return res

    def _lsr(self, v):
        self._setc(v & 0x01)
        self._setv(False)
        res = v >> 1
        self._set_nz(res)
        return res

    def _asr(self, v):
        self._setc(v & 0x01)
        res = (v >> 1) | (v & 0x80)
        self._set_nz(res)
        return res

    def _ror(self, v):
        cy = 1 if self.cc & C else 0
        self._setc(v & 0x01)
        res = (v >> 1) | (cy << 7)
        self._set_nz(res)
        return res

    def _neg(self, v):
        res = (0x100 - v) & 0xFF
        self._setc(res != 0)
        self._setv(v == 0x80)
        self._set_nz(res)
        return res

    def _com(self, v):
        res = v ^ 0xFF
        self._setc(True)
        self._setv(False)
        self._set_nz(res)
        return res

    def _dec(self, v):
        res = (v - 1) & 0xFF
        self._setv(v == 0x80)
        self._set_nz(res)
        return res

    def _inc(self, v):
        res = (v + 1) & 0xFF
        self._setv(v == 0x7F)
        self._set_nz(res)
        return res

    # -------------------------------------------------------------- branches
    def _cond(self, code):
        cc = self.cc
        if code == 0x0:
            return True
        if code == 0x1:
            return False
        if code == 0x2:                                  # LSHI
            return not (cc & (C | Z))
        if code == 0x3:                                  # LSHS
            return bool(cc & (C | Z))
        if code == 0x4:                                  # SHCC
            return not (cc & C)
        if code == 0x5:                                  # SHCS
            return bool(cc & C)
        if code == 0x6:                                  # SHNE
            return not (cc & Z)
        if code == 0x7:                                  # SHEQ
            return bool(cc & Z)
        if code == 0x8:                                  # SHVC
            return not (cc & V)
        if code == 0x9:                                  # SHVS
            return bool(cc & V)
        if code == 0xA:                                  # SHPL
            return not (cc & N)
        if code == 0xB:                                  # SHMI
            return bool(cc & N)
        if code == 0xC:                                  # SHGE
            return not ((cc & N) ^ (cc & V) << 1) if False else (bool(cc & N) == bool(cc & V))
        if code == 0xD:                                  # SHLT
            return bool(cc & N) != bool(cc & V)
        if code == 0xE:                                  # SHGT
            return (not (cc & Z)) and (bool(cc & N) == bool(cc & V))
        return (bool(cc & Z)) or (bool(cc & N) != bool(cc & V))  # SHLE

    # ------------------------------------------------------------- interrupts
    def _vector(self, addr):
        hi = self.bus.read(addr)
        lo = self.bus.read((addr + 1) & 0xFFFF)
        return (hi << 8) | lo

    def _interrupt(self, vector, fast=False):
        # 16-bit stack law: HIGH byte at the lower address, so the low
        # byte is pushed first [C, confirmed against the Dragon32 oracle;
        # the Waterloo ROM's PSHS X / PULS A,B idiom derailed otherwise]
        if fast:
            self._push(self.pc & 0xFF)
            self._push((self.pc >> 8) & 0xFF)
            self._push(self.cc)
            self.cc |= F
        else:
            self._push(self.pc & 0xFF)
            self._push((self.pc >> 8) & 0xFF)
            for name in ("u", "y", "x"):
                v = getattr(self, name)
                self._push(v & 0xFF)
                self._push((v >> 8) & 0xFF)
            for name in ("dp", "b", "a"):
                self._push(getattr(self, name))
            self._push(self.cc | E)
            self.cc &= ~E
        self.cc |= I
        self.pc = self._vector(vector)

    def reset(self):
        self.cc = I | F | E
        self.a = self.b = self.dp = 0
        self.x = self.y = self.u = 0
        self.s = 0
        self.waiting = False
        self.pc = self._vector(0xFFFE)

    def _service_pending(self, ignore_masks):
        if self._nmi_pending:
            self._nmi_pending = False
            self._interrupt(0xFFFC)
            return True
        if self.firq_line and (ignore_masks or not (self.cc & F)):
            self._interrupt(0xFFF6, fast=True)
            return True
        if self.irq_line and (ignore_masks or not (self.cc & I)):
            self._interrupt(0xFFF8)
            return True
        return False

    # -------------------------------------------------------------- main loop
    def step(self):
        if self.waiting:
            # SYNC/CWAI: any asserted interrupt is taken, masks ignored [S]
            if self._service_pending(True):
                self.waiting = False
                self.cycles += 7
            return
        if self._nmi_pending or (self.irq_line and not (self.cc & I)) \
                or (self.firq_line and not (self.cc & F)):
            self._service_pending(False)
            return
        op = self._fetch()
        if op in (0x10, 0x11):
            op2 = self._fetch()
            key = (op << 8) | op2
            entry = self._table.get(key)
            self.cycles += 1  # prefix cycle [TBD]
        else:
            key = op
            entry = self._table.get(op)
        if entry is None:
            self.cycles += 1  # unimplemented/illegal: NOP [S]
            return
        handler, mode, size, cycles = entry
        self.cycles += cycles
        if mode == "imm":
            handler(self._fetch() if size == 1 else self._fetch16())
        elif mode == "dir":
            handler(self._ea_direct())
        elif mode == "idx":
            handler(self._ea_indexed())
        elif mode == "ext":
            handler(self._ea_extended())
        else:
            handler()

    def run(self, steps):
        for _ in range(steps):
            self.step()

    # ----------------------------------------------------- handler factories
    def _mk_ld(self, reg, size):
        def h(v):
            if reg == "d":
                self.d = v
            else:
                setattr(self, reg, v)
            self._logic_nz(v, size)

        def h_mem(ea):
            v = self._rd(ea, size)
            if reg == "d":
                self.d = v
            else:
                setattr(self, reg, v)
            self._logic_nz(v, size)
        return h, h_mem

    def _mk_st(self, reg, size):
        def h(ea):
            v = self.d if reg == "d" else getattr(self, reg)
            self._wr(ea, v, size)
            self._logic_nz(v, size)
        return h

    def _mk_alu8(self, fn, reg):
        def h_val(v):
            setattr(self, reg, fn(getattr(self, reg), v))
        return h_val, None

    def _mk_memrw(self, fn):
        def h(ea):
            self.bus.write(ea, fn(self.bus.read(ea)))
        return h

    def _mk_tst(self):
        def h(ea):
            # TST sets N/Z, clears V, and does NOT touch C (6809 law,
            # unlike the 6800 which clears it) [C, per the Dragon32 oracle]
            self._setv(False)
            self._set_nz(self.bus.read(ea))
        return h

    def _mk_jmp(self):
        def h(ea):
            self.pc = ea
        return h

    def _mk_clr(self):
        def h(ea):
            self.bus.write(ea, 0)
            self.cc &= ~(N | V | C)
            self.cc |= Z
        return h

    def _mk_acc(self, fn, name):
        def h():
            setattr(self, name, fn(getattr(self, name)))
        return h

    def _mk_tst_acc(self, name):
        def h():
            # TSTA/TSTB: N/Z set, V cleared, C untouched [C]
            self._setv(False)
            self._set_nz(getattr(self, name))
        return h

    def _mk_clr_acc(self, name):
        def h():
            setattr(self, name, 0)
            self.cc &= ~(N | V | C)
            self.cc |= Z
        return h

    def _mk_cmp16(self, reg):
        def h_val(v):
            self._sub16(getattr(self, reg), v)
        def h_mem(ea):
            self._sub16(getattr(self, reg), self._rd(ea, 2))
        return h_val, h_mem

    def _mk_ldst16(self, reg, st=False):
        if st:
            def h(ea):
                v = getattr(self, reg)
                self._wr(ea, v, 2)
                self._logic_nz(v, 2)
        else:
            def h_val(v):
                setattr(self, reg, v)
                self._logic_nz(v, 2)

            def h_mem(ea):
                setattr(self, reg, self._rd(ea, 2))
                self._logic_nz(getattr(self, reg), 2)
            return h_val, h_mem
        return h, None

    def _mk_branch(self, code, long_):
        def h():
            if long_:
                off = _s16(self._fetch16())
            else:
                off = _s8(self._fetch())
            if self._cond(code):
                self.pc = (self.pc + off) & 0xFFFF
        return h

    def _mk_bsr(self, long_):
        def h():
            if long_:
                off = _s16(self._fetch16())
            else:
                off = _s8(self._fetch())
            ret = self.pc
            self._push(ret & 0xFF)
            self._push((ret >> 8) & 0xFF)
            self.pc = (ret + off) & 0xFFFF
        return h

    def _mk_jsr(self):
        def h(ea):
            ret = self.pc
            self._push(ret & 0xFF)
            self._push((ret >> 8) & 0xFF)
            self.pc = ea
        return h

    # --------------------------------------------------------- inherent ops
    def _daa(self):
        t = self.a
        cor = 0
        if (t & 0x0F) > 9 or (self.cc & H):
            cor |= 0x06
        if (t > 0x99) or (self.cc & C):
            cor |= 0x60
        res = (t + cor) & 0xFF
        self._setc(bool(cor & 0x60) or bool(self.cc & C))
        self._set_nz(res)
        self.a = res

    def _sex(self):
        self.b = 0xFF if self.a & 0x80 else 0x00
        self._setv(False)
        self._set_nz16(self.d)

    def _mul(self):
        self.d = self.a * self.b
        self._setc(self.d & 0x8000)

    def _sync(self):
        self.waiting = True

    def _cwai(self, v):
        self.cc &= v          # CWAI #$EF idiom: clear the I mask, then wait
        self.waiting = True

    def _rts(self):
        hi = self._pop()
        lo = self._pop()
        self.pc = (hi << 8) | lo

    def _rti(self):
        self.cc = self._pop()
        if self.cc & E:
            self.a = self._pop()
            self.b = self._pop()
            self.dp = self._pop()
            hi = self._pop()
            lo = self._pop()
            self.x = (hi << 8) | lo
            hi = self._pop()
            lo = self._pop()
            self.y = (hi << 8) | lo
            hi = self._pop()
            lo = self._pop()
            self.u = (hi << 8) | lo
        hi = self._pop()
        lo = self._pop()
        self.pc = (hi << 8) | lo

    def _get_exg(self, code):
        """Value of EXG/TFR register code, plus its width."""
        if code < 8:
            name = _EXG_NAMES[code]
            return (self.d if name == "d" else getattr(self, name)), 16
        return getattr(self, _EXG_NAMES[code]), 8

    def _set_exg(self, code, v):
        name = _EXG_NAMES[code]
        if name == "d":
            self.d = v
        elif name == "pc":
            self.pc = v & 0xFFFF
        else:
            setattr(self, name, v & (0xFF if code >= 8 else 0xFFFF))

    def _exg_tfr(self, pb, transfer):
        src, dst = (pb >> 4) & 0xF, pb & 0xF
        sval, sw = self._get_exg(src)
        dval, dw = self._get_exg(dst)
        # width conversion: 8->16 duplicates the byte; 16->8 keeps low byte
        def conv(v, from_w, to_w):
            if from_w == to_w:
                return v
            if from_w == 8 and to_w == 16:
                return (v << 8) | v
            return v & 0xFF
        self._set_exg(dst, conv(sval, sw, dw))
        if not transfer:
            self._set_exg(src, conv(dval, dw, sw))

    def _lea(self, reg, ea):
        setattr(self, reg, ea)
        if reg in ("x", "y"):
            self.cc &= ~Z
            if ea == 0:
                self.cc |= Z

    def _push_s(self, pb):
        # Push order is PC, U, Y, X, DP, B, A, CC (CC last, at the lowest
        # address); pull order is the reverse [C, confirmed against the
        # Dragon32 oracle: the Waterloo ROM's JSR [,S] callback trick
        # requires PSHS A,B of D=$BB97 to read back as $BB97 at [S]]
        for i in reversed(range(8)):
            name = _PUSH_ORDER[i]
            if not (pb & (1 << i)):
                continue
            if name in ("a", "b", "cc", "dp"):
                self._push(getattr(self, name))
            else:
                v = self.u if name == "_sp" else getattr(self, name)
                self._push(v & 0xFF)
                self._push((v >> 8) & 0xFF)

    def _pull_s(self, pb):
        # pull order: CC, A, B, DP, X, Y, U/S, PC (reverse of push)
        for i in range(8):
            if not (pb & (1 << i)):
                continue
            name = _PUSH_ORDER[i]
            if name in ("a", "b", "cc", "dp"):
                setattr(self, name, self._pop())
            elif name == "_sp":
                hi = self._pop()
                lo = self._pop()
                self.u = (hi << 8) | lo
            elif name == "pc":
                hi = self._pop()
                lo = self._pop()
                self.pc = (hi << 8) | lo
            else:
                hi = self._pop()
                lo = self._pop()
                setattr(self, name, (hi << 8) | lo)

    def _push_u(self, pb):
        saved = self.s
        self.s = self.u
        self._push_s(pb)
        self.u = self.s
        self.s = saved

    def _pull_u(self, pb):
        saved = self.s
        self.s = self.u
        self._pull_s(pb)
        self.u = self.s
        self.s = saved

    # --------------------------------------------------------------- dispatch
    def _build(self):
        t = {}

        def add(key, handler, mode="inh", size=1, cycles=2):
            t[key] = (handler, mode, size, cycles)

        # ---- byte LD/ST (imm/dir/idx/ext columns) ----
        # LDA: 86/96/A6/B6  LDB: C6/D6/E6/F6
        for base, reg in ((0x86, "a"), (0xC6, "b")):
            hv, hm = self._mk_ld(reg, 1)
            add(base + 0x00, hv, "imm", 1, 2)
            add(base + 0x10, hm, "dir", 1, 4)
            add(base + 0x20, hm, "idx", 1, 4)
            add(base + 0x30, hm, "ext", 1, 5)
        # LDD: CC/DC/EC/FC
        hv, hm = self._mk_ld("d", 2)
        add(0xCC, hv, "imm", 2, 3)
        add(0xDC, hm, "dir", 2, 5)
        add(0xEC, hm, "idx", 2, 5)
        add(0xFC, hm, "ext", 2, 6)
        # LDX: 8E/9E/AE/BE   LDU: CE/DE/EE/FE
        for base, reg in ((0x8E, "x"), (0xCE, "u")):
            hv, hm = self._mk_ld(reg, 2)
            add(base + 0x00, hv, "imm", 2, 3)
            add(base + 0x10, hm, "dir", 2, 5)
            add(base + 0x20, hm, "idx", 2, 5)
            add(base + 0x30, hm, "ext", 2, 6)
        # LDY (10): 108E/109E/10AE/10BE   LDS (10): 10CE/10DE/10EE/10FE
        for base, reg in ((0x108E, "y"), (0x10CE, "s")):
            hv, hm = self._mk_ld(reg, 2)
            add(base + 0x00, hv, "imm", 2, 4)
            add(base + 0x10, hm, "dir", 2, 6)
            add(base + 0x20, hm, "idx", 2, 6)
            add(base + 0x30, hm, "ext", 2, 7)
        # STA: 97/A7/B7  STB: D7/E7/F7  STD: DD/ED/FD
        # STX: 9F/AF/BF  STU: DF/EF/FF  STY: 109F/10AF/10BF  STS: 10DF/10EF/10FF
        for base, reg, w in ((0x97, "a", 1), (0xD7, "b", 1), (0xDD, "d", 2),
                             (0x9F, "x", 2), (0xDF, "u", 2),
                             (0x109F, "y", 2), (0x10DF, "s", 2)):
            stcyc = {0x97: (4, 4, 5), 0xD7: (4, 4, 5), 0xDD: (5, 5, 6),
                     0x9F: (5, 5, 6), 0xDF: (5, 5, 6),
                     0x109F: (6, 6, 7), 0x10DF: (6, 6, 7)}[base]
            add(base + 0x00, self._mk_st(reg, w), "dir", w, stcyc[0])
            add(base + 0x10, self._mk_st(reg, w), "idx", w, stcyc[1])
            add(base + 0x20, self._mk_st(reg, w), "ext", w, stcyc[2])

        # ---- byte ALU ops ----
        # op low nibbles: SUB=0 CMP=1 SBC=2 AND=4 BIT=5 EOR=8 ADC=9 OR=A ADD=B
        alu = {0x0: self._sub8, 0x1: self._sub8,
               0x2: self._sbc8, 0x4: lambda r, m: (self._logic_nz(r & m), r & m)[1],
               0x5: lambda r, m: (self._logic_nz(r & m), r & m)[1],
               0x8: lambda r, m: (self._logic_nz(r ^ m), r ^ m)[1],
               0x9: self._adc8,
               0xA: lambda r, m: (self._logic_nz(r | m), r | m)[1],
               0xB: self._add8}
        for col, reg in ((0x80, "a"), (0xC0, "b")):
            for low, fn in alu.items():
                if low == 0x1:
                    # CMPA/CMPB: flags only, accumulator unchanged
                    def hv(v, reg=reg):
                        self._sub8(getattr(self, reg), v)

                    def hm(ea, reg=reg):
                        self._sub8(getattr(self, reg), self.bus.read(ea))
                else:
                    hv = self._mk_alu8(fn, reg)[0]

                    def hm(ea, fn=fn, reg=reg):
                        setattr(self, reg, fn(getattr(self, reg), self.bus.read(ea)))
                add(col + low, hv, "imm", 1, 2)
                add(col + 0x10 + low, hm, "dir", 1, 4)
                add(col + 0x20 + low, hm, "idx", 1, 4)
                add(col + 0x30 + low, hm, "ext", 1, 5)

        # ---- 16-bit arithmetic ----
        # SUBD: 83/93/A3/B3   ADDD: C3/D3/E3/F3
        for base, fn, cyc in ((0x83, self._sub16, (4, 6, 6, 7)),
                              (0xC3, self._add16, (4, 6, 6, 7))):
            add(base, lambda v, fn=fn: setattr(self, "d", fn(self.d, v)), "imm", 2, cyc[0])

            def hm(ea, fn=fn):
                setattr(self, "d", fn(self.d, self._rd(ea, 2)))
            add(base + 0x10, hm, "dir", 2, cyc[1])
            add(base + 0x20, hm, "idx", 2, cyc[2])
            add(base + 0x30, hm, "ext", 2, cyc[3])
        # CMPX: 8C/9C/AC/BC  CMPD(10 83)  CMPY(10 8C)  CMPU(11 83)  CMPS(11 8C)
        for base, reg, cc in ((0x8C, "x", (4, 6, 6, 7)), (0x1083, "d", (5, 7, 7, 8)),
                              (0x108C, "y", (5, 7, 7, 8)),
                              (0x1183, "u", (5, 7, 7, 8)), (0x118C, "s", (5, 7, 7, 8))):
            hv, hmem = self._mk_cmp16(reg)
            add(base, hv, "imm", 2, cc[0])
            add(base + 0x10, hmem, "dir", 2, cc[1])
            add(base + 0x20, hmem, "idx", 2, cc[2])
            add(base + 0x30, hmem, "ext", 2, cc[3])

        # ---- memory read-modify-write (dir 00-0F / idx 60-6F / ext 70-7F) ----
        memops = {0x0: self._neg, 0x3: self._com, 0x4: self._lsr, 0x6: self._ror,
                  0x7: self._asr, 0x8: self._asl, 0x9: self._rol, 0xA: self._dec,
                  0xC: self._inc}
        for low, fn in memops.items():
            add(low, self._mk_memrw(fn), "dir", 1, 6)
            add(0x60 | low, self._mk_memrw(fn), "idx", 1, 6)
            add(0x70 | low, self._mk_memrw(fn), "ext", 1, 7)
        for base, am, (ct, cj, cc) in ((0x00, "dir", (6, 3, 6)),
                                       (0x60, "idx", (6, 3, 6)),
                                       (0x70, "ext", (7, 3, 7))):
            add(base | 0x0D, self._mk_tst(), am, 1, ct)
            add(base | 0x0E, self._mk_jmp(), am, 1, cj)
            add(base | 0x0F, self._mk_clr(), am, 1, cc)

        # ---- accumulator inherent (40-5F) ----
        for name, base in (("a", 0x40), ("b", 0x50)):
            add(base | 0x00, self._mk_acc(self._neg, name))
            add(base | 0x03, self._mk_acc(self._com, name))
            add(base | 0x04, self._mk_acc(self._lsr, name))
            add(base | 0x06, self._mk_acc(self._ror, name))
            add(base | 0x07, self._mk_acc(self._asr, name))
            add(base | 0x08, self._mk_acc(self._asl, name))
            add(base | 0x09, self._mk_acc(self._rol, name))
            add(base | 0x0A, self._mk_acc(self._dec, name))
            add(base | 0x0C, self._mk_acc(self._inc, name))
            add(base | 0x0D, self._mk_tst_acc(name))
            add(base | 0x0F, self._mk_clr_acc(name))

        # ---- LEA ----
        add(0x30, lambda ea: self._lea("x", ea), "idx", 1, 4)
        add(0x31, lambda ea: self._lea("y", ea), "idx", 1, 4)
        add(0x32, lambda ea: setattr(self, "s", ea), "idx", 1, 4)
        add(0x33, lambda ea: setattr(self, "u", ea), "idx", 1, 4)

        # ---- push/pull ----
        add(0x34, lambda: self._push_s(self._fetch()), "inh", 1, 5)
        add(0x35, lambda: self._pull_s(self._fetch()), "inh", 1, 5)
        add(0x36, lambda: self._push_u(self._fetch()), "inh", 1, 5)
        add(0x37, lambda: self._pull_u(self._fetch()), "inh", 1, 5)

        # ---- branches: 20-2F, long 10 20-2F, LBRA 16, LBSR 17, BSR 8D ----
        for code in range(0x10):
            add(0x20 | code, self._mk_branch(code, False), "inh", 1, 3)
            add(0x1020 | code, self._mk_branch(code, True), "inh", 1, 5)
        add(0x16, self._mk_branch(0x0, True), "inh", 1, 5)
        add(0x17, self._mk_bsr(True), "inh", 1, 9)
        add(0x8D, self._mk_bsr(False), "inh", 1, 7)

        # ---- JSR/JMP ----
        add(0x9D, self._mk_jsr(), "dir", 1, 7)
        add(0xAD, self._mk_jsr(), "idx", 1, 7)
        add(0xBD, self._mk_jsr(), "ext", 1, 8)
        add(0x0E, self._mk_jmp(), "dir", 1, 3)
        add(0x6E, self._mk_jmp(), "idx", 1, 3)
        add(0x7E, self._mk_jmp(), "ext", 1, 3)

        # ---- inherent ----
        add(0x12, lambda: None)                                  # NOP
        add(0x13, self._sync)                                    # SYNC
        add(0x19, self._daa)                                     # DAA
        add(0x1A, lambda v: setattr(self, "cc", self.cc | v), "imm", 1, 3)   # ORCC
        add(0x1C, lambda v: setattr(self, "cc", self.cc & v), "imm", 1, 3)   # ANDCC
        add(0x1D, self._sex)                                     # SEX
        add(0x1E, lambda: self._exg_tfr(self._fetch(), False), "inh", 1, 8)
        add(0x1F, lambda: self._exg_tfr(self._fetch(), True), "inh", 1, 7)
        add(0x39, self._rts, "inh", 1, 5)
        add(0x3A, lambda: setattr(self, "x", (self.x + self.b) & 0xFFFF), "inh", 1, 3)
        add(0x3B, self._rti, "inh", 1, 6)
        add(0x3C, self._cwai, "imm", 1, 21)
        add(0x3D, self._mul, "inh", 1, 11)
        add(0x3F, lambda: self._interrupt(0xFFFA), "inh", 1, 19)         # SWI
        add(0x103F, lambda: self._interrupt(0xFFF4), "inh", 1, 20)       # SWI2
        add(0x113F, lambda: self._interrupt(0xFFF2), "inh", 1, 20)       # SWI3

        return t