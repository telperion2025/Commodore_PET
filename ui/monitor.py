# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Monitor window: idle-loop classification, Ace law (milestone 80).

The Ace-method monitor law: do not GUESS what the machine is doing —
SAMPLE IT.  The monitor samples the CPU PC across scheduler frames and
classifies the machine by where the program counter spends its time.

Idle-loop tables [C, empirical 2026-12-08, booted each rung on its real
ROMs to READY., then sampled the PC every 10 steps for 12k steps]:
- 2001 (BASIC 1): the editor key-scan loop sits at $E297-$E29D
  (~76% of samples at READY); the jiffy IRQ handler runs $E6F9-$E712.
- 3032 (BASIC 2): editor loop $E29D-$E2A1; jiffy handler $E698-$E6BA.
- 4032 (BASIC 4): editor loop $E0BF-$E0C3.
- 8032 (BASIC 4, 80-col): editor loop $E0BF-$E0C3; jiffy handler
  $E4D7-$E4FC.
- 8096/SuperPET share the 8032 editor/kernal layout (same ROM set /
  business keyboard).
During user code (RUN of a BASIC program, tape transfer) the PC leaves
the window and the classifier reports "running".
"""

import collections

# name -> (lo, hi) inclusive windows per rung [C, empirical]
IDLE_LOOPS = {
    "2001": {"editor-scan": (0xE290, 0xE2A0),
             "jiffy-irq": (0xE6F0, 0xE720)},
    "3032": {"editor-scan": (0xE297, 0xE2A5),
             "jiffy-irq": (0xE690, 0xE6C0)},
    "4032": {"editor-scan": (0xE0B8, 0xE0C8)},
    "8032": {"editor-scan": (0xE0B8, 0xE0C8),
             "jiffy-irq": (0xE4D0, 0xE500)},
}
IDLE_LOOPS["8096"] = IDLE_LOOPS["8032"]
IDLE_LOOPS["superpet"] = IDLE_LOOPS["8032"]

# a cluster is "dominant" (the machine is parked in it) above this
# share of samples [C: at READY the editor window holds ~76% on the
# 2001 and ~95% on the BASIC 4 rungs; user code drops it near zero].
DOMINANT_SHARE = 0.50


def sample_pcs(machine, frames=6, every=10):
    """Sample machine.cpu.pc every `every` steps for `frames` x 2000
    steps.  Returns a Counter of PC values."""
    ctr = collections.Counter()
    for _ in range(frames):
        for i in range(2000):
            machine.step()
            if i % every == 0:
                ctr[machine.cpu.pc] += 1
    return ctr


def _in(pc, lo, hi):
    return lo <= pc <= hi


def classify(rung, counter):
    """Classify a PC sample counter for a rung.

    Returns (label, detail) where label is one of
    "idle" / "running" / "unknown-rung".
    detail names the dominant window (label = "idle") or the
    top PC (label = "running")."""
    windows = IDLE_LOOPS.get(rung)
    if windows is None:
        return "unknown-rung", ""
    total = sum(counter.values())
    if not total:
        return "running", "no samples"
    for name, (lo, hi) in windows.items():
        share = sum(n for pc, n in counter.items() if _in(pc, lo, hi)) / total
        if share >= DOMINANT_SHARE:
            return "idle", "%s loop $%04X-$%04X (%d%%)" % (
                name, lo, hi, round(share * 100))
    top_pc, top_n = counter.most_common(1)[0]
    return "running", "top PC $%04X (%d%%)" % (top_pc,
                                               round(100 * top_n / total))
