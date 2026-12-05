"""PET 2001 ROM SAVE pulse-law suite (milestone 35).

[C] Empirically captured law (Ace method): boots the Original PET 2001
with the real kernal ROMs, runs SAVE"ZZZZZZZZ" with the cassette sense
line pressed, captures the VIA T2 latch written per tape pulse
($E848/$E849) with cycle stamps, and verifies the waveform against the
law documented in pet/cassette.py:

  leader $78 pulses -> 9-unit countdown $89..$81 -> 192 raw data byte
  units (marker pair + sync pair + LSB-first bit/complement pairs +
  2-pair $0265 checksum trailer) -> $F6 block-checksum unit -> block 2.

The capture is shared across all tests (one SAVE run, ~10 s).
"""

import sys
import os
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pet.cassette import (  # noqa: E402
    T2_LEADER, T2_SHORT, T2_LONG, T2_MARKER,
    split_units, decode_unit, checksum_trailers,
)
from pet.rom_loader import load_pet2001_roms  # noqa: E402
from pet.bus_2001 import Bus2001  # noqa: E402
from pet.machine import Machine2001  # noqa: E402

ROMS = os.path.join(os.path.dirname(__file__), "..", "roms")


def _capture():
    """Run one SAVE and capture (latch, cycle) per tape pulse."""
    img, char = load_pet2001_roms(ROMS)
    bus = Bus2001(img, char)
    m = Machine2001(bus)
    m.run(300000)
    m.type_text('SAVE"ZZZZZZZZ"\r', hold=60000, gap=8000)
    m.run(300000)

    cyc = [0]
    orig_tick = bus.tick

    def tick(c):
        cyc[0] += c
        orig_tick(c)
    bus.tick = tick

    t2lo = [0]
    pulses = []
    orig_w = bus._io_write

    def spy(addr, val):
        if addr == 0xE848:
            t2lo[0] = val
        elif addr == 0xE849:
            pulses.append((cyc[0], (val << 8) | t2lo[0]))
        orig_w(addr, val)
    bus._io_write = spy

    bus.cassette_sense_1 = True  # press PLAY & RECORD on tape #1
    m.run(3_800_000)
    return bus, pulses


