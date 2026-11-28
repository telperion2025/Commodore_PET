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


# PET 8032 (BASIC 4, 80-col) chip layout
PET8032_CHIPS = [
    ("basic-4-b000.901465-23.bin", 0x3000),  # patched BASIC 4
    ("basic-4-c000.901465-20.bin", 0x4000),
    ("edit-4-80-b-50Hz.901474-04.bin", 0x5000),
    ("basic-4-d000.901465-21.bin", 0x4800),  # hmm layout differs; keep simple
]


def load_pet8032_roms(roms_dir):
    # 8032 layout in MAME: basic at 0x3000 (b), 0x4000 (c), editor 0x5000, kernal 0x6000
    img = bytearray([0xFF]) * 0x7000
    mapping = [
        ("basic-4-b000.901465-23.bin", 0x3000),
        ("basic-4-c000.901465-20.bin", 0x4000),
        ("basic-4-d000.901465-21.bin", 0x4800),  # not standard; ignore if missing
    ]
    # editor
    # kernal
    for fname, off in mapping:
        path = os.path.join(roms_dir, fname)
        if os.path.exists(path):
            with open(path, "rb") as f:
                data = f.read()
            for i, b in enumerate(data):
                if off + i < len(img):
                    img[off + i] = b
    # editor at 0x5000
    for cand in ["edit-4-80-b-50Hz.901474-04.bin", "edit-4-80-b-60Hz.901474-03.bin"]:
        p = os.path.join(roms_dir, cand)
        if os.path.exists(p):
            with open(p, "rb") as f:
                data = f.read()
            for i, b in enumerate(data):
                img[0x5000 + i] = b
            break
    # kernal at 0x6000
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
