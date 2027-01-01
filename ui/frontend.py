# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Tk-free frontend controller for the PET 2001."""

class FrontendController:
    def __init__(self, bus, machine):
        self.bus = bus
        self.machine = machine

    def boot(self, steps=200000):
        self.machine.run(steps)
        return self.machine.screen_text()

    def step(self, n=1):
        self.machine.run(n)

    def screen(self):
        return self.machine.screen_text()
