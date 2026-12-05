"""Commodore 1541 D64 disk container reader (S6, milestone 66).

Decoded-sector D64 images (the CBM DOS geometry: 35 tracks, variable
sectors per track, 256-byte sectors, directory chain at track 18),
per the CBM DOS reference / VICE PETdoc reading [C].  Pure stdlib,
no dependencies on the rest of the emulator, so it is testable
headless and reusable from pet/ieee488.py's VirtualDrive.

D80 (8050/8250) containers are a separate milestone [TBD].
"""

# Sectors per track for the 1541 zone layout [C, CBM DOS reference]
SECTORS_PER_TRACK = (
    21, 21, 21, 21, 21,          # tracks 1-5
    20, 20, 20, 20, 20, 20,      # tracks 6-11
    19, 19, 19, 19, 19, 19,     # tracks 12-17
    18, 18,                     # tracks 18-19
    17, 17, 17, 17, 17, 17,     # tracks 20-25
    16, 16, 16, 16, 16, 16,     # tracks 26-31
    15, 15, 15,                 # tracks 32-35
)

DIR_TRACK = 18

# File types (dir entry byte 0 low nibble) [C]
FTYPES = {0: "DEL", 1: "SEQ", 2: "PRG", 3: "USR", 4: "REL"}
FT_CLOSED = 0x80   # bit 7: file properly closed

# CBM DOS interleave is irrelevant to a decoded image; sectors are
# laid out sequentially per track.


def _sector_offset(track, sector):
    """Byte offset of a sector in the image (tracks 1-based)."""
    if not 1 <= track <= len(SECTORS_PER_TRACK):
        raise ValueError("track %d out of range" % track)
    if not 0 <= sector < SECTORS_PER_TRACK[track - 1]:
        raise ValueError("sector %d out of range for track %d" % (sector, track))
    off = 0
    for t in range(1, track):
        off += SECTORS_PER_TRACK[t - 1] * 256
    return off + sector * 256


class DirEntry:
    """One 32-byte directory entry."""

    def __init__(self, raw, image):
        self.type_byte = raw[0]
        self.start_track = raw[1]
        self.start_sector = raw[2]
        self.raw_name = bytes(raw[3:19]).rstrip(b"\xa0")
        self.name = self.raw_name.decode("ascii", "replace")
        self.ftype = FTYPES.get(self.type_byte & 0x0F, "???")
        self.closed = bool(self.type_byte & FT_CLOSED)
        self.locked = bool(self.type_byte & 0x40)
        self.size_sectors = raw[23] | (raw[24] << 8)
        self._image = image

    def __repr__(self):
        return "<%s %-16s %d sectors @%d/%d%s>" % (
            self.ftype, self.name, self.size_sectors,
            self.start_track, self.start_sector,
            "" if self.closed else " (open)")

    def read(self):
        """File bytes: the chained data sectors, without the link bytes.
        PRG/SEQ payloads follow; the first two bytes of a PRG are its
        load address (CBM convention), kept in the payload."""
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


class D64:
    """A decoded-sector D64 image (optionally with error bytes appended;
    those are ignored for reading)."""

    def __init__(self, image):
        self.image = bytes(image)

    @classmethod
    def from_file(cls, path):
        with open(path, "rb") as f:
            return cls(f.read())

    def directory(self):
        """All valid directory entries, in disk order."""
        entries = []
        track, sector = DIR_TRACK, 1
        seen = set()
        while track != 0:
            if (track, sector) in seen:
                break
            seen.add((track, sector))
            off = _sector_offset(track, sector)
            raw = self.image[off:off + 256]
            track, sector = raw[0], raw[1]
            # 8 entries per sector, the first at byte 2 (after the T/S
            # link); the 8th entry's tail is truncated by the sector
            # boundary [C, CBM DOS directory layout]
            for i in range(8):
                start = 2 + i * 32
                ent = raw[start:start + 32]
                if len(ent) < 32 or ent[0] == 0:
                    continue   # deleted/unused slot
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
        """File bytes by name; ValueError if absent."""
        e = self.find(name)
        if e is None:
            raise KeyError("no such file: %r" % name)
        return e.read()

    def disk_name(self):
        """The BAM-block disk title (track 18 sector 0, bytes 144-159)."""
        off = _sector_offset(DIR_TRACK, 0)
        return self.image[off + 144:off + 160].rstrip(b"\xa0").decode(
            "ascii", "replace")