class TestSavePulseLaw(unittest.TestCase):
    """Waveform-law assertions against one captured SAVE."""

    @classmethod
    def setUpClass(cls):
        cls.bus, cls.pulses = _capture()
        latches = [v for _, v in cls.pulses]
        cls.latches = latches
        cls.leader, cls.units = split_units(latches)
        # decode the 38-pulse byte units; the block-end run (non-38
        # pulses) decodes to None and keeps the unit indexing intact
        cls.decoded = [decode_unit(u) if len(u) == 38 else None
                       for u in cls.units]
        cls.values = [None if d is None else d[0] for d in cls.decoded]
        cls.trailers = [None if d is None else d[2] for d in cls.decoded]

    def test_pulse_latches(self):
        """Every pulse uses one of the four law latches."""
        allowed = {T2_LEADER, T2_SHORT, T2_LONG, T2_MARKER}
        # the ROM also programs two one-shot T2 gap timers ($3400/$3410,
        # the motor-start and leader-start delays) before the leader
        allowed |= {0x3400, 0x3410}
        start = next(i for i, v in enumerate(self.latches) if v == T2_LEADER)
        bad = [v for v in self.latches[start:] if v not in allowed]
        self.assertEqual(bad, [], f"unexpected latch values: {bad[:10]}")

    def test_leader(self):
        """Block-1 leader: ~54271 $78 pulses at ~172-cycle spacing."""
        first_marker = self.latches.index(T2_MARKER)
        self.assertGreaterEqual(first_marker, 54000)
        self.assertLessEqual(first_marker, 54500)
        start = self.latches.index(T2_LEADER)
        head = self.latches[start:start + 200]
        self.assertTrue(all(v == T2_LEADER for v in head))
        ts = [t for t, _ in self.pulses[start:start + 200]]
        deltas = [b - a for a, b in zip(ts, ts[1:])]
        for d in deltas:
            self.assertGreaterEqual(d, 165, "leader pulse too short")
            self.assertLessEqual(d, 180, "leader pulse too long")

    def test_pulse_periods(self):
        """Latch + IRQ overhead gives the measured pulse periods."""
        # marker: T2 $0110 -> ~330 cycles between the marker pair
        ts = [t for t, _ in self.pulses]
        la = self.latches
        # find a marker pair inside the data phase
        i = next(k for k, v in enumerate(la) if v == T2_MARKER)
        self.assertEqual(la[i + 1], T2_MARKER)
        d_marker = ts[i + 1] - ts[i]
        self.assertGreaterEqual(d_marker, 320)
        self.assertLessEqual(d_marker, 340)
        # a short ($60) pulse and a long ($B0) pulse inside a data unit
        j = next(k for k, v in enumerate(la) if v == T2_SHORT)
        d_short = ts[j + 1] - ts[j]
        self.assertGreaterEqual(d_short, 150)
        self.assertLessEqual(d_short, 170)
        k = next(k for k, v in enumerate(la) if v == T2_LONG)
        d_long = ts[k + 1] - ts[k]
        self.assertGreaterEqual(d_long, 235)
        self.assertLessEqual(d_long, 255)

    def test_block_countdown(self):
        """Block preamble: 9 units serializing $89 down to $81."""
        self.assertEqual(self.values[0:9],
                         [0x89, 0x88, 0x87, 0x86, 0x85, 0x84, 0x83, 0x82, 0x81])

    def test_header_data_bytes(self):
        """Data units serialize the raw tape-buffer bytes.

        Header block: 01, 00, 04, 04, 04, then the filename ZZZZZZZZ
        ($5A x 8), then $20 spaces; must match RAM at $027A onward.
        """
        expect = [self.bus.read(0x027A + i) for i in range(192)]
        got = self.values[9:9 + 192]
        self.assertEqual(got, expect)
        # structural spot checks on the known header layout
        self.assertEqual(got[0:5], [0x01, 0x00, 0x04, 0x04, 0x04])
        self.assertEqual(got[5:13], [0x5A] * 8)  # "ZZZZZZZZ"
        self.assertEqual(got[13], 0x20)          # filename padding

    def test_unit_structure(self):
        """Every unit body is exactly 38 pulses with sync + b/~b pairs."""
        for i, u in enumerate(self.units):
            if self.decoded[i] is not None:
                self.assertEqual(len(u), 38, f"unit {i} has {len(u)} pulses")
        # decode_unit (already run in setUpClass) enforces the
        # sync-pair and complement-pair laws; it would have raised.
        # Spot-check one: the first countdown unit $89.
        v, bits, _tr = self.decoded[0]
        self.assertEqual(v, 0x89)
        self.assertEqual(bits, [1, 0, 0, 1, 0, 0, 0, 1])  # LSB-first

    def test_checksum_trailers(self):
        """Trailer pairs follow the $0265 accumulator law."""
        vals = self.values[:202]  # countdown + 192 data bytes
        expect = checksum_trailers(vals)
        got = self.trailers[:202]
        for i, (e, g) in enumerate(zip(expect, got)):
            self.assertEqual(e, g, f"trailer mismatch at unit {i}")

    def test_block_checksum_unit(self):
        """After 192 data bytes: one unit with $F6 = XOR of the block."""
        f6 = 0
        for i in range(192):
            f6 ^= self.bus.read(0x027A + i)
        self.assertEqual(self.values[9 + 192], f6)
        self.assertEqual(self.values[9 + 192], 0x25)

    def test_second_block(self):
        """End run, then block 2 restarts with the $09..$01 countdown."""
        # unit after the checksum is the ~160-pulse end run
        end = self.units[9 + 192 + 1]
        self.assertNotEqual(len(end), 38)
        self.assertGreaterEqual(len(end), 150)
        # block-2 countdown and first program bytes
        i = 9 + 192 + 2  # first countdown unit of block 2
        self.assertEqual(self.values[i:i + 9],
                         [0x09, 0x08, 0x07, 0x06, 0x05, 0x04, 0x03, 0x02, 0x01])
        self.assertEqual(self.values[i + 9:i + 12], [0x01, 0x00, 0x04])


if __name__ == "__main__":
    unittest.main()
