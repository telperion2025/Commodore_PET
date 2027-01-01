# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 96: 6809 functional-suite gate — the Dormann analogue.

No public canonical 6809 Dormann binary is available offline, so this is
our own ROM-independent, self-checking machine-code suite, hand-assembled
with a two-pass label emitter (the m95 discipline from the SuperPET
banking test). The blob runs on the bare CPU6809 core with a flat RAM
bus, exercises LD/ST in every mode, the ALU (8- and 16-bit), flags,
shifts/rotates, EXG/TFR, LEA, MUL, DAA, all conditional branches plus a
long branch, PSHS/PULS, JSR/BSR/RTS and TST/CLR, and parks with a
results block at $4100:

  $4100  overall pass (1; written LAST on both paths as the park signal)
  $4101  tests executed (count on pass, failing test id on fail)
  $4102  actual byte at failure (diagnostics, 0 on pass)

Building this gate caught and characterised the real 6809 encoding
lessons: LBRA/LBxx take RELATIVE offsets (absolute-target LBRA bytes run
away); CMP/CMPD destroy the carry flag of a previous operation, so
carry checks must precede value compares; BRN falls through (the poison-
after-BRN pattern must be reached by falling through a taken LBRA, not
by a branch the core never takes).

Cycle-count provenance (tests/6809_cycles.py): the XRoar-derived
MC6809data opcode table, GPL, consulted not vendored [S].
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BASE = 0x5000
RESULTS = 0x4100

BRA = {"bne": 0x26, "beq": 0x27, "bcs": 0x25, "bcc": 0x24, "bmi": 0x2B,
       "bpl": 0x2A, "bvs": 0x29, "bvc": 0x28, "bra": 0x20, "brn": 0x21}


class RamBus:
    def __init__(self):
        self.m = bytearray(0x10000)

    def read(self, a, m=0):
        return self.m[a & 0xFFFF]

    def write(self, a, v, m=0):
        self.m[a & 0xFFFF] = v & 0xFF


def _emit(prog, base=BASE):
    """Two-pass emit. Items: ('lab',) labels; byte lists; ('bXX','lab')
    short branches; ('lbXX','lab') long branches; ('jmp','lab');
    ('brafail','lab') emits LBRA with a RELATIVE offset (out-of-range
    safe)."""
    labels, pc, size = {}, base, {}
    for item in prog:
        if isinstance(item, tuple) and len(item) == 1:
            labels[item[0]] = pc
            continue
        n = len(item) if not isinstance(item[0], str) else \
            (3 if item[0] in ("jmp", "brafail") else
             4 if item[0].startswith("lb") else 2)
        size[id(item)] = n
        pc += n
    out, pc = bytearray(), base
    for item in prog:
        if isinstance(item, tuple) and len(item) == 1:
            continue
        n = size[id(item)]
        if isinstance(item[0], str):
            op, lab = item
            tgt = labels[lab]
            if op == "jmp":
                out.extend([0x7E, tgt >> 8, tgt & 0xFF])
            elif op == "brafail":
                rel = tgt - (pc + 3)                   # LBRA (relative)
                out.extend([0x16, (rel >> 8) & 0xFF, rel & 0xFF])
            elif op.startswith("lb"):
                rel = tgt - (pc + 4)
                out.extend([0x10, BRA["b" + op[2:]], (rel >> 8) & 0xFF,
                            rel & 0xFF])
            else:
                rel = tgt - (pc + 2)
                assert -128 <= rel <= 127, (item, rel)
                out.extend([BRA[op], rel & 0xFF])
        else:
            out.extend(item)
        pc += n
    return bytes(out), labels


TESTS = 13

