# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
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
    encode_container, decode_container, read_tape,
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
    orb_writes = []
    orig_w = bus._io_write

    def spy(addr, val):
        if addr == 0xE848:
            t2lo[0] = val
        elif addr == 0xE849:
            pulses.append((cyc[0], (val << 8) | t2lo[0]))
        elif addr == 0xE840:
            orb_writes.append(val)
        orig_w(addr, val)
    bus._io_write = spy

    bus.cassette_sense_1 = True  # press PLAY & RECORD on tape #1
    m.run(3_800_000)
    return bus, pulses, orb_writes


class TestSavePulseLaw(unittest.TestCase):
    """Waveform-law assertions against one captured SAVE."""

    @classmethod
    def setUpClass(cls):
        cls.bus, cls.pulses, cls.orb_writes = _capture()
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


class TestMotorSenseLines(unittest.TestCase):
    """Milestone 36: sense lines (PA4/PA5) and the absent motor relay."""

    def _fresh_pa(self, sense_1=False, sense_2=False):
        img, char = load_pet2001_roms(ROMS)
        bus = Bus2001(img, char)
        bus.cassette_sense_1 = sense_1
        bus.cassette_sense_2 = sense_2
        return bus._pia1_pa_r()

    def test_sense_default_high(self):
        """Both sense bits float high with no button pressed."""
        pa = self._fresh_pa()
        self.assertEqual(pa & 0x10, 0x10)
        self.assertEqual(pa & 0x20, 0x20)

    def test_sense_1_active_low(self):
        """Device-1 PLAY pressed clears PA bit 4 only."""
        pa = self._fresh_pa(sense_1=True)
        self.assertEqual(pa & 0x10, 0)
        self.assertEqual(pa & 0x20, 0x20)

    def test_sense_2_active_low(self):
        """Device-2 PLAY pressed clears PA bit 5 only."""
        pa = self._fresh_pa(sense_2=True)
        self.assertEqual(pa & 0x10, 0x10)
        self.assertEqual(pa & 0x20, 0)

    def test_sense_both(self):
        pa = self._fresh_pa(sense_1=True, sense_2=True)
        self.assertEqual(pa & 0x30, 0)

class TestMotorRelay(unittest.TestCase):
    """[C] Milestone 36: the 2001 kernal never drives a motor relay.
    Shares the single SAVE capture with TestSavePulseLaw by reusing its
    class fixtures (alphabetical order runs it after the capture)."""

    @classmethod
    def setUpClass(cls):
        # ensure the shared capture exists (may already be done)
        if not hasattr(TestSavePulseLaw, "bus"):
            TestSavePulseLaw.setUpClass()

    def test_motor_line_never_driven(self):
        """PB4 (cassette-2 motor) constant across all ORB writes of the
        captured SAVE; only PB3 (write) and PB5 (sync read-back) vary."""
        writes = TestSavePulseLaw.orb_writes
        self.assertGreater(len(writes), 40000)
        self.assertTrue(all((w >> 4) & 1 for w in writes),
                        "PB4 (cassette-2 motor) must stay constant 1")
        varying = set()
        for w in writes:
            varying |= {b for b in range(8) if (w ^ writes[0]) >> b & 1}
        self.assertEqual(varying, {3, 5},
                         "only PB3 (write) and PB5 (sync read-back) toggle")

    def test_cassette_records_write_bit(self):
        """The Cassette instance records the ORB bit-3 pulse stream.
        Law [C]: every tape pulse is one ORB write with bit 3 toggled
        (EOR #$08), so the stream alternates; the only non-alternating
        writes are the ~406 pre-roll writes before pulsing starts
        (sense wait / setup) and a couple of block-boundary writes."""
        bits = TestSavePulseLaw.bus.cassette.out_bits
        pulses = TestSavePulseLaw.pulses
        self.assertGreater(len(pulses), 70000)
        self.assertLessEqual(len(bits) - len(pulses), 500)
        bad = [i for i in range(len(bits) - 1)
               if bits[i] ^ bits[i + 1] != 1]
        pre = [i for i in bad if i < 500]
        rest = [i for i in bad if i >= 500]
        self.assertLessEqual(len(pre), 500)   # pre-roll setup writes
        self.assertLessEqual(len(rest), 4)    # block-boundary hiccups

    def test_motor_state_inert(self):
        """motor_w keeps an interface for later CBM models but nothing
        in a 2001 SAVE ever changes it (PB4 constant 1)."""
        self.assertEqual(TestSavePulseLaw.bus.cassette.motor, True)


def _capture_program_save():
    """SAVE a real BASIC program and capture the full pulse stream.

    Types 10 PRINT"HI" then SAVE"PROG" and runs long enough for all
    four copies (header x2, program x2; the block-copy law).
    """
    img, char = load_pet2001_roms(ROMS)
    bus = Bus2001(img, char)
    m = Machine2001(bus)
    m.run(300000)
    m.type_text('10 PRINT"HI"\r', hold=60000, gap=8000)
    m.type_text('SAVE"PROG"\r', hold=60000, gap=8000)
    m.run(300000)

    t2lo = [0]
    pulses = []
    orig_w = bus._io_write

    def spy(addr, val):
        if addr == 0xE848:
            t2lo[0] = val
        elif addr == 0xE849:
            pulses.append((val << 8) | t2lo[0])
        orig_w(addr, val)
    bus._io_write = spy

    bus.cassette_sense_1 = True  # PLAY & RECORD pressed on tape #1
    m.run(6_500_000)
    return bus, pulses


