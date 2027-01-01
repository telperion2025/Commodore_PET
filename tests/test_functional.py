# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 20: the Dormann 6502 functional suite as the conformance
gate, in headless checkpoint mode.

The suite (Klaus Dormann, 6502_65C02_functional_tests) is assembled at
$0000 with its entry at $0400 and expects flat 64K RAM.  It signals
success by trapping in a JMP-to-self at $3469; a failure traps in a
branch/JMP-to-self anywhere else (the failing test number is live at
$0200/$0201).  Checkpoint mode polls $0200 periodically so a timeout
reports the test number reached.

Vendoring law [C]: the repo's GitHub push path carries text content
only, so the 65536-byte 6502_functional_test.bin is committed as
tests/6502_functional_test.bin.b64 (87384 chars) and decoded in
memory here.  If a genuine binary is dropped in as
tests/6502_functional_test.bin (same md5) it is used directly.

History [C]: this gate caught a real ADC flag bug — binary ADC
computed N/V from the decimal-adjusted intermediate even with D=0,
and (after that fix) from a self-clobbered A.  Both fixed in
pet6502/core.py _adc per the Bruce Clark law.
"""

import base64
import hashlib
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, "6502_functional_test.bin")
B64 = os.path.join(HERE, "6502_functional_test.bin.b64")
MD5 = "9905ef74087a2ffb67b9d632d0acd6b1"

SUCCESS_PC = 0x3469     # JMP-to-self on success
ENTRY_PC = 0x0400
STEP_BUDGET = 130_000_000   # the suite needs ~31M steps; generous margin
WALL_SECONDS = 240          # hard wall-clock cap for slow machines


def load_suite_image():
    """Return the 64K suite image, or None if it is not vendored."""
    if os.path.exists(BIN):
        image = open(BIN, "rb").read()
    elif os.path.exists(B64):
        image = base64.b64decode(open(B64, "r").read())
    else:
        return None
    if hashlib.md5(image).hexdigest() != MD5:
        raise ValueError("6502 functional suite image md5 mismatch")
    return image


class _FlatRAM:
    """64K flat RAM bus for the functional suite."""

    def __init__(self, image):
        self.ram = bytearray(image) + bytearray(0x10000 - len(image))

    def read(self, addr):
        return self.ram[addr & 0xFFFF]

    def write(self, addr, value):
        self.ram[addr & 0xFFFF] = value & 0xFF


def run_functional():
    """Run the suite; returns (ok, detail)."""
    from pet6502.core import CPU6502
    image = load_suite_image()
    if image is None:
        return False, "suite image not vendored"
    bus = _FlatRAM(image)
    cpu = CPU6502(bus)
    cpu.reset()
    cpu.pc = ENTRY_PC
    cpu.sp = 0xFF
    t0 = time.time()
    steps = 0
    while steps < STEP_BUDGET:
        pc0 = cpu.pc
        cpu.step()
        steps += 1
        if pc0 == cpu.pc:      # instruction kept PC: a trap loop
            if pc0 == SUCCESS_PC and bus.read(pc0) == 0x4C:
                return True, "success trap $3469 at %d steps" % steps
            return False, "trapped at $%04X, test #%d" % (
                pc0, bus.ram[0x0200] | (bus.ram[0x0201] << 8))
        if steps % 20_000_000 == 0:
            # checkpoint: report progress via the live test number
            sys.stderr.write("functional: %dM steps, test #%d\n" % (
                steps // 1_000_000,
                bus.ram[0x0200] | (bus.ram[0x0201] << 8)))
        if steps % 4_000_000 == 0 and time.time() - t0 > WALL_SECONDS:
            return False, "wall-clock budget exhausted at test #%d" % (
                bus.ram[0x0200] | (bus.ram[0x0201] << 8))
    return False, "step budget exhausted at $%04X, test #%d" % (
        cpu.pc, bus.ram[0x0200] | (bus.ram[0x0201] << 8))


class TestDormannFunctional(unittest.TestCase):
    def test_vendored_image(self):
        image = load_suite_image()
        if image is None:
            self.skipTest("functional suite not vendored")
        self.assertEqual(len(image), 65536)

    @unittest.skipUnless(os.path.exists(B64) or os.path.exists(BIN),
                         "functional suite not vendored")
    def test_functional_suite_green(self):
        ok, detail = run_functional()
        self.assertTrue(ok, "Dormann 6502 functional suite: " + detail)


if __name__ == "__main__":
    unittest.main()
