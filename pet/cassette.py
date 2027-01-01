# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Datasette cassette model (minimal).

Records bits written via VIA PB3 and feeds bits back via PIA1 CA1.
Full pulse-law decoding is captured in S3; this module provides the
hardware-facing interface (motor, sense, read/write) used by the bus.

Motor/sense line law (milestone 36, [C] empirical from a full traced
SAVE on the booted 2001 kernal):
  * Sense: PIA1 PA ($E810) bit 4 = cassette #1, bit 5 = cassette #2,
    active LOW (PLAY pressed).  The kernal wait at $F85D spins while
    the masked bit is SET.  Modelled as bus.cassette_sense_1/_2.
  * Motor: the 2001 has NO motor relay.  VIA PB bit 4 is the
    cassette-#2 motor line in the port tables, but across all 41513
    ORB writes of a captured SAVE it is constant 1 — the kernal never
    drives it; the user presses PLAY & RECORD mechanically.  PB5
    "toggling" in the write log is the video-sync INPUT read back by
    the $FC11 LDA $E840 / EOR #$08 / STA $E840 read-modify-write.
    Cassette.motor_w is kept as an inert interface for later CBM
    models that do have a relay.
"""

class Cassette:
    def __init__(self):
        self.motor = False
        self.sense = False  # tape present / sense switch
        # recorded output bits (from SAVE)
        self.out_bits = []
        # input bits (for LOAD), consumed one at a time
        self.in_bits = []
        self.in_pos = 0

    def motor_w(self, state):
        self.motor = bool(state)

    def write(self, bit):
        # called by VIA PB3
        self.out_bits.append(1 if bit else 0)

    def sense_r(self):
        return 1 if self.sense else 0

    def read_bit(self):
        if self.in_pos < len(self.in_bits):
            b = self.in_bits[self.in_pos]
            self.in_pos += 1
            return b
        return 1

    def load_bits(self, bits):
        self.in_bits = list(bits)
        self.in_pos = 0

    def bits_to_bytes(self, bits):
        # group 8 bits LSB-first
        out = bytearray()
        for i in range(0, len(bits) - 7, 8):
            v = 0
            for j in range(8):
                v |= (bits[i + j] & 1) << j
            out.append(v)
        return bytes(out)

# ---------------------------------------------------------------------------
# PET 2001 ROM SAVE pulse law.  [C] Empirically captured from the booted
# Original PET 2001 kernal ROM (Commodore_PET repo, roms/901447-*) by
# tracing the interrupt-driven tape writer (Ace method), 2026-12-05.
#
# Waveform law (all verified against captured SAVE waveforms):
#   * Tape write line = VIA ORB ($E840) bit 3, toggled every pulse
#     ($FC11: LDA $E840 / EOR #$08 / STA $E840).  One pulse per T2 IRQ.
#   * Pulse widths are set by the 6522 T2 latch written per pulse at
#     $E848 (lo) / $E849 (hi):  leader $78, data-0 $60, data-1 $B0,
#     byte marker $0110 (16-bit latch, written with X=1).
#     Measured pulse periods (latch + IRQ overhead): leader ~172 cyc,
#     short ~154, long ~249, marker ~330.
#   * Leader: long run of $78 pulses (block 1: ~54271 pulses; block 2:
#     ~10751; motor-start gap ~19616 cyc before it; inter-block gap
#     ~13858 cyc).
#   * Block preamble: 9 units serializing $89,$88,...,$81 (the $0270
#     block counter, bit 7 set via $FC7D-$FC8C).
#   * Byte unit (40 pulses total): 2 marker pulses ($0110), one sync
#     pair (2 x $B0, hardcoded via $FC07), then the 8 data bits LSB-first
#     of the RAW buffer byte ($FC = byte, loaded at $FCA3), each bit sent
#     as an equal-pulse pair ($B0 = 1 / $60 = 0) followed by its
#     complement pair (error-detect; the $FC EOR #$01 / LSR $FC dance at
#     $FC4D-$FC68, gated by the write-line state so the dance advances
#     once per pulse pair), then a 2-pair trailer carrying the $0265
#     checksum accumulator state.
#   * $0265 checksum: starts 0 per block; per unit $0265 ^= parity(byte);
#     trailer bit t = bit0 of ($0265 EOR 1); afterwards $0265 ^= (1-t).
#   * Block end: one unit serializing $F6 = XOR of all 192 data bytes,
#     then a ~160-pulse end run and the inter-block gap/leader.
#   * Data source: tape buffer via pointer $E3/$E4 (header block starts
#     at $027A: 01, 00, 04, 04, 04, filename, spaces...).
#
# Block/copy law (milestone 37, [C] empirical, SAVE"PROG" of a typed
# 10 PRINT"HI" line): every block is written TWICE — the kernal is
# called with $FD=2 and each copy decrements it.  Copy 1 serializes the
# countdown units $89..$81 (bit 7 set), copy 2 the same units as
# $09..$01.  Block sources come from $F7/$F8 (reloaded per copy):
#   1. header copy 1 (countdown $89..): leader 54271, 192 data units,
#   2. header copy 2 (countdown $09..): leader 10751, same 192 units,
#   3. program copy 1 (countdown $89..): RAM from $0400 up to the
#      program end (BASIC start/end), a SHORT block (<192 units),
#   4. program copy 2 (countdown $09..): same short block again.
# Header data layout: 01, start lo/hi ($00,$04 = $0400), end lo/hi
# ($0E,$04 = $040E), then the filename, then $20 padding.  The final
# unit of every copy = XOR of the copy's data bytes (the $F6/$0265
# unit law of milestone 35), followed by a ~160-pulse end run.
# ---------------------------------------------------------------------------

T2_LEADER = 0x78     # leader pulse latch
T2_SHORT = 0x60      # data-0 pulse latch
T2_LONG = 0xB0       # data-1 / sync pulse latch
T2_MARKER = 0x0110   # byte-marker latch (16-bit)

MARKER_PULSES = 2    # marker pulses before each byte unit
UNIT_DATA_PULSES = 38  # pulses between marker pairs (sync+bits+trailer)


def split_units(latches):
    """Split a captured latch sequence into byte units.

    ``latches`` is a flat list of T2 latch values (one per pulse).
    Returns (leader, units): the leading leader pulses and a list of
    the 38-pulse data bodies (markers excluded).
    """
    units, cur = [], []
    started = False
    for v in latches:
        if v == T2_MARKER:
            if started and len(cur) >= 30:
                units.append(cur)
            started = True
            cur = []
            continue
        if started:
            cur.append(v)
    # Milestone 40 [C]: a real SAVE ends with a ~160-pulse end run of
    # $78 leader pulses and NO following marker, so the trailing run
    # would otherwise be invisible to the unit list (the golden 2001
    # capture only closed its final unit because the capture window
    # caught one extra $0110 latch write).  Append the trailing run as
    # a final unit so the reader can enforce the end-run law on the
    # LAST copy too; read_tape skips >= END_RUN_MIN runs.
    if started and cur:
        units.append(cur)
    leader = len(latches)
    for u in units:
        leader -= len(u) + 2 * MARKER_PULSES
    return leader, units


def decode_unit(body):
    """Decode one 38-pulse byte unit body.

    Returns (value, data_bits, trailer) where value is the serialized
    byte (LSB-first data pairs), data_bits is the 8-bit list, and
    trailer is the 2-bit trailer (checksum state bit, then complement).
    Raises ValueError if the pulse structure does not match the law.
    """
    if len(body) != UNIT_DATA_PULSES:
        raise ValueError(f"unit body has {len(body)} pulses, expected 38")
    bits = [1 if v == T2_LONG else 0 for v in body]
    pairs = [bits[i] for i in range(0, len(bits), 2)]
    # pair 0: sync (hardcoded long); pairs 1..16: b,~b per bit; 17,18: trailer
    data = [pairs[1 + 2 * j] for j in range(8)]
    comp = [pairs[2 + 2 * j] for j in range(8)]
    for j in range(8):
        if comp[j] != 1 - data[j]:
            raise ValueError(f"complement-pair law violated at bit {j}")
    if pairs[0] != 1:
        raise ValueError("missing sync pair")
    trailer = (pairs[17], pairs[18])
    if trailer[1] != 1 - trailer[0]:
        raise ValueError("trailer is not a complement pair")
    value = sum(b << j for j, b in enumerate(data))
    return value, data, trailer


def checksum_trailers(values):
    """Expected trailer bits for a sequence of serialized byte values.

    Simulates the kernal $0265 accumulator: starts at 0, per unit
    ^= parity(value); trailer bit t = bit0 of ($0265 ^ 1); then
    $0265 ^= (1 - t).  Returns a list of (t, 1-t) pairs.
    """
    ck = 0
    out = []
    for v in values:
        p = bin(v & 0xFF).count("1") & 1
        ck ^= p
        t = (ck ^ 1) & 1
        out.append((t, 1 - t))
        ck ^= 1 - t
    return out


# ---------------------------------------------------------------------------
# PET 2001 tape container format "PTAP" v1 (milestone 37).
#
# A container stores the exact pulse stream the ROM kernal produced for
# one SAVE, as the per-pulse T2 latch values the ROM wrote ($E848/$E849):
# that is the ROM's own width command per pulse and reproduces the
# waveform exactly (leader $78 / data-0 $60 / data-1 $B0 / marker
# $0110, plus the two one-shot gap timers $3400/$3410 before the
# leader).  Layout, all integers little-endian:
#
#   offset 0   4s  magic b"PTAP"
#   offset 4   u16 version (1)
#   offset 6   u32 pulse count N
#   offset 10  N x u16 latch values
# ---------------------------------------------------------------------------

CONTAINER_MAGIC = b"PTAP"
CONTAINER_VERSION = 1


def encode_container(latches):
    """Encode a captured latch stream into a PTAP container (bytes)."""
    out = bytearray(CONTAINER_MAGIC)
    out += CONTAINER_VERSION.to_bytes(2, "little")
    out += len(latches).to_bytes(4, "little")
    for v in latches:
        out += (v & 0xFFFF).to_bytes(2, "little")
    return bytes(out)


def decode_container(data):
    """Decode a PTAP container back into its latch stream (list of u16).

    Raises ValueError on a bad magic, unsupported version, or a size
    that does not match the declared pulse count.
    """
    if len(data) < 10 or data[:4] != CONTAINER_MAGIC:
        raise ValueError("not a PTAP container")
    version = int.from_bytes(data[4:6], "little")
    if version != CONTAINER_VERSION:
        raise ValueError(f"unsupported PTAP version {version}")
    n = int.from_bytes(data[6:10], "little")
    if len(data) != 10 + 2 * n:
        raise ValueError(f"PTAP size {len(data)} != 10 + 2*{n}")
    return [int.from_bytes(data[10 + 2 * i:12 + 2 * i], "little")
            for i in range(n)]

# ---------------------------------------------------------------------------
# PET 2001 tape reader (milestone 38): leader/sync/block/checksum decode
# of a captured latch stream (or PTAP container) back into a structured
# tape.  [C] All laws verified empirically against traced SAVE output:
#   * stream = leader ($78 pulses, any length >= LEADER_MIN) then copies
#   * one copy = 9 countdown units ($89..$81 for copy 1, $09..$01 for
#     copy 2), then data units, then one XOR-of-data unit, then a
#     ~160-pulse end run of $78 pulses
#   * the $0265 trailer law (checksum_trailers) spans every unit of the
#     copy: countdown, data and XOR units alike
#   * copies come in pairs (1 then 2) with identical content
#   * first pair = header (01, start lo/hi, end lo/hi, filename,
#     $20 padding); remaining pairs = data blocks (the last one is a
#     SHORT block of raw RAM bytes; per $F6-style law its final unit is
#     the XOR of the copy's data bytes)
# ---------------------------------------------------------------------------

COUNTDOWN_1 = [0x89, 0x88, 0x87, 0x86, 0x85, 0x84, 0x83, 0x82, 0x81]
COUNTDOWN_2 = [0x09, 0x08, 0x07, 0x06, 0x05, 0x04, 0x03, 0x02, 0x01]
LEADER_MIN = 1000          # sanity floor for a leader run of $78 pulses
END_RUN_MIN = 150          # end runs are ~160 $78 pulses


class TapeBlock:
    """One decoded copy of a tape block."""

    def __init__(self, copy, countdown, data, xor_byte):
        self.copy = copy              # 1 or 2
        self.countdown = countdown    # the 9 countdown unit values
        self.data = bytes(data)       # data units, XOR unit excluded
        self.xor_byte = xor_byte      # the final XOR-of-data unit
        self.xor_ok = (xor_byte ==
                       _xor_bytes(self.data)) if data else False

    def __repr__(self):
        return (f"TapeBlock(copy={self.copy}, len={len(self.data)}, "
                f"xor_ok={self.xor_ok})")


def _xor_bytes(data):
    x = 0
    for b in data:
        x ^= b
    return x


def _decode_copy(units, i):
    """Decode the copy starting at units[i]; return (block, next_i).

    Raises ValueError if the countdown, unit structure, trailer law
    or XOR-unit law is violated.
    """
    countdown = []
    for j in range(9):
        if i + j >= len(units) or len(units[i + j]) != 38:
            raise ValueError("truncated countdown")
        countdown.append(decode_unit(units[i + j])[0])
    if countdown == COUNTDOWN_1:
        copy = 1
    elif countdown == COUNTDOWN_2:
        copy = 2
    else:
        raise ValueError(f"bad countdown {[hex(c) for c in countdown]}")
    i += 9
    # trailers ($0265 law) span every unit: countdown + data + XOR
    vals_all = []
    trail_all = []
    for j in range(i - 9, i):
        vals_all.append(decode_unit(units[j])[0])
        trail_all.append(decode_unit(units[j])[2])
    data = []
    while i < len(units) and len(units[i]) == 38:
        v, _, tr = decode_unit(units[i])
        data.append(v)
        trail_all.append(tr)
        i += 1
    if not data:
        raise ValueError("copy has no data units")
    xor_byte = data.pop()
    # trailer law spans countdown + data + XOR units
    expected = checksum_trailers(vals_all + data + [xor_byte])
    if expected != trail_all:
        raise ValueError("trailer ($0265) law violated")
    block = TapeBlock(copy, countdown, data, xor_byte)
    if not block.xor_ok:
        raise ValueError(f"XOR unit ${xor_byte:02X} != "
                         f"${_xor_bytes(block.data):02X}")
    # end run must follow
    if i >= len(units) or len(units[i]) < END_RUN_MIN:
        raise ValueError("missing end run")
    i += 1
    return block, i


def read_tape(latches):
    """Decode a latch stream (one full SAVE) into a Tape.

    Raises ValueError on any law violation (leader, countdown, unit
    structure, trailer parity, XOR checksum, copy pairing, header).
    """
    units = split_units(latches)[1]
    first_marker = latches.index(T2_MARKER) if T2_MARKER in latches else -1
    leader = first_marker if first_marker >= 0 else 0
    if leader < LEADER_MIN:
        raise ValueError(f"no leader run ({leader} pulses)")
    # sanity: every latch before the first marker is a leader/gap latch
    pre = latches[:first_marker]
    for v in pre:
        if v not in (T2_LEADER, 0x3400, 0x3410):
            raise ValueError(f"unexpected pre-leader latch ${v:04X}")
    blocks = []
    i = 0
    while i < len(units):
        u = units[i]
        if len(u) == 38:
            block, i = _decode_copy(units, i)
            blocks.append(block)
        elif len(u) >= END_RUN_MIN:
            i += 1  # end run or inter-pair leader
        else:
            raise ValueError(f"unexpected {len(u)}-pulse run")
    if len(blocks) < 2:
        raise ValueError("tape has no copy pairs")
    # pair the copies: (1, 2) with identical data
    pairs = []
    k = 0
    while k < len(blocks):
        if k + 1 >= len(blocks):
            raise ValueError("odd number of copies")
        b1, b2 = blocks[k], blocks[k + 1]
        if (b1.copy, b2.copy) != (1, 2):
            raise ValueError("copies out of order")
        if b1.data != b2.data or b1.xor_byte != b2.xor_byte:
            raise ValueError("copy pair mismatch")
        pairs.append(b1)
        k += 2
    # first pair = header
    hdr = pairs[0].data
    if len(hdr) < 6 or hdr[0] != 0x01:
        raise ValueError("bad header block")
    start = hdr[1] | (hdr[2] << 8)
    end = hdr[3] | (hdr[4] << 8)
    if end < start:
        raise ValueError("header end < start")
    name_bytes = hdr[5:]
    while name_bytes and name_bytes[-1] == 0x20:
        name_bytes = name_bytes[:-1]
    filename = bytes(name_bytes).decode("latin-1")
    data = b"".join(p.data for p in pairs[1:])
    return Tape(blocks, pairs, filename, start, end, data)


class Tape:
    """A decoded tape: blocks, header fields and the data payload."""

    def __init__(self, blocks, pairs, filename, start, end, data):
        self.blocks = blocks     # every decoded copy, in stream order
        self.pairs = pairs       # one block per pair (copy-1 content)
        self.filename = filename
        self.start = start       # header start address
        self.end = end           # header end address (exclusive)
        self.data = data         # concatenated data-block payload

    def __repr__(self):
        return (f"Tape({self.filename!r}, ${self.start:04X}-${self.end:04X}, "
                f"{len(self.blocks)} copies, {len(self.data)} data bytes)")
