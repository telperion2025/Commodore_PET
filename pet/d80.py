"""Commodore 8050 D80 disk container reader (S6, milestone 67).

Sector-for-sector D80 images (256-byte sectors, 77 tracks, 2083 sectors
total) per Peter Schepers' D80-D82 format document (ist.uwaterloo.ca),
cross-checked against the VICE-derived samples it documents [C].  The
8050 geometry differs from the 1541's D64 materially:

  * zones: tracks 1-39 have 29 sectors, 40-53 have 27, 54-64 have 25,
    65-77 have 23;
  * the header block is 39/0 (points at the BAM on track 38, interleaved
    every 3 sectors; D80 uses 38/0 and 38/3);
  * the directory chain starts at 39/1, and directory entries start at
    byte 0 of the sector: the FIRST entry's bytes 0-1 double as the next
    track/sector link, so the entry field layout is shifted by two
    versus the D64 entry (file type at +2, not +0).

Pure stdlib, same API surface as pet/d64.py so pet/ieee488.py can serve
either container uniformly.
"""

# Sectors per track for the 8050 zone layout [C, Schepers D80-D82.TXT]
def _sectors_per_track(track):
    if 1 <= track <= 39:
        return 29
    if 40 <= track <= 53:
        return 27
    if 54 <= track <= 64:
        return 25
    if 65 <= track <= 77:
        return 23
    raise ValueError("track %d out of range" % track)


def _sector_offset(track, sector):
    """Byte offset of a sector in the image (tracks 1-based)."""
    if not 1 <= track <= 77:
        raise ValueError("track %d out of range" % track)
    if not 0 <= sector < _sectors_per_track(track):
        raise ValueError("sector %d out of range for track %d" % (sector, track))
    off = 0
    for t in range(1, track):
        off += _sectors_per_track(t) * 256
    return off + sector * 256


HEADER_TRACK = 39
DIR_TRACK = 39

FTYPES = {0: "DEL", 1: "SEQ", 2: "PRG", 3: "USR", 4: "REL"}
FT_CLOSED = 0x80


class DirEntry:
    """One 32-byte directory entry (fields shifted +2 vs the D64)."""

    def __init__(self, raw, image):
        self.type_byte = raw[2]
        self.start_track = raw[3]
        self.start_sector = raw[4]
        self.raw_name = bytes(raw[5:21]).rstrip(b"\xa0")
        self.name = self.raw_name.decode("ascii", "replace")
        self.ftype = FTYPES.get(self.type_byte & 0x0F, "???")
        self.closed = bool(self.type_byte & FT_CLOSED)
        self.locked = bool(self.type_byte & 0x40)
        self.size_sectors = raw[30] | (raw[31] << 8)
        self._image = image

    def __repr__(self):
        return "<%s %-16s %d sectors @%d/%d%s>" % (
            self.ftype, self.name, self.size_sectors,
            self.start_track, self.start_sector,
            "" if self.closed else " (open)")

    def read(self):
        return read_chain(self._image, self.start_track, self.start_sector)


def read_chain(image, track, sector):
    """Follow a T/S chain and return the data bytes (link bytes
    stripped; the final sector's link-sector byte is the byte count)."""
    out = bytearray()
    seen = set()
    while True:
        if (track, sector) in seen:
            raise ValueError("T/S chain loop at %d/%d" % (track, sector))
        seen.add((track, sector))
        off = _sector_offset(track, sector)
        raw = image[off:off + 256]
        next_t, next_s = raw[0], raw[1]
        if next_t == 0:
            out += raw[2:2 + (next_s if 0 < next_s <= 254 else 254)]
            return bytes(out)
        out += raw[2:]
        track, sector = next_t, next_s


class D80:
    """A D80 image (8050 disk).  D82 (8250, double-sided) is [TBD]."""

    def __init__(self, image):
        self.image = bytes(image)

    @classmethod
    def from_file(cls, path):
        with open(path, "rb") as f:
            return cls(f.read())

    def disk_name(self):
        """Header block 39/0: disk name at bytes $06-$16 (padded $A0)."""
        off = _sector_offset(HEADER_TRACK, 0)
        return self.image[off + 6:off + 22].rstrip(b"\xa0").decode(
            "ascii", "replace")

    def directory(self):
        """All valid directory entries, in disk order (chain from 39/1)."""
        entries = []
        track, sector = DIR_TRACK, 1
        seen = set()
        while track != 0:
            if (track, sector) in seen:
                break
            seen.add((track, sector))
            off = _sector_offset(track, sector)
            raw = self.image[off:off + 256]
            # the first entry starts at byte 0 and its bytes 0-1 ARE
            # the next-sector link; entries 2-8 start at 32, 64, ...
            track, sector = raw[0], raw[1]
            for i in range(8):
                ent = raw[i * 32:(i + 1) * 32]
                if ent[2] == 0:
                    continue   # scratched/unused slot
                entries.append(DirEntry(ent, self.image))
        return entries

    def find(self, name):
        """Case-insensitive lookup; returns the DirEntry or None."""
        want = name.strip().lower()
        for e in self.directory():
            if e.name.strip().lower() == want:
                return e
        return None

    def read_file(self, name):
        e = self.find(name)
        if e is None:
            raise KeyError("no such file: %r" % name)
        return e.read()
