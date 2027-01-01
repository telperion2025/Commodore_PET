# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""PET 2001 machine: frame scheduler, interrupt cadence."""

import os

# Video frame length in CPU cycles for boards without a CRTC (2001/3032):
# 1 MHz CPU clock / 60 Hz NTSC vertical refresh.
DEFAULT_FRAME_CYCLES = 16667


def frame_cycles(bus):
    """Cycles per video frame: the CRTC program when there is one."""
    crtc = getattr(bus, "crtc", None)
    if crtc is not None and hasattr(crtc, "frame_cycles"):
        n = crtc.frame_cycles()
        if n:
            return n
    return DEFAULT_FRAME_CYCLES


class Machine2001:
    def __init__(self, bus):
        self.bus = bus
        from pet6502.core import CPU6502
        self.cpu = CPU6502(bus)
        self.cpu.reset()
        self.steps = 0
        bus.sync = 1
        bus.pia1.cb1_w(1)
        # the sync line toggles every half frame, timed by bus cycles
        self._next_sync = bus.cycles + frame_cycles(bus) // 2

    def step(self):
        cyc = self.cpu.step()
        if not cyc:
            cyc = 2
        self.bus.tick(cyc)
        # video sync toggle -> PIA1 CB1 interrupt source.  Timed in bus
        # cycles (not instructions) so the jiffy clock runs at the real
        # frame rate: 60 Hz on the 2001/3032, the CRTC program's rate on
        # the 4032/8032.
        if self.bus.cycles >= self._next_sync:
            self.bus.sync ^= 1
            self.bus.pia1.cb1_w(self.bus.sync)
            self._next_sync += frame_cycles(self.bus) // 2
        # interrupt lines: PIA1 (CB1/CB2/CA1/CA2) or VIA. No step-count gate:
        # the corrected PIA law only asserts IRQ when a flag AND its enable
        # bit are set, so the ROM itself gates when interrupts start flowing.
        pia_irq = self.bus.pia1.irq() if hasattr(self.bus.pia1, "irq") else False
        if pia_irq or self.bus.via.irq():
            self.cpu.irq_line = True
        else:
            self.cpu.irq_line = False
        # NMI not used for 2001 boot
        self.steps += 1

    def run(self, n):
        for _ in range(n):
            self.step()

    def run_cycles(self, n):
        """Run whole instructions until at least n bus cycles elapse."""
        end = self.bus.cycles + n
        while self.bus.cycles < end:
            self.step()

    def press(self, row, col):
        """Hold the matrix key at (row, col) down (bit pulled low)."""
        self.bus.key_rows[row] &= ~(1 << col) & 0xFF

    def release(self, row, col):
        self.bus.key_rows[row] |= (1 << col)

    def _keymap(self):
        """Milestone 47: the 4032 graphics keyboard remap.  The 4032
        (Bus40xx, 1K/40-column screen) uses MATRIX_4032; the 8032
        (Bus40xx, 2K/80-column screen) uses MATRIX_8032 (milestone
        27); the 2001 keeps the chiclet map.

        Milestone 32 [C, empirical]: the 3032 (Bus2001 with 32K RAM —
        BASIC 2, no CRTC, edit-2-n.901447-24 editor) uses the SAME
        graphics matrix as the 4032 — verified by holding every
        (row,col) on the booted 3032 and reading the echo: letters
        echo the shifted-letter screen set $01-$1A, digits/punctuation
        echo ASCII, @[\\]^_ echo $00/$1B-$1F, and the four
        PETdoc-disputed positions (0,4)/(1,4)/(1,3)/(1,2) echo
        ( ) \\($1C) ' exactly like the 901498-01 editor."""
        from pet.bus_2001 import Bus2001
        from pet.bus_40xx import Bus40xx
        if (isinstance(self.bus, Bus2001) and not isinstance(self.bus, Bus40xx)
                and getattr(self.bus, "ram_size", 0) >= 0x8000):
            from pet.keyboard import KEYMAP_4032
            return KEYMAP_4032
        if isinstance(self.bus, Bus40xx) and len(self.bus.screen) >= 2048:
            from pet.keyboard import KEYMAP_8032
            return KEYMAP_8032
        if isinstance(self.bus, Bus40xx) and len(self.bus.screen) <= 1024:
            from pet.keyboard import KEYMAP_4032
            return KEYMAP_4032
        from pet.keyboard import KEYMAP_2001
        return KEYMAP_2001

    def _return_pos(self):
        """RETURN sits at (6,5) on the chiclet and graphics keyboards
        but at (3,4) on the 8032 business keyboard [C, milestone 27]."""
        from pet.bus_40xx import Bus40xx
        if isinstance(self.bus, Bus40xx) and len(self.bus.screen) >= 2048:
            return (3, 4)
        return (6, 5)

    def type_text(self, text, hold=60000, gap=8000):
        """Type a string through the machine's keyboard matrix as the
        ROM editor's own scan reads it (milestones 23/28/47).  The
        keymap is chosen per machine (2001 chiclet vs 4032 graphics);
        both share the special-key positions, so RETURN is (6,5) on
        every PET.  Uppercase letters, digits, punctuation and space
        all type unshifted [C].  '\\r' or '\\n' presses RETURN.
        """
        keymap = self._keymap()
        for ch in text:
            if ch in "\r\n":
                pos = self._return_pos()
                shift = None
            else:
                pos = keymap.get(ch.upper())
                shift = None
                if pos is None:
                    shifted = self._shifted_keymap()
                    spos = shifted.get(ch.upper()) if shifted else None
                    if spos is not None:
                        pos, shift = spos, self._shift_pos()
            if pos is None:
                raise ValueError("no matrix position for %r" % ch)
            # SHIFT goes down a frame before the key and comes up a frame
            # after it: pressed together, a keyboard scan already past the
            # SHIFT row would read the key unshifted.
            if shift:
                self.press(*shift)
                self.run_cycles(frame_cycles(self.bus))
            self.press(*pos)
            self.run(hold)
            self.release(*pos)
            if shift:
                self.run_cycles(frame_cycles(self.bus))
                self.release(*shift)
            self.run(gap)

    def _shifted_keymap(self):
        """Shifted legends for characters with no unshifted key
        (milestone 27, 8032 business keyboard only)."""
        from pet.bus_40xx import Bus40xx
        if isinstance(self.bus, Bus40xx) and len(self.bus.screen) >= 2048:
            from pet.keyboard import SHIFTED_8032
            return SHIFTED_8032
        return None

    def _shift_pos(self):
        """L-SHIFT position for the machine's keyboard."""
        from pet.bus_40xx import Bus40xx
        if isinstance(self.bus, Bus40xx) and len(self.bus.screen) >= 2048:
            return (6, 0)      # business-keyboard SHIFT [C, milestone 27]
        return (8, 0)          # chiclet/graphics SHIFT (8,0)

    def screen_text(self):
        rows = []
        scr = self.bus.screen
        # 1K screen = 40 columns x 25 rows; 2K screen = 80 columns x 25 rows
        cols = 80 if len(scr) >= 2048 else 40
        # Milestone 53: on a CRTC bus the display window follows the 6545
        # program (pet/crtc.py) — R12/R13 start address (offset law, scaled
        # x2 on the 8032's doubled-fetch board) and R1-derived column count
        # (2 x R1 with two_byte_fetch).  Before the ROM programs the CRTC
        # (or on a non-CRTC bus) fall back to the screen-size heuristic.
        base = 0
        crtc = getattr(self.bus, "crtc", None)
        if crtc is not None and crtc.display_columns:
            cols = crtc.display_columns
            base = crtc.video_start_offset() % len(scr)
        for r in range(25):
            line = []
            for c in range(cols):
                idx = base + r * cols + c
                if idx >= len(scr):
                    # the display window wraps through screen RAM
                    idx %= len(scr)
                # PET screen-code law (BASIC 1..4): 0x00-0x1F are the
                # shifted-letter set (@A-Z[\]^_), 0x20-0x5F is ASCII,
                # 0x60-0x7F are the graphics glyphs. Bit 7 = reverse video.
                # [C verified empirically 2026-11-28: the real BASIC 1 ROM
                # writes "COMMODORE" as codes 0x03..0x0F.]
                code = scr[idx] & 0x7F
                if 0x20 <= code < 0x60:
                    ch = chr(code)
                elif code < 0x20:
                    ch = chr(code + 64)
                else:
                    ch = "·"  # graphics glyph placeholder
                line.append(ch)
            rows.append(''.join(line).rstrip())
        return '\n'.join(rows)


# Generic alias for 4032/8032 buses
Machine = Machine2001
