# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
""".TAP (VICE raw tape) images and the GUI tape deck, against the real
ROMs: a SAVE writes a standard PET tape, .TAP files round trip, LOAD
finds a named file on a multi-file tape, and tapes with nominal PET
timing (as VICE or real hardware would make them) load too."""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROMS = os.path.join(ROOT, "roms")

from pet import tapfile  # noqa: E402
from _stdtape import classify, decode_bytes  # noqa: E402


def _rung_ok(rung):
    from ui.controller import verify_roms
    try:
        return verify_roms(rung, ROMS)["__ok__"]
    except Exception:
        return False


def _lines(c):
    return [l.strip() for l in c.screen_text().splitlines() if l.strip()]


def _ready(c, frames=12000):
    ok = c.run_until(lambda x: x.ready_prompt(), max_frames=frames)
    c.run_frames(8)                       # let the deck see READY.
    return ok


class TestTapCodec(unittest.TestCase):
    def test_header(self):
        tap = tapfile.encode_tap([352, 512, 672])
        self.assertEqual(tap[:12], b"C64-TAPE-RAW")
        self.assertEqual(tap[12], 1)                    # version 1
        self.assertEqual(tap[13], tapfile.PLATFORM_PET)  # 3 = PET
        self.assertEqual(int.from_bytes(tap[16:20], "little"), 3)
        self.assertEqual(list(tap[20:]), [44, 64, 84])

    def test_long_values_use_v1_escape(self):
        tap = tapfile.encode_tap([352, 1_000_000])
        self.assertEqual(list(tap[20:]), [44, 0, 0x40, 0x42, 0x0F])
        self.assertEqual(tapfile.decode_tap(tap), [352, 1_000_000])

    def test_other_platform_clock_is_rescaled(self):
        # a C64 PAL value of 100*8 cycles at 985248 Hz -> PET cycles
        tap = tapfile.encode_tap([800], platform=0, video=0)
        self.assertAlmostEqual(tapfile.decode_tap(tap)[0],
                               800 * 1_000_000 / 985248, places=3)

    def test_rejects_non_tap_and_v2(self):
        with self.assertRaises(ValueError):
            tapfile.decode_tap(b"PTAP" + bytes(20))
        v2 = bytearray(tapfile.encode_tap([352]))
        v2[12] = 2
        with self.assertRaises(ValueError):
            tapfile.decode_tap(bytes(v2))

    def test_waves_survive_latch_round_trip(self):
        waves = [5000, 352, 512, 352, 672, 512, 2_000_000, 352, 352]
        back = tapfile.latches_to_waves(tapfile.waves_to_latches(waves))
        self.assertEqual(len(back), len(waves))
        for a, b in zip(waves, back):
            self.assertLessEqual(abs(a - b), 1, (a, b))

    def test_silence_has_no_edges(self):
        self.assertEqual(tapfile.latches_to_waves(tapfile.silence(500_000)), [])
        total = sum(v + tapfile.OVERHEAD for v in tapfile.silence(500_000))
        self.assertLessEqual(abs(total - 500_000), tapfile.OVERHEAD)


class _DeckTest:
    rung = None

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        cls.tmp = tempfile.mkdtemp()
        c = PetController(cls.rung, roms_dir=ROMS)
        assert c.boot(max_frames=3000)
        c.type_text('10 PRINT"ONE"\r')
        c.type_text('SAVE"ONE"\r')
        assert _ready(c), c.screen_text()
        cls.after_first = len(c.recorded_tape)
        c.type_text("NEW\r")
        c.run_frames(5)
        c.type_text('10 PRINT"TWO"\r')
        c.type_text('SAVE"TWO"\r')
        assert _ready(c), c.screen_text()
        cls.sense_after_save = c.machine.bus.cassette_sense_1
        cls.tap = os.path.join(cls.tmp, "two.tap")
        c.save_recorded_tape(cls.tap)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def _load(self, path, name):
        from ui.controller import PetController
        c = PetController(self.rung, roms_dir=ROMS)
        c.boot(max_frames=3000)
        c.mount_tape_file(path)
        c.type_text('LOAD"%s"\r' % name)
        ok = _ready(c)
        c.type_text("RUN\r")
        c.run_frames(20)
        return ok, _lines(c), c

    def test_deck_records_each_save_and_lets_go(self):
        with open(self.tap, "rb") as f:
            waves = tapfile.decode_tap(f.read())
        self.assertGreater(self.after_first, 1000)
        self.assertFalse(self.sense_after_save)        # PLAY released
        # two files: about twice the waves of the first SAVE alone
        # (two latches per wave)
        first_waves = self.after_first // 2
        self.assertGreater(len(waves), 1.8 * first_waves)
        self.assertLess(len(waves), 2.2 * first_waves)

    def test_tap_is_a_standard_pet_tape(self):
        with open(self.tap, "rb") as f:
            waves = tapfile.decode_tap(f.read())
        data = decode_bytes(waves)
        self.assertTrue(all(parity for _, parity in data))
        raw = bytes(v for v, _ in data)
        # countdown $89..$81, then the header: type 1, start $0400/$0401
        self.assertEqual(raw[:9], bytes(range(0x89, 0x80, -1)))
        self.assertEqual(raw[9], 0x01)
        self.assertIn(raw[10:12], (b"\x00\x04", b"\x01\x04"))
        self.assertIn(b"ONE", raw)
        self.assertIn(b"TWO", raw)

    def test_load_second_file_by_name(self):
        ok, lines, c = self._load(self.tap, "TWO")
        self.assertTrue(ok, lines)
        self.assertEqual(lines[-2:], ["TWO", "READY."])
        self.assertFalse(c.machine.bus.cassette_sense_1)

    def test_tape_with_nominal_pet_timing_loads(self):
        # every wave snapped to the textbook 352/512/672 us: a tape as
        # VICE or a real PET datasette would produce it
        with open(self.tap, "rb") as f:
            waves = tapfile.decode_tap(f.read())
        nominal = {"S": 352, "M": 512, "L": 672}
        snapped = [nominal.get(classify(w), w) for w in waves]
        path = os.path.join(self.tmp, "nominal.tap")
        with open(path, "wb") as f:
            f.write(tapfile.encode_tap(snapped))
        ok, lines, _ = self._load(path, "ONE")
        self.assertTrue(ok, lines)
        self.assertEqual(lines[-2:], ["ONE", "READY."])


@unittest.skipUnless(_rung_ok("2001"), "PET 2001 ROMs not present")
class TestDeck2001(_DeckTest, unittest.TestCase):
    rung = "2001"

    def test_c64_clocked_tap_loads(self):
        with open(self.tap, "rb") as f:
            waves = tapfile.decode_tap(f.read())
        path = os.path.join(self.tmp, "c64.tap")
        with open(path, "wb") as f:      # same tape, C64 PAL timer units
            f.write(tapfile.encode_tap([w * 0.985248 for w in waves],
                                       platform=0, video=0))
        ok, lines, _ = self._load(path, "TWO")
        self.assertTrue(ok, lines)
        self.assertEqual(lines[-2:], ["TWO", "READY."])


@unittest.skipUnless(_rung_ok("4032"), "PET 4032 ROMs not present")
class TestDeck4032(_DeckTest, unittest.TestCase):
    rung = "4032"


@unittest.skipUnless(_rung_ok("8032"), "PET 8032 ROMs not present")
class TestDeck8032(_DeckTest, unittest.TestCase):
    rung = "8032"


if __name__ == "__main__":
    unittest.main()