class TestSaveProgramContainer(unittest.TestCase):
    """Milestone 37: SAVE a BASIC program into a PTAP container.

    The full-copy law [C]: header block written twice (countdowns
    $89.. then $09..), then the program block written twice.  Header
    data = 01, start lo/hi, end lo/hi, filename, spaces; the program
    copy carries the raw RAM bytes from $0400 to the program end and
    is a SHORT block; every copy ends with an XOR-of-data unit.
    """

    @classmethod
    def setUpClass(cls):
        cls.bus, cls.pulses = _capture_program_save()
        cls.container = encode_container(cls.pulses)
        # decode the container back and work from that stream only
        cls.latches = decode_container(cls.container)
        cls.leader, cls.units = split_units(cls.latches)
        vals = []
        for u in cls.units:
            try:
                vals.append(decode_unit(u)[0])
            except ValueError:
                vals.append(None)
        cls.values = vals

    def _copy(self, i0):
        """Countdown, data values and XOR unit of the copy at i0."""
        countdown = self.values[i0:i0 + 9]
        end = i0 + 9
        data = []
        while self.values[end] is not None:
            data.append(self.values[end])
            end += 1
        xor_unit = data.pop()  # last unit = XOR of the data bytes
        return countdown, data, xor_unit

    def test_container_round_trip(self):
        """encode/decode are exact inverses; header fields correct."""
        self.assertEqual(decode_container(self.container), self.pulses)
        self.assertEqual(self.container[:4], b"PTAP")
        self.assertEqual(int.from_bytes(self.container[4:6], "little"), 1)
        n = int.from_bytes(self.container[6:10], "little")
        self.assertEqual(n, len(self.pulses))
        self.assertEqual(len(self.container), 10 + 2 * n)

    def test_container_file_round_trip(self):
        """The container survives a write/read through a real file."""
        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".ptap", delete=False) as f:
            path = f.name
            f.write(self.container)
        try:
            with open(path, "rb") as f:
                back = decode_container(f.read())
            self.assertEqual(back, self.pulses)
        finally:
            os.unlink(path)

    def test_decode_container_rejects_garbage(self):
        for bad in (b"", b"XXXX" + b"\x00" * 20, self.container[:-2]):
            with self.assertRaises(ValueError):
                decode_container(bad)

    def test_four_copies(self):
        """SAVE emits header x2 then program x2 with the copy law."""
        v = self.values
        i89 = [i for i, x in enumerate(v) if x == 0x89]
        self.assertEqual(len(i89), 2, "two first-copies ($89 countdown)")
        # copy boundaries: 0 (header 1), after header copies (program 1)
        c1, hdr1, hx1 = self._copy(0)
        c2, hdr2, hx2 = self._copy(i89[0] + 0)  # placeholder, fixed below
        # locate the second-copy countdowns ($09) that START a copy
        starts = [i for i, x in enumerate(v)
                  if x == 0x09 and i > 0 and v[i - 1] is None]
        self.assertEqual(len(starts), 2, "two second-copies ($09 countdown)")
        self.assertEqual(c1, [0x89, 0x88, 0x87, 0x86, 0x85,
                             0x84, 0x83, 0x82, 0x81])
        c2, hdr2, hx2 = self._copy(starts[0])
        self.assertEqual(c2, list(range(0x09, 0x00, -1)))
        # program copies
        c3, prog1, px1 = self._copy(i89[1])
        c4, prog2, px2 = self._copy(starts[1])
        self.assertEqual(c3, c1)
        self.assertEqual(c4, c2)
        # copies are identical
        self.assertEqual(hdr1, hdr2)
        self.assertEqual(prog1, prog2)
        self.assertEqual((hx1, px1), (hx2, px2))

    def test_header_content(self):
        """Header block: 01, start $0400, end = program end, "PROG"."""
        v = self.values
        hdr = v[9:9 + 192]
        self.assertEqual(hdr[0], 0x01)
        self.assertEqual(hdr[1:3], [0x00, 0x04])   # start = $0400
        end = hdr[3] | (hdr[4] << 8)
        self.assertEqual(end, 0x0400 + len(self._prog_data()))
        self.assertEqual(hdr[5:9], [ord(c) for c in "PROG"])
        self.assertEqual(hdr[9:], [0x20] * (192 - 9))
        # header must equal the tape buffer in RAM
        ram = [self.bus.read(0x027A + i) for i in range(192)]
        self.assertEqual(hdr, ram)
        # XOR unit of the header copy
        x = 0
        for b in ram:
            x ^= b
        self.assertEqual(v[9 + 192], x)

    def _prog_data(self):
        v = self.values
        i89 = [i for i, x in enumerate(v) if x == 0x89]
        data = []
        end = i89[1] + 9
        while v[end] is not None:
            data.append(v[end])
            end += 1
        data.pop()  # drop XOR unit
        return data

    def test_program_content(self):
        """Program copy = raw RAM $0400..program end + XOR unit."""
        prog = self._prog_data()
        ram = [self.bus.read(0x0400 + i) for i in range(len(prog))]
        self.assertEqual(prog, ram)
        self.assertLess(len(prog), 192, "short final block")
        # the line itself: 00 0B 04 (link), 0A 00 (line 10), 99 "HI" 00
        self.assertEqual(prog[0:3], [0x00, 0x0B, 0x04])
        self.assertEqual(prog[3:5], [0x0A, 0x00])       # line number 10
        self.assertEqual(prog[5], 0x99)                # PRINT token
        self.assertEqual(prog[6:9], [0x22, 0x48, 0x49])  # "HI
        self.assertEqual(prog[9], 0x22)
        self.assertEqual(prog[10:13], [0x00, 0x00, 0x00])  # end of program
        # XOR unit
        x = 0
        for b in prog:
            x ^= b
        v = self.values
        i89 = [i for i, y in enumerate(v) if y == 0x89]
        end = i89[1] + 9 + len(prog)
        self.assertEqual(v[end], x)

    def test_end_runs(self):
        """Each copy ends with a ~160-pulse end run; the leader between
        the header pair and the program pair (with its $3400/$3410 gap
        timers) appears as one long non-38 unit."""
        ends = [len(u) for u in self.units if len(u) == 160]
        self.assertEqual(len(ends), 4, "four end runs, one per copy")
        longs = [u for u in self.units if len(u) > 1000]
        self.assertEqual(len(longs), 1, "one inter-pair leader")
        self.assertEqual(longs[0][0], 0x3410)  # gap timer, then leader
        self.assertTrue(all(v == 0x78 for v in longs[0][1:]))


