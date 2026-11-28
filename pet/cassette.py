"""Datasette cassette model (minimal).

Records bits written via VIA PB3 and feeds bits back via PIA1 CA1.
Full pulse-law decoding is captured in S3; this module provides the
hardware-facing interface (motor, sense, read/write) used by the bus.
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