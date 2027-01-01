# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Tkinter frontend for the PET ladder (milestones 77-82).

The S7 GUI law: the Tk layer is a THIN shell over the headless
controller (ui/controller.py) and the keysym tables (ui/keysyms.py).
Every decision this module makes — which rung, which ROMs passed the
md5 gate, which matrix position a keypress hits, what the machine is
doing, what a screenshot/snapshot contains — is made in headless-
testable code; Tk only draws and forwards events.

ROM picker (milestone 77): `pick()` builds the per-rung md5-gate
report from ui.controller.verify_roms and shows it as a table; a rung
whose report["__ok__"] is False cannot be booted from the picker (the
gate raises in PetController anyway — the picker just shows WHY).

Tool buttons (milestones 79-82): tape mount (auto-plays at the
loader's PRESS PLAY prompt), screenshots (ui/screenshots.py), state
snapshots (ui/snapshots.py).  The monitor (milestone 80) exposes a
one-shot classification readout.
"""

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ui.controller import RUNGS, verify_roms, PetController, RomGateError
from ui.keysyms import build_keysym_table, GLYPH_TO_KEYSYM
from pet.machine import frame_cycles
from ui import screen_render
from ui.keyqueue import KeyQueue


def tkinter_available():
    """True when this process can actually create a Tk root window."""
    try:
        import tkinter as tk
        tk.Tk().destroy()
        return True
    except Exception:
        return False


class GuiUnavailable(RuntimeError):
    """Raised when PetGui is constructed without a usable Tk/display."""


def picker_rows(rung, roms_dir):
    """Display rows for the ROM picker: [(file, status, md5_or_empty)].
    Pure logic — unit-tested without Tk."""
    report = verify_roms(rung, roms_dir)
    rows = []
    for name in sorted(k for k in report if k != "__ok__"):
        entry = report[name]
        rows.append((name, entry["status"], entry["md5"] or ""))
    return rows, report["__ok__"]


class PetGui:
    """Main window: PET screen text + keyboard event forwarding.

    The frame scheduler cadence: the Tk after-loop ticks at ~30Hz and
    each tick runs as many scheduler frames (video-sync half-periods,
    see ui/controller.py) as wall-clock time says are due, so the
    machine runs at its real speed.  If the host cannot keep up, a tick
    runs at most MAX_FRAMES_PER_TICK frames and the emulation slows
    down instead of starving the Tk event loop.  Keystrokes go through a
    KeyQueue (ui/keyqueue.py), which plays them into the PET matrix one
    at a time, so fast typing and pastes arrive intact.  The host's
    modifier keys are not forwarded: the keysym table decides SHIFT.
    """

    TICK_MS = 33
    MAX_FRAMES_PER_TICK = 8   # catch-up cap (~67ms of machine time)
    # host keys never forwarded to the matrix (SHIFT comes from the table)
    MODIFIERS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L",
                 "Alt_R", "Meta_L", "Meta_R", "Super_L", "Super_R",
                 "Caps_Lock", "Option_L", "Option_R"}

    def __init__(self, rung="2001", roms_dir=None, controller=None,
                 boot_frames=12000):
        self.roms_dir = roms_dir or os.path.join(ROOT, "roms")
        if rung not in RUNGS:
            raise ValueError("unknown rung %r" % rung)
        self.rung = rung
        self.controller = controller
        self.boot_frames = boot_frames
        self.keysym_table = build_keysym_table(rung)
        self._keys = None                # KeyQueue, made once booted
        self._last_tick = None
        self._palette = screen_render.palette_for(rung)
        self._screen = screen_render.ScreenDiff()
        self._layout_cols = None
        self._glyphs = {}
        self._cells = []
        self._zoom = (2, 2)
        try:
            import tkinter as tk
        except Exception as e:
            raise GuiUnavailable("tkinter is not usable: %s" % e)
        self.tk = tk
        self._build()

    # -- m79-82 tool buttons (each calls the headless-tested modules) --
    def mount_tape_file(self, path=None):
        from tkinter import filedialog
        if path is None:
            path = filedialog.askopenfilename(
                filetypes=[("Tape image", "*.tap *.ptap *.b64*"),
                           ("All files", "*")])
        if not path:
            return
        try:
            self.controller.mount_tape_file(path)
        except (OSError, ValueError) as e:
            self._report("Mount tape failed: %s" % e)
            return
        self._report("Tape %s in the deck: LOAD plays it from the start"
                     % os.path.basename(path))

    def save_tape_file(self, path=None):
        """Write everything SAVEd to tape so far (the deck records each
        SAVE onto its blank tape automatically)."""
        from tkinter import filedialog
        if not self.controller.recorded_tape:
            self._report("Nothing saved to tape yet: SAVE\"NAME\" in BASIC "
                         "first")
            return
        if path is None:
            path = filedialog.asksaveasfilename(
                defaultextension=".tap",
                filetypes=[("VICE tape image", "*.tap"),
                           ("PTAP container", "*.ptap")])
        if path:
            self.controller.save_recorded_tape(path)
            self._report("Tape saved to %s" % os.path.basename(path))

    def new_disk(self, kind=None):
        """Format a blank disk in device 8 (D64, or D80 when asked)."""
        if kind is None:
            from tkinter import messagebox
            ans = messagebox.askyesnocancel(
                "New disk", "Format a D64 (1541, 170K)?\n\n"
                "Yes = D64   No = D80 (8050, 520K)")
            if ans is None:
                return
            kind = "d64" if ans else "d80"
        try:
            self.controller.new_disk(kind)
        except RuntimeError as e:
            self._report("New disk failed: %s" % e)
            return
        self._report("Blank %s in device 8: DSAVE onto it, then Save disk..."
                     % kind.upper())

    def _report(self, msg):
        """Show a one-line message in the status bar (errors included)."""
        self._message = msg
        if getattr(self, "status", None) is not None:
            self.status.config(text=msg)

    def load_prg_file(self, path=None, t64_index=None):
        from tkinter import filedialog
        if path is None:
            path = filedialog.askopenfilename(
                filetypes=[("PET program", "*.prg *.t64"), ("All files", "*")])
        if not path:
            return
        try:
            if path.lower().endswith(".t64") and t64_index is None:
                t64_index = self._pick_t64_entry(path)
                if t64_index is None:
                    return
            start, end = self.controller.load_prg(path, t64_index or 0)
        except (OSError, ValueError, RuntimeError, IndexError) as e:
            self._report("Load PRG failed: %s" % e)
            return
        kind = "BASIC program: type RUN" if start in (0x0401,) else \
            "machine code: start with SYS %d" % start
        self._report("Loaded %s at $%04X-$%04X (%s)"
                     % (os.path.basename(path), start, end - 1, kind))

    def _pick_t64_entry(self, path):
        """Index of the program to load from a T64 (asks when it holds
        more than one)."""
        entries = self.controller.t64_entries(path)
        if len(entries) <= 1:
            return 0
        from tkinter import simpledialog
        listing = "\n".join("%d  %s  ($%04X, %d bytes)"
                            % (i + 1, e.name, e.start, len(e.data))
                            for i, e in enumerate(entries[:20]))
        n = simpledialog.askinteger(
            "T64 archive", "Which program?\n\n" + listing,
            minvalue=1, maxvalue=len(entries), initialvalue=1)
        return None if n is None else n - 1

    def mount_disk_file(self, path=None):
        from tkinter import filedialog
        if path is None:
            path = filedialog.askopenfilename(
                filetypes=[("Disk image", "*.d64 *.d80"), ("All files", "*")])
        if not path:
            return
        try:
            self.controller.mount_disk(path)
        except (OSError, ValueError, RuntimeError) as e:
            self._report("Mount disk failed: %s" % e)
            return
        self._report("Disk %s in device 8 (changes stay in memory until "
                     "Save disk...)" % os.path.basename(path))

    def save_disk_file(self, path=None):
        from tkinter import filedialog
        if self.controller.disk_image() is None:
            self._report("No disk mounted")
            return
        if path is None:
            ext = os.path.splitext(self.controller.disk_path or "")[1] or ".d64"
            path = filedialog.asksaveasfilename(defaultextension=ext)
        if path:
            self.controller.save_disk(path)
            self._report("Disk saved to %s" % os.path.basename(path))

    def save_screenshot(self, path=None):
        from tkinter import filedialog
        from ui.screenshots import render_ppm, render_svg
        if path is None:
            path = filedialog.asksaveasfilename(defaultextension=".ppm")
        if path:
            if path.endswith(".svg"):
                render_svg(self.controller.machine, path)
            else:
                render_ppm(self.controller.machine, path)

    def save_state(self, path=None):
        from tkinter import filedialog
        from ui.snapshots import save_snapshot
        if path is None:
            path = filedialog.asksaveasfilename(defaultextension=".petsnap")
        if path:
            save_snapshot(self.controller.machine, path)

    def restore_state(self, path=None):
        from tkinter import filedialog
        from ui.snapshots import load_snapshot
        if path is None:
            path = filedialog.askopenfilename(
                filetypes=[("PET snapshot", "*.petsnap")])
        if path:
            load_snapshot(self.controller.machine, path)

    def monitor_status(self):
        """One-shot monitor readout (milestone 80, Ace law: sample,
        do not guess)."""
        from ui.monitor import sample_pcs, classify
        ctr = sample_pcs(self.controller.machine, frames=1)
        return " ".join(classify(self.controller.rung, ctr))

    # -- construction ------------------------------------------------------
    def _build(self):
        if self.controller is None:
            self.controller = PetController(self.rung, roms_dir=self.roms_dir)
        self.controller.boot(max_frames=self.boot_frames)
        tk = self.tk
        self.root = tk.Tk()
        self.root.title("PET %s" % self.rung)
        bar = tk.Frame(self.root)
        bar.pack(fill="x")
        for label, cmd in (
                ("Load PRG...", self.load_prg_file),
                ("Mount disk...", self.mount_disk_file),
                ("New disk...", self.new_disk),
                ("Save disk...", self.save_disk_file),
                ("Mount tape...", self.mount_tape_file),
                ("Save tape...", self.save_tape_file),
                ("Screenshot...", self.save_screenshot),
                ("Save state...", self.save_state),
                ("Restore state...", self.restore_state)):
            tk.Button(bar, text=label, command=cmd).pack(side="left")
        self.status = tk.Label(self.root, text="", anchor="w")
        self.status.pack(fill="x")
        # bitmap screen: one canvas image item per character cell, each
        # showing a cached glyph image drawn from the real character ROM
        self.canvas = tk.Canvas(self.root, highlightthickness=0,
                                bg=self._palette[1])
        self.canvas.pack(padx=self.BORDER, pady=self.BORDER)
        self.root.configure(bg=self._palette[1])
        self.root.bind("<Key>", self._on_key)
        self.root.bind("<KeyRelease>", self._on_keyrelease)
        self.canvas.focus_set()
        self._refresh()
        self._tick()

    # -- bitmap screen ------------------------------------------------------
    BORDER = 16          # pixels of background around the screen
    SCALE_Y = 2          # each glyph pixel is drawn 2 high

    def _scale(self, cols):
        """(x, y) zoom per glyph pixel: 40 columns at 2x2 and 80 columns
        at 1x2 both give a 640 x 400 screen, like the real 4:3 tube."""
        return (2 if cols <= 40 else 1), self.SCALE_Y

    def _glyph_image(self, key):
        """Cached Tk image for (charset, code), zoomed to screen scale."""
        img = self._glyphs.get(key)
        if img is None:
            charset, code = key
            fg, bg = self._palette
            rom = screen_render.pet_bus(self.controller.machine).char_rom
            base = self.tk.PhotoImage(width=screen_render.CELL,
                                      height=screen_render.CELL)
            base.put(screen_render.tk_photo_data(
                screen_render.glyph_rows(rom, charset, code), fg, bg))
            sx, sy = self._zoom
            img = base.zoom(sx, sy) if (sx, sy) != (1, 1) else base
            self._glyphs[key] = img
        return img

    def _layout(self, cols):
        """(Re)create the cell grid for a column count."""
        self.canvas.delete("all")
        self._zoom = self._scale(cols)
        sx, sy = self._zoom
        cw, ch = screen_render.CELL * sx, screen_render.CELL * sy
        self.canvas.config(width=cols * cw, height=screen_render.ROWS * ch)
        self._glyphs = {}       # zoom may have changed: rebuild lazily
        self._cells = [self.canvas.create_image(c * cw, r * ch, anchor="nw")
                       for r in range(screen_render.ROWS) for c in range(cols)]

    # -- keyboard events ---------------------------------------------------
    def _key_queue(self):
        if self._keys is None:
            self._keys = KeyQueue(self.controller,
                                  self.keysym_table["Shift_L"][:2])
        return self._keys

    def _keysym_for(self, event):
        """The table key for a host key event.  A printable character
        (event.char) wins over the keysym: it is what the user typed
        under their own keyboard layout ('(' for Shift+9 on a US Mac),
        and synthetic or remapped events can carry a keysym that does
        not match the character.  Non-printing keys (Return, arrows,
        BackSpace, Escape) go by keysym."""
        if event.keysym in self.MODIFIERS:
            return None
        ch = getattr(event, "char", "") or ""
        if len(ch) == 1 and " " <= ch <= "~":
            name = "space" if ch == " " else GLYPH_TO_KEYSYM.get(ch, ch)
            if name in self.keysym_table:
                return name
            return None          # a character the PET keyboard lacks
        return event.keysym if event.keysym in self.keysym_table else None

    def _on_key(self, event):
        name = self._keysym_for(event)
        if name is not None:
            self._key_queue().push(*self.keysym_table[name])

    def _on_keyrelease(self, event):
        # timing is the queue's job: each key is held for KeyQueue.HOLD
        # frames however briefly the host key was down
        pass

    # -- scheduler + screen --------------------------------------------------
    def _frames_due(self):
        """Frames owed since the last tick, from wall-clock time."""
        now = time.monotonic()
        last, self._last_tick = self._last_tick, now
        if last is None:
            return 1
        m = self.controller.machine
        bus = getattr(m.bus, "b", m.bus)            # SuperPET wraps the 8032 bus
        frame_s = frame_cycles(bus) / 2 / 1_000_000  # one sync toggle at 1 MHz
        due = int(round((now - last) / frame_s))
        return max(1, min(due, self.MAX_FRAMES_PER_TICK))

    def _tick(self):
        keys = self._key_queue()
        for _ in range(self._frames_due()):
            keys.step()
            self.controller.run_frames(1, record=False)
        self._refresh()
        self.root.after(self.TICK_MS, self._tick)

    def _refresh(self):
        layout, changes = self._screen.update(self.controller.machine)
        if layout and self._screen.cols != self._layout_cols:
            self._layout(self._screen.cols)
            self._layout_cols = self._screen.cols
        for i, key in changes:
            self.canvas.itemconfigure(self._cells[i],
                                      image=self._glyph_image(key))
        msg = getattr(self, "_message", None)
        self.status.config(text=msg or "")

    def mainloop(self):
        self.root.mainloop()


def pick(roms_dir=None):
    """ROM picker dialog (milestone 77): rung dropdown + md5-gate table.
    Returns the chosen (rung, roms_dir) or None.  Headless callers get
    the same data from picker_rows()."""
    roms_dir = roms_dir or os.path.join(ROOT, "roms")
    if not tkinter_available():
        raise GuiUnavailable("no display for the ROM picker")
    import tkinter as tk
    from tkinter import ttk

    result = {}

    def boot_selected():
        result["rung"] = rung_var.get()
        root.destroy()

    root = tk.Tk()
    root.title("PET — pick a rung")
    rung_var = tk.StringVar(value="2001")
    ttk.Label(root, text="Rung:").pack()
    ttk.Combobox(root, textvariable=rung_var, values=list(RUNGS),
                 state="readonly").pack()
    rows_ok = {}

    table_frame = ttk.Frame(root)
    table_frame.pack(fill="both", expand=True)

    def refresh_table(_event=None):
        for w in table_frame.winfo_children():
            w.destroy()
        rung = rung_var.get()
        rows, ok = picker_rows(rung, roms_dir)
        rows_ok["ok"] = ok
        for i, (name, status, md5) in enumerate(rows):
            ttk.Label(table_frame, text="%-34s %-9s %s" % (name, status, md5),
                      foreground="green" if status == "ok" else "red",
                      font=("Courier", 10)).pack(anchor="w")

    rung_var.trace_add("write", refresh_table)
    refresh_table()
    ttk.Button(root, text="Boot", command=boot_selected).pack()
    root.mainloop()
    rung = result.get("rung")
    return (rung, roms_dir) if rung else None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    roms_dir = os.path.join(ROOT, "roms")
    rung = None
    if "--roms" in argv:
        i = argv.index("--roms")
        roms_dir = argv[i + 1]
        del argv[i:i + 2]
    if argv:
        rung = argv[0]
    if rung is None:
        picked = pick(roms_dir)
        if picked is None:
            return
        rung, roms_dir = picked
    gui = PetGui(rung, roms_dir=roms_dir)
    gui.mainloop()


def cli():
    """Console entry point: a plain message instead of a traceback when
    no display or Tk is available."""
    try:
        main()
    except GuiUnavailable as e:
        sys.exit("pet-emu: %s (the GUI needs a display and Tk; "
                 "pet-headless runs without one)" % e)
    except RomGateError as e:
        sys.exit("pet-emu: %s" % e)


if __name__ == "__main__":
    cli()