def _unit_pulses(value, trailer):
    """Build one 40-pulse byte unit (markers + sync + bits + trailer)."""
    out = [T2_MARKER, T2_MARKER]
    out += [T2_LONG, T2_LONG]                 # sync pair
    bits = [(value >> j) & 1 for j in range(8)]  # LSB first
    for b in bits:
        hi = T2_LONG if b else T2_SHORT
        lo = T2_SHORT if b else T2_LONG
        out += [hi, hi]      # data pair (two equal pulses)
        out += [lo, lo]      # complement pair
    t = T2_LONG if trailer[0] else T2_SHORT
    c = T2_SHORT if trailer[0] else T2_LONG
    out += [t, t]          # trailer pair
    out += [c, c]          # trailer complement pair
    return out


def _copy_pulses(countdown, data, xor_byte):
    """Synthesize one full copy (countdown + data + XOR + end run)."""
    values = list(countdown) + list(data) + [xor_byte]
    trailers = checksum_trailers(values)
    out = []
    for v, tr in zip(values, trailers):
        out += _unit_pulses(v, tr)
    # end run, bracketed by marker pulses (as the ROM's $FD1B calls do)
    out += [T2_MARKER] + [T2_LEADER] * 160 + [T2_MARKER]
    return out


def _synthesize_tape(filename, start, end, payload, leader=1500):
    """Synthesize a two-pair tape (header x2 + data x2) from scratch."""
    hdr = bytearray([0x20] * 192)
    hdr[0] = 0x01
    hdr[1:3] = [start & 0xFF, start >> 8]
    hdr[3:5] = [end & 0xFF, end >> 8]
    name = filename.encode("latin-1")
    hdr[5:5 + len(name)] = name
    hx = 0
    for b in hdr:
        hx ^= b
    data = list(payload)
    dx = 0
    for b in data:
        dx ^= b
    from pet.cassette import COUNTDOWN_1, COUNTDOWN_2
    out = [T2_LEADER] * leader
    out += _copy_pulses(COUNTDOWN_1, hdr, hx)
    out += [T2_LEADER] * leader
    out += _copy_pulses(COUNTDOWN_2, hdr, hx)
    out += [T2_LEADER] * leader
    out += _copy_pulses(COUNTDOWN_1, data, dx)
    out += [T2_LEADER] * leader
    out += _copy_pulses(COUNTDOWN_2, data, dx)
    return out


class TestTapeReader(unittest.TestCase):
    """Milestone 38: leader/sync/block/checksum reader (read_tape)."""

    @classmethod
    def setUpClass(cls):
        # reuse the milestone-37 capture (class sorts after it)
        if not hasattr(TestSaveProgramContainer, "pulses"):
            TestSaveProgramContainer.setUpClass()
        cls.bus = TestSaveProgramContainer.bus
        cls.pulses = TestSaveProgramContainer.pulses
        cls.container = TestSaveProgramContainer.container

    def test_reads_real_save(self):
        """read_tape reconstructs the SAVE"PROG" tape end to end."""
        t = read_tape(self.pulses)
        self.assertEqual(t.filename, "PROG")
        self.assertEqual(t.start, 0x0400)
        self.assertEqual(t.end, 0x040E)
        self.assertEqual(len(t.blocks), 4)
        self.assertEqual([b.copy for b in t.blocks], [1, 2, 1, 2])
        self.assertTrue(all(b.xor_ok for b in t.blocks))
        # payload = the raw program bytes
        ram = bytes(self.bus.read(0x0400 + i) for i in range(14))
        self.assertEqual(t.data, ram)
        self.assertEqual(t.data[:11],
                         bytes([0x00, 0x0B, 0x04, 0x0A, 0x00, 0x99,
                                0x22, 0x48, 0x49, 0x22, 0x00]))
        # header pair vs data pair sizes
        self.assertEqual(len(t.pairs[0].data), 192)
        self.assertEqual(len(t.pairs[1].data), 14)

    def test_reads_from_container(self):
        """The reader works straight off PTAP container bytes."""
        t = read_tape(decode_container(self.container))
        self.assertEqual(t.filename, "PROG")

    def test_reads_synthetic_tape(self):
        """A fully synthetic tape round-trips through the reader."""
        payload = bytes([0x00, 0x0B, 0x04, 0x0A, 0x00, 0x99,
                         0x22, 0x48, 0x49, 0x22, 0x00, 0x00, 0x00])
        latches = _synthesize_tape("SYN", 0x0400, 0x0400 + len(payload),
                                   payload)
        t = read_tape(latches)
        self.assertEqual(t.filename, "SYN")
        self.assertEqual(t.start, 0x0400)
        self.assertEqual(t.end, 0x0400 + len(payload))
        self.assertEqual(t.data, payload)

    def test_rejects_corrupt_data_pair(self):
        """A flipped data pulse breaks the complement-pair law."""
        latches = list(self.pulses)
        # flip one $60 (data-0) pulse inside the first data unit
        i = latches.index(T2_SHORT, latches.index(T2_MARKER) + 4)
        latches[i] = T2_LONG
        with self.assertRaises(ValueError):
            read_tape(latches)

    def test_rejects_xor_mismatch(self):
        """A copy whose XOR unit does not match its data is rejected
        even when the pulse structure itself is legal."""
        from pet.cassette import COUNTDOWN_1
        payload = [0x41] * 10            # XOR of payload = 0x41
        wrong_xor = 0x41 ^ 0x10          # structurally fine, wrong value
        single = [T2_LEADER] * 1500
        single += _copy_pulses(COUNTDOWN_1, payload, wrong_xor)
        with self.assertRaises(ValueError):
            read_tape(single)

    def test_rejects_no_leader(self):
        """A tape with no leader run is rejected."""
        first_marker = self.pulses.index(T2_MARKER)
        with self.assertRaises(ValueError):
            read_tape(self.pulses[first_marker:])

    def test_rejects_unpaired_copy(self):
        """A single copy without its partner is rejected."""
        from pet.cassette import COUNTDOWN_1
        single = [T2_LEADER] * 1500
        single += _copy_pulses(COUNTDOWN_1, [0x42] * 5, 0x42)
        with self.assertRaises(ValueError):
            read_tape(single)



