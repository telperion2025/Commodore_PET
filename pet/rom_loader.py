"""Load PET ROMs into a 28K (0x9000-0xFFFF) image.

ROM law [C, verified against the VICE manual (vice-emu.sourceforge.io/vice_3.html)
and the zimmers.net firmware directory 2026-11-28]:
  - PET 2001 (BASIC 1): BASIC 8K at $C000-$DFFF, editor 2K at $E000-$E7FF,
    kernal 4K at $F000-$FFFF. VICE file names:
      basic-1.901439-09-05-02-06.bin (chips 901447-09/-02/-03/-04)
      edit-1-n.901439-03.bin          (chip 901447-05)
      kernal-1.901439-04-07.bin       (chips 901447-06/-07)
  - PET 4032 (BASIC 2): BASIC 8K at $C000-$DFFF, editor 2K at $E000, kernal
    4K at $F000.
  - PET 8032 (BASIC 4): BASIC 12K at $B000-$DFFF (three 4K chips),
    editor 2K at $E000, kernal 4K at $F000.
Offsets below are relative to 0x9000 in the assembled image.
"""

import os

# PET 2001: (file, offset into 0x9000-based image)
PET2001_FILES = [
    ("basic-1.901439-09-05-02-06.bin", 0x3000),  # $C000-$DFFF
    ("edit-1-n.901439-03.bin", 0x5000),         # $E000-$E7FF
    ("kernal-1.901439-04-07.bin", 0x6000),       # $F000-$FFFF
]


def load_pet2001_roms(roms_dir):
    img = bytearray([0xFF]) * 0x7000
    for fname, off in PET2001_FILES:
        path = os.path.join(roms_dir, fname)
        with open(path, "rb") as f:
            data = f.read()
        for i, b in enumerate(data):
            if off + i < len(img):
                img[off + i] = b
    char_path = os.path.join(roms_dir, "characters-1.901447-08.bin")
    with open(char_path, "rb") as f:
        char = f.read()
    return img, char


# PET 4032 (BASIC 2, 40-col, no CRTC or CRTC depending) chip layout
PET4032_CHIPS = [
    ("basic-2-c000.901465-01.bin", 0x3000),
    ("basic-2-d000.901465-02.bin", 0x4000),
    ("edit-2-n.901447-24.bin", 0x5000),
    ("kernal-2.901465-03.bin", 0x6000),
]


def load_pet4032_roms(roms_dir):
    img = bytearray([0xFF]) * 0x7000
    for fname, off in PET4032_CHIPS:
        path = os.path.join(roms_dir, fname)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            data = f.read()
        for i, b in enumerate(data):
            img[off + i] = b
    char_path = os.path.join(roms_dir, "characters-2.901447-10.bin")
    if not os.path.exists(char_path):
        return None
    with open(char_path, "rb") as f:
        char = f.read()
    return img, char


# PET 8032 (BASIC 4, 80-col) chip layout [C]:
# BASIC 4 spans $B000-$DFFF (b000 chip at $B000, c000 at $C000, d000 at $D000),
# editor at $E000, kernal at $F000. Offsets relative to 0x9000.
PET8032_CHIPS = [
    ("basic-4-b000.901465-23.bin", 0x2000),  # $B000 (patched -23; use -19 for original)
    ("basic-4-c000.901465-20.bin", 0x3000),  # $C000
    ("basic-4-d000.901465-21.bin", 0x4000),  # $D000
    ("edit-4-80-b-50Hz.901474-04.bin", 0x5000),  # $E000
    ("kernal-4.901465-22.bin", 0x6000),      # $F000
]


def load_pet8032_roms(roms_dir):
    img = bytearray([0xFF]) * 0x7000
    # BASIC 4 chips
    mapping = [
        ("basic-4-b000.901465-23.bin", 0x2000),
        ("basic-4-c000.901465-20.bin", 0x3000),
        ("basic-4-d000.901465-21.bin", 0x4000),
    ]
    for fname, off in mapping:
        path = os.path.join(roms_dir, fname)
        if os.path.exists(path):
            with open(path, "rb") as f:
                data = f.read()
            for i, b in enumerate(data):
                if off + i < len(img):
                    img[off + i] = b
    # editor at $E000
    for cand in ["edit-4-80-b-50Hz.901474-04.bin", "edit-4-80-b-60Hz.901474-03.bin"]:
        p = os.path.join(roms_dir, cand)
        if os.path.exists(p):
            with open(p, "rb") as f:
                data = f.read()
            for i, b in enumerate(data):
                img[0x5000 + i] = b
            break
    # kernal at $F000
    kp = os.path.join(roms_dir, "kernal-4.901465-22.bin")
    if os.path.exists(kp):
        with open(kp, "rb") as f:
            data = f.read()
        for i, b in enumerate(data):
            img[0x6000 + i] = b
    char_path = os.path.join(roms_dir, "characters-2.901447-10.bin")
    if not os.path.exists(char_path):
        return None
    with open(char_path, "rb") as f:
        char = f.read()
    return img, char
