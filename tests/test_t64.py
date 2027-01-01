# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""T64 archives: directory parsing (including the common bad end
address) and Load PRG from a T64 on the real 2001 ROM."""

import os
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
ROMS = os.path.join(ROOT, "roms")

from pet.t64 import is_t64, read_t64  # noqa: E402


def basic_prg(load, text):
    """A one-line BASIC program 10 PRINT"text" as .prg bytes."""
    toks = b'\x99"' + text + b'"'
    nxt = load + 4 + len(toks) + 1
    body = struct.pack("<HH", nxt, 10) + toks + b"\0" + b"\0\0"
    return struct.pack("<H", load) + body


def make_t64(files, bad_end_for=()):
    """files: [(name, prg_bytes)].  bad_end_for: indexes whose directory
    entry gets the classic wrong end address $C3C6."""
    n = len(files)
    head = bytearray(64)
    head[:19] = b"C64S tape image file"[:19]
    struct.pack_into("<HHH", head, 32, 0x0101, n, n)
    head[40:64] = b"TEST TAPE".ljust(24)
    dirs = bytearray(32 * n)
    data = bytearray()
    base = 64 + 32 * n
    for i, (name, prg) in enumerate(files):
        start = prg[0] | (prg[1] << 8)
        body = prg[2:]
        end = 0xC3C6 if i in bad_end_for else start + len(body)
        struct.pack_into("<BBHH", dirs, 32 * i, 1, 0x82, start, end)
        struct.pack_into("<I", dirs, 32 * i + 8, base + len(data))
        dirs[32 * i + 16:32 * i + 32] = name.ljust(16)
        data += body
    return bytes(head + dirs + data)


class TestT64Parse(unittest.TestCase):
    def test_entries_and_bad_end_address(self):
        a = basic_prg(0x0401, b"FIRST")
        b = basic_prg(0x0401, b"SECOND PROGRAM")
        img = make_t64([(b"ALPHA", a), (b"BETA", b)], bad_end_for=(0, 1))
        self.assertTrue(is_t64(img))
        es = read_t64(img)
        self.assertEqual([e.name for e in es], ["ALPHA", "BETA"])
        self.assertEqual(es[0].prg(), a)      # length from next offset
        self.assertEqual(es[1].prg(), b)      # length from image end

    def test_not_t64(self):
        self.assertFalse(is_t64(b"\x01\x04" + bytes(100)))
        with self.assertRaises(ValueError):
            read_t64(b"\x01\x04" + bytes(100))


def _rung_ok(rung):
    from ui.controller import verify_roms
    try:
        return verify_roms(rung, ROMS)["__ok__"]
    except Exception:
        return False


@unittest.skipUnless(_rung_ok("2001"), "PET 2001 ROMs not present")
class TestT64Load2001(unittest.TestCase):
    def test_load_chosen_entry_and_run(self):
        from ui.controller import PetController
        img = make_t64([(b"ALPHA", basic_prg(0x0401, b"FIRST")),
                        (b"BETA", basic_prg(0x0801, b"FROM T64"))],
                       bad_end_for=(1,))
        path = os.path.join(tempfile.mkdtemp(), "two.t64")
        with open(path, "wb") as f:
            f.write(img)
        c = PetController("2001", roms_dir=ROMS)
        c.boot(max_frames=300)
        self.assertEqual([e.name for e in c.t64_entries(path)], ["ALPHA", "BETA"])
        start, _ = c.load_prg(path, t64_index=1)   # a C64 $0801 program
        self.assertEqual(start, 0x0401)
        c.type_text("RUN\r")
        c.run_frames(20)
        lines = [l.strip() for l in c.screen_text().splitlines() if l.strip()]
        self.assertEqual(lines[-2:], ["FROM T64", "READY."])


if __name__ == "__main__":
    unittest.main()
