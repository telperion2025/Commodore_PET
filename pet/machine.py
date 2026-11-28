"""PET 2001 machine: frame scheduler, interrupt cadence."""

import os


class Machine2001:
    def __init__(self, bus):
        self.bus = bus
        from pet6502.core import CPU6502
        self.cpu = CPU6502(bus)
        self.cpu.reset()
        self.steps = 0

    def step(self):
        cyc = self.cpu.step()
        if not cyc:
            cyc = 2
        self.bus.tick(cyc)
        # video sync toggle
        if self.steps % 2000 == 1999:
            self.bus.sync ^= 1
        # interrupt lines
        if self.bus.via.irq():
            self.cpu.irq_line = True
        else:
            self.cpu.irq_line = False
        # NMI not used for 2001 boot
        self.steps += 1

    def run(self, n):
        for _ in range(n):
            self.step()

    def screen_text(self):
        rows = []
        scr = self.bus.screen
        cols = len(scr) // 25 if len(scr) >= 25 else 40
        if cols < 40:
            cols = 40
        for r in range(25):
            line = []
            for c in range(cols):
                idx = r * cols + c
                if idx >= len(scr):
                    break
                # PET screen codes are ASCII for 0x20-0x7F; 0x00-0x1F are the
                # graphics glyphs (NOT shifted letters), bit 7 = reverse video.
                code = scr[idx] & 0x7F
                if 0x20 <= code < 0x7F:
                    ch = chr(code)
                elif code == 0x7F:
                    ch = "█"
                else:
                    ch = "·"  # graphics glyph placeholder
                line.append(ch)
            rows.append(''.join(line).rstrip())
        return '\n'.join(rows)


# Generic alias for 4032/8032 buses
Machine = Machine2001
