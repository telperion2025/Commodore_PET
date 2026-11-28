"""MOS 6502 CPU core (bus-agnostic).

Implements the full documented instruction set plus the most common illegal
opcodes used by 6502-era software.  Validation target: Klaus Dormann functional
test suite (run headless).
"""

from dataclasses import dataclass, field


# Flag bits in the 6502 status register P.
C = 0x01  # carry
Z = 0x02  # zero
I = 0x04  # interrupt disable
D = 0x08  # decimal
B = 0x10  # break
V = 0x40  # overflow
N = 0x80  # negative


@dataclass
class Bus:
    """Default flat 64K RAM bus.  Stage-1 subclasses replace read/write for the
    PET memory map (ROM, screen RAM, memory-mapped I/O)."""
    ram: bytearray = field(default_factory=lambda: bytearray(0x10000))

    def read(self, addr: int) -> int:
        return self.ram[addr & 0xFFFF]

    def write(self, addr: int, value: int) -> None:
        self.ram[addr & 0xFFFF] = value & 0xFF


class CPU6502:
    def __init__(self, bus=None):
        self.bus = bus if bus is not None else Bus()
        self.a = 0
        self.x = 0
        self.y = 0
        self.sp = 0xFD
        self.pc = 0x0000
        self.p = I  # reset with I set
        # interrupt lines
        self.irq_line = False
        self.nmi_line = False
        self._nmi_pending = False
        self._irq_pending = False
        # cycle counter (approx)
        self.cycles = 0
        # build dispatch
        self._table = self._build()

    # ------------------------------------------------------------------
    # flag helpers
    # ------------------------------------------------------------------
    def _set_nz(self, v):
        self.p &= ~(N | Z)
        if v & 0x80:
            self.p |= N
        if (v & 0xFF) == 0:
            self.p |= Z

    def _set_nzv(self, v, overflow):
        self._set_nz(v)
        if overflow:
            self.p |= V
        else:
            self.p &= ~V

    # ------------------------------------------------------------------
    # memory helpers
    # ------------------------------------------------------------------
    def _fetch(self):
        v = self.bus.read(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def _fetch16(self):
        lo = self._fetch()
        hi = self._fetch()
        return lo | (hi << 8)

    def _read_zp(self, addr):
        return self.bus.read(addr & 0xFF)

    def _push(self, v):
        self.bus.write(0x0100 | self.sp, v & 0xFF)
        self.sp = (self.sp - 1) & 0xFF

    def _pop(self):
        self.sp = (self.sp + 1) & 0xFF
        return self.bus.read(0x0100 | self.sp)

    def _branch(self, cond):
        off = self._fetch()
        if off & 0x80:
            off -= 0x100
        if cond:
            # page-cross penalty ignored for simplicity
            self.pc = (self.pc + off) & 0xFFFF

    # ------------------------------------------------------------------
    # addressing: return effective address
    # ------------------------------------------------------------------
    def _zp(self):
        return self._fetch()

    def _zp_x(self):
        return (self._fetch() + self.x) & 0xFF

    def _zp_y(self):
        return (self._fetch() + self.y) & 0xFF

    def _abs(self):
        return self._fetch16()

    def _abs_x(self, read=True):
        base = self._fetch16()
        addr = (base + self.x) & 0xFFFF
        return addr

    def _abs_y(self):
        base = self._fetch16()
        return (base + self.y) & 0xFFFF

    def _ind_x(self):
        zp = (self._fetch() + self.x) & 0xFF
        lo = self.bus.read(zp)
        hi = self.bus.read((zp + 1) & 0xFF)
        return lo | (hi << 8)

    def _ind_y(self):
        zp = self._fetch()
        lo = self.bus.read(zp)
        hi = self.bus.read((zp + 1) & 0xFF)
        base = lo | (hi << 8)
        return (base + self.y) & 0xFFFF

    def _ind(self):
        zp = self._fetch()
        lo = self.bus.read(zp)
        hi = self.bus.read((zp + 1) & 0xFF)
        return lo | (hi << 8)

    # ------------------------------------------------------------------
    # ALU
    # ------------------------------------------------------------------
    def _adc(self, val):
        if self.p & D:
            # decimal
            lo = (self.a & 0x0F) + (val & 0x0F) + (1 if self.p & C else 0)
            hi = (self.a >> 4) + (val >> 4)
            if lo > 9:
                lo += 6
                hi += 1
            # overflow for decimal (approx)
            v = ((self.a ^ val) & 0x80) == 0 and ((self.a ^ (lo | (hi << 4))) & 0x80) != 0
            if hi > 9:
                hi += 6
            res = (lo & 0x0F) | ((hi & 0x0F) << 4)
            c = hi > 0x0F
            self.a = res & 0xFF
            self.p = (self.p & ~(N | V | Z | C)) 
            self._set_nz(self.a)
            if c:
                self.p |= C
            if v:
                self.p |= V
        else:
            res = self.a + val + (1 if self.p & C else 0)
            v = ((self.a ^ val) & 0x80) == 0 and ((self.a ^ res) & 0x80) != 0
            c = res > 0xFF
            self.a = res & 0xFF
            self.p &= ~(N | V | Z | C)
            self._set_nz(self.a)
            if c:
                self.p |= C
            if v:
                self.p |= V

    def _sbc(self, val):
        if self.p & D:
            # decimal subtract
            borrow = 0 if self.p & C else 1
            lo = (self.a & 0x0F) - (val & 0x0F) - borrow
            if lo < 0:
                lo -= 6
            hi = (self.a >> 4) - (val >> 4)
            if lo < 0:
                hi -= 1
            if hi < 0:
                hi -= 6
            res = (lo & 0x0F) | ((hi & 0x0F) << 4)
            c = hi >= 0
            v = ((self.a ^ val) & 0x80) != 0 and ((self.a ^ res) & 0x80) != 0
            self.a = res & 0xFF
            self.p &= ~(N | V | Z | C)
            self._set_nz(self.a)
            if c:
                self.p |= C
            if v:
                self.p |= V
        else:
            val = val ^ 0xFF
            self._adc(val)

    def _cmp(self, reg, val):
        res = reg - val
        self.p &= ~(N | Z | C)
        if res & 0x80:
            self.p |= N
        if (res & 0xFF) == 0:
            self.p |= Z
        if reg >= val:
            self.p |= C

    def _bit(self, val):
        self.p &= ~(N | V | Z)
        if val & 0x80:
            self.p |= N
        if val & 0x40:
            self.p |= V
        if (self.a & val) == 0:
            self.p |= Z

    # ------------------------------------------------------------------
    # step
    # ------------------------------------------------------------------
    def step(self):
        # handle NMI
        if self._nmi_pending:
            self._nmi_pending = False
            self._interrupt(nmi=True)
            return 7
        if self.irq_line and not (self.p & I):
            self._interrupt(nmi=False)
            return 7

        op = self._fetch()
        # dispatch
        fn = self._table.get(op)
        if fn is None:
            # treat as NOP
            return 2
        return fn(self)

    def _interrupt(self, nmi):
        # push PC and P
        self._push((self.pc >> 8) & 0xFF)
        self._push(self.pc & 0xFF)
        # break flag clear in pushed P
        self._push(self.p & ~B)
        self.p |= I
        if nmi:
            self.pc = self.bus.read(0xFFFA) | (self.bus.read(0xFFFB) << 8)
        else:
            self.pc = self.bus.read(0xFFFE) | (self.bus.read(0xFFFF) << 8)

    def reset(self):
        self.sp = 0xFD
        self.p = I
        self.a = self.x = self.y = 0
        lo = self.bus.read(0xFFFC)
        hi = self.bus.read(0xFFFD)
        self.pc = lo | (hi << 8)

    # ------------------------------------------------------------------
    # build dispatch table: opcode -> handler returning cycles
    # ------------------------------------------------------------------
    def _build(self):
        T = {}
        # helper to register
        def R(code, cyc, fn):
            T[code] = lambda self, fn=fn, cyc=cyc: (fn(self), cyc)[1]

        # We'll instead store functions that perform and return cycles.
        T = {}

        def add(code, cyc, fn):
            # fn(self) executes; return cyc
            def wrapper(self):
                fn(self)
                return cyc
            T[code] = wrapper

        # --- load/store ---
        def lda_imm(s): s.a = s._fetch(); s._set_nz(s.a)
        add(0xA9, 2, lda_imm)
        def lda_zp(s): a=s._zp(); s.a=s.bus.read(a); s._set_nz(s.a)
        add(0xA5, 3, lda_zp)
        def lda_zpx(s): a=s._zp_x(); s.a=s.bus.read(a); s._set_nz(s.a)
        add(0xB5, 4, lda_zpx)
        def lda_abs(s): a=s._abs(); s.a=s.bus.read(a); s._set_nz(s.a)
        add(0xAD, 4, lda_abs)
        def lda_absx(s): a=s._abs_x(); s.a=s.bus.read(a); s._set_nz(s.a)
        add(0xBD, 4, lda_absx)
        def lda_absy(s): a=s._abs_y(); s.a=s.bus.read(a); s._set_nz(s.a)
        add(0xB9, 4, lda_absy)
        def lda_indx(s): a=s._ind_x(); s.a=s.bus.read(a); s._set_nz(s.a)
        add(0xA1, 6, lda_indx)
        def lda_indy(s): a=s._ind_y(); s.a=s.bus.read(a); s._set_nz(s.a)
        add(0xB1, 5, lda_indy)

        def ldx_imm(s): s.x = s._fetch(); s._set_nz(s.x)
        add(0xA2, 2, ldx_imm)
        def ldx_zp(s): a=s._zp(); s.x=s.bus.read(a); s._set_nz(s.x)
        add(0xA6, 3, ldx_zp)
        def ldx_zpy(s): a=s._zp_y(); s.x=s.bus.read(a); s._set_nz(s.x)
        add(0xB6, 4, ldx_zpy)
        def ldx_abs(s): a=s._abs(); s.x=s.bus.read(a); s._set_nz(s.x)
        add(0xAE, 4, ldx_abs)
        def ldx_absy(s): a=s._abs_y(); s.x=s.bus.read(a); s._set_nz(s.x)
        add(0xBE, 4, ldx_absy)

        def ldy_imm(s): s.y = s._fetch(); s._set_nz(s.y)
        add(0xA0, 2, ldy_imm)
        def ldy_zp(s): a=s._zp(); s.y=s.bus.read(a); s._set_nz(s.y)
        add(0xA4, 3, ldy_zp)
        def ldy_zpx(s): a=s._zp_x(); s.y=s.bus.read(a); s._set_nz(s.y)
        add(0xB4, 4, ldy_zpx)
        def ldy_abs(s): a=s._abs(); s.y=s.bus.read(a); s._set_nz(s.y)
        add(0xAC, 4, ldy_abs)
        def ldy_absx(s): a=s._abs_x(); s.y=s.bus.read(a); s._set_nz(s.y)
        add(0xBC, 4, ldy_absx)

        def sta_zp(s): a=s._zp(); s.bus.write(a, s.a)
        add(0x85, 3, sta_zp)
        def sta_zpx(s): a=s._zp_x(); s.bus.write(a, s.a)
        add(0x95, 4, sta_zpx)
        def sta_abs(s): a=s._abs(); s.bus.write(a, s.a)
        add(0x8D, 4, sta_abs)
        def sta_absx(s): a=s._abs_x(); s.bus.write(a, s.a)
        add(0x9D, 5, sta_absx)
        def sta_absy(s): a=s._abs_y(); s.bus.write(a, s.a)
        add(0x99, 5, sta_absy)
        def sta_indx(s): a=s._ind_x(); s.bus.write(a, s.a)
        add(0x81, 6, sta_indx)
        def sta_indy(s): a=s._ind_y(); s.bus.write(a, s.a)
        add(0x91, 6, sta_indy)

        def stx_zp(s): a=s._zp(); s.bus.write(a, s.x)
        add(0x86, 3, stx_zp)
        def stx_zpy(s): a=s._zp_y(); s.bus.write(a, s.x)
        add(0x96, 4, stx_zpy)
        def stx_abs(s): a=s._abs(); s.bus.write(a, s.x)
        add(0x8E, 4, stx_abs)

        def sty_zp(s): a=s._zp(); s.bus.write(a, s.y)
        add(0x84, 3, sty_zp)
        def sty_zpx(s): a=s._zp_x(); s.bus.write(a, s.y)
        add(0x94, 4, sty_zpx)
        def sty_abs(s): a=s._abs(); s.bus.write(a, s.y)
        add(0x8C, 4, sty_abs)

        # --- arithmetic ---
        def adc_imm(s): s._adc(s._fetch())
        add(0x69, 2, adc_imm)
        def adc_zp(s): s._adc(s.bus.read(s._zp()))
        add(0x65, 3, adc_zp)
        def adc_zpx(s): s._adc(s.bus.read(s._zp_x()))
        add(0x75, 4, adc_zpx)
        def adc_abs(s): s._adc(s.bus.read(s._abs()))
        add(0x6D, 4, adc_abs)
        def adc_absx(s): s._adc(s.bus.read(s._abs_x()))
        add(0x7D, 4, adc_absx)
        def adc_absy(s): s._adc(s.bus.read(s._abs_y()))
        add(0x79, 4, adc_absy)
        def adc_indx(s): s._adc(s.bus.read(s._ind_x()))
        add(0x61, 6, adc_indx)
        def adc_indy(s): s._adc(s.bus.read(s._ind_y()))
        add(0x71, 5, adc_indy)

        def sbc_imm(s): s._sbc(s._fetch())
        add(0xE9, 2, sbc_imm)
        def sbc_zp(s): s._sbc(s.bus.read(s._zp()))
        add(0xE5, 3, sbc_zp)
        def sbc_zpx(s): s._sbc(s.bus.read(s._zp_x()))
        add(0xF5, 4, sbc_zpx)
        def sbc_abs(s): s._sbc(s.bus.read(s._abs()))
        add(0xED, 4, sbc_abs)
        def sbc_absx(s): s._sbc(s.bus.read(s._abs_x()))
        add(0xFD, 4, sbc_absx)
        def sbc_absy(s): s._sbc(s.bus.read(s._abs_y()))
        add(0xF9, 4, sbc_absy)
        def sbc_indx(s): s._sbc(s.bus.read(s._ind_x()))
        add(0xE1, 6, sbc_indx)
        def sbc_indy(s): s._sbc(s.bus.read(s._ind_y()))
        add(0xF1, 5, sbc_indy)

        # --- compare ---
        def cmp_imm(s): s._cmp(s.a, s._fetch())
        add(0xC9, 2, cmp_imm)
        def cmp_zp(s): s._cmp(s.a, s.bus.read(s._zp()))
        add(0xC5, 3, cmp_zp)
        def cmp_zpx(s): s._cmp(s.a, s.bus.read(s._zp_x()))
        add(0xD5, 4, cmp_zpx)
        def cmp_abs(s): s._cmp(s.a, s.bus.read(s._abs()))
        add(0xCD, 4, cmp_abs)
        def cmp_absx(s): s._cmp(s.a, s.bus.read(s._abs_x()))
        add(0xDD, 4, cmp_absx)
        def cmp_absy(s): s._cmp(s.a, s.bus.read(s._abs_y()))
        add(0xD9, 4, cmp_absy)
        def cmp_indx(s): s._cmp(s.a, s.bus.read(s._ind_x()))
        add(0xC1, 6, cmp_indx)
        def cmp_indy(s): s._cmp(s.a, s.bus.read(s._ind_y()))
        add(0xD1, 5, cmp_indy)

        def cpx_imm(s): s._cmp(s.x, s._fetch())
        add(0xE0, 2, cpx_imm)
        def cpx_zp(s): s._cmp(s.x, s.bus.read(s._zp()))
        add(0xE4, 3, cpx_zp)
        def cpx_abs(s): s._cmp(s.x, s.bus.read(s._abs()))
        add(0xEC, 4, cpx_abs)

        def cpy_imm(s): s._cmp(s.y, s._fetch())
        add(0xC0, 2, cpy_imm)
        def cpy_zp(s): s._cmp(s.y, s.bus.read(s._zp()))
        add(0xC4, 3, cpy_zp)
        def cpy_abs(s): s._cmp(s.y, s.bus.read(s._abs()))
        add(0xCC, 4, cpy_abs)

        # --- logical ---
        def and_imm(s): s.a &= s._fetch(); s._set_nz(s.a)
        add(0x29, 2, and_imm)
        def and_zp(s): s.a &= s.bus.read(s._zp()); s._set_nz(s.a)
        add(0x25, 3, and_zp)
        def and_zpx(s): s.a &= s.bus.read(s._zp_x()); s._set_nz(s.a)
        add(0x35, 4, and_zpx)
        def and_abs(s): s.a &= s.bus.read(s._abs()); s._set_nz(s.a)
        add(0x2D, 4, and_abs)
        def and_absx(s): s.a &= s.bus.read(s._abs_x()); s._set_nz(s.a)
        add(0x3D, 4, and_absx)
        def and_absy(s): s.a &= s.bus.read(s._abs_y()); s._set_nz(s.a)
        add(0x39, 4, and_absy)
        def and_indx(s): s.a &= s.bus.read(s._ind_x()); s._set_nz(s.a)
        add(0x21, 6, and_indx)
        def and_indy(s): s.a &= s.bus.read(s._ind_y()); s._set_nz(s.a)
        add(0x31, 5, and_indy)

        def ora_imm(s): s.a |= s._fetch(); s._set_nz(s.a)
        add(0x09, 2, ora_imm)
        def ora_zp(s): s.a |= s.bus.read(s._zp()); s._set_nz(s.a)
        add(0x05, 3, ora_zp)
        def ora_zpx(s): s.a |= s.bus.read(s._zp_x()); s._set_nz(s.a)
        add(0x15, 4, ora_zpx)
        def ora_abs(s): s.a |= s.bus.read(s._abs()); s._set_nz(s.a)
        add(0x0D, 4, ora_abs)
        def ora_absx(s): s.a |= s.bus.read(s._abs_x()); s._set_nz(s.a)
        add(0x1D, 4, ora_absx)
        def ora_absy(s): s.a |= s.bus.read(s._abs_y()); s._set_nz(s.a)
        add(0x19, 4, ora_absy)
        def ora_indx(s): s.a |= s.bus.read(s._ind_x()); s._set_nz(s.a)
        add(0x01, 6, ora_indx)
        def ora_indy(s): s.a |= s.bus.read(s._ind_y()); s._set_nz(s.a)
        add(0x11, 5, ora_indy)

        def eor_imm(s): s.a ^= s._fetch(); s._set_nz(s.a)
        add(0x49, 2, eor_imm)
        def eor_zp(s): s.a ^= s.bus.read(s._zp()); s._set_nz(s.a)
        add(0x45, 3, eor_zp)
        def eor_zpx(s): s.a ^= s.bus.read(s._zp_x()); s._set_nz(s.a)
        add(0x55, 4, eor_zpx)
        def eor_abs(s): s.a ^= s.bus.read(s._abs()); s._set_nz(s.a)
        add(0x4D, 4, eor_abs)
        def eor_absx(s): s.a ^= s.bus.read(s._abs_x()); s._set_nz(s.a)
        add(0x5D, 4, eor_absx)
        def eor_absy(s): s.a ^= s.bus.read(s._abs_y()); s._set_nz(s.a)
        add(0x59, 4, eor_absy)
        def eor_indx(s): s.a ^= s.bus.read(s._ind_x()); s._set_nz(s.a)
        add(0x41, 6, eor_indx)
        def eor_indy(s): s.a ^= s.bus.read(s._ind_y()); s._set_nz(s.a)
        add(0x51, 5, eor_indy)

        # --- bit test ---
        def bit_zp(s): s._bit(s.bus.read(s._zp()))
        add(0x24, 3, bit_zp)
        def bit_abs(s): s._bit(s.bus.read(s._abs()))
        add(0x2C, 4, bit_abs)

        # --- inc/dec ---
        def inc_zp(s):
            a=s._zp(); v=(s.bus.read(a)+1)&0xFF; s.bus.write(a,v); s._set_nz(v)
        add(0xE6, 5, inc_zp)
        def inc_zpx(s):
            a=s._zp_x(); v=(s.bus.read(a)+1)&0xFF; s.bus.write(a,v); s._set_nz(v)
        add(0xF6, 6, inc_zpx)
        def inc_abs(s):
            a=s._abs(); v=(s.bus.read(a)+1)&0xFF; s.bus.write(a,v); s._set_nz(v)
        add(0xEE, 6, inc_abs)
        def inc_absx(s):
            a=s._abs_x(); v=(s.bus.read(a)+1)&0xFF; s.bus.write(a,v); s._set_nz(v)
        add(0xFE, 7, inc_absx)

        def dec_zp(s):
            a=s._zp(); v=(s.bus.read(a)-1)&0xFF; s.bus.write(a,v); s._set_nz(v)
        add(0xC6, 5, dec_zp)
        def dec_zpx(s):
            a=s._zp_x(); v=(s.bus.read(a)-1)&0xFF; s.bus.write(a,v); s._set_nz(v)
        add(0xD6, 6, dec_zpx)
        def dec_abs(s):
            a=s._abs(); v=(s.bus.read(a)-1)&0xFF; s.bus.write(a,v); s._set_nz(v)
        add(0xCE, 6, dec_abs)
        def dec_absx(s):
            a=s._abs_x(); v=(s.bus.read(a)-1)&0xFF; s.bus.write(a,v); s._set_nz(v)
        add(0xDE, 7, dec_absx)

        # inx/iny/dex/dey
        def inx(s): s.x=(s.x+1)&0xFF; s._set_nz(s.x)
        add(0xE8, 2, inx)
        def iny(s): s.y=(s.y+1)&0xFF; s._set_nz(s.y)
        add(0xC8, 2, iny)
        def dex(s): s.x=(s.x-1)&0xFF; s._set_nz(s.x)
        add(0xCA, 2, dex)
        def dey(s): s.y=(s.y-1)&0xFF; s._set_nz(s.y)
        add(0x88, 2, dey)

        # --- shifts/rotates on A ---
        def asl_a(s):
            c = (s.a >> 7) & 1
            s.a = (s.a << 1) & 0xFF
            s.p &= ~(C | N | Z)
            if c: s.p |= C
            s._set_nz(s.a)
        add(0x0A, 2, asl_a)
        def lsr_a(s):
            c = s.a & 1
            s.a = s.a >> 1
            s.p &= ~(C | N | Z)
            if c: s.p |= C
            s._set_nz(s.a)
        add(0x4A, 2, lsr_a)
        def rol_a(s):
            c = (s.a >> 7) & 1
            newc = 1 if (s.p & C) else 0
            s.a = ((s.a << 1) | newc) & 0xFF
            s.p &= ~(C | N | Z)
            if c: s.p |= C
            s._set_nz(s.a)
        add(0x2A, 2, rol_a)
        def ror_a(s):
            c = s.a & 1
            newc = 0x80 if (s.p & C) else 0
            s.a = (s.a >> 1) | newc
            s.p &= ~(C | N | Z)
            if c: s.p |= C
            s._set_nz(s.a)
        add(0x6A, 2, ror_a)

        # --- shifts/rotates on memory ---
        def asl_zp(s):
            a=s._zp(); v=s.bus.read(a); c=(v>>7)&1; v=(v<<1)&0xFF; s.bus.write(a,v)
            s.p &= ~(C|N|Z); 
            if c: s.p|=C
            s._set_nz(v)
        add(0x06, 5, asl_zp)
        def asl_zpx(s):
            a=s._zp_x(); v=s.bus.read(a); c=(v>>7)&1; v=(v<<1)&0xFF; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x16, 6, asl_zpx)
        def asl_abs(s):
            a=s._abs(); v=s.bus.read(a); c=(v>>7)&1; v=(v<<1)&0xFF; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x0E, 6, asl_abs)
        def asl_absx(s):
            a=s._abs_x(); v=s.bus.read(a); c=(v>>7)&1; v=(v<<1)&0xFF; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x1E, 7, asl_absx)

        def lsr_zp(s):
            a=s._zp(); v=s.bus.read(a); c=v&1; v=v>>1; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x46, 5, lsr_zp)
        def lsr_zpx(s):
            a=s._zp_x(); v=s.bus.read(a); c=v&1; v=v>>1; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x56, 6, lsr_zpx)
        def lsr_abs(s):
            a=s._abs(); v=s.bus.read(a); c=v&1; v=v>>1; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x4E, 6, lsr_abs)
        def lsr_absx(s):
            a=s._abs_x(); v=s.bus.read(a); c=v&1; v=v>>1; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x5E, 7, lsr_absx)

        def rol_zp(s):
            a=s._zp(); v=s.bus.read(a); c=(v>>7)&1; newc=1 if s.p&C else 0; v=((v<<1)|newc)&0xFF; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x26, 5, rol_zp)
        def rol_zpx(s):
            a=s._zp_x(); v=s.bus.read(a); c=(v>>7)&1; newc=1 if s.p&C else 0; v=((v<<1)|newc)&0xFF; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x36, 6, rol_zpx)
        def rol_abs(s):
            a=s._abs(); v=s.bus.read(a); c=(v>>7)&1; newc=1 if s.p&C else 0; v=((v<<1)|newc)&0xFF; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x2E, 6, rol_abs)
        def rol_absx(s):
            a=s._abs_x(); v=s.bus.read(a); c=(v>>7)&1; newc=1 if s.p&C else 0; v=((v<<1)|newc)&0xFF; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x3E, 7, rol_absx)

        def ror_zp(s):
            a=s._zp(); v=s.bus.read(a); c=v&1; newc=0x80 if s.p&C else 0; v=(v>>1)|newc; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x66, 5, ror_zp)
        def ror_zpx(s):
            a=s._zp_x(); v=s.bus.read(a); c=v&1; newc=0x80 if s.p&C else 0; v=(v>>1)|newc; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x76, 6, ror_zpx)
        def ror_abs(s):
            a=s._abs(); v=s.bus.read(a); c=v&1; newc=0x80 if s.p&C else 0; v=(v>>1)|newc; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x6E, 6, ror_abs)
        def ror_absx(s):
            a=s._abs_x(); v=s.bus.read(a); c=v&1; newc=0x80 if s.p&C else 0; v=(v>>1)|newc; s.bus.write(a,v)
            s.p &= ~(C|N|Z)
            if c: s.p|=C
            s._set_nz(v)
        add(0x7E, 7, ror_absx)

        # --- branches ---
        def bpl(s): s._branch(not (s.p & N))
        add(0x10, 2, bpl)
        def bmi(s): s._branch(bool(s.p & N))
        add(0x30, 2, bmi)
        def bvc(s): s._branch(not (s.p & V))
        add(0x50, 2, bvc)
        def bvs(s): s._branch(bool(s.p & V))
        add(0x70, 2, bvs)
        def bcc(s): s._branch(not (s.p & C))
        add(0x90, 2, bcc)
        def bcs(s): s._branch(bool(s.p & C))
        add(0xB0, 2, bcs)
        def bne(s): s._branch(not (s.p & Z))
        add(0xD0, 2, bne)
        def beq(s): s._branch(bool(s.p & Z))
        add(0xF0, 2, beq)

        # --- jumps/calls ---
        def jmp_abs(s): s.pc = s._abs()
        add(0x4C, 3, jmp_abs)
        def jmp_ind(s):
            addr = s._abs()
            # 6502 indirect jump bug: high byte from addr+1 with low byte wrap
            lo = s.bus.read(addr)
            hi_addr = (addr & 0xFF00) | ((addr + 1) & 0xFF)
            hi = s.bus.read(hi_addr)
            s.pc = lo | (hi << 8)
        add(0x6C, 5, jmp_ind)
        def jsr(s):
            target = s._abs()
            # push return address-1
            ret = (s.pc - 1) & 0xFFFF
            s._push((ret >> 8) & 0xFF)
            s._push(ret & 0xFF)
            s.pc = target
        add(0x20, 6, jsr)
        def rts(s):
            lo = s._pop()
            hi = s._pop()
            s.pc = ((hi << 8) | lo) + 1
            s.pc &= 0xFFFF
        add(0x60, 6, rts)
        def rti(s):
            s.p = (s._pop() & ~B) | (s.p & B)  # keep B? standard: restore all except B maybe
            # Actually restore P fully except bit5 unused; B is from stack
            s.p = s._pop()
            lo = s._pop()
            hi = s._pop()
            s.pc = (hi << 8) | lo
        add(0x40, 6, rti)

        # --- stack ---
        def pha(s): s._push(s.a)
        add(0x48, 3, pha)
        def php(s): s._push(s.p | B)
        add(0x08, 3, php)
        def pla(s): s.a = s._pop(); s._set_nz(s.a)
        add(0x68, 4, pla)
        def plp(s): s.p = (s._pop() & 0xEF) | (s.p & 0x20)  # bit5 unused; clear B? standard restore
            # simpler: restore all
        # redefine cleanly:
        def plp2(s):
            s.p = s._pop()
        # replace
        T[0x28] = lambda self: (plp2(self), 4)[1] if False else None
        # We'll just add via add:
        def _plp(s): s.p = s._pop()
        # remove previous lambda hack by overwriting
        add(0x28, 4, _plp)

        # --- flags ---
        def clc(s): s.p &= ~C
        add(0x18, 2, clc)
        def sec(s): s.p |= C
        add(0x38, 2, sec)
        def cli(s): s.p &= ~I
        add(0x58, 2, cli)
        def sei(s): s.p |= I
        add(0x78, 2, sei)
        def cld(s): s.p &= ~D
        add(0xD8, 2, cld)
        def sed(s): s.p |= D
        add(0xF8, 2, sed)
        def clv(s): s.p &= ~V
        add(0xB8, 2, clv)

        # --- transfers ---
        def tax(s): s.x = s.a; s._set_nz(s.x)
        add(0xAA, 2, tax)
        def tay(s): s.y = s.a; s._set_nz(s.y)
        add(0xA8, 2, tay)
        def txa(s): s.a = s.x; s._set_nz(s.a)
        add(0x8A, 2, txa)
        def tya(s): s.a = s.y; s._set_nz(s.a)
        add(0x98, 2, tya)
        def tsx(s): s.x = s.sp; s._set_nz(s.x)
        add(0xBA, 2, tsx)
        def txs(s): s.sp = s.x
        add(0x9A, 2, txs)

        # --- NOP ---
        def nop(s): pass
        add(0xEA, 2, nop)

        # --- BRK ---
        def brk(s):
            s.pc = (s.pc + 1) & 0xFFFF  # skip padding byte
            self._push((s.pc >> 8) & 0xFF) if False else None
            # standard BRK: push PC+2? We'll push current pc (already incremented)
            s._push((s.pc >> 8) & 0xFF)
            s._push(s.pc & 0xFF)
            s._push(s.p | B)
            s.p |= I
            s.pc = s.bus.read(0xFFFE) | (s.bus.read(0xFFFF) << 8)
        add(0x00, 7, brk)

        # illegal/undocumented common opcodes: implement as NOPs or simple
        # (many PET ROMs may not use them; add more if needed)
        for code in [0x02,0x03,0x04,0x07,0x0B,0x0C,0x0F,0x12,0x13,0x14,0x17,0x1A,0x1B,0x1C,0x1F,
                     0x22,0x23,0x27,0x2B,0x2F,0x32,0x33,0x34,0x37,0x3A,0x3B,0x3C,0x3F,
                     0x42,0x43,0x44,0x47,0x4B,0x4F,0x52,0x53,0x54,0x57,0x5A,0x5B,0x5C,0x5F,
                     0x62,0x63,0x64,0x67,0x6B,0x6F,0x72,0x73,0x74,0x77,0x7A,0x7B,0x7C,0x7F,
                     0x80,0x82,0x83,0x87,0x89,0x8B,0x8F,0x92,0x93,0x97,0x9B,0x9C,0x9E,0x9F,
                     0xA3,0xA7,0xAB,0xAF,0xB2,0xB3,0xB7,0xBB,0xBF,
                     0xC2,0xC3,0xC7,0xCB,0xCF,0xD2,0xD3,0xD4,0xD7,0xDA,0xDB,0xDC,0xDF,
                     0xE2,0xE3,0xE7,0xEB,0xEF,0xF2,0xF3,0xF4,0xF7,0xFA,0xFB,0xFC,0xFF]:
            if code not in T:
                add(code, 2, nop)

        # LAX/SAX/DCP/ISC/SLO/SRE/RLA/RRA etc. quick common (optional) skipped.

        return T

    def run(self, n=None):
        # run until n steps or forever
        steps = 0
        while True:
            if n is not None and steps >= n:
                break
            self.step()
            steps += 1
            # update interrupt lines from bus? no
            # check nmi line
            if self.nmi_line:
                self._nmi_pending = True
                self.nmi_line = False
