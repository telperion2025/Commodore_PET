# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""SuperPET / MMF 9000 bus: the 6809's 64K address space.

Memory-map law [S, per Andre Fachat's SuperPET page, which derives it from
the schematics; cross-checked against the Waterloo ROM behaviour]:

  $0000-$7FFF  6502 mainboard RAM (32K) - both CPUs share the map
  $8000-$87FF  8032 screen RAM (2K)
  $9000-$9FFF  64K dynamic RAM, banked: 16 x 4K banks, selected by the
               write-only bank register at $EFFC-$EFFD (bits 0-3);
               bit 0 of $EFFE-$EFFF switches $9xxx between the optional
               4K ROM socket (1) and the dynamic RAM (0); cleared on /RES
  $A000-$BFFF  Waterloo ROM (8K)
  $C000-$DFFF  Waterloo ROM (8K)
  $E000-$E7FF  Waterloo ROM (2K)
  $E800-$EFFF  I/O: the 8032's own I/O area ($E8xx: CRTC/VIA/PIA) plus the
               SuperPET registers:
                 $EFF0-$EFF3  6551 ACIA
                 $EFE0-$EFE3  6702 protection chip (dongle) [m93: the
                                full register law is in pet/dongle.py]
                 $EFF8-$EFFB  system latch (w/o):
                                D0 CPU select: 0=6809, 1=6502
                                D1 dynamic-RAM write-protect
                                D3 diagnostic pin on the user port
                              Writes are GATED by the bank latch $EFFC
                              bit 7 (gate open = 1) [m94]
                 $EFFC-$EFFD  bank select (w/o), bits 0-3;
                                bit 7 = system-latch write gate
                 $EFFE-$EFFF  $9xxx ROM(1)/RAM(0) select (w/o), cleared /RES
  $F000-$FFFF  Waterloo ROM (4K, includes the 6809 vectors)