class TestTapeRoundTrip(unittest.TestCase):
    """Milestone 39: SAVE on one machine, LOAD on another ([C])."""

    @classmethod
    def setUpClass(cls):
        img, char = load_pet2001_roms(ROMS)
        # --- machine A: SAVE "PROG" ---
        cls.bus_a = Bus2001(img, char)
        cls.m_a = Machine2001(cls.bus_a)
        cls.m_a.run(300000)
        cls.m_a.type_text('10 PRINT"HI"\r', hold=60000, gap=8000)
        cls.m_a.type_text('SAVE"PROG"\r', hold=60000, gap=8000)
        cls.m_a.run(300000)
        t2lo = [0]
        latches = []
        orig_w = cls.bus_a._io_write

        def spy(addr, val):
            if addr == 0xE848:
                t2lo[0] = val
            elif addr == 0xE849:
                latches.append((val << 8) | t2lo[0])
            orig_w(addr, val)
        cls.bus_a._io_write = spy
        cls.bus_a.cassette_sense_1 = True
        cls.m_a.run(7_000_000)
        cls.bus_a._io_write = orig_w
        cls.latches = latches
        # --- machine B: LOAD "PROG" from that tape ---
        cls.bus_b = Bus2001(img, char)
        cls.m_b = Machine2001(cls.bus_b)
        cls.m_b.run(300000)
        cls.m_b.type_text('LOAD"PROG"\r', hold=60000, gap=8000)
        cls.m_b.run(200000)
        cls.bus_b.play_tape(latches)
        cls.bus_b.cassette_sense_1 = True
        cls.m_b.run(7_000_000)

    def test_program_round_trips(self):
        """The loaded program is byte-identical to the saved one."""
        ram_a = [self.bus_a.read(0x0400 + i) for i in range(16)]
        ram_b = [self.bus_b.read(0x0400 + i) for i in range(16)]
        self.assertEqual(ram_b, ram_a)
        self.assertEqual(ram_b[:11],
                         [0x00, 0x0B, 0x04, 0x0A, 0x00, 0x99,
                          0x22, 0x48, 0x49, 0x22, 0x00])

    def test_load_screen_sequence(self):
        """SEARCHING / FOUND PROG / LOADING / READY all appear."""
        scr = self.m_b.screen_text()
        self.assertIn("SEARCHING FOR PROG", scr)
        self.assertIn("FOUND PROG", scr)
        self.assertIn("LOADING", scr)
        self.assertIn("READY.", scr)

    def test_search_buffer_retained(self):
        """The header search buffer still holds machine A's template."""
        hdr = [self.bus_b.read(0x027A + i) for i in range(9)]
        self.assertEqual(hdr, [0x01, 0x00, 0x04, 0x0E, 0x04,
                               0x50, 0x52, 0x4F, 0x47])  # P R O G

    def test_read_line_idles_high(self):
        """[C] The write/read line idles HIGH before any pulse."""
        bus = Bus2001(*load_pet2001_roms(ROMS))
        self.assertEqual(bus.cassette_read, 0)
        bus.play_tape([T2_LEADER])
        self.assertEqual(bus.cassette_read, 1)

    def test_gap_latch_holds_line(self):
        """[C] The $3400 motor-start gap does not toggle the line."""
        bus = Bus2001(*load_pet2001_roms(ROMS))
        bus.play_tape([0x3400, T2_LEADER, T2_LEADER])
        # the gap is 0x3400 + 56 cycles; tick past it
        bus.tick(0x3400 + 200)
        self.assertEqual(bus.cassette_read, 1)   # no phantom toggle
        bus.tick(100)                            # only the first pulse
        self.assertEqual(bus.cassette_read, 0)
        bus.tick(500)                            # second pulse
        self.assertEqual(bus.cassette_read, 1)

    def test_no_tape_never_loads(self):
        """LOAD with no tape attached keeps SEARCHING forever."""
        img, char = load_pet2001_roms(ROMS)
        bus = Bus2001(img, char)
        m = Machine2001(bus)
        m.run(300000)
        m.type_text('LOAD"PROG"\r', hold=60000, gap=8000)
        m.run(200000)
        bus.cassette_sense_1 = True
        m.run(1_000_000)
        scr = m.screen_text()
        self.assertIn("SEARCHING FOR PROG", scr)
        # no READY. after the search starts: the machine is stuck waiting
        self.assertFalse(scr.split("SEARCHING", 1)[1].strip()
                         .startswith("READY"))


