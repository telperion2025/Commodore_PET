# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 79: tape mount/record with auto-play on loader entry,
through the headless controller.  All law references: the cassette
round-trip tests (milestones 39/48) and the golden tape (milestone 44).
"""

import base64
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")
GOLDEN = os.path.join(ROOT, "tests", "golden")


def _golden_available():
    try:
        parts = sorted(p for p in os.listdir(GOLDEN)
                       if p.startswith("prog-hi.ptap.b64."))
        return len(parts) == 5
    except OSError:
        return False


def _roms_available():
    try:
        from pet.rom_loader import load_pet2001_roms
        load_pet2001_roms(ROMS)
        return True
    except Exception:
        return False


def _golden_container():
    parts = sorted(p for p in os.listdir(GOLDEN)
                   if p.startswith("prog-hi.ptap.b64."))
    b64 = "".join(open(os.path.join(GOLDEN, p), "r").read().strip()
                  for p in parts)
    return base64.b64decode(b64)


@unittest.skipUnless(_roms_available() and _golden_available(),
                     "2001 ROMs or golden tape not present")
class TestTapeAutoplayAndRecord(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        cls.c = PetController("2001", roms_dir=ROMS)
        cls.c.boot(max_frames=200)

    def test_mount_golden_and_autoplay_on_loader_entry(self):
        """mount_tape arms; LOAD"PROG" triggers the tape exactly at
        loader entry (the PRESS PLAY prompt, before SEARCHING), and the
        golden program lands in RAM byte-identically [C, golden tape =
        SAVE"PROG" of 10 PRINT"HI" on the 2001]."""
        from pet.cassette import decode_container
        container = _golden_container()
        latches = decode_container(container)
        self.assertEqual(len(latches), 83754)
        self.c.mount_tape(latches)
        self.assertFalse(self.c.tape_played)
        screen = self.c.load_tape("PROG")
        self.assertIsNotNone(screen)
        self.assertTrue(self.c.tape_played)
        self.assertIn("SEARCHING FOR PROG", screen)
        self.assertIn("FOUND PROG", screen)
        self.assertIn("READY.", screen)
        # golden payload lands at $0400 [C, MANIFEST]
        ram = bytes(self.c.machine.bus.read(0x0400 + i) for i in range(14))
        self.assertEqual(ram.hex(), "000b040a00992248492200000024")

    def test_record_and_file_round_trip(self):
        """record_start/stop captures the SAVE latch stream; the PTAP
        file round-trips through save_tape_file/decode and the stream
        decodes with the milestone-38 reader law."""
        from pet.cassette import read_tape, decode_container
        c = self.c
        c.type_text('NEW\r')
        c.run_frames(2)
        c.type_text('10 PRINT"HI"\r')
        c.record_start()
        c.type_text('SAVE"PROG"\r')
        fired = c.run_until(lambda x: x.ready_prompt(), max_frames=6000)
        latches = c.record_stop()
        self.assertTrue(fired)
        self.assertGreater(len(latches), 1000)
        tape = read_tape(latches)
        self.assertEqual(tape.filename, "PROG")
        # the capture must equal the RAM the SAVE copied ($0400..end);
        # the byte past the end-of-program 00 00 is untouched RAM
        # (the golden capture's $24 tail vs this run's $0A — same
        # program, different uninitialized tail).
        ram = bytes(c.machine.bus.read(tape.start + i)
                    for i in range(tape.end - tape.start))
        self.assertEqual(tape.data, ram)
        self.assertEqual(tape.data[:13].hex(),
                         "000b040a009922484922000000")
        # PTAP file round trip
        tmp = tempfile.mkdtemp()
        try:
            path = os.path.join(tmp, "save.ptap")
            c.save_tape_file(latches, path)
            with open(path, "rb") as f:
                back = decode_container(f.read())
            self.assertEqual(back, latches)
        finally:
            import shutil
            shutil.rmtree(tmp)

    def test_unmount_and_no_tape_searches_forever(self):
        """LOAD with no tape mounted keeps SEARCHING (the m39 no-tape
        law) — the controller must not attach anything."""
        c = self.c
        c.unmount_tape()
        c.type_text('LOAD"PROG"\r')
        fired = c.run_until(lambda x: x.ready_prompt(), max_frames=300)
        self.assertFalse(fired)
        self.assertIn("SEARCHING FOR PROG", c.screen_text())


if __name__ == "__main__":
    unittest.main()
