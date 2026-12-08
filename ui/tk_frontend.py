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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ui.controller import RUNGS, verify_roms, PetController, RomGateError
from ui.keysyms import build_keysym_table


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
    runs FRAMES_PER_TICK scheduler frames per tick, so machine time
    advances at FRAMES_PER_TICK * 2000 steps per 33ms.  A keypress is
    held for HOLD_FRAMES frames (the ROM editor scan needs the key
    down across its scan cycles [C, machine.type_text law]).
    """

    TICK_MS = 33
    FRAMES_PER_TICK = 25      # 50k steps per tick ≈ real-time-ish
    HOLD_FRAMES = 30          # 60k steps held, like type_text(hold=60000)

    def __init__(self, rung="2001", roms_dir=None, controller=None,
                 boot_frames=12000):
        self.roms_dir = roms_dir or os.path.join(ROOT, "roms")
        if rung not in RUNGS:
            raise ValueError("unknown rung %r" % rung)
        self.rung = rung
        self.controller = controller
        self.boot_frames = boot_frames
        self.keysym_table = build_keysym_table(rung)
        self._held = {}                  # keysym -> (shift_r, shift_c, r, c)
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
                filetypes=[("PTAP tape", "*.ptap"), ("PTAP b64", "*.b64*")])
        if path:
            self.controller.mount_tape_file(path)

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
                ("Mount tape...", self.mount_tape_file),
                ("Screenshot...", self.save_screenshot),
                ("Save state...", self.save_state),
                ("Restore state...", self.restore_state)):
            tk.Button(bar, text=label, command=cmd).pack(side="left")
        self.status = tk.Label(self.root, text="", anchor="w")
        self.status.pack(fill="x")
        cols = 80 if self.rung in ("8032", "8096", "superpet") else 40
        self.text = tk.Text(self.root, width=cols, height=25,
                            font=("Courier", 12), state="disabled")
        self.text.pack()
        self.text.bind("<Key>", self._on_key)
        self.text.bind("<KeyRelease>", self._on_keyrelease)
        self._refresh()
        self._tick()

    # -- keyboard events ---------------------------------------------------
    def _on_key(self, event):
        pos = self.keysym_table.get(event.keysym)
        if pos is None:
            return
        row, col, needs_shift = pos
        if needs_shift:
            # hold L-SHIFT down for the duration of the keypress
            srow, scol = self.keysym_table["Shift_L"][:2]
            self.controller.press(srow, scol)
            self._held[event.keysym] = (srow, scol, row, col)
        else:
            self._held[event.keysym] = (None, None, row, col)
        self.controller.press(row, col)

    def _on_keyrelease(self, event):
        held = self._held.pop(event.keysym, None)
        if held is None:
            return
        srow, scol, row, col = held
        self.controller.release(row, col)
        if srow is not None:
            self.controller.release(srow, scol)

    # -- scheduler + screen --------------------------------------------------
    def _tick(self):
        self.controller.run_frames(self.FRAMES_PER_TICK, record=False)
        # release keys held long enough (HOLD_FRAMES worth of machine
        # frames at FRAMES_PER_TICK per tick)
        if self._held and self.controller.frame % (
                self.HOLD_FRAMES // self.FRAMES_PER_TICK or 1) == 0:
            for keysym in list(self._held):
                self._on_keyrelease(keysym)
        self._refresh()
        self.root.after(self.TICK_MS, self._tick)

    def _refresh(self):
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self.controller.screen_text())
        self.text.config(state="disabled")
        self.status.config(text="frame %d" % self.controller.frame)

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


if __name__ == "__main__":
    main()
