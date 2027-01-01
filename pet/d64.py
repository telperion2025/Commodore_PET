# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Commodore 1541 D64 disk container reader (S6, milestone 66).

Decoded-sector D64 images (the CBM DOS geometry: 35 tracks, variable
sectors per track, 256-byte sectors, directory chain at track 18),
per the CBM DOS reference / VICE PETdoc reading [C].  Pure stdlib,
no dependencies on the rest of the emulator, so it is testable
headless and reusable from pet/ieee488.py's VirtualDrive.

D80 (8050/8250) containers are a separate milestone [TBD].
"""

# Sectors per track for the 1541 zone layout [S, Schepers D64.TXT;
# corrected in milestone 75 -- the m66 table (20/19/18/17/16 zones)
# was wrong: the real law is 21 sectors for ALL of tracks 1-17, then
# 19 (tracks 18-24), 18 (25-30), 17 (31-35), total 683 sectors/174848
# bytes, which is why mount_image sniffs exactly that size]
SECTORS_PER_TRACK = (
    21, 21, 21, 21, 21, 21, 21, 21,  # tracks 1-8
    21, 21, 21, 21, 21, 21, 21, 21, 21,  # tracks 9-17
    19, 19, 19, 19, 19, 19, 19,     # tracks 18-24
    18, 18, 18, 18, 18, 18,         # tracks 25-30
    17, 17, 17, 17, 17,             # tracks 31-35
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
            # 8 entries per sector: the FIRST at byte 2 (after the
            # T/S link), entries 2-8 at the aligned offsets $20, $40,
            # ... $E0 -- the +2 shift applies only to entry 1, whose
            # tail overlaps entry 2's unused first two bytes [S,
            # Schepers D64.TXT; corrected in milestone 75 -- the m66
            # reader used 2+i*32 for every entry]
            for i in range(8):
                start = 2 if i == 0 else i * 32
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

    def disk_id(self):
        """The BAM-block disk ID (18/0 bytes 162-163) [S, CBM DOS]."""
        off = _sector_offset(DIR_TRACK, 0)
        return bytes(self.image[off + 162:off + 164])

    def dos_version(self):
        """The BAM-block DOS version bytes (18/0 bytes 165-166, "2A")."""
        off = _sector_offset(DIR_TRACK, 0)
        v = bytes(self.image[off + 165:off + 167])
        return v if v.strip(b"\x00\xa0 ") else b"2A"

    # ---- BAM law [S, CBM DOS reference; C, milestone 75] --------------
    # 18/0: per track (1-35) a 4-byte entry at offset 4+(t-1)*4:
    # byte 0 = free-sector count, bytes 1-3 = allocation bitmap,
    # one bit per sector, MSB first, 1 = free.  Real 1541 DOS marks
    # the ENTIRE directory track 18 as used on format (hence the
    # canonical 664 blocks free, not 681).

    def _bam_entry(self, img, track):
        off = _sector_offset(DIR_TRACK, 0)
        return off + 4 + (track - 1) * 4

    def _bam_free(self, img):
        """Free (track, sector) pairs per the BAM bitmap."""
        free = {}
        for t in range(1, 36):
            base = self._bam_entry(img, t)
            cnt = img[base]
            free[t] = set()
            for s in range(SECTORS_PER_TRACK[t - 1]):
                bit = (img[base + 1 + s // 8] >> (7 - s % 8)) & 1
                if bit:
                    free[t].add(s)
            if cnt and len(free[t]) != cnt:
                # bitmap is the authority; the count byte is advisory
                pass
        return free

    def _bam_alloc(self, img, track, sector):
        base = self._bam_entry(img, track)
        img[base + 1 + sector // 8] &= ~(1 << (7 - sector % 8)) & 0xFF
        if img[base] > 0:
            img[base] -= 1

    def _bam_dealloc(self, img, track, sector):
        base = self._bam_entry(img, track)
        img[base + 1 + sector // 8] |= 1 << (7 - sector % 8)
        img[base] += 1

    def blocks_free(self):
        """Sum of BAM free counts, the directory track excluded (the
        real 1541 BLOCKS FREE figure)."""
        off = _sector_offset(DIR_TRACK, 0)
        return sum(self.image[self._bam_entry(self.image, t)]
                   for t in range(1, 36) if t != DIR_TRACK)

    def _dir_chain(self, img):
        """The list of directory-sector (track, sector) pairs."""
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
        """Write a file per the CBM DOS law [S/C, milestone 75].

        Allocates data sectors from the BAM (first-fit, tracks 1-17
        then 19-35, ascending -- the directory track is never used for
        data, mirroring the 1541's format convention), chains them
        (254 data bytes per sector; the final sector's link byte is the
        byte count), appends or replaces the 32-byte directory entry
        on the 18/1 chain, and returns the NEW image bytes.  The
        allocation ORDER is an emulator choice; the BAM/chain/entry
        formats are law.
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
        # first free directory slot
        slot_off = None
        match_off = None
        for ts in dir_chain:
            off = _sector_offset(*ts)
            for i in range(8):
                e_off = off + (2 if i == 0 else i * 32)
                ent = img[e_off:e_off + 32]
                if ent[0] == 0:
                    if slot_off is None:
                        slot_off = e_off   # first free slot
                    continue
                if bytes(ent[3:19]).rstrip(b"\xa0").lower() == want:
                    match_off = e_off
        if match_off is not None:
            if not replace:
                raise KeyError("file exists: %r" % name)
            # scratch the old entry: free its chain's sectors in the BAM
            ent = img[match_off:match_off + 32]
            t, s = ent[1], ent[2]
            seen = set()
            while t:
                if (t, s) in seen:
                    break
                seen.add((t, s))
                self._bam_dealloc(img, t, s)
                p = _sector_offset(t, s)
                t, s = img[p], img[p + 1]
            slot_off = match_off   # reuse the same slot, like SAVE@
        if slot_off is None:
            # no free slot: extend the directory with a new 18-track
            # sector (marked used in the BAM like the real format)
            used = set(dir_chain)
            cand = None
            for s in range(SECTORS_PER_TRACK[DIR_TRACK - 1]):
                if s == 0 or (DIR_TRACK, s) in used:
                    continue
                if s in free[DIR_TRACK]:
                    cand = (DIR_TRACK, s)
                    break
            if cand is None:
                raise IOError("directory full")
            prev = dir_chain[-1]
            p_off = _sector_offset(*prev)
            img[p_off], img[p_off + 1] = cand[0], cand[1]
            n_off = _sector_offset(*cand)
            img[n_off] = 0
            img[n_off + 1] = 0
            self._bam_alloc(img, *cand)
            slot_off = n_off + 2

        # allocate the data chain
        order = [t for t in range(1, 36) if t != DIR_TRACK]
        sectors = []
        need = max(1, -(-len(data) // 254))
        for t in order:
            for s in sorted(free[t]):
                if len(sectors) < need:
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

        # the directory entry
        ent = bytearray(32)
        ent[0] = 0x80 | (ftype & 0x0F)      # closed + type
        ent[1], ent[2] = sectors[0]
        ent[3:19] = name_b
        ent[23] = need & 0xFF
        ent[24] = (need >> 8) & 0xFF
        img[slot_off:slot_off + 32] = ent
        return bytes(img)


def blank_d64(disk_name=b"TESTDISK", disk_id=b"64"):
    """A formatted-blank D64 [S/C, milestone 75]: full 35-track
    geometry, BAM all-free except the entire directory track 18
    (the real 1541 format convention -> 664 blocks free), header with
    disk name/ID/DOS bytes, and an empty one-sector directory chain."""
    img = bytearray(256 * sum(SECTORS_PER_TRACK))
    bam_off = _sector_offset(DIR_TRACK, 0)
    img[bam_off], img[bam_off + 1] = DIR_TRACK, 1
    img[bam_off + 2] = 0x41                       # DOS version 'A'
    for t in range(1, 36):
        base = bam_off + 4 + (t - 1) * 4
        if t == DIR_TRACK:
            continue                              # count 0, bits 0
        n = SECTORS_PER_TRACK[t - 1]
        img[base] = n
        for s in range(n):
            img[base + 1 + s // 8] |= 1 << (7 - s % 8)
    nm = disk_name.ljust(16, b"\xa0")[:16]
    img[bam_off + 144:bam_off + 160] = nm
    img[bam_off + 162:bam_off + 164] = disk_id[:2].ljust(2, b" ")
    img[bam_off + 164] = 0xA0
    img[bam_off + 165:bam_off + 167] = b"2A"
    # the directory chain: the whole directory track is pre-chained at
    # format time (18/1..18/18 = 144 entries max, the canonical 1541
    # limit; 18/19 stays allocated but unused)
    for s in range(1, 19):
        off = _sector_offset(DIR_TRACK, s)
        if s < 18:
            img[off], img[off + 1] = DIR_TRACK, s + 1
        else:
            img[off] = 0
            img[off + 1] = 0xFF
        img[off + 2] = 0                     # first entry free
    return bytes(img)
