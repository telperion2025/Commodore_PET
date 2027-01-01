# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 71: the Waterloo file-image block format, on real bytes.

The m65 mystery closed: the microMonitor does NOT expect a flat
payload.  A file served to its load command is a sequence of 6-byte
header blocks (load address and byte count BIG-ENDIAN, a flag byte, a
bank byte) terminated by the end block 00 00 00 00 02 00.  Every law
below is pinned against the genuine m69 disks [C, empirical] and
cross-checked [S] against the badline SuperPET emulator, whose
waterloo_traps_spec.rb loads a synthetic flat block at $1000 through
the real menu.
"""

import os
import unittest

from pet.waterloo import (END_BLOCK, BANK_WINDOW, BANK_SIZE, Block,
                          WaterlooFormatError, parse_file_image,
                          is_block_image)

HERE = os.path.dirname(os.path.abspath(__file__))
DISKS = os.path.join(os.path.dirname(HERE), "disks")
LANG_D80 = os.path.join(DISKS, "sp9000lang.d80")
V1_D64 = os.path.join(DISKS, "Waterloo-Language-1.d64")
N1_D64 = os.path.join(DISKS, "Waterloo2-Language-No6702-1.d64")
N2_D64 = os.path.join(DISKS, "Waterloo2-Language-No6702-2.d64")


def _read_d80(path, name):
    from pet.d80 import D80
    with open(path, "rb") as fh:
        return D80(fh.read()).read_file(name)


def _read_d64(path, name):
    from pet.d64 import D64
    with open(path, "rb") as fh:
        return D64(fh.read()).read_file(name)


def _have(*paths):
    return all(os.path.exists(p) for p in paths)


def _parse_all(data):
    """Every block of a banked image: parse, then per-block laws."""
    blocks, trailing = parse_file_image(data)
    return blocks, trailing


class TestLoaderBlock(unittest.TestCase):
    """LOADER: one flat block at $7000 — the endian correction.

    The m70 note read the LOADER header 70 00 as load address $0070;
    the block-format law (big-endian, cross-checked against badline's
    synthetic $1000 flat block) corrects it to $7000.
    """

    @unittest.skipUnless(_have(V1_D64), "Waterloo-Language-1.d64 not in disks/")
    def test_loader_flat_block(self):
        loader = _read_d64(V1_D64, "LOADER")
        self.assertEqual(len(loader), 1293)
        blocks, trailing = parse_file_image(loader)
        self.assertEqual(len(blocks), 1)
        blk = blocks[0]
        self.assertEqual(blk.addr, 0x7000)      # big-endian 70 00
        self.assertEqual(blk.count, 1280)        # big-endian 05 00
        self.assertEqual(blk.flag, 0x00)         # flat load, not banked
        self.assertEqual(blk.bank, 0)
        self.assertEqual(blk.data, loader[6:6 + 1280])
        # exact file accounting: header + data + end block + 1 trailing
        self.assertEqual(6 + 1280 + len(END_BLOCK) + len(trailing), len(loader))
        self.assertEqual(trailing, b"\x01")

    @unittest.skipUnless(_have(LANG_D80), "sp9000lang.d80 not in disks/")
    def test_loader_identical_on_the_d80(self):
        loader80 = _read_d80(LANG_D80, "LOADER")
        loader64 = _read_d64(V1_D64, "LOADER")
        self.assertEqual(loader80, loader64)

    def test_flat_block_endianness_crosscheck(self):
        """[S] badline waterloo_traps_spec.rb: a program that loads at
        $1000, 13 code bytes, end block, no trailing byte."""
        code = bytes([0x8e, 0x80, 0x00, 0x86, 0x4f, 0xa7, 0x80,
                      0x86, 0x4b, 0xa7, 0x84, 0x20, 0xfe])
        program = (bytes([0x10, 0x00, 0x00, len(code), 0x00, 0x00])
                   + code + END_BLOCK)
        blocks, trailing = parse_file_image(program)
        self.assertEqual(blocks, [Block(0x1000, len(code), 0x00, 0, code)])
        self.assertEqual(trailing, b"")  # the loader accepts no trailing bytes


class TestBankedKernelBlocks(unittest.TestCase):
    """The language kernels: flag-$01 blocks through the $9000 window."""

    @unittest.skipUnless(_have(LANG_D80), "sp9000lang.d80 not in disks/")
    def test_edit_three_banks(self):
        edit = _read_d80(LANG_D80, "EDIT")
        blocks, trailing = parse_file_image(edit)
        self.assertEqual(len(blocks), 3)
        self.assertEqual([b.bank for b in blocks], [0, 1, 2])
        for b in blocks:
            self.assertEqual(b.flag, 0x01)       # banked load
            self.assertEqual(b.addr, BANK_WINDOW)  # through the window
            self.assertLessEqual(b.count, BANK_SIZE)
            self.assertGreater(b.count, 0)
        self.assertEqual(trailing, b"\xff")     # the extra byte is real

    @unittest.skipUnless(_have(LANG_D80), "sp9000lang.d80 not in disks/")
    def test_every_program_file_parses_exactly(self):
        """Every block image on the d80 parses to blocks + end block,
        leaving at most the one trailing byte."""
        from pet.d80 import D80
        with open(LANG_D80, "rb") as fh:
            disk = D80(fh.read())
        names = []
        for entry in disk.directory():
            data = disk.read_file(entry.name)
            if is_block_image(data):
                blocks, trailing = parse_file_image(data)
                total = sum(6 + b.count for b in blocks)
                self.assertEqual(total + len(END_BLOCK) + len(trailing),
                                 len(data),
                                 msg="unaccounted bytes in %r" % entry.name)
                self.assertLessEqual(len(trailing), 2)   # 0-2 [TBD] bytes
                for b in blocks:
                    self.assertIn(b.flag, (0x00, 0x01))
                    self.assertLessEqual(b.count, BANK_SIZE)
                names.append(entry.name)
        # the eight genuine 6809 programs are all block images
        self.assertEqual(sorted(names), sorted(
            ["LOADER", "EDIT", "BASIC", "PASCAL",
             "FORTRAN", "APL", "COBOL", "DEVELOPMENT"]))

    @unittest.skipUnless(_have(N1_D64), "No6702-1 not in disks/")
    def test_no6702_continuation_pairs(self):
        """The v2 BASIC splits each bank into two records: the second
        record's address continues the first (addr += count), both
        carry the same bank number, and the pair fits one 4K bank."""
        basic = _read_d64(N1_D64, "BASIC")
        blocks, trailing = parse_file_image(basic)
        self.assertGreater(len(blocks), 4)
        for first, second in zip(blocks[0::2], blocks[1::2]):
            self.assertEqual(second.bank, first.bank)
            self.assertEqual(second.addr, first.addr + first.count)
            self.assertLessEqual(first.count + second.count, BANK_SIZE)
            self.assertEqual(first.flag, 0x01)
            self.assertEqual(second.flag, 0x01)
        self.assertEqual(trailing, b"\x0d\x06")

    @unittest.skipUnless(_have(N2_D64), "No6702-2 not in disks/")
    def test_no6702_apl_banks(self):
        apl = _read_d64(N2_D64, "APL")
        blocks, trailing = parse_file_image(apl)
        self.assertEqual([b.bank for b in blocks],
                         list(range(len(blocks))))   # sequential banks
        self.assertGreater(len(blocks), 8)
        self.assertEqual(trailing, b"\x0d\x35")


class TestNonBlockImages(unittest.TestCase):
    """APL workspaces and text files are not block images."""

    @unittest.skipUnless(_have(LANG_D80), "sp9000lang.d80 not in disks/")
    def test_workspace_rejected(self):
        apl_index = _read_d80(LANG_D80, "apl.index")
        self.assertFalse(is_block_image(apl_index))
        with self.assertRaises(WaterlooFormatError):
            parse_file_image(apl_index)

    def test_end_block_constant(self):
        self.assertEqual(END_BLOCK, b"\x00\x00\x00\x00\x02\x00")


if __name__ == "__main__":
    unittest.main()
