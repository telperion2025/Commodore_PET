# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""VICE / CCS64 raw tape images (.TAP, "C64-TAPE-RAW") for the PET.

The emulator's tape model (pet/cassette.py, bus.play_tape) is a stream of
6522 T2 latch values, one per HALF wave: the read line toggles once per
latch, (latch + overhead) cycles after the previous toggle; latches of
$1000 and above are silent gaps (time passes, no toggle).  The line idles
high, so toggles alternate falling, rising, falling, ...

A .TAP file stores FULL waves: each value is the time from one falling
edge to the next (the edge the PET's cassette input triggers on).

Format [VICE manual, "The TAP format"]:
  $00-$0B  "C64-TAPE-RAW"
  $0C      version: 0 = original, 1 = $00 escapes a 3-byte cycle count
  $0D      platform: 0 C64, 1 VIC-20, 2 C16/Plus4, 3 PET, ...
  $0E      video standard (0 PAL, 1 NTSC)
  $0F      reserved
  $10-$13  data size, little endian
  $14...   one byte per wave: cycles / 8; v1: $00 + 24-bit exact cycles
Timer clocks: PET 1 000 000 Hz, C64 985 248 (PAL) / 1 022 730 (NTSC),
VIC-20 1 108 405 (PAL) / 1 022 727 (NTSC), C16 886 724 / 894 886.
Waves from another platform's file are rescaled to the PET's 1 MHz.
"""

import struct

MAGIC = b"C64-TAPE-RAW"
PLATFORM_PET = 3
OVERHEAD = 56          # bus.play_tape's per-latch overhead [C, m39]
GAP_MIN = 0x1000       # latches >= this are silent
PET_CLOCK = 1_000_000

_CLOCKS = {             # (platform, video) -> timer clock in Hz
    (0, 0): 985248, (0, 1): 1022730, (0, 2): 1022730, (0, 3): 1023440,
    (1, 0): 1108405, (1, 1): 1022727,
    (2, 0): 886724, (2, 1): 894886,
    (3, 0): PET_CLOCK, (3, 1): PET_CLOCK,
}


def is_tap(data):
    return data[:12] == MAGIC


# -- latch stream -> TAP --------------------------------------------------------

def latches_to_waves(latches, overhead=OVERHEAD):
    """Full-wave durations (falling edge to falling edge, in cycles) of a
    latch stream as bus.play_tape would play it.  The first value is the
    time from the start of the stream to the first falling edge."""
    t = 0
    level = 1                      # read line idles high
    last_fall = 0
    waves = []
    for v in latches:
        t += (v & 0xFFFF) + overhead
        if v >= GAP_MIN:
            continue
        level ^= 1
        if level == 0:             # falling edge
            waves.append(t - last_fall)
            last_fall = t
    return waves


def encode_tap(waves, version=1, platform=PLATFORM_PET, video=0):
    """A .TAP image from full-wave durations in cycles."""
    body = bytearray()
    for c in waves:
        c = int(round(c))
        n = (c + 4) // 8
        if 1 <= n <= 255:
            body.append(n)
        elif version >= 1:
            body.append(0)
            c = min(c, 0xFFFFFF)
            body += bytes((c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF))
        else:
            body.append(0)          # v0: "longer than 255*8"
    head = MAGIC + bytes((version, platform, video, 0))
    return head + struct.pack("<I", len(body)) + bytes(body)


def latches_to_tap(latches, overhead=OVERHEAD):
    return encode_tap(latches_to_waves(latches, overhead))


# -- TAP -> latch stream -------------------------------------------------------

def decode_tap(data):
    """Full-wave durations in PET (1 MHz) cycles from a .TAP image."""
    if not is_tap(data):
        raise ValueError("not a TAP image (no C64-TAPE-RAW signature)")
    if len(data) < 20:
        raise ValueError("TAP image too short")
    version, platform, video = data[12], data[13], data[14]
    if version > 1:
        raise ValueError("TAP version %d is not supported (v2 is the "
                         "C16 half-wave format)" % version)
    size = struct.unpack_from("<I", data, 16)[0]
    body = data[20:20 + size] if size else data[20:]
    clock = _CLOCKS.get((platform, video), _CLOCKS.get((platform, 0), PET_CLOCK))
    scale = PET_CLOCK / clock
    waves = []
    i = 0
    while i < len(body):
        b = body[i]
        i += 1
        if b:
            c = b * 8
        elif version == 1:
            if i + 3 > len(body):
                break
            c = body[i] | (body[i + 1] << 8) | (body[i + 2] << 16)
            i += 3
        else:
            c = 256 * 8                 # v0 overflow: a pause
        waves.append(c * scale)
    return waves


def silence(cycles, overhead=OVERHEAD):
    """Silent gap latches (no edges) lasting about `cycles`."""
    out = []
    rest = int(cycles)
    while rest >= GAP_MIN + overhead:
        chunk = min(rest, 0xFFFF + overhead)
        if 0 < rest - chunk < GAP_MIN + overhead:
            chunk = rest - (GAP_MIN + overhead)
        out.append(chunk - overhead)
        rest -= chunk
    return out


def _edge_after(cycles, overhead):
    """Latches putting ONE toggle `cycles` after the previous toggle:
    silent gaps for most of a long wait, then the toggle itself."""
    cycles = int(round(cycles))
    if cycles - overhead < GAP_MIN:
        return [max(cycles - overhead, 0)]
    tail = 300                                   # final toggling latch
    return silence(cycles - tail - overhead, overhead) + [tail]


def waves_to_latches(waves, overhead=OVERHEAD):
    """A latch stream that plays the given full waves with each wave's
    FALLING edge at its end, so the intervals between falling edges are
    exactly the waves.  The line idles high, so the first wave is just
    its falling edge; every later wave is a rising edge at its midpoint
    and a falling edge at its end.  A long wave (a pause on the tape)
    is silence followed by a short wave."""
    out = []
    short_half = 176                     # half of a PET "short" wave
    for i, c in enumerate(waves):
        c = int(round(c))
        if i == 0:
            out += _edge_after(c, overhead)
        elif c < 2 * (GAP_MIN + overhead) - 200:
            h1 = c // 2
            out.append(max(h1 - overhead, 0))
            out.append(max(c - h1 - overhead, 0))
        else:
            out += _edge_after(c - short_half, overhead)    # rising, late
            out.append(short_half - overhead)               # falling
    return out


def tap_to_latches(data, overhead=OVERHEAD):
    return waves_to_latches(decode_tap(data), overhead)
