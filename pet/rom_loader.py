"""Load PET 2001 ROM chips into a 28K (0x9000-0xFFFF) image."""

import os

# Default chip files (relative to roms/) for PET 2001 (static, original BASIC 1)
PET2001_CHIPS = [
    ("rom-1-c000.901447-01.bin", 0x3000),
    ("rom-1-c800.901447-02.bin", 0x3800),
    ("rom-1-d000.901447-03.bin", 0x4000),
    ("rom-1-d800.901447-04.bin", 0x4800),
    ("rom-1-e000.901447-05.bin", 0x5000),
    ("rom-1-f000.901447-06.bin", 0x6000),
    ("rom-1-f800.901447-07.bin", 0x6800),
]


def load_pet2001_roms(roms_dir):
    img = bytearray([0xFF]) * 0x7000
    for fname, off in PET2001_CHIPS:
        path = os.path.join(roms_dir, fname)
        with open(path, "rb") as f:
            data = f.read()
        for i, b in enumerate(data):
            img[off + i] = b
    char_path = os.path.join(roms_dir, "characters-1.901447-08.bin")
    with open(char_path, "rb") as f:
        char = f.read()
    return img, char
