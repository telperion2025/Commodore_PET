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
                 $EFE0-$EFE3  6702 protection chip (dongle) [TBD]
                 $EFF8-$EFFB  system latch (w/o):
                                D0 CPU select: 0=6809, 1=6502
                                D1 dynamic-RAM write-protect
                                D3 diagnostic pin on the user port
                 $EFFC-$EFFD  bank select (w/o), bits 0-3;
                                bit 7 low = write-protect system latch
                 $EFFE-$EFFF  $9xxx ROM(1)/RAM(0) select (w/o), cleared /RES
  $F000-$FFFF  Waterloo ROM (4K, includes the 6809 vectors)

The 6502-mode boot of a SuperPET is a stock 8032 (bus_40xx); this bus only
serves the 6809 side.
"""

from pet.bus_40xx import Bus40xx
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
        self.select9 = 0            # $EFFE bit0: 0=RAM (reset state)
        self.syslatch = 0
        self.acia = ACIA6551()
        # optional 4K ROM socket at $9xxx (not part of the Waterloo set)
        self.rom9 = None

    def reset(self):
        """[S: Fachat's SuperPET page] /RES clears the write-only
        SuperPET registers: bank select, the $9xxx ROM/RAM select and
        the system latch all power up 0."""
        self.bank = 0
        self.select9 = 0
        self.syslatch = 0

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
            # 6702 protection chip: undocumented [TBD].  Return 0xFF;
            # if a Waterloo ROM checks it, this is the knob to adjust.
            return 0xFF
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
            return          # 6702: ignore [TBD]
        if 0xEFF0 <= addr <= 0xEFF3:
            self.acia.write(addr - 0xEFF0, value)
            return
        if 0xEFF8 <= addr <= 0xEFFB:
            # D0=1 would power up the 6502: modelled as a flag only [TBD]
            self.syslatch = value
            return
        if 0xEFFC <= addr <= 0xEFFD:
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


class MachineSuperpet:
    """SuperPET in 6809 mode: Waterloo ROM boots from the 6809 reset vector
    ($FFFE -> $FF00) and prints its menu to the shared 8032 screen RAM.
    The 6502 side stays parked (syslatch D0); switching CPUs is [TBD]."""

    # Unshifted business-keyboard matrix, observed empirically against the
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

    def __init__(self, bus):
        self.bus = bus
        if hasattr(bus, "reset"):
            bus.reset()
        self.cpu = CPU6809(bus)
        self.cpu.reset()
        self.steps = 0
        b = self.bus.b
        b.sync = 1
        if hasattr(b.pia1, "cb1_w"):
            b.pia1.cb1_w(1)

    def step(self):
        self.cpu.step()
        b = self.bus.b
        b.tick(2)
        # video sync toggle (60Hz cadence, same law as Machine2001): the
        # Waterloo monitor's idle loop SYNCs waiting for this interrupt
        if self.steps % 1000 == 999:
            b.sync ^= 1
            if hasattr(b.pia1, "cb1_w"):
                b.pia1.cb1_w(b.sync)
        pia_irq = b.pia1.irq() if hasattr(b.pia1, "irq") else False
        self.cpu.irq_line = pia_irq or b.via.irq()
        self.steps += 1

    def run(self, n):
        for _ in range(n):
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
