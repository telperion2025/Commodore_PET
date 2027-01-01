# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""T64 tape archives (C64S format) [VICE manual, "The T64 format"].

  0   32  signature, starts "C64" ("C64 tape image file", "C64S tape ...")
  32   2  version ($0100 / $0101)
  34   2  directory entries
  36   2  used entries
  40  24  tape name
  64  32*n directory: type(1: normal file), CBM file type ($82 = PRG),
          start addr(2), end addr(2), unused(2), data offset(4), unused(4),
          file name(16, padded with $20)

Many T64 files in circulation carry a wrong end address (often $C3C6),
so a file's length is taken from the end address only when that stays
inside the image and before the next file's data; otherwise the data
runs to the next file or the end of the image.
"""

import struct


def is_t64(data):
    return len(data) >= 64 and data[:3] == b"C64" and b"tape" in data[:32].lower()


class T64Entry:
    def __init__(self, name, ftype, start, data):
        self.name = name                 # str, trailing spaces stripped
        self.ftype = ftype
        self.start = start
        self.data = data                 # program bytes, no load address

    def prg(self):
        """The file as a .prg: 2-byte load address + data."""
        return struct.pack("<H", self.start) + self.data

    def __repr__(self):
        return "T64Entry(%r, $%04X, %d bytes)" % (self.name, self.start,
                                                  len(self.data))


def read_t64(data):
    """The used entries of a T64 image, in directory order."""
    if not is_t64(data):
        raise ValueError("not a T64 image")
    max_entries, used = struct.unpack_from("<HH", data, 34)
    n = max(max_entries, used, 1)
    raw = []
    for i in range(n):
        off = 64 + 32 * i
        if off + 32 > len(data):
            break
        etype, ftype, start, end = struct.unpack_from("<BBHH", data, off)
        offset = struct.unpack_from("<I", data, off + 8)[0]
        name = data[off + 16:off + 32].rstrip(b" \x00\xa0")
        if etype == 0 or offset >= len(data):
            continue
        raw.append((offset, start, end, ftype, name))
    offsets = sorted(r[0] for r in raw)
    entries = []
    for offset, start, end, ftype, name in raw:
        later = [o for o in offsets if o > offset]
        limit = later[0] if later else len(data)
        length = (end - start) & 0xFFFF
        if length == 0 or offset + length > limit:
            length = limit - offset
        entries.append(T64Entry(name.decode("latin-1"), ftype, start,
                                bytes(data[offset:offset + length])))
    return entries
