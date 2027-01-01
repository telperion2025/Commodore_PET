# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Milestone 76: headless controller API (frame scheduler, interrupt
cadence ledger, ROM md5 gate).  The S7 GUI law: everything the tkinter
frontend will do must be exercisable headless from THIS test."""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROMS = os.path.join(ROOT, "roms")


def _local_rungs():
    try:
        from ui.controller import verify_roms
    except ImportError:
        return []
    return [r for r in ("2001", "3032", "4032", "8032", "8096")
            if verify_roms(r, ROMS)["__ok__"]]


@unittest.skipUnless(_local_rungs(), "verified PET ROMs not present in roms/")
class TestRomGate(unittest.TestCase):
    def test_gate_ok_for_every_local_rung(self):
        from ui.controller import verify_roms
        for rung in _local_rungs():
            report = verify_roms(rung, ROMS)
            self.assertTrue(report["__ok__"], (rung, report))
            for name, entry in report.items():
                if name == "__ok__":
                    continue
                self.assertEqual(entry["status"], "ok", (rung, name))

    def test_gate_detects_corruption(self):
        from ui.controller import verify_roms, RomGateError, PetController
        tmp = tempfile.mkdtemp()
        try:
            for name in os.listdir(ROMS):
                shutil.copy(os.path.join(ROMS, name), tmp)
            victim = os.path.join(tmp, "rom-1-c800.901447-02.bin")
            with open(victim, "rb") as f:
                data = bytearray(f.read())
            data[0] ^= 0xFF
            with open(victim, "wb") as f:
                f.write(data)
            report = verify_roms("2001", tmp)
            self.assertEqual(report["rom-1-c800.901447-02.bin"]["status"],
                             "mismatch")
            self.assertFalse(report["__ok__"])
            with self.assertRaises(RomGateError):
                PetController("2001", roms_dir=tmp)
        finally:
            shutil.rmtree(tmp)

    def test_gate_absent_roms(self):
        from ui.controller import verify_roms, RomGateError, PetController
        tmp = tempfile.mkdtemp()
        try:
            report = verify_roms("2001", tmp)
            self.assertFalse(report["__ok__"])
            self.assertEqual(report["rom-1-f000.901447-06.bin"]["status"],
                             "absent")
            self.assertIsNone(report["rom-1-f000.901447-06.bin"]["md5"])
            with self.assertRaises(RomGateError):
                PetController("2001", roms_dir=tmp)
        finally:
            shutil.rmtree(tmp)

    def test_2001_accepts_revised_c000_chip_variant(self):
        """The -09 C000 chip is the revised -01; the gate accepts either
        [C, loader law: -09 preferred]."""
        from ui.controller import verify_roms
        tmp = tempfile.mkdtemp()
        try:
            for name in os.listdir(ROMS):
                if name == "rom-1-c000.901447-09.bin":
                    continue
                shutil.copy(os.path.join(ROMS, name), tmp)
            alt = os.path.join(ROMS, "rom-1-c000.901447-01.bin")
            if not os.path.exists(alt):
                self.skipTest("rom-1-c000.901447-01.bin not archived locally")
            shutil.copy(alt, tmp)
            report = verify_roms("2001", tmp)
            self.assertEqual(report["rom-1-c000.901447-09.bin"]["status"],
                             "ok")
            self.assertTrue(report["__ok__"])
        finally:
            shutil.rmtree(tmp)

    def test_unknown_rung_rejected(self):
        from ui.controller import verify_roms, PetController
        with self.assertRaises(ValueError):
            verify_roms("pet2000", ROMS)
        with self.assertRaises(ValueError):
            PetController("pet2000", roms_dir=ROMS, verify=False)


@unittest.skipUnless("2001" in _local_rungs(), "verified PET 2001 ROMs not present")
class TestFrameScheduler(unittest.TestCase):
    """One real 2001 boot through the controller, then the scheduler
    and ledger laws on the READY machine."""

    @classmethod
    def setUpClass(cls):
        from ui.controller import PetController
        cls.c = PetController("2001", roms_dir=ROMS)
        cls.ready = cls.c.boot(max_frames=200)

    def test_boot_reaches_ready(self):
        self.assertTrue(self.ready)
        text = self.c.screen_text()
        self.assertIn("*** COMMODORE BASIC ***", text)
        self.assertIn("READY.", text)

    def test_boot_frame_count_matches_machine_law(self):
        # 2001 boots in ~107k steps = ~46 scheduler frames (sync toggles
        # every 8333 cycles) [C, empirical]; every step is in the ledger
        self.assertLessEqual(self.c.frame, 200)
        self.assertEqual(self.c.machine.steps,
                         sum(e["steps"] for e in self.c.ledger))

    def test_ledger_records_every_frame(self):
        n = len(self.c.ledger)
        base = self.c.frame
        self.c.run_frames(3)
        self.assertEqual(len(self.c.ledger), n + 3)
        for i, e in enumerate(self.c.ledger[n:]):
            # one frame = one sync toggle = 8333 cycles at ~3.5 cyc/step
            self.assertGreater(e["steps"], 1000)
            self.assertLess(e["steps"], 8333)
            self.assertEqual(e["frame"], base + i + 1)

    def test_interrupt_cadence_on_idle_ready_machine(self):
        """At READY the 2001 ROM sits in the IRQ-driven editor loop:
        the ledger must show the empirical 1/25 alternating cadence
        [C: every frame carries IRQ activity, alternating tallies]."""
        before = len(self.c.ledger)
        self.c.run_frames(6)
        entries = self.c.ledger[before:]
        active = [e for e in entries if e["irq_steps"] > 0]
        self.assertTrue(active, "no IRQ activity recorded at READY: %r" % entries)
        summary = self.c.cadence_summary()
        self.assertGreater(summary["irq_frames"], 0)
        self.assertGreater(summary["mean_irq_steps"], 0)
        # the period-2 law: consecutive idle frames alternate 1/25
        tallies = [e["irq_steps"] for e in entries]
        self.assertTrue(all(t in (1, 25) for t in tallies), tallies)
        self.assertEqual(tallies[0], 1)
        self.assertEqual(tallies[1], 25)

    def test_type_and_evaluate_through_controller(self):
        self.c.type_text("PRINT 9\r")

        def result_line(c):
            return any(line.strip() == "9" and not line.startswith("PRINT")
                       for line in c.machine.screen_text().splitlines())
        fired = self.c.run_until(result_line, max_frames=400)
        self.assertTrue(fired, self.c.screen_text())

    def test_press_release_passthrough(self):
        m = self.c.machine
        before = m.steps
        self.c.press(0, 0)
        self.assertEqual(m.bus.key_rows[0] & 0x01, 0)
        self.c.release(0, 0)
        self.assertEqual(m.bus.key_rows[0] & 0x01, 1)
        self.assertEqual(m.steps, before)


def _superpet_roms_present():
    """True when the full Waterloo/SuperPET ROM set verifies locally."""
    try:
        from ui.controller import verify_roms
    except ImportError:
        return False
    return verify_roms("superpet", ROMS)["__ok__"]


@unittest.skipUnless(not _superpet_roms_present(),
                     "superpet ROMs locally present")
class TestSuperpetGateOnly(unittest.TestCase):
    def test_waterloo_absent_reports_cleanly(self):
        from ui.controller import verify_roms
        report = verify_roms("superpet", ROMS)
        self.assertFalse(report["__ok__"])
        self.assertEqual(report["waterloo-a000.901898-01.bin"]["status"],
                         "absent")


if __name__ == "__main__":
    unittest.main()
