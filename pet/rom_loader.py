# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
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

# PET 2001: per-chip files (as distributed in the zimmers firmware directory)
# with VICE combined files as fallback. Each chip is 2K. The -09 C000 chip is
# the REVISED -01 (VICE's basic-1 set starts with -09); prefer it when present.
PET2001_CHIPS = [
    [("rom-1-c000.901447-09.bin", "rom-1-c000.901447-01.bin"), 0x3000],
    ["rom-1-c800.901447-02.bin", 0x3800],
    ["rom-1-d000.901447-03.bin", 0x4000],
    ["rom-1-d800.901447-04.bin", 0x4800],
    ["rom-1-e000.901447-05.bin", 0x5000],
    ["rom-1-f000.901447-06.bin", 0x6000],
    ["rom-1-f800.901447-07.bin", 0x6800],
]
# VICE combined equivalents (901439 part numbers on zimmers):
#   basic 8K = 901447-09(rev -01)/-02/-03/-04, editor 2K = -05, kernal 4K = -06/-07
PET2001_COMBINED = [
    ("basic-1.901439-09-05-02-06.bin", 0x3000),
    ("edit-1-n.901439-03.bin", 0x5000),
    ("kernal-1.901439-04-07.bin", 0x6000),
]


def load_pet2001_roms(roms_dir):
    img = bytearray([0xFF]) * 0x7000
    # resolve each chip entry: (name-or-[alternatives], offset)
    def resolve(entry):
        names, off = entry[0], entry[1]
        if isinstance(names, str):
            names = [names]
        for name in names:
            path = os.path.join(roms_dir, name)
            if os.path.exists(path):
                return path, off
        return None, off
    layout = None
    first = PET2001_CHIPS[0][0]
    first = first if isinstance(first, str) else first[0]
    if resolve(PET2001_CHIPS[0])[0]:
        layout = PET2001_CHIPS
    elif os.path.exists(os.path.join(roms_dir, PET2001_COMBINED[0][0])):
        layout = PET2001_COMBINED
    if layout is None:
        raise FileNotFoundError(
            "neither chip-level (%s ...) nor VICE combined (%s) PET 2001 ROMs found in %s"
            % (first, PET2001_COMBINED[0][0], roms_dir))
    for entry in layout:
        path, off = resolve(entry)
        with open(path, "rb") as f:
            data = f.read()
        for i, b in enumerate(data):
            if off + i < len(img):
                img[off + i] = b
    char_path = os.path.join(roms_dir, "characters-1.901447-08.bin")
    with open(char_path, "rb") as f:
        char = f.read()
    return img, char


# PET 4032 [C correction 2026-11-28]: the 4032 shipped with BASIC 4 on the
# universal CRTC board (40-column). The earlier "BASIC 2" layout was actually
# the 3032 (no-CRTC editor edit-2-n) — that variant is kept as load_pet3032_roms.
PET4032_CHIPS = [
    ("basic-4-b000.901465-23.bin", 0x2000),
    ("basic-4-c000.901465-20.bin", 0x3000),
    ("basic-4-d000.901465-21.bin", 0x4000),
    ("edit-4-40-n-50Hz.901498-01.bin", 0x5000),
    ("kernal-4.901465-22.bin", 0x6000),
]

# PET 3032: BASIC 2, 40 columns, NO CRTC (original keyboard)
PET3032_CHIPS = [
    ("basic-2-c000.901465-01.bin", 0x3000),
    ("basic-2-d000.901465-02.bin", 0x4000),
    ("edit-2-n.901447-24.bin", 0x5000),
    ("kernal-2.901465-03.bin", 0x6000),
]


def _load_chipset(roms_dir, chips, charfile, charset):
    img = bytearray([0xFF]) * 0x7000
    for fname, off in chips:
        path = os.path.join(roms_dir, fname)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            data = f.read()
        for i, b in enumerate(data):
            if off + i < len(img):
                img[off + i] = b
    char_path = os.path.join(roms_dir, charfile)
    if not os.path.exists(char_path):
        return None
    with open(char_path, "rb") as f:
        char = f.read()
    return img, char


def load_pet4032_roms(roms_dir):
    return _load_chipset(roms_dir, PET4032_CHIPS, "characters-2.901447-10.bin", 2)


def load_pet3032_roms(roms_dir):
    return _load_chipset(roms_dir, PET3032_CHIPS, "characters-2.901447-10.bin", 2)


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
    """BASIC 4 / 80-column image.  Returns (image, char_rom) or None when
    any chip is absent (same contract as the other loaders)."""
    img = bytearray([0xFF]) * 0x7000
    # BASIC 4 chips
    mapping = [
        ("basic-4-b000.901465-23.bin", 0x2000),
        ("basic-4-c000.901465-20.bin", 0x3000),
        ("basic-4-d000.901465-21.bin", 0x4000),
    ]
    for fname, off in mapping:
        path = os.path.join(roms_dir, fname)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            data = f.read()
        for i, b in enumerate(data):
            if off + i < len(img):
                img[off + i] = b
    # editor at $E000 (accept the dated/archived filename variants)
    for cand in ["edit-4-80-b-50Hz.901474-04.bin", "edit-4-80-b-50Hz.901474-04-0283.bin",
                 "edit-4-80-b-50Hz.901474-04-3681.bin", "edit-4-80-b-50Hz.901474-04_alt.bin",
                 "edit-4-80-b-60Hz.901474-03.bin"]:
        p = os.path.join(roms_dir, cand)
        if os.path.exists(p):
            with open(p, "rb") as f:
                data = f.read()
            for i, b in enumerate(data):
                img[0x5000 + i] = b
            break
    else:
        return None
    # kernal at $F000
    kp = os.path.join(roms_dir, "kernal-4.901465-22.bin")
    if not os.path.exists(kp):
        return None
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


# SuperPET / MMF 9000: 8032 plus the Waterloo add-on boards (6809 CPU, 6551
# ACIA, 64K RAM). The Waterloo ROM set lives in the 6809's 64K address space
# at the addresses their names carry [C per VICE manual + Fachat's SuperPET
# page]. 6502-mode boot is a standard 8032. The 6809 core is its own stage;
# this loader only stages the ROM image.
SUPERPET_WATERLOO = [
    ("waterloo-a000.901898-01.bin", 0xA000),
    ("waterloo-b000.901898-02.bin", 0xB000),
    ("waterloo-c000.901898-03.bin", 0xC000),
    ("waterloo-d000.901898-04.bin", 0xD000),
    ("waterloo-e000.901897-01.bin", 0xE000),
    ("waterloo-f000.901898-05.bin", 0xF000),
]


def load_superpet_roms(roms_dir):
    """Assemble the Waterloo ROM set into a 64K 6809-space image.
    Returns (image_64k, char_rom_4k) or None when the files are absent."""
    img = bytearray([0xFF]) * 0x10000
    for fname, off in SUPERPET_WATERLOO:
        path = os.path.join(roms_dir, fname)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            data = f.read()
        for i, b in enumerate(data):
            if off + i < len(img):
                img[off + i] = b
    char_path = os.path.join(roms_dir, "characters.901640-01.bin")
    if not os.path.exists(char_path):
        return None
    with open(char_path, "rb") as f:
        char = f.read()
    return img, char