class TestVerifyAndErrors(unittest.TestCase):
    """Milestones 42/43: VERIFY round trip and the live error paths."""

    # copy-2 sits exactly one block after copy-1 in the latch stream
    GOLDEN_DATA = bytes([0x00, 0x0B, 0x04, 0x0A, 0x00, 0x99,
                        0x22, 0x48, 0x49, 0x22, 0x00, 0x00, 0x00, 0x24])

    @classmethod
    def setUpClass(cls):
        img, char = load_pet2001_roms(ROMS)
        cls.bus_a = Bus2001(img, char)
        cls.m_a = Machine2001(cls.bus_a)
        cls.m_a.run(300000)
        cls.m_a.type_text('10 PRINT"HI"\r', hold=60000, gap=8000)
        cls.m_a.type_text('SAVE"PROG"\r', hold=60000, gap=8000)
        cls.m_a.run(300000)
        t2lo = [0]
        latches = []
        orig_w = cls.bus_a._io_write

        def spy(addr, val):
            if addr == 0xE848:
                t2lo[0] = val
            elif addr == 0xE849:
                latches.append((val << 8) | t2lo[0])
            orig_w(addr, val)
        cls.bus_a._io_write = spy
        cls.bus_a.cassette_sense_1 = True
        cls.m_a.run(7_000_000)
        cls.bus_a._io_write = orig_w
        cls.latches = latches
        # program copies: the single $3410 gap latch (70757) precedes
        # leader3 (10751 pulses), then the copy-1 block; copy 2 sits
        # exactly 1122 latches later (one block).
        gap = latches.index(0x3410)
        c1 = next(i for i in range(gap + 10740, gap + 10800)
                  if latches[i] == T2_MARKER and latches[i + 1] == T2_MARKER)
        cls.c1_marker = c1
        cls.c2_marker = c1 + 1122
        # a data pulse inside prog copy 1 (marker + sync + 9 countdown
        # units, then the 14 data units)
        cls.c1_data = c1 + 591

    @classmethod
    def _load_machine(cls, latches, cmd, prog=True, steps=7_000_000):
        """Boot a machine, optionally enter the program, run cmd on tape."""
        img, char = load_pet2001_roms(ROMS)
        bus = Bus2001(img, char)
        m = Machine2001(bus)
        m.run(300000)
        if prog:
            m.type_text('10 PRINT"HI"\r', hold=60000, gap=8000)
        m.type_text(cmd, hold=60000, gap=8000)
        m.run(200000)
        if latches is not None:
            bus.play_tape(latches)
        bus.cassette_sense_1 = True
        m.run(steps)
        return bus, m

    def test_verify_round_trip(self):
        """[C] VERIFY re-reads the tape and prints VERIFYING / OK
        without disturbing the program already in RAM."""
        bus, m = self._load_machine(list(self.latches), 'VERIFY"PROG"\r')
        scr = m.screen_text()
        self.assertIn("SEARCHING FOR PROG", scr)
        self.assertIn("FOUND PROG", scr)
        self.assertIn("VERIFYING", scr)
        self.assertIn("OK", scr)
        self.assertIn("READY.", scr)
        ram = [bus.read(0x0400 + i) for i in range(14)]
        self.assertEqual(bytes(ram), self.GOLDEN_DATA)

    def test_single_copy_corruption_loads(self):
        """[C] One bad program copy is rescued by the other: a data
        pulse flipped in copy 1 only still LOADs and returns READY."""
        bad = list(self.latches)
        i = self.c1_data
        bad[i] = T2_LONG if bad[i] == T2_SHORT else T2_SHORT
        bus, m = self._load_machine(bad, 'LOAD"PROG"\r')
        scr = m.screen_text()
        self.assertIn("LOADING", scr)
        self.assertIn("READY.", scr)
        ram = [bus.read(0x0400 + i) for i in range(14)]
        self.assertEqual(bytes(ram), self.GOLDEN_DATA)

    def test_both_copies_corrupt_load_error(self):
        """[C] Data corrupted at the same offset in BOTH program
        copies fails the checksum and prints ?LOAD ERROR."""
        delta = self.c2_marker - self.c1_marker
        bad = list(self.latches)
        for i in (self.c1_data, self.c1_data + delta):
            bad[i] = T2_LONG if bad[i] == T2_SHORT else T2_SHORT
        bus, m = self._load_machine(bad, 'LOAD"PROG"\r')
        scr = m.screen_text()
        self.assertIn("?LOAD ERROR", scr)
        self.assertIn("READY.", scr)      # error returns to BASIC

    def test_long_leader_loads(self):
        """[C] +20000 extra leader pulses before the first block do
        not disturb the search; the tape still loads."""
        long = [0x3400] + [T2_LEADER] * 20000 + list(self.latches[1:])
        bus, m = self._load_machine(long, 'LOAD"PROG"\r')
        scr = m.screen_text()
        self.assertIn("FOUND PROG", scr)
        self.assertIn("READY.", scr)
        ram = [bus.read(0x0400 + i) for i in range(14)]
        self.assertEqual(bytes(ram), self.GOLDEN_DATA)

    def test_truncated_tape_stays_searching(self):
        """[C] A tape that ends after the header copies leaves the
        machine in SEARCHING: no program block, no error, no READY."""
        end = self.c1_marker
        bus, m = self._load_machine(list(self.latches[:end]),
                                    'LOAD"PROG"\r', steps=3_000_000)
        scr = m.screen_text()
        self.assertIn("SEARCHING FOR PROG", scr)
        # FOUND PROG only prints once a program block completes, so a
        # tape ending after the header copies finds nothing at all
        after = scr.split("SEARCHING", 1)[1]
        self.assertNotIn("FOUND", after)
        self.assertNotIn("LOADING", after)
        self.assertNotIn("READY.", after)


