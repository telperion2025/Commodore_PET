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
