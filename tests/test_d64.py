"""Tests for the D64 container reader (pet/d64.py).

Builds synthetic D64 images in-memory (no fixture files needed):
the CBM DOS geometry is constructed from scratch, so the tests double
as documentation of the container law."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pet.d64 import D64, _sector_offset, SECTORS_PER_TRACK


def build_d64(files, disk_name=b"LANGUAGE ONE"):
    """files: list of (name_ascii, payload_bytes).  Chains each file's
    data through spare sectors, writes the directory chain on track 18,
    and returns the image bytes."""
    n_sectors = sum(len(SECTORS_PER_TRACK) for _ in [0]) and sum(SECTORS_PER_TRACK)
    img = bytearray(b"\x00" * (n_sectors * 256))

    def put(ts, data):
        off = _sector_offset(ts[0], ts[1])
        img[off:off + len(data)] = data

    # spare data sectors: everything outside track 18
    spare = []
    for t in range(1, len(SECTORS_PER_TRACK) + 1):
        if t == 18:
            continue
        for s in range(SECTORS_PER_TRACK[t - 1]):
            spare.append((t, s))
    spare.reverse()   # pop() gives track order

    # write files
    entries = []
    for name, payload in files:
        name_b = name.encode().ljust(16, b"\xa0")
        nbytes = len(payload)
        data = bytearray()
        first = spare.pop()
        chain = [first]
        # split into 254-byte sectors
        i = 0
        secs = []
        while i < nbytes or not secs:
            secs.append(payload[i:i + 254])
            i += 254
            if i >= nbytes:
                break
        cur = first
        for k, blob in enumerate(secs):
            if k + 1 < len(secs):
                nxt = spare.pop()
                put(cur, bytes([nxt[0], nxt[1]]) + blob.ljust(254, b"\x00"))
                chain.append(nxt)
                cur = nxt
            else:
                used = len(blob)
                put(cur, bytes([0, used if used else 254]) +
                    blob.ljust(254, b"\x00"))
        entries.append((name_b, 0x82, first, len(secs)))  # PRG, closed

    # BAM sector (18/0): disk name at 144-159, id at 162-163
    bam = bytearray(b"\x00" * 256)
    bam[0:2] = b"\x12\x01"          # next dir sector: none
    bam[2] = 0x41                   # DOS version 'A'
    bam[144:160] = disk_name.ljust(16, b"\xa0")
    bam[162:164] = b"64"
    put((18, 0), bytes(bam))

    # first directory sector (18/1)
    d = bytearray(b"\x00" * 256)
    d[0:2] = b"\x00\x00"             # end of chain
    for i, (name_b, tbyte, first, nsec) in enumerate(entries):
        o = 2 + i * 32
        d[o + 0] = tbyte
        d[o + 1] = first[0]
        d[o + 2] = first[1]
        d[o + 3:o + 19] = name_b
        d[o + 23] = nsec & 0xFF
        d[o + 24] = (nsec >> 8) & 0xFF
    put((18, 1), bytes(d))
    return bytes(img)


class TestD64(unittest.TestCase):
    def test_geometry(self):
        self.assertEqual(_sector_offset(1, 0), 0)
        self.assertEqual(_sector_offset(18, 0),
                         sum(SECTORS_PER_TRACK[:17]) * 256)
        with self.assertRaises(ValueError):
            _sector_offset(36, 0)
        with self.assertRaises(ValueError):
            _sector_offset(1, 21)

    def test_directory_and_read(self):
        payload = b"\x40\x00" + b"hello waterloo" * 20   # PRG at $0040
        img = build_d64([
            ("setup", payload),
            ("basic", b"\x00\x28" + bytes(range(256))),
        ])
        d = D64(img)
        self.assertEqual(d.disk_name(), "LANGUAGE ONE")
        names = [e.name for e in d.directory()]
        self.assertEqual(names, ["setup", "basic"])
        e = d.directory()[0]
        self.assertEqual(e.ftype, "PRG")
        self.assertTrue(e.closed)
        self.assertEqual(d.read_file("setup"), payload)
        self.assertEqual(d.read_file("BASIC"), b"\x00\x28" + bytes(range(256)))
        with self.assertRaises(KeyError):
            d.read_file("fortran")

    def test_multi_sector_chain(self):
        payload = bytes((i * 7) & 0xFF for i in range(1000))
        img = build_d64([("monitor", payload)])
        d = D64(img)
        self.assertEqual(d.read_file("monitor"), payload)
        e = d.find("MONITOR")
        self.assertEqual(e.size_sectors, 4)   # 1000 = 3*254 + 238

    def test_empty_image(self):
        img = build_d64([])
        d = D64(img)
        self.assertEqual(d.directory(), [])


if __name__ == "__main__":
    unittest.main()