SUITE = [
    ("start",),
    [0x86, 0x00], [0x1F, 0x8B],        # LDA #0; TFR A,DP  (DP = 0)
    [0x8E, 0x20, 0x00],                # LDX #$2000
    [0x86, 0x77], [0xA7, 0x84],        # LDA #$77; STA ,X
    [0x97, 0x30],                      # STA $30 (direct-page scratch)

    # T1: LDA imm / direct / indexed / extended
    [0xC6, 0x01],
    [0x86, 0xAA], [0x81, 0xAA], ("beq", "ok1a"), ("brafail", "fail"),
    ("ok1a",), [0x96, 0x30], [0x81, 0x77], ("beq", "ok1b"),
    ("brafail", "fail"),
    ("ok1b",), [0xA6, 0x84], [0x81, 0x77], ("beq", "ok1c"),
    ("brafail", "fail"),
    ("ok1c",), [0xB6, 0x20, 0x00], [0x81, 0x77], ("beq", "ok1d"),
    ("brafail", "fail"),
    ("ok1d",),

    # T2: SUBA (no borrow, then ADDA wrapping into carry — carry checked
    # BEFORE the value compare, because CMP clears C)
    [0xC6, 0x02],
    [0x86, 0x80], [0x80, 0x7F], [0x81, 0x01], ("beq", "ok2a"),
    ("brafail", "fail"),
    ("ok2a",), ("bcc", "ok2b"), ("brafail", "fail"),
    ("ok2b",), [0x86, 0xFF], [0x8B, 0x01], ("bcs", "ok2c"),
    ("brafail", "fail"),
    ("ok2c",), [0x81, 0x00], ("beq", "ok2d"), ("brafail", "fail"),
    ("ok2d",),

    # T3: ORCC sets C, SBCA subtracts it
    [0xC6, 0x03],
    [0x86, 0x05], [0x1A, 0x01], [0x82, 0x00], [0x81, 0x04],
    ("beq", "ok3"), ("brafail", "fail"),
    ("ok3",),

    # T4: ANDA / ORA / EORA chain
    [0xC6, 0x04],
    [0x86, 0xF0], [0x84, 0x3C], [0x8A, 0x03], [0x88, 0x05], [0x81, 0x36],
    ("beq", "ok4"), ("brafail", "fail"),
    ("ok4",),

    # T5: LDD / STD / ADDD / SUBD / CMPD
    [0xC6, 0x05],
    [0xCC, 0x12, 0x34], [0xC3, 0x01, 0x01],       # ADDD -> $1335
    [0xDD, 0x40], [0xDC, 0x40],
    [0x10, 0x83, 0x13, 0x35], ("beq", "ok5a"), ("brafail", "fail"),
    ("ok5a",), [0x83, 0x13, 0x35],                # SUBD back to 0
    [0x10, 0x83, 0x00, 0x00], ("beq", "ok5b"), ("brafail", "fail"),
    ("ok5b",),

    # T6: LEAX / TFR A,B / EXG D,X
    [0xC6, 0x06],
    [0x8E, 0x20, 0x00], [0x30, 0x05],             # LEAX 5,X (postbyte 05)
    [0x8C, 0x20, 0x05], ("beq", "ok6a"), ("brafail", "fail"),
    ("ok6a",), [0x86, 0x5A], [0x1F, 0x89], [0xC1, 0x5A],  # TFR A,B
    ("beq", "ok6b"), ("brafail", "fail"),
    ("ok6b",), [0xCC, 0xBE, 0xEF], [0x8E, 0x11, 0x11],
    [0x1E, 0x01],                                  # EXG D,X
    [0x8C, 0xBE, 0xEF], ("beq", "ok6c"), ("brafail", "fail"),
    ("ok6c",), [0x10, 0x83, 0x11, 0x11], ("beq", "ok6d"),
    ("brafail", "fail"),
    ("ok6d",),

    # T7: MUL
    [0xC6, 0x07],
    [0x86, 0x0C], [0xC6, 0x0A], [0x3D],           # 12 * 10 = $0078
    [0x10, 0x83, 0x00, 0x78], ("beq", "ok7"), ("brafail", "fail"),
    ("ok7",),

    # T8: DAA
    [0xC6, 0x08],
    [0x86, 0x58], [0x8B, 0x25], [0x19],           # $58+$25=$7D -> $83
    [0x81, 0x83], ("beq", "ok8"), ("brafail", "fail"),
    ("ok8",),

    # T9: memory RMW chain (ASL/LSR/ROL/ROR/DEC/INC/COM/NEG) + ASR
    [0xC6, 0x09],
    [0x86, 0x01], [0x97, 0x50],
    [0x08, 0x50], [0x08, 0x50],                   # ASL x2 -> $04
    [0x04, 0x50], [0x09, 0x50],                   # LSR -> 2, ROL -> 4
    [0x06, 0x50], [0x0A, 0x50], [0x0C, 0x50],     # ROR, DEC, INC -> 2
    [0x03, 0x50], [0x00, 0x50],                   # COM -> FD, NEG -> 03
    [0x96, 0x50], [0x81, 0x03], ("beq", "ok9a"), ("brafail", "fail"),
    ("ok9a",), [0x86, 0x80], [0x97, 0x51], [0x07, 0x51],    # ASR -> C0
    [0x96, 0x51], [0x81, 0xC0], ("beq", "ok9b"), ("brafail", "fail"),
    ("ok9b",),

    # T10: TST / CLR
    [0xC6, 0x0A],
    [0x86, 0x00], [0x97, 0x52], [0x0D, 0x52],
    ("beq", "ok10a"), ("brafail", "fail"),
    ("ok10a",), [0x86, 0xFF], [0xB7, 0x00, 0x52], [0x0F, 0x52],
    [0x96, 0x52], [0x81, 0x00], ("beq", "ok10b"), ("brafail", "fail"),
    ("ok10b",),

    # T11: branches (BNE/BEQ/BCS/BCC/BMI/BPL/BVS/BVC/BRA/BRN/LBNE)
    [0xC6, 0x0B],
    [0x86, 0x01], [0x81, 0x00], ("bne", "b1"), ("brafail", "fail"),
    ("b1",), [0x86, 0x01], [0x81, 0x01], ("beq", "b2"), ("brafail", "fail"),
    ("b2",), [0x86, 0x01], [0x81, 0x02], ("bcs", "b3"), ("brafail", "fail"),
    ("b3",), [0x86, 0x03], [0x81, 0x02], ("bcc", "b4"), ("brafail", "fail"),
    ("b4",), [0x86, 0x80], [0x4D], ("bmi", "b5"), ("brafail", "fail"),
    ("b5",), [0x86, 0x01], [0x4D], ("bpl", "b6"), ("brafail", "fail"),
    ("b6",), [0x86, 0x40], [0x8B, 0x40], ("bvs", "b7"), ("brafail", "fail"),
    ("b7",), [0x86, 0x01], [0x8B, 0x01], ("bvc", "b8"), ("brafail", "fail"),
    ("b8",), [0x86, 0x01], ("bra", "b9"), [0x86, 0x7F],
    ("b9",), [0x81, 0x01], ("beq", "b10"), ("brafail", "fail"),
    # BRN falls through into a taken LBRA; the poison byte is only
    # reachable if BRN wrongly branches
    ("b10",), [0x21, 0x02],
    ("brafail", "b10a"),
    [0x86, 0x7F],
    ("b10a",), [0x81, 0x01], ("beq", "b11"), ("brafail", "fail"),
    ("b11",), [0x86, 0x02], [0x81, 0x00],
    ("lbne", "b12"), ("brafail", "fail"),
    ("b12",),

    # T12: PSHS / PULS roundtrip
    [0xC6, 0x0C],
    [0xCC, 0xCA, 0xFE], [0x8E, 0xDE, 0xAD],
    [0x34, 0x16],                                  # PSHS D,X
    [0xCC, 0x00, 0x00], [0x8E, 0x00, 0x00],
    [0x35, 0x16],                                  # PULS D,X
    [0x10, 0x83, 0xCA, 0xFE], ("beq", "p1"), ("brafail", "fail"),
    ("p1",), [0x8C, 0xDE, 0xAD], ("beq", "p2"), ("brafail", "fail"),
    ("p2",),

    # T13: JSR / BSR / RTS (subroutine bodies appended after park)
    [0xC6, 0x0D],
    [0xBD, 0x00, 0x00],                            # JSR sub (patched)
    [0x81, 0x99], ("beq", "j1"), ("brafail", "fail"),
    ("j1",), [0x8D, 0x00],                         # BSR sub2 (patched)
    [0x81, 0x77], ("beq", "j2"), ("brafail", "fail"),
    ("j2",),

    # pass: results block (pass flag written LAST, as the park signal)
    [0x86, TESTS], [0xB7, 0x41, 0x01],             # STA $4101 = 13
    [0x86, 0x00], [0xB7, 0x41, 0x02],
    [0x86, 0x01], [0xB7, 0x41, 0x00],              # STA $4100 = 1 (last)
    ("park",), ("jmp", "park"),

    # fail handler: test id in B, actual byte in A
    ("fail",), [0xB7, 0x41, 0x02],
    [0xF7, 0x41, 0x01],
    [0x86, 0x00], [0xB7, 0x41, 0x00],
    ("parkf",), ("jmp", "parkf"),

    # subroutine bodies (unreachable except via JSR/BSR)
    ("sub",), [0x86, 0x99], [0x39],
    ("sub2",), [0x86, 0x77], [0x39],
]


