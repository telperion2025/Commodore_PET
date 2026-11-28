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
        for r in range(25):
            line = []
            for c in range(40):
                code = scr[r * 40 + c] & 0x7F
                if code < 32:
                    ch = chr(code + 64)
                elif code < 64:
                    ch = chr(code)
                elif code < 96:
                    ch = chr(code)  # approx
                else:
                    ch = chr(code)
                line.append(ch)
            rows.append(''.join(line).rstrip())
        return '\n'.join(rows)