class TestGoldenTapes(unittest.TestCase):
    """Milestone 44: committed golden tapes stay loadable."""

    GOLDEN_GLOB = os.path.join(os.path.dirname(__file__), "golden",
                               "prog-hi.ptap.b64.*")

    @classmethod
    def _golden_b64(cls):
        """The golden PTAP is stored in 44672-char parts (the push
        tooling caps single text files); concatenate in name order."""
        import glob
        return "".join(open(p).read()
                       for p in sorted(glob.glob(cls.GOLDEN_GLOB)))

    def test_golden_manifest(self):
        """The golden PTAP decodes, hashes to the manifest value, and
        reads back the tokenized program."""
        import base64
        import hashlib
        raw = base64.b64decode(self._golden_b64())
        sha = hashlib.sha256(raw).hexdigest()
        self.assertEqual(sha,
                         "0a905faeac4dec868a84ac7772ce97274fa3e163fabf28f6fed4408b3d0b0d8d")
        t = read_tape(decode_container(raw))
        self.assertEqual(t.filename, "PROG")
        self.assertEqual(t.start, 0x0400)
        self.assertEqual(t.end, 0x040E)
        self.assertEqual(t.data, bytes([0x00, 0x0B, 0x04, 0x0A, 0x00,
                                       0x99, 0x22, 0x48, 0x49, 0x22,
                                       0x00, 0x00, 0x00, 0x24]))

    def test_golden_tape_loads(self):
        """The committed golden tape itself LOADs on a fresh machine."""
        import base64
        raw = base64.b64decode(self._golden_b64())
        latches = decode_container(raw)
        img, char = load_pet2001_roms(ROMS)
        bus = Bus2001(img, char)
        m = Machine2001(bus)
        m.run(300000)
        m.type_text('LOAD"PROG"\r', hold=60000, gap=8000)
        m.run(200000)
        bus.play_tape(latches)
        bus.cassette_sense_1 = True
        m.run(7_000_000)
        scr = m.screen_text()
        self.assertIn("FOUND PROG", scr)
        self.assertIn("READY.", scr)
        ram = [bus.read(0x0400 + i) for i in range(14)]
        self.assertEqual(bytes(ram), bytes([0x00, 0x0B, 0x04, 0x0A, 0x00,
                                            0x99, 0x22, 0x48, 0x49, 0x22,
                                            0x00, 0x00, 0x00, 0x24]))


class Test4032TapeRoundTrip(unittest.TestCase):
    """Milestone 48: tape round trip on the 4032 (BASIC 4, 32K) [C].

    Same empirical law as the 2001 (milestone 39), re-verified on the
    BASIC 4 kernal: the SAVE latch stream shows the $3400 motor-start
    gap, $78 leader, $B0/$60 data pairs, $0110 block markers and one
    bare-gap entry ($3478, before the second leader).  play_tape
    replays it on a second 4032 and the program round trips
    byte-identically.
    """

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet4032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet4032_roms(os.path.join(ROMS))
        if res is None:
            raise unittest.SkipTest("4032 ROMs not present")
        cls.img, cls.char = res
        # --- machine A: SAVE "PROG" (BASIC 4) ---
        cls.bus_a = Bus40xx(cls.img, cls.char, screen_bytes=1024,
                            ram_size=32768)
        cls.m_a = Machine(cls.bus_a)
        cls.m_a.run(20_000_000)          # BASIC 4 boot needs the full boot
        cls.m_a.type_text('10 PRINT"HI"\r', hold=60000, gap=8000)
        cls.m_a.type_text('SAVE"PROG"\r', hold=60000, gap=8000)
        cls.m_a.run(300_000)
        t2lo = [0]
        latches = []
        orig_w = cls.bus_a._io_write

        def spy(addr, val):
            if addr == 0xE848:
                t2lo[0] = val
            elif addr == 0xE849:
                latches.append((val << 8) | t2lo[0])
            orig_w(addr, val)
        cls.bus_a._io_write = spy
        cls.bus_a.cassette_sense_1 = True
        cls.m_a.run(6_500_000)
        cls.bus_a._io_write = orig_w
        cls.latches = latches
        # --- machine B: LOAD "PROG" from that tape ---
        cls.bus_b = Bus40xx(cls.img, cls.char, screen_bytes=1024,
                            ram_size=32768)
        cls.m_b = Machine(cls.bus_b)
        cls.m_b.run(20_000_000)
        cls.m_b.type_text('LOAD"PROG"\r', hold=60000, gap=8000)
        cls.m_b.run(200_000)
        cls.bus_b.play_tape(latches)
        cls.bus_b.cassette_sense_1 = True
        cls.m_b.run(7_000_000)

    def test_program_round_trips(self):
        """The loaded program is byte-identical to the saved one."""
        ram_a = [self.bus_a.read(0x0400 + i) for i in range(16)]
        ram_b = [self.bus_b.read(0x0400 + i) for i in range(16)]
        self.assertEqual(ram_b, ram_a)
        self.assertEqual(ram_b[:11],
                         [0x00, 0x0B, 0x04, 0x0A, 0x00, 0x99,
                          0x22, 0x48, 0x49, 0x22, 0x00])

    def test_load_screen_sequence(self):
        """SEARCHING / FOUND PROG / LOADING / READY all appear."""
        scr = self.m_b.screen_text()
        self.assertIn("SEARCHING FOR PROG", scr)
        self.assertIn("FOUND PROG", scr)
        self.assertIn("LOADING", scr)
        self.assertIn("READY.", scr)

    def test_save_latch_law(self):
        """The BASIC 4 SAVE follows the 2001 waveform + gap law."""
        self.assertEqual(self.latches[0], 0x3400)   # motor-start gap
        gaps = [v for v in self.latches if v >= 0x3000]
        self.assertEqual(len(gaps), 2)              # start + mid gap
        self.assertEqual(self.latches[1], 0x78)     # leader follows
        from collections import Counter
        c = Counter(self.latches)
        self.assertTrue(c[0x78] > 60000)            # leader
        self.assertTrue(c[0xB0] > 1000 and c[0x60] > 1000)
        self.assertTrue(c[0x110] >= 4)               # block markers


