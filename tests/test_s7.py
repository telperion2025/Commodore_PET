# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""S7 milestones 80-85, headless per the GUI law:
80 — monitor window classifying idle loops (Ace law)
81 — screenshot pipeline (PPM/SVG, white-on-green)
82 — state snapshots (save/restore full machine state)
83 — cross-run determinism (golden boot logs per rung)
84 — speed budget (boot profile per rung)
85 — S7 exit: the full ladder demonstrable per rung through the
     controller (boot + PRINT 9 acceptance on every rung).
"""

import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")
GOLDEN = os.path.join(ROOT, "tests", "golden")


def _local_rungs():
    try:
        from ui.controller import verify_roms
    except ImportError:
        return []
    return [r for r in ("2001", "3032", "4032", "8032", "8096")
            if verify_roms(r, ROMS)["__ok__"]]


LOCAL_RUNGS = _local_rungs()


@unittest.skipUnless(LOCAL_RUNGS, "no verified PET ROMs in roms/")
class TestS7Ladder(unittest.TestCase):
    """One boot per rung shared by the m80-85 assertions."""

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        cls.controllers = {}
        cls.boot_screens = {}
        cls.boot_seconds = {}
        for rung in LOCAL_RUNGS:
            t0 = time.time()
            c = PetController(rung, roms_dir=ROMS)
            ok = c.boot(max_frames=12000)
            cls.boot_seconds[rung] = time.time() - t0
            if not ok:
                raise AssertionError("%s failed to boot: %r"
                                     % (rung, c.screen_text()[:200]))
            cls.controllers[rung] = c
            cls.boot_screens[rung] = c.screen_text()

    # -- milestone 80: monitor idle-loop classification ---------------
    def test_m80_idle_at_ready(self):
        from ui.monitor import sample_pcs, classify
        for rung, c in self.controllers.items():
            ctr = sample_pcs(c.machine, frames=2)
            label, detail = classify(rung, ctr)
            self.assertEqual(label, "idle",
                             "%s at READY classified %s (%s)"
                             % (rung, label, detail))
            self.assertIn("editor-scan", detail, rung)

    def test_m80_running_user_code(self):
        """A BASIC GOTO loop leaves the editor window: the monitor
        must report 'running' [C, empirical PC sampling]."""
        from ui.monitor import sample_pcs, classify
        from ui.controller import PetController
        c = PetController("2001", roms_dir=ROMS)
        c.boot(max_frames=200)
        c.type_text('10 GOTO 10\r')
        c.type_text('RUN\r')
        c.run_frames(2)
        ctr = sample_pcs(c.machine, frames=2)
        label, detail = classify("2001", ctr)
        self.assertEqual(label, "running", detail)

    # -- milestone 81: screenshots --------------------------------------
    def test_m81_ppm_and_svg(self):
        from ui.screenshots import render_ppm, render_svg
        tmp = tempfile.mkdtemp()
        try:
            for rung, c in self.controllers.items():
                cols = 80 if rung in ("8032", "8096") else 40
                ppm = os.path.join(tmp, "%s.ppm" % rung)
                svg = os.path.join(tmp, "%s.svg" % rung)
                w, h = render_ppm(c.machine, ppm)
                self.assertEqual((w, h), (cols * 8, 25 * 8), rung)
                with open(ppm) as f:
                    head = f.read(64).splitlines()
                self.assertEqual(head[0], "P3")
                self.assertEqual(head[1], "%d %d" % (w, h))
                self.assertEqual(head[2], "255")
                # white-on-green: a blank cell row is pure phosphor
                with open(ppm) as f:
                    rows = f.read().splitlines()[3:]
                blank = rows[24 * 8]          # bottom screen row (blank)
                px = [int(v) for v in blank.split()]
                greens = all(px[i] == 0 and px[i + 1] == 160 and
                            px[i + 2] == 0 for i in range(0, 24, 3))
                self.assertTrue(greens, "%s phosphor row: %s"
                                % (rung, blank[:48]))
                # banner glyph rows contain white pixels
                banner = rows[0]               # first screen row
                self.assertIn("255", banner, rung)
                w2, h2 = render_svg(c.machine, svg)
                self.assertEqual((w2, h2), (cols * 16, 25 * 16), rung)
                with open(svg) as f:
                    svg_text = f.read()
                self.assertIn("<svg", svg_text)
                self.assertIn("COMMODORE", svg_text, rung)
                self.assertIn('fill="rgb(0,160,0)"', svg_text)
        finally:
            import shutil
            shutil.rmtree(tmp)

    # -- milestone 82: state snapshots -----------------------------------
    def test_m82_snapshot_restore_determinism(self):
        """Snapshot at T, run on; restore into an identically-prepared
        second machine, run the same: states and screens must match."""
        from ui.snapshots import snapshot, restore, save_snapshot, \
            load_snapshot
        from ui.controller import PetController

        def make_and_type():
            c = PetController("2001", roms_dir=ROMS)
            c.boot(max_frames=200)
            c.type_text('10 PRINT"X"\r')
            return c

        a = make_and_type()
        b = make_and_type()
        snap = snapshot(a.machine)
        a.run_frames(50)
        b.run_frames(50)
        # sanity: identical paths stay identical
        self.assertEqual(a.screen_text(), b.screen_text())
        # now diverge A, restore, and catch up
        a.type_text('20 PRINT"Y"\r')
        restore(a.machine, snap)
        a.run_frames(50)
        self.assertEqual(a.screen_text(), b.screen_text())
        # snapshot file round trip
        tmp = tempfile.mkdtemp()
        try:
            path = os.path.join(tmp, "snap.bin")
            save_snapshot(b.machine, path)
            a.type_text('999\r')
            load_snapshot(a.machine, path)
            a.run_frames(10)
            b.run_frames(10)
            self.assertEqual(a.screen_text(), b.screen_text())
        finally:
            import shutil
            shutil.rmtree(tmp)

    # -- milestone 83: cross-run determinism + golden boot logs ---------
    def test_m83_boot_is_deterministic_across_runs(self):
        from ui.controller import PetController
        for rung in ("2001",):        # the cheap rung; others cost a boot
            c2 = PetController(rung, roms_dir=ROMS)
            c2.boot(max_frames=12000)
            self.assertEqual(c2.screen_text(),
                             self.boot_screens[rung])

    def test_m83_golden_boot_logs(self):
        for rung, c in self.controllers.items():
            golden = os.path.join(GOLDEN, "boot-%s.txt" % rung)
            if not os.path.exists(golden):
                self.skipTest("golden boot log for %s not generated"
                              % rung)
            with open(golden) as f:
                self.assertEqual(self.boot_screens[rung], f.read(), rung)

    # -- milestone 84: speed budget ----------------------------------------
    def test_m84_boot_under_budget(self):
        """Budget: every rung boots through the controller in under
        15 s wall clock (pure Python, this class of machine; observed
        ~0.3-2 s per rung — the profile printed in the knowledge log)."""
        for rung, seconds in self.boot_seconds.items():
            self.assertLess(seconds, 15.0,
                            "%s boot took %.1fs" % (rung, seconds))

    # -- milestone 85: S7 exit, the ladder demonstrable per rung ----------
    def test_m85_every_rung_prints_9(self):
        """The S1-style acceptance through the controller on EVERY
        local rung: boot (done in setUpClass) + PRINT 9 -> ' 9'."""
        for rung, c in self.controllers.items():
            c.type_text('PRINT 9\r')

            def result(x):
                return any(line.strip() == "9"
                           and not line.startswith("PRINT")
                           for line in x.machine.screen_text()
                           .splitlines())
            fired = c.run_until(result, max_frames=400)
            self.assertTrue(fired, "%s: %r" % (rung, c.screen_text()))


if __name__ == "__main__":
    unittest.main()
