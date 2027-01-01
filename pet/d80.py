# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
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
BAM_TRACK = 38
# D80 BAM sectors (interleave 3) [S, Schepers]: 38/0 covers tracks
# 1-50, 38/3 covers 51-77.  Entry: 5 bytes at offset 6+(t-lo)*5:
# 1 free-count byte + 4 bitmap bytes (bit per sector, MSB first,
# 1 = free; bits for sectors that do not exist are 0).
BAM_SECTORS = (0, 3)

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

    def disk_id(self):
        """Header block 39/0 bytes $18-$19 [S, Schepers]."""
        off = _sector_offset(HEADER_TRACK, 0)
        return bytes(self.image[off + 0x18:off + 0x1A])

    def dos_version(self):
        """Header block 39/0 bytes $1B-$1C ("2C") [S, Schepers]."""
        off = _sector_offset(HEADER_TRACK, 0)
        v = bytes(self.image[off + 0x1B:off + 0x1D])
        return v if v.strip(b"\x00\xa0 ") else b"2C"

    # ---- BAM law [S, Schepers D80-D82.TXT; C, milestone 75] ----------

    def _bam_bases(self, img):
        """(base_offset, lo_track, hi_track_exclusive) per BAM sector."""
        out = []
        for s in BAM_SECTORS:
            off = _sector_offset(BAM_TRACK, s)
            lo, hi = img[off + 4], img[off + 5]
            out.append((off + 6, lo, hi))
        return out

    def _bam_track_base(self, img, track):
        for base, lo, hi in self._bam_bases(img):
            if lo <= track < hi:
                return base + (track - lo) * 5
        raise ValueError("track %d not covered by any BAM sector" % track)

    def _bam_free(self, img):
        free = {}
        for t in range(1, 78):
            base = self._bam_track_base(img, t)
            free[t] = set()
            for s in range(_sectors_per_track(t)):
                bit = (img[base + 1 + s // 8] >> (7 - s % 8)) & 1
                if bit:
                    free[t].add(s)
        return free

    def _bam_alloc(self, img, track, sector):
        base = self._bam_track_base(img, track)
        img[base + 1 + sector // 8] &= ~(1 << (7 - sector % 8)) & 0xFF
        if img[base] > 0:
            img[base] -= 1

    def _bam_dealloc(self, img, track, sector):
        base = self._bam_track_base(img, track)
        img[base + 1 + sector // 8] |= 1 << (7 - sector % 8)
        img[base] += 1

    def blocks_free(self):
        """Sum of BAM free counts, the directory track 39 excluded
        (mirroring the 1541 BLOCKS FREE convention; the BAM track's
        free sectors are file storage and DO count)."""
        total = 0
        for t in range(1, 78):
            if t == DIR_TRACK:
                continue
            total += self.image[self._bam_track_base(self.image, t)]
        return total

    def _dir_chain(self, img):
        chain = []
        track, sector = DIR_TRACK, 1
        seen = set()
        while track != 0 and (track, sector) not in seen:
            seen.add((track, sector))
            chain.append((track, sector))
            off = _sector_offset(track, sector)
            track, sector = img[off], img[off + 1]
        return chain

    def write_file(self, name, data, ftype=2, replace=True):
        """Write a file per the 8050 law [S/C, milestone 75].

        Allocates data sectors from the BAM (first-fit starting at the
        BAM track 38, sector 1 -- the documented blank-disk behaviour
        "first data write on a blank disk starts at 38/1" -- skipping
        the BAM sectors, then tracks 40-77 and 1-37; the directory
        track is never used for data), chains them (254 data bytes per
        sector; the final sector's link byte is the byte count), fills
        the first free +2-shifted directory slot on the 39/1 chain
        (max 224 entries, the format limit), and returns the NEW
        image bytes.  The allocation ORDER is an emulator choice; the
        BAM/chain/entry formats are law.
        """
        img = bytearray(self.image)
        name_b = name.encode() if isinstance(name, str) else bytes(name)
        if len(name_b) > 16:
            raise ValueError("filename too long (max 16)")
        name_b = name_b.ljust(16, b"\xa0")
        want = name_b.rstrip(b"\xa0").lower()

        free = self._bam_free(img)
        dir_chain = self._dir_chain(img)

        # find an existing entry of the same name (replace) or the
        # first free slot (type byte, entry offset +2, == 0)
        slot = None      # (sector_offset, entry_index_in_sector)
        match = None
        for ts in dir_chain:
            off = _sector_offset(*ts)
            for i in range(8):
                e_off = off + i * 32
                if img[e_off + 2] == 0:
                    # free slot; entry 0 is usable too -- its bytes
                    # 0-1 hold the sector link, which the entry
                    # writer (offsets +2..) leaves intact
                    if slot is None:
                        slot = (e_off, i)
                    continue
                if bytes(img[e_off + 5:e_off + 21]).rstrip(
                        b"\xa0").lower() == want:
                    match = (e_off, i)
        if match is not None:
            if not replace:
                raise KeyError("file exists: %r" % name)
            e_off, _ = match
            # scratch the old entry: free its chain in the BAM
            t, s = img[e_off + 3], img[e_off + 4]
            seen = set()
            while t:
                if (t, s) in seen:
                    break
                seen.add((t, s))
                self._bam_dealloc(img, t, s)
                p = _sector_offset(t, s)
                t, s = img[p], img[p + 1]
            slot = match
        if slot is None:
            raise IOError("directory full (224 entries)")

        # allocate the data chain
        order = [BAM_TRACK] + list(range(40, 78)) + list(range(1, 38))
        sectors = []
        need = max(1, -(-len(data) // 254))
        for t in order:
            for s in sorted(free[t]):
                if len(sectors) < need:
                    if t == BAM_TRACK and s in BAM_SECTORS:
                        continue
                    sectors.append((t, s))
        if len(sectors) < need:
            raise IOError("disk full")
        for t, s in sectors:
            self._bam_alloc(img, t, s)
        for k, (t, s) in enumerate(sectors):
            off = _sector_offset(t, s)
            chunk = bytes(data[k * 254:(k + 1) * 254])
            if k + 1 < len(sectors):
                nxt = sectors[k + 1]
                img[off:off + 256] = bytes([nxt[0], nxt[1]]) + \
                    chunk.ljust(254, b"\x00")
            else:
                cnt = len(chunk) or 254
                img[off:off + 256] = bytes([0, cnt]) + \
                    chunk.ljust(254, b"\x00")

        # the directory entry (+2 shift; entry 0 keeps the T/S link in
        # its bytes 0-1)
        e_off, i = slot
        img[e_off + 2] = 0x80 | (ftype & 0x0F)
        img[e_off + 3], img[e_off + 4] = sectors[0]
        img[e_off + 5:e_off + 21] = name_b
        img[e_off + 30] = need & 0xFF
        img[e_off + 31] = (need >> 8) & 0xFF
        return bytes(img)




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


def blank_d80(disk_name=b"TESTDISK", disk_id=b"RW"):
    """A formatted-blank D80 [S/C, milestone 75]: full 77-track/2083-
    sector geometry; BAM sectors 38/0 (tracks 1-50) and 38/3 (51-77)
    all-free except the BAM sectors themselves and the whole directory
    track 39; header 39/0; the directory chain 39/1..39/28 pre-built
    (224 entries max, the format limit) with an empty 0/FF tail."""
    img = bytearray(256 * 2083)
    # header 39/0
    off = _sector_offset(HEADER_TRACK, 0)
    img[off], img[off + 1] = BAM_TRACK, BAM_SECTORS[0]
    img[off + 2] = 0x43                          # 'C' DOS format version
    img[off + 6:off + 22] = disk_name.ljust(16, b"\xa0")[:16]
    img[off + 0x17] = 0xA0
    img[off + 0x18:off + 0x1A] = disk_id[:2].ljust(2, b" ")
    img[off + 0x1A] = 0xA0
    img[off + 0x1B:off + 0x1D] = b"2C"
    # BAM sectors
    for s, lo, hi in zip(BAM_SECTORS, (1, 51), (51, 78)):
        off = _sector_offset(BAM_TRACK, s)
        nxt = (BAM_TRACK, BAM_SECTORS[1]) if s == 0 else (DIR_TRACK, 1)
        img[off], img[off + 1] = nxt
        img[off + 2] = 0x43
        img[off + 4], img[off + 5] = lo, hi
        for t in range(lo, hi):
            base = off + 6 + (t - lo) * 5
            if t == DIR_TRACK:
                continue                         # count 0, bits 0
            n = _sectors_per_track(t)
            used = set()
            if t == BAM_TRACK:
                used = set(BAM_SECTORS)
            free_n = 0
            for sec in range(n):
                if sec in used:
                    continue
                img[base + 1 + sec // 8] |= 1 << (7 - sec % 8)
                free_n += 1
            img[base] = free_n
    # directory chain 39/1..39/28 (first sector's entry 0 carries the
    # link; all entries free)
    for s in range(1, 29):
        off = _sector_offset(DIR_TRACK, s)
        if s < 28:
            img[off], img[off + 1] = DIR_TRACK, s + 1
        else:
            img[off] = 0
            img[off + 1] = 0xFF
        img[off + 2] = 0                          # entry 0: free
    return bytes(img)