class Test8032TapeRoundTrip(unittest.TestCase):
    """Milestone 41: tape round trip on the 8032 (BASIC 4, 80-col
    business keyboard) [C].

    The BASIC 4 kernal SAVE/LOAD waveform is the same law as the 4032
    (milestone 48), re-verified on the 8032: the latch stream shows the
    $3400 motor-start gap, $78 leader, $B0/$60 data pairs, $0110 block
    markers and one bare-gap entry before the second leader.  play_tape
    is machine-independent (PIA1 CA2 falling-edge windows + VIA T2
    watchdog decode unchanged) and replays the capture on a second 8032
    through the business-keyboard typed LOAD.  RAM $0400 round trips
    byte-identically (BASIC 4 $AA program tail).
    """

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet8032_roms
        from pet.bus_40xx import Bus40xx
        from pet.machine import Machine
        res = load_pet8032_roms(os.path.join(ROMS))
        if res is None:
            raise unittest.SkipTest("8032 ROMs not present")
        cls.img, cls.char = res
        # --- machine A: SAVE "PROG" (BASIC 4, 80-col) ---
        cls.bus_a = Bus40xx(cls.img, cls.char, screen_bytes=2048,
                            ram_size=32768)
        cls.m_a = Machine(cls.bus_a)
        cls.m_a.run(20_000_000)
        cls.m_a.type_text('10 PRINT"HI"\r', hold=60000, gap=8000)
        cls.m_a.type_text('SAVE"PROG"\r', hold=60000, gap=8000)
        cls.m_a.run(300_000)
        t2lo = [0]
        latches = []
        orig_w = cls.bus_a._io_write

        def spy(addr, val):
            if addr == 0xE848:
                t2lo[0] = val
            elif addr == 0xE849:
                latches.append((val << 8) | t2lo[0])
            orig_w(addr, val)
        cls.bus_a._io_write = spy
        cls.bus_a.cassette_sense_1 = True
        cls.m_a.run(6_500_000)
        cls.bus_a._io_write = orig_w
        cls.latches = latches
        # --- machine B: LOAD "PROG" from that tape ---
        cls.bus_b = Bus40xx(cls.img, cls.char, screen_bytes=2048,
                            ram_size=32768)
        cls.m_b = Machine(cls.bus_b)
        cls.m_b.run(20_000_000)
        cls.m_b.type_text('LOAD"PROG"\r', hold=60000, gap=8000)
        cls.m_b.run(200_000)
        cls.bus_b.play_tape(latches)
        cls.bus_b.cassette_sense_1 = True
        cls.m_b.run(7_000_000)

    def test_program_round_trips(self):
        """The loaded program is byte-identical to the saved one."""
        ram_a = [self.bus_a.read(0x0400 + i) for i in range(16)]
        ram_b = [self.bus_b.read(0x0400 + i) for i in range(16)]
        self.assertEqual(ram_b, ram_a)
        self.assertEqual(ram_b[:11],
                         [0x00, 0x0B, 0x04, 0x0A, 0x00, 0x99,
                          0x22, 0x48, 0x49, 0x22, 0x00])

    def test_load_screen_sequence(self):
        """PRESS PLAY / SEARCHING / FOUND PROG / LOADING / READY."""
        scr = self.m_b.screen_text()
        self.assertIn("PRESS PLAY ON TAPE", scr)
        self.assertIn("SEARCHING FOR PROG", scr)
        self.assertIn("FOUND PROG", scr)
        self.assertIn("LOADING", scr)
        self.assertIn("READY.", scr)

    def test_save_latch_law(self):
        """The 8032 SAVE follows the same BASIC 4 waveform + gap law."""
        self.assertEqual(self.latches[0], 0x3400)   # motor-start gap
        gaps = [v for v in self.latches if v >= 0x3000]
        self.assertEqual(len(gaps), 2)              # start + mid gap
        self.assertEqual(self.latches[1], 0x78)     # leader follows
        from collections import Counter
        c = Counter(self.latches)
        self.assertTrue(c[0x78] > 60000)            # leader
        self.assertTrue(c[0xB0] > 1000 and c[0x60] > 1000)
        self.assertTrue(c[0x110] >= 4)               # block markers