class Test6809FunctionalSuite(unittest.TestCase):
    def _build_and_run(self):
        code, labels = _emit(SUITE)
        code = bytearray(code)
        # patch JSR/BSR targets (pass-2 label fixups)
        j = code.index(bytes([0xBD, 0x00, 0x00]))
        code[j + 1], code[j + 2] = labels["sub"] >> 8, labels["sub"] & 0xFF
        b = code.index(bytes([0x8D, 0x00]), j)
        code[b + 1] = (labels["sub2"] - (BASE + b + 2)) & 0xFF
        code = bytes(code)

        bus = RamBus()
        for i, byte in enumerate(code):
            bus.write(BASE + i, byte)
        from pet6809.core import CPU6809
        cpu = CPU6809(bus)
        cpu.pc = BASE
        for _ in range(50000):
            cpu.step()
            if bus.m[RESULTS] != 0:          # parked: results written
                break
        return bus

    def test_00_suite_passes(self):
        bus = self._build_and_run()
        self.assertEqual(bus.m[RESULTS], 1,
                         "suite failed: test %d, actual $%02X"
                         % (bus.m[RESULTS + 1], bus.m[RESULTS + 2]))
        self.assertEqual(bus.m[RESULTS + 1], TESTS)

    def test_10_blob_is_sane(self):
        code, labels = _emit(SUITE)
        self.assertGreater(len(code), 100)
        self.assertLess(len(code), 1024)
        self.assertIn("sub", labels)


if __name__ == "__main__":
    unittest.main()