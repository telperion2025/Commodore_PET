"""Minimal Tkinter frontend for the PET 2001."""

import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pet.rom_loader import load_pet2001_roms
from pet.bus_2001 import Bus2001
from pet.machine import Machine


def main():
    img, char = load_pet2001_roms(os.path.join(ROOT, "roms"))
    bus = Bus2001(img, char)
    m = Machine(bus)
    m.run(200000)

    root = tk.Tk()
    root.title("PET 2001")
    text = tk.Text(root, width=40, height=25, font=("Courier", 12))
    text.pack()
    text.insert("1.0", m.screen_text())
    root.mainloop()


if __name__ == "__main__":
    main()