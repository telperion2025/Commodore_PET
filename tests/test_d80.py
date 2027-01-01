# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Tests for the D80 (8050) container reader — milestone 67.

Builds synthetic D80 images in memory (no ROMs or real disk images
needed) and verifies the 8050 geometry, header, directory and T/S-chain
laws against the format documented by Peter Schepers [C].
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pet import d80
from pet.d80 import (D80, _sector_offset, _sectors_per_track,
                     blank_d80)


def empty_image():
    return bytearray(b"\x00" * (2083 * 256))


def put_sector(img, track, sector, data, at=0):
    off = _sector_offset(track, sector)
    img[off + at:off + at + len(data)] = data


def add_dir_entry(img, first, ftype, start, name, size_sectors):
    """Write a directory entry into 39/1 (single-sector dir here).

    first=True: entry at byte 0 (bytes 0-1 hold the next T/S link).
    first=False: entry at byte 32 with bytes 0-1 zeroed.
    """
    off = _sector_offset(39, 1)
    base = 0 if first else 32
    if not first:
        img[off + base] = 0
        img[off + base + 1] = 0
    img[off + base + 2] = ftype | 0x80      # type, closed
    img[off + base + 3], img[off + base + 4] = start
    nm = name.encode("ascii").ljust(16, b"\xa0")
    img[off + base + 5:off + base + 21] = nm
    img[off + base + 30] = size_sectors & 0xFF
    img[off + base + 31] = (size_sectors >> 8) & 0xFF


class TestGeometry(unittest.TestCase):
    def test_zones(self):
        self.assertEqual(_sectors_per_track(1), 29)
        self.assertEqual(_sectors_per_track(39), 29)
        self.assertEqual(_sectors_per_track(40), 27)
        self.assertEqual(_sectors_per_track(53), 27)
        self.assertEqual(_sectors_per_track(54), 25)
        self.assertEqual(_sectors_per_track(64), 25)
        self.assertEqual(_sectors_per_track(65), 23)
        self.assertEqual(_sectors_per_track(77), 23)
        total = sum(_sectors_per_track(t) for t in range(1, 78))
        self.assertEqual(total, 2083)

    def test_offsets(self):
        # track 1 starts at 0; track 40 after 39*29 sectors; 78 is invalid
        self.assertEqual(_sector_offset(1, 0), 0)
        self.assertEqual(_sector_offset(40, 0), 39 * 29 * 256)
        with self.assertRaises(ValueError):
            _sector_offset(78, 0)
        with self.assertRaises(ValueError):
            _sector_offset(1, 29)


class TestDirectory(unittest.TestCase):
    def test_disk_name(self):
        img = empty_image()
        put_sector(img, 39, 0, b"\x26\x00" + b" sample d80 \xa0\xa0\xa0" +
                   b"\xa0\xa0" + b"er", at=0)
        # name lives at $06..; header starts with BAM link 38/0
        img[_sector_offset(39, 0) + 0:2] = b"\x26\x00"
        img[_sector_offset(39, 0) + 6:22] = b"my test disk".ljust(16, b"\xa0")
        d = D80(bytes(img))
        self.assertEqual(d.disk_name(), "my test disk")

    def test_entries_and_read(self):
        img = empty_image()
        add_dir_entry(img, True, 0x02, (2, 0), "setup", 1)
        add_dir_entry(img, False, 0x01, (3, 0), "data", 1)
        payload = bytes(range(64))
        # one data sector at 2/0: link 0,0 then 64 bytes (count at byte 1)
        put_sector(img, 2, 0, b"\x00\x40" + payload)
        put_sector(img, 3, 0, b"\x00\x03abc")
        d = D80(bytes(img))
        entries = d.directory()
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].name, "setup")
        self.assertEqual(entries[0].ftype, "PRG")
        self.assertTrue(entries[0].closed)
        self.assertEqual(entries[1].name, "data")
        self.assertEqual(entries[1].ftype, "SEQ")
        self.assertEqual(d.read_file("setup"), payload)
        self.assertEqual(d.read_file("DATA"), b"abc")   # case-insensitive
        self.assertIsNone(d.find("nope"))

    def test_multi_sector_chain(self):
        img = empty_image()
        add_dir_entry(img, True, 0x02, (2, 0), "big", 3)
        # 2/0 -> 2/1 -> 2/2 (final, 10 bytes)
        put_sector(img, 2, 0, b"\x02\x01" + b"A" * 254)
        put_sector(img, 2, 1, b"\x02\x02" + b"B" * 254)
        put_sector(img, 2, 2, b"\x00\x0a" + b"C" * 10)
        d = D80(bytes(img))
        self.assertEqual(len(d.read_file("big")), 254 + 254 + 10)
        self.assertEqual(d.read_file("big")[:5], b"AAAAA")
        self.assertEqual(d.read_file("big")[-3:], b"CCC")

    def test_dir_chain_two_sectors(self):
        img = empty_image()
        # 39/1 first entry's bytes 0-1 link to 39/2
        img[_sector_offset(39, 1) + 0:2] = b"\x27\x02"   # 39/2
        add_dir_entry(img, True, 0x02, (2, 0), "one", 1)
        add_dir_entry(img, False, 0x02, (2, 0), "two", 1)
        # second dir sector: entries at 0 and 32 (first doubles as link 0,0)
        img[_sector_offset(39, 2) + 0:2] = b"\x00\x00"
        e = bytearray(32)
        e[2] = 0x82; e[3], e[4] = 5, 6
        e[5:21] = b"three".ljust(16, b"\xa0")
        img[_sector_offset(39, 2):_sector_offset(39, 2) + 32] = e
        d = D80(bytes(img))
        names = [x.name for x in d.directory()]
        self.assertEqual(names, ["one", "two", "three"])

    def test_empty_directory(self):
        img = empty_image()
        img[_sector_offset(39, 1) + 0:2] = b"\x00\x00"
        d = D80(bytes(img))
        self.assertEqual(d.directory(), [])


if __name__ == "__main__":
    unittest.main()


class TestBlankAndWrite(unittest.TestCase):
    """Milestone 75: the D80 write path — blank_d80 factory, the
    Schepers BAM law (38/0 covers tracks 1-50, 38/3 covers 51-77,
    5-byte entries), write_file, replace, and the 39/1..39/28
    pre-chained directory (224 entries max)."""

    def test_blank_disk(self):
        img = blank_d80(b"TESTDISK", b"RW")
        self.assertEqual(len(img), 533248)
        d = D80(img)
        self.assertEqual(d.directory(), [])
        # 2083 sectors minus the whole directory track 39 (29) and
        # the two BAM sectors on track 38
        self.assertEqual(d.blocks_free(), 2052)
        self.assertEqual(d.disk_name(), "TESTDISK")
        self.assertEqual(d.disk_id(), b"RW")
        self.assertEqual(d.dos_version(), b"2C")
        # header links: 39/0 -> 38/0 -> 38/3 -> 39/1
        h = _sector_offset(39, 0)
        self.assertEqual((img[h], img[h + 1]), (38, 0))
        b0 = _sector_offset(38, 0)
        self.assertEqual((img[b0], img[b0 + 1]), (38, 3))
        self.assertEqual((img[b0 + 4], img[b0 + 5]), (1, 51))
        b3 = _sector_offset(38, 3)
        self.assertEqual((img[b3], img[b3 + 1]), (39, 1))
        self.assertEqual((img[b3 + 4], img[b3 + 5]), (51, 78))

    def test_write_starts_at_38_1_and_reads_back(self):
        payload = b"\x01\x04" + b"\x0b\x04\x0a\x00\x99\"HI\"\x00\x00\x00"
        d = D80(blank_d80())
        d2 = D80(d.write_file(b"PROG", payload))
        e = d2.directory()[0]
        self.assertEqual(e.name, "PROG")
        self.assertEqual(e.ftype, "PRG")
        # the documented blank-disk law: first data write at 38/1
        self.assertEqual((e.start_track, e.start_sector), (38, 1))
        self.assertEqual(d2.read_file("prog"), payload)
        self.assertEqual(d2.blocks_free(), 2051)

    def test_write_multi_sector_chain(self):
        payload = bytes((i * 7) & 0xFF for i in range(1000))
        d = D80(blank_d80())
        d2 = D80(d.write_file("BIG", payload))
        self.assertEqual(d2.directory()[0].size_sectors, 4)
        self.assertEqual(d2.read_file("BIG"), payload)
        self.assertEqual(d2.blocks_free(), 2052 - 4)

    def test_write_replaces_same_name(self):
        d = D80(blank_d80())
        d = D80(d.write_file("PROG", b"\x01\x04AA"))
        d = D80(d.write_file("PROG", bytes((i * 3) & 0xFF
                                            for i in range(600))))
        entries = d.directory()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].size_sectors, 3)
        self.assertEqual(d.read_file("PROG"),
                         bytes((i * 3) & 0xFF for i in range(600)))
        self.assertEqual(d.blocks_free(), 2052 - 3)

    def test_directory_spans_sectors(self):
        # 9 files: the 9th lands in 39/2 (entry 0 of the next dir
        # sector, sharing its first two bytes with the T/S link)
        d = D80(blank_d80())
        for k in range(9):
            d = D80(d.write_file(b"F%d" % k, b"\x01\x04X"))
        self.assertEqual([e.name for e in d.directory()],
                         ["F%d" % k for k in range(9)])
        # the F8 entry occupies bytes 2.. of sector 39/2 while its
        # link bytes 0-1 stay intact
        off = _sector_offset(39, 2)
        self.assertEqual(d.image[off], 39)
        self.assertEqual(d.image[off + 1], 3)
