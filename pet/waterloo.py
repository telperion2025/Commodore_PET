# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Waterloo file-image block format (milestone 71).

What the SuperPET microMonitor expects to receive after the IEEE-488
read: the loaded file is a sequence of fixed-header blocks, terminated
by an end block.  Decoded empirically from the genuine Waterloo disks
(m69 set: sp9000lang.d80, sp9000tut.d80, the v1 and v2 language d64s)
and cross-checked [S] against the working SuperPET emulator badline
(elektronaut/badline, waterloo_traps_spec.rb, PR #819), whose synthetic
menu-loaded program uses exactly this layout.

Block record (milestone 71 [C, empirical]):

    byte 0-1   load address, BIG-ENDIAN (the m70 note read the LOADER
               header 70 00 as $0070; the endian law corrects it: $7000)
    byte 2-3   byte count of the data, BIG-ENDIAN
    byte 4     flag: $00 = flat load at the stated address (LOADER at
               $7000); $01 = load through the 4K bank window at $9000
    byte 5     bank number (0..15) for flag-$01 blocks: the SuperPET's
               64K board is 16 banks of 4K mapped one at a time at $9000
               through the bank latch at $EFFC.  Flag-$00 blocks carry 0.
    byte 6..   data (count bytes)

End block (the load terminator): 00 00 00 00 02 00 (address 0000,
count 0000).  Every genuine program file carries one further trailing
byte after the end block (LOADER: 01, EDIT: ff, BASIC: 97, ...); its
semantics stay [TBD] — badline's synthetic file omits it and the
loader still completes the load, so the parser accepts 0 or 1 trailing
byte and reports it.

Non-program files (APL workspaces apl.* with headers 0a 82 / 00 36,
text files, hd.map) are NOT block images; parse_file_image raises
WaterlooFormatError on them.
"""

END_BLOCK = b"\x00\x00\x00\x00\x02\x00"
FLAG_FLAT = 0x00
FLAG_BANK = 0x01
BANK_WINDOW = 0x9000
BANK_SIZE = 0x1000


class WaterlooFormatError(ValueError):
    """The bytes are not a Waterloo block-format file image."""


class Block(object):
    """One load record: address, count, flag, bank, data."""

    __slots__ = ("addr", "count", "flag", "bank", "data")

    def __init__(self, addr, count, flag, bank, data):
        self.addr = addr
        self.count = count
        self.flag = flag
        self.bank = bank
        self.data = data

    def __eq__(self, other):
        return (isinstance(other, Block)
                and (self.addr, self.count, self.flag, self.bank, self.data)
                == (other.addr, other.count, other.flag, other.bank,
                    other.data))

    def __repr__(self):
        return "Block(addr=$%04x count=%d flag=$%02x bank=%d)" % (
            self.addr, self.count, self.flag, self.bank)


def parse_file_image(data):
    """Parse a Waterloo block-format file image.

    Returns (blocks, trailing) where blocks is the list of Block
    records (in file order, end block excluded) and trailing is the
    0-2 bytes after the end block (b"" when the file ends with the
    end block, badline-style).

    Raises WaterlooFormatError on a malformed or non-block image.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise WaterlooFormatError("file image must be bytes")
    data = bytes(data)
    off = 0
    blocks = []
    while True:
        if off + 6 > len(data):
            raise WaterlooFormatError(
                "block header truncated at offset %d" % off)
        header = data[off:off + 6]
        if header == END_BLOCK:
            off += 6
            break
        addr = (header[0] << 8) | header[1]
        count = (header[2] << 8) | header[3]
        flag = header[4]
        bank = header[5]
        if addr == 0 or count == 0:
            raise WaterlooFormatError(
                "bad block header %s at offset %d" % (header.hex(), off))
        if off + 6 + count > len(data):
            raise WaterlooFormatError(
                "block data truncated at offset %d" % off)
        blocks.append(Block(addr, count, flag, bank,
                            data[off + 6:off + 6 + count]))
        off += 6 + count
    rest = len(data) - off
    if rest > 2:
        raise WaterlooFormatError("%d bytes after the end block" % rest)
    trailing = data[off:]
    return blocks, trailing


def is_block_image(data):
    """Cheap sniff: does the first block header look genuine?

    The genuine program files on the m69 disks open with a flat LOADER
    block (addr $7000) or a banked kernel block (addr $9000, flag 01).
    """
    if not isinstance(data, (bytes, bytearray)) or len(data) < 6:
        return False
    data = bytes(data)
    addr = (data[0] << 8) | data[1]
    return addr in (0x7000, 0x9000) and data[4] in (0, 1)