The 6502-mode boot of a SuperPET is a stock 8032 (bus_40xx); this bus only
serves the 6809 side.  CPU switching (m94): the syslatch $EFF8 D0 selects
which CPU drives the shared bus; the incoming CPU is released from RESET,
the other freezes; the PET IRQ line reaches both.  SW2 on the MMF 9000
board hard-wires the 6502 select to the program position, so the latch bit
is the only software path [S: badline superpet.rb/board.rb after Levak
PET-Interfaces.txt, Fachat's SuperPET page, Commodore 324037 schematic].
"""

from pet.bus_40xx import Bus40xx
from pet.dongle import Dongle6702
from pet6809.core import CPU6809


class ACIA6551:
    """MOS 6551 ACIA (RS232), register map per the datasheet [C]:
    $EFF0 data (r: receive, w: transmit), $EFF1 status (read-only),
    $EFF2 command (write), $EFF3 control (read/write).  The Waterloo
    monitor programs command=$6B / control=$36 (2400 baud) at boot and
    uses the line as a device, not the console; TX bytes are captured
    to a log for debugging [S].  A full serial line is a later stage.
    """

    def __init__(self):
        self.ctrl = 0
        self.cmd = 0
        self.status = 0x02   # bit1 TDRE: transmitter ready
        self.rx = bytearray()
        self.tx_log = bytearray()

    def read(self, reg):
        reg &= 3
        if reg == 0:
            if self.rx:
                b = self.rx.pop(0)
                if not self.rx:
                    self.status &= ~0x08
                return b
            return 0
        if reg == 1:
            return self.status
        if reg == 2:
            return self.cmd
        return self.ctrl

    def write(self, reg, value):
        reg &= 3
        value &= 0xFF
        if reg == 0:
            self.tx_log.append(value)
            self.status |= 0x02
        elif reg == 1:
            pass            # status register is read-only
        elif reg == 2:
            self.cmd = value
        else:
            self.ctrl = value

    def send(self, data):
        for b in data:
            self.rx.append(b & 0xFF)
        self.status |= 0x08  # bit3: receive register full


class BusSuperpet:
    """6809-space bus.  Wraps the shared 8032 bus for RAM, screen and the
    $E8xx I/O (keyboard PIA/VIA, CRTC), and layers the SuperPET additions
    on top."""

    def __init__(self, bus8032, waterloo_image):
        self.b = bus8032            # Bus40xx: mainboard RAM/screen/IO
        self.rom = waterloo_image   # 64K Waterloo image (holes 0xFF)
        self.ram64 = bytearray(0x10000)   # 16 x 4K banks at $9xxx
        self.bank = 0
        self.bank_latch = 0         # raw $EFFC byte (bit 7 = syslatch gate)
        self.select9 = 0            # $EFFE bit0: 0=RAM (reset state)
        self.syslatch = 0
        self.acia = ACIA6551()
        self.dongle = Dongle6702(bus8032)   # 6702 protection chip [m93]
        # optional 4K ROM socket at $9xxx (not part of the Waterloo set)
        self.rom9 = None

    def reset(self):
        """[S: Fachat's SuperPET page] /RES clears the write-only
        SuperPET registers: bank select, the $9xxx ROM/RAM select and
        the system latch all power up 0."""
        self.bank = 0
        self.bank_latch = 0
        self.select9 = 0
        self.syslatch = 0
        self.dongle.reset()

    # ---------------------------------------------------------------- state
    @property
    def screen(self):
        return self.b.screen

    @property
    def ram(self):
        return self.b.ram

    # ------------------------------------------------------------------ I/O
    def _superpet_io_read(self, addr):
        if 0xEFE0 <= addr <= 0xEFE3:
            return self.dongle.read(addr - 0xEFE0)
        if 0xEFF0 <= addr <= 0xEFF3:
            return self.acia.read(addr - 0xEFF0)
        if 0xEFF8 <= addr <= 0xEFFB:
            return 0xFF   # system latch: write-only
        if 0xEFFC <= addr <= 0xEFFD:
            return 0xFF   # bank select: write-only
        if 0xEFFE <= addr <= 0xEFFF:
            return 0xFF   # $9xxx select: write-only
        return 0xFF

    def _superpet_io_write(self, addr, value):
        if 0xEFE0 <= addr <= 0xEFE3:
            self.dongle.write(addr - 0xEFE0, value)
            return
        if 0xEFF0 <= addr <= 0xEFF3:
            self.acia.write(addr - 0xEFF0, value)
            return
        if 0xEFF8 <= addr <= 0xEFFB:
            # [m94] System-latch writes are gated by bank-latch bit 7
            # [S: Commodore 324037 schematic; badline board.rb].  D0
            # selects the CPU, D1 write-protects the dynamic RAM (the
            # write() path), D3 pulls the PIA1 PA7 diagnostic sense low.
            if not (self.bank_latch & 0x80):
                return
            self.syslatch = value
            self.b.diag_low = bool(value & 0x08)
            return
        if 0xEFFC <= addr <= 0xEFFD:
            # bank select; the raw byte is kept: bit 7 gates $EFF8 writes
            self.bank_latch = value & 0xFF
            self.bank = value & 0x0F
            return
        if 0xEFFE <= addr <= 0xEFFF:
            self.select9 = value & 0x01
            return

    # -------------------------------------------------------------- traffic
    def read(self, addr):
        addr &= 0xFFFF
        b = self.b
        if addr < 0x9000:
            # mainboard RAM, screen RAM (delegate to the shared 8032 bus;
            # its read also covers the 0x8800-0x8FFF screen mirror as 0xFF)
            return b.read(addr)
        if addr < 0xA000:
            # $9xxx: optional ROM socket or banked 64K RAM
            if self.select9:
                if self.rom9:
                    return self.rom9[addr - 0x9000]
                return 0xFF
            return self.ram64[(self.bank << 12) | (addr - 0x9000)]
        if 0xE800 <= addr <= 0xEFFF:
            if addr >= 0xEFE0:
                return self._superpet_io_read(addr)
            return b.read(addr)   # 8032 I/O: CRTC/VIA/PIA
        return self.rom[addr]

    def write(self, addr, value):
        addr &= 0xFFFF
        value &= 0xFF
        b = self.b
        if addr < 0x9000:
            b.write(addr, value)
            return
        if addr < 0xA000:
            if self.select9:
                return   # ROM socket: not writable
            if self.syslatch & 0x02:
                return   # system latch D1: dynamic-RAM write-protect
            self.ram64[(self.bank << 12) | (addr - 0x9000)] = value
            return
        if 0xE800 <= addr <= 0xEFFF:
            if addr >= 0xEFE0:
                self._superpet_io_write(addr, value)
                return
            b.write(addr, value)
            return
        # Waterloo ROM area: not writable


class BusSuperpet6502View:
    """6502-space view of the SuperPET (m94).  The 6502 sees the stock
    8032 map through the shared bus (RAM, screen, ROM, $E8xx PIA/VIA/
    CRTC), EXCEPT $EFE0-$EFFF, which are the SuperPET registers (6702
    dongle, ACIA, syslatch, bank select, $9xxx select) [S: the 324037
    schematic decodes the register block for whichever CPU is active]."""

    def __init__(self, bus):
        self._bus = bus          # the BusSuperpet
        # attributes the machine/tests poke on the shared bus:
        self.b = bus.b

    def read(self, addr):
        addr &= 0xFFFF
        if 0xEFE0 <= addr <= 0xEFFF:
            return self._bus._superpet_io_read(addr)
        return self._bus.b.read(addr)

    def write(self, addr, value):
        addr &= 0xFFFF
        value &= 0xFF
        if 0xEFE0 <= addr <= 0xEFFF:
            self._bus._superpet_io_write(addr, value)
            return
        self._bus.b.write(addr, value)


from pet.machine import frame_cycles


class MachineSuperpet:
    """SuperPET with CPU switching (m94).  Waterloo ROM boots from the
    6809 reset vector ($FFFE -> $FF00) and prints its menu to the shared
    8032 screen RAM.  The syslatch $EFF8 D0 (gate $EFFC bit 7 open)
    selects the active CPU: the incoming CPU is released from RESET, the
    other freezes; the PET IRQ line reaches both."""

    def __init__(self, bus):
        self.bus = bus
        if hasattr(bus, "reset"):
            bus.reset()
        self.cpu = CPU6809(bus)
        self.cpu.reset()
        self.cpu6502 = None        # created lazily on first switch
        self.active_cpu = self.cpu
        self.steps = 0
        b = self.bus.b
        b.sync = 1
        if hasattr(b.pia1, "cb1_w"):
            b.pia1.cb1_w(1)
        self._next_sync = b.cycles + frame_cycles(b) // 2

    def _ensure_6502(self):
        """Create the 6502 (with its stock-8032 bus view) on demand."""
        if self.cpu6502 is None:
            from pet6502.core import CPU6502
            self.cpu6502 = CPU6502(BusSuperpet6502View(self.bus))
        return self.cpu6502

    def _switch_to(self, cpu):
        """[S: 324037 schematic] the incoming CPU starts from RESET."""
        if cpu is self.active_cpu:
            return
        cpu.reset()
        self.active_cpu = cpu

    def step(self):
        # syslatch D0: 1 = 6502 drives the bus, 0 = 6809 [m94]
        want = self._ensure_6502() if (self.bus.syslatch & 1) else self.cpu
        self._switch_to(want)
        cpu = self.active_cpu
        if cpu is self.cpu:
            before = cpu.cycles
            cpu.step()
            cycles = (cpu.cycles - before) or 1
        else:
            cycles = cpu.step()
            if not cycles:
                cycles = 2
        b = self.bus.b
        b.tick(cycles)
        # video sync toggle (60Hz cadence, same law as Machine2001): the
        # Waterloo monitor's idle loop SYNCs waiting for this interrupt
        if b.cycles >= self._next_sync:
            b.sync ^= 1
            if hasattr(b.pia1, "cb1_w"):
                b.pia1.cb1_w(b.sync)
            self._next_sync += frame_cycles(b) // 2
        # PET IRQ line reaches both CPUs; only the active one samples it
        pia_irq = b.pia1.irq() if hasattr(b.pia1, "irq") else False
        cpu.irq_line = pia_irq or b.via.irq()
        if self.cpu6502 is not None and self.cpu6502 is not cpu:
            self.cpu6502.irq_line = pia_irq or b.via.irq()
        self.steps += 1
    # Waterloo monitor's own scan (press each row/col, read the echo) [S].
    # A keypress pulls the matrix bit LOW; key_rows[row] bit col = 0.
    # (0,5) also emits space and several positions emit Return (business
    # keyboard has return/enter/keypad-enter); (6,3)/(6,4) are '.' keys.
    KEYMAP = {
        '1': (1, 0), '2': (0, 0), '3': (9, 1), '4': (1, 1),
        '5': (0, 1), '6': (9, 2), '7': (1, 2), '8': (0, 2),
        '9': (9, 3), '0': (1, 3),
        'a': (3, 0), 'b': (6, 2), 'c': (6, 1), 'd': (3, 1),
        'e': (5, 1), 'f': (2, 2), 'g': (3, 2), 'h': (2, 3),
        'i': (4, 5), 'j': (3, 3), 'k': (2, 5), 'l': (3, 5),
        'm': (8, 3), 'n': (7, 2), 'o': (5, 5), 'p': (4, 6),
        'q': (5, 0), 'r': (4, 2), 's': (2, 1), 't': (5, 2),
        'u': (5, 3), 'v': (7, 1), 'w': (4, 1), 'x': (8, 1),
        'y': (4, 3), 'z': (7, 0),
        '-': (0, 3), ',': (7, 3), '/': (8, 6), ' ': (8, 2),
        ':': (9, 5), ';': (2, 6), '@': (3, 6), '[': (5, 6),
        '\\': (4, 4), ']': (2, 4), '^': (1, 5), '_': (9, 0),
        '\r': (0, 6),
    }
    SHIFT = (6, 6)     # held while typing gives uppercase [C, observed]

    def run(self, n):
        for _ in range(n):
            self.step()

    def run_cycles(self, n):
        """Run whole instructions until at least n bus cycles elapse."""
        end = self.bus.b.cycles + n
        while self.bus.b.cycles < end:
            self.step()

    # ---------------------------------------------------------- keyboard
    def press(self, row, col):
        """Hold the matrix key at (row, col) down (bit pulled low)."""
        self.bus.b.key_rows[row] &= ~(1 << col) & 0xFF

    def release(self, row, col):
        self.bus.b.key_rows[row] |= (1 << col)

    def type_text(self, text, hold=30000, gap=8000):
        """Type an ASCII string through the keyboard matrix, as the
        Waterloo monitor's own scan reads it.  Uppercase is typed by
        holding SHIFT (6,6); lowercase letters, digits, space and
        Return all work."""
        for ch in text:
            if ch.isupper():
                key = ch.lower()
                row_s, col_s = self.SHIFT
                self.press(row_s, col_s)
                # SHIFT leads the key by a frame (see Machine2001.type_text)
                self.run_cycles(frame_cycles(self.bus.b))
            else:
                key = ch
            rc = self.KEYMAP.get(key)
            if rc is None:
                raise ValueError("no matrix position for %r" % ch)
            row, col = rc
            self.press(row, col)
            self.run(hold)
            self.release(row, col)
            if ch.isupper():
                self.run_cycles(frame_cycles(self.bus.b))
                self.release(row_s, col_s)
            self.run(gap)

    def screen_text(self):
        """Decode the 2K screen.  The SuperPET's own character ROM
        (characters.901640-01) is ASCII-ordered, so the Waterloo monitor
        writes plain ASCII bytes into screen RAM."""
        rows = []
        scr = self.bus.screen
        cols = 80
        for r in range(25):
            line = []
            for c in range(cols):
                idx = r * cols + c
                if idx >= len(scr):
                    break
                ch = scr[idx] & 0x7F
                line.append(chr(ch) if 0x20 <= ch < 0x7F else
                            ("\x00" if ch == 0 else " "))
            rows.append(''.join(line).replace("\x00", "").rstrip())
        return '\n'.join(rows)