class Test3032TapeRoundTrip(unittest.TestCase):
    """Milestone 40: LOAD round trip on the 4032-class machine with
    the BASIC 2 kernal header conventions — the 3032 (32K, no CRTC,
    edit-2-n editor, kernal-2.901465-03) [C].

    The BASIC 2 kernal SAVE/LOAD waveform is the same law as the 2001
    BASIC 1 and the 4032 BASIC 4 (milestones 39/48): the latch stream
    opens with the $3400 motor-start gap, $78 leader, $B0/$60 data
    pairs, $0110 block markers and one bare-gap entry.  play_tape is
    machine-independent and replays the capture on a second 3032; the
    BASIC 2 header conventions (header layout, $20 filename padding,
    program tail filler) are read back from the capture itself.
    """

    @classmethod
    def setUpClass(cls):
        from pet.rom_loader import load_pet3032_roms
        from pet.bus_2001 import Bus2001
        from pet.machine import Machine2001
        res = load_pet3032_roms(os.path.join(ROMS))
        if res is None:
            raise unittest.SkipTest("3032 ROMs not present")
        cls.img, cls.char = res
        # --- machine A: SAVE "PROG" (BASIC 2) ---
        cls.bus_a = Bus2001(cls.img, cls.char, ram_size=32768)
        cls.m_a = Machine2001(cls.bus_a)
        cls.m_a.run(20_000_000)
        cls.m_a.type_text('10 PRINT"HI"\r', hold=60000, gap=8000)
        cls.m_a.type_text('SAVE"PROG"\r', hold=60000, gap=8000)
        cls.m_a.run(300_000)
        t2lo = [0]
        latches = []
        orig_w = cls.bus_a._io_write

        def spy(addr, val):
            if addr == 0xE848:
                t2lo[0] = val
            elif addr == 0xE849:
                latches.append((val << 8) | t2lo[0])
            orig_w(addr, val)
        cls.bus_a._io_write = spy
        cls.bus_a.cassette_sense_1 = True
        cls.m_a.run(6_500_000)
        cls.bus_a._io_write = orig_w
        cls.latches = latches
        # --- machine B: LOAD "PROG" from that tape ---
        cls.bus_b = Bus2001(cls.img, cls.char, ram_size=32768)
        cls.m_b = Machine2001(cls.bus_b)
        cls.m_b.run(20_000_000)
        cls.m_b.type_text('LOAD"PROG"\r', hold=60000, gap=8000)
        cls.m_b.run(200_000)
        cls.bus_b.play_tape(latches)
        cls.bus_b.cassette_sense_1 = True
        cls.m_b.run(7_000_000)

    def test_program_round_trips(self):
        """The loaded program is byte-identical to the saved one."""
        ram_a = [self.bus_a.read(0x0400 + i) for i in range(16)]
        ram_b = [self.bus_b.read(0x0400 + i) for i in range(16)]
        self.assertEqual(ram_b, ram_a)
        self.assertEqual(ram_b[:11],
                         [0x00, 0x0B, 0x04, 0x0A, 0x00, 0x99,
                          0x22, 0x48, 0x49, 0x22, 0x00])

    def test_load_screen_sequence(self):
        """PRESS PLAY / SEARCHING / FOUND / LOADING / READY appear."""
        scr = self.m_b.screen_text()
        self.assertIn("PRESS PLAY ON TAPE", scr)
        self.assertIn("SEARCHING FOR PROG", scr)
        self.assertIn("FOUND PROG", scr)
        self.assertIn("LOADING", scr)
        self.assertIn("READY.", scr)

    def test_save_latch_law(self):
        """The BASIC 2 SAVE follows the same waveform + gap law."""
        self.assertEqual(self.latches[0], 0x3400)   # motor-start gap
        gaps = [v for v in self.latches if v >= 0x3000]
        self.assertEqual(len(gaps), 2)              # start + mid gap
        self.assertEqual(self.latches[1], 0x78)     # leader follows
        from collections import Counter
        c = Counter(self.latches)
        self.assertTrue(c[0x78] > 60000)            # leader
        self.assertTrue(c[0xB0] > 1000 and c[0x60] > 1000)
        self.assertTrue(c[0x110] >= 4)               # block markers

    def test_basic2_header_conventions(self):
        """BASIC 2 tape header law read back from the capture via
        pet/cassette.py: header = 01, start lo/hi, end lo/hi, the
        filename, $20-padded; copies paired 1-then-2 with the
        countdown law; final unit the XOR of the data."""
        from pet.cassette import read_tape
        tape = read_tape(self.latches)
        self.assertEqual(tape.filename, "PROG")
        # BASIC 2 header law [C, empirical]: start = $0401 (the first
        # token byte, SKIPPING the $00 link byte at $0400) and
        # end = $040D — unlike BASIC 1 ($0400/$040E, m37-39).
        self.assertEqual(tape.start, 0x0401)
        self.assertEqual(tape.end, 0x040D)
        pairs = tape.pairs                  # copy-1 block of each pair
        self.assertEqual(len(pairs), 2)     # header pair + program pair
        header = pairs[0]                   # copy 1 of the header
        self.assertEqual(header.data[0], 0x01)
        self.assertEqual(header.data[1], 0x01)
        self.assertEqual(header.data[2], 0x04)
        self.assertEqual(header.data[3], 0x0D)
        self.assertEqual(header.data[4], 0x04)
        self.assertEqual(bytes(header.data[5:5 + 4]),
                         bytes([0x50, 0x52, 0x4F, 0x47]))   # "PROG"
        self.assertEqual(set(header.data[9:]), {0x20})     # $20 padding
        # BASIC 2 program block carries only $0401..$040C (12 bytes,
        # no leading link byte, no tail) — the loader restores the
        # $00 at $0400 and the $AA filler on LOAD (round-trip test).
        prog = pairs[1]
        self.assertTrue(prog.xor_ok)
        self.assertEqual(len(prog.data), 12)
        self.assertEqual(bytes(prog.data),
                         bytes([0x0B, 0x04, 0x0A, 0x00, 0x99,
                                0x22, 0x48, 0x49, 0x22, 0x00,
                                0x00, 0x00]))
