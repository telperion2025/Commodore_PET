# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Headless runner for the PET 2001 emulator."""

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from pet.rom_loader import load_pet2001_roms
from pet.bus_2001 import Bus2001
from pet.machine import Machine2001


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roms", default=os.path.join(ROOT, "roms"))
    ap.add_argument("--steps", type=int, default=200000)
    args = ap.parse_args()

    img, char = load_pet2001_roms(args.roms)
    bus = Bus2001(img, char)
    m = Machine2001(bus)
    m.run(args.steps)
    print(m.screen_text())


if __name__ == "__main__":
    main()