# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Headless controller API for the PET ladder (milestone 76).

The S7 GUI law (design-spec S3, the Ace/TRS-80 frontend doctrine): the
frontend is a THIN shell over a headless-testable controller.  This
module is that controller.  It imports no tkinter and needs no display:
every capability it exposes (ROM gate, frame scheduler, interrupt
cadence ledger, typing, screen reads, run-until) is exercisable from
unittest, which is exactly how the milestone-77+ GUI is tested.

Frame scheduler law: the machine toggles the video-sync line (PIA1
CB1, the interrupt source on every PET) once per half video frame,
timed in bus cycles (machine.py: 8333 cycles on the 2001/3032 at
60 Hz; the CRTC program's half-frame on the 4032/8032, ~10000 cycles
at 50 Hz).  The controller adopts one sync toggle as its scheduling
quantum ("frame") and drives the machine through machine.step()
itself, so the frames it counts are the machine's own video timing.
The number of steps in a frame varies with the instruction mix.

Interrupt cadence ledger: while a frame runs, the controller tallies
the number of steps on which the CPU IRQ line was asserted
(cpu.irq_line True at the end of the step).  cadence_summary() turns
the per-frame tallies into the empirical cadence record (frames with
IRQ activity, mean IRQ-active steps per such frame), which is the
evidence the monitor window (milestone 80) classifies idle loops
against.  At READY the IRQ is taken on the sync edge the ROM enables,
i.e. once per video frame, so idle frames alternate between an
IRQ-active and an IRQ-free tally.

md5 gate: ROM_MD5 is the fingerprint record from docs/pet/rom-manifest.md
[S, recorded 2026-11-28/29].  verify_roms() checks the files a rung
needs before any boot; the controller refuses to construct a machine
from failed ROMs unless verify=False (the GUI picker shows the diff).

Tape deck (milestone 79): mount/record with auto-play on loader entry.
The tape law [C, milestones 39/48, the cassette round-trip tests]:
bus.play_tape() schedules its pulse events from the CURRENT bus cycle,
so a mounted tape must be ATTACHED at loader entry, not at mount
time — attaching early lets the events elapse behind the loader.  The
loader-entry signature the ROMs print is their own prompt: BASIC 1
prints "PRESS PLAY ON TAPE #1" and waits on the sense line BEFORE
printing "SEARCHING FOR" [C, empirical — the screen at loader entry
shows the PRESS PLAY prompt; SEARCHING only appears once the sense
line is set].  There is no motor relay on these machines (the sense
line is just asserted).
"""

import hashlib
import os

# ---------------------------------------------------------------------------
# md5 gate — single source: docs/pet/rom-manifest.md [S]
ROM_MD5 = {
    # PET 2001 (BASIC 1)
    "rom-1-c000.901447-09.bin": "9eaf58aa938083ad74117a81ac460e37",
    "rom-1-c000.901447-01.bin": "b45778bdc95d67ccb475008718f4466b",
    "rom-1-c800.901447-02.bin": "d03ee896c37ad1bd86773655948e1174",
    "rom-1-d000.901447-03.bin": "e13b5675386beb93e8397df891113f5b",
    "rom-1-d800.901447-04.bin": "673b61a8fe11cd5d7e4003f81a2d8453",
    "rom-1-e000.901447-05.bin": "ef9bd0e62dfc47eb463fef20d0344826",
    "rom-1-f000.901447-06.bin": "2d44afcab9713ad4d11118a9e7429a81",
    "rom-1-f800.901447-07.bin": "9e1357c33c0d5a4a89b263f0c3c317ff",
    "characters-1.901447-08.bin": "29a82eb54e73ebc5673c718c489b174b",
    # PET 3032 (BASIC 2, no CRTC)
    "basic-2-c000.901465-01.bin": "6b13eb6a7e4a2e15f3fff18461ce9c0d",
    "basic-2-d000.901465-02.bin": "8b7779f1afe3a6542bd17f6b80917d67",
    "edit-2-n.901447-24.bin": "cb8e8404c0b28eda10469792dfd1dbc2",
    "kernal-2.901465-03.bin": "51a38bfef8f9e72cb64bf7d874b4c8c6",
    # 4032 / 8032 / 8096 (BASIC 4)
    "basic-4-b000.901465-23.bin": "43b3a9f5e1c762af0b3bb6cc71aafb84",
    "basic-4-c000.901465-20.bin": "398217f35fa50417c7e84883a93a349b",
    "basic-4-d000.901465-21.bin": "ab780e94772dca756a0678a17b5bc3a2",
    "edit-4-40-n-50Hz.901498-01.bin": "b76d756e7ac8752ae0035f3ce5f1383c",
    "edit-4-80-b-50Hz.901474-04-0283.bin": "3a0e2ef328040aa30b30a8134426879a",
    "kernal-4.901465-22.bin": "16ec21443ea5431ab63d511061054e6f",
    "characters-2.901447-10.bin": "9880432e633b15998d58884ff34c4e70",
    # SuperPET / MMF 9000 (Waterloo)
    "waterloo-a000.901898-01.bin": "6eb1c1bfa6ce1444737794432966dfcc",
    "waterloo-b000.901898-02.bin": "537498d75ecf761d4991f9ebd85129ca",
    "waterloo-c000.901898-03.bin": "3e8dd04902dc9fee172084698f84695f",
    "waterloo-d000.901898-04.bin": "80f4d2351ee19673820989919c7c1e9b",
    "waterloo-e000.901897-01.bin": "a740ff5d0d1132ab18cfc1974fca908d",
    "waterloo-f000.901898-05.bin": "049e2d26fde71a741f6075ecbf0a432d",
    "characters.901640-01.bin": "dd30641d9e6a221edd725d1e529dcbdb",
}

# Files each rung REQUIRES before a boot is meaningful.  Mirrors the
# chip lists in pet/rom_loader.py (single source: the loader).
RUNG_FILES = {
    "2001": [
        "rom-1-c000.901447-09.bin",      # -09 preferred; -01 accepted
        "rom-1-c800.901447-02.bin",
        "rom-1-d000.901447-03.bin",
        "rom-1-d800.901447-04.bin",
        "rom-1-e000.901447-05.bin",
        "rom-1-f000.901447-06.bin",
        "rom-1-f800.901447-07.bin",
        "characters-1.901447-08.bin",
    ],
    "3032": [
        "basic-2-c000.901465-01.bin",
        "basic-2-d000.901465-02.bin",
        "edit-2-n.901447-24.bin",
        "kernal-2.901465-03.bin",
        "characters-2.901447-10.bin",
    ],
    "4032": [
        "basic-4-b000.901465-23.bin",
        "basic-4-c000.901465-20.bin",
        "basic-4-d000.901465-21.bin",
        "edit-4-40-n-50Hz.901498-01.bin",
        "kernal-4.901465-22.bin",
        "characters-2.901447-10.bin",
    ],
    "8032": [
        "basic-4-b000.901465-23.bin",
        "basic-4-c000.901465-20.bin",
        "basic-4-d000.901465-21.bin",
        "edit-4-80-b-50Hz.901474-04-0283.bin",
        "kernal-4.901465-22.bin",
        "characters-2.901447-10.bin",
    ],
    "8096": [
        "basic-4-b000.901465-23.bin",
        "basic-4-c000.901465-20.bin",
        "basic-4-d000.901465-21.bin",
        "edit-4-80-b-50Hz.901474-04-0283.bin",
        "kernal-4.901465-22.bin",
        "characters-2.901447-10.bin",
    ],
    "superpet": [
        "waterloo-a000.901898-01.bin",
        "waterloo-b000.901898-02.bin",
        "waterloo-c000.901898-03.bin",
        "waterloo-d000.901898-04.bin",
        "waterloo-e000.901897-01.bin",
        "waterloo-f000.901898-05.bin",
        "characters.901640-01.bin",
    ],
}

RUNGS = ("2001", "3032", "4032", "8032", "8096", "superpet")


class RomGateError(Exception):
    """Raised when a rung's ROM files fail the md5 gate."""


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_roms(rung, roms_dir):
    """Check every file the rung needs against the manifest md5s.

    Returns {filename: {"status": "ok"|"mismatch"|"absent", "md5": actual}}.
    The 2001 C000 slot is a special case: -09 (revised) or -01 both
    boot; ok if EITHER matches [C, loader prefers -09].
    """
    if rung not in RUNGS:
        raise ValueError("unknown rung %r (expected one of %s)" % (rung, RUNGS))
    report = {}
    ok = True
    for name in RUNG_FILES[rung]:
        path = os.path.join(roms_dir, name)
        if not os.path.exists(path):
            report[name] = {"status": "absent", "md5": None}
            if name != "rom-1-c000.901447-09.bin":
                ok = False
            continue
        actual = _md5(path)
        if actual == ROM_MD5[name]:
            report[name] = {"status": "ok", "md5": actual}
        else:
            report[name] = {"status": "mismatch", "md5": actual}
            ok = False
    # 2001: absent -09 may still boot from -01
    if rung == "2001" and report["rom-1-c000.901447-09.bin"]["status"] == "absent":
        alt = os.path.join(roms_dir, "rom-1-c000.901447-01.bin")
        if os.path.exists(alt) and _md5(alt) == ROM_MD5["rom-1-c000.901447-01.bin"]:
            report["rom-1-c000.901447-09.bin"]["status"] = "ok"
            report["rom-1-c000.901447-09.bin"]["md5"] = _md5(alt)
            ok = True
    report["__ok__"] = ok
    return report


def _build(rung, roms_dir):
    """Construct the (bus, machine) for a rung.  ROMs must already be
    verified by the caller (or verification deliberately skipped)."""
    from pet import rom_loader
    if rung == "2001":
        from pet.bus_2001 import Bus2001
        from pet.machine import Machine2001
        img, char = rom_loader.load_pet2001_roms(roms_dir)
        return Machine2001(Bus2001(img, char))
    if rung == "3032":
        from pet.bus_2001 import Bus2001
        from pet.machine import Machine2001
        res = rom_loader.load_pet3032_roms(roms_dir)
        if res is None:
            raise RomGateError("3032 ROMs not present in %s" % roms_dir)
        img, char = res
        return Machine2001(Bus2001(img, char, ram_size=32768))
    if rung in ("4032", "8032", "8096"):
        from pet.machine import Machine
        if rung == "4032":
            from pet.bus_40xx import Bus40xx
            res = rom_loader.load_pet4032_roms(roms_dir)
            if res is None:
                raise RomGateError("4032 ROMs not present in %s" % roms_dir)
            img, char = res
            return Machine(Bus40xx(img, char, screen_bytes=1024, ram_size=32768))
        res = rom_loader.load_pet8032_roms(roms_dir)
        if res is None:
            raise RomGateError("%s ROMs not present in %s" % (rung, roms_dir))
        img, char = res
        if rung == "8032":
            from pet.bus_40xx import Bus40xx
            return Machine(Bus40xx(img, char, screen_bytes=2048, ram_size=32768))
        from pet.bus_8096 import Bus8096
        return Machine(Bus8096(img, char))
    if rung == "superpet":
        from pet.bus_40xx import Bus40xx
        from pet.bus_superpet import BusSuperpet, MachineSuperpet
        res = rom_loader.load_superpet_roms(roms_dir)
        if res is None:
            raise RomGateError("SuperPET Waterloo ROMs not present in %s" % roms_dir)
        img, char = res
        b8032 = Bus40xx(bytearray(0x7000 * b"\xff"), char,
                        screen_bytes=2048, ram_size=32768)
        return MachineSuperpet(BusSuperpet(b8032, img))
    raise ValueError("unknown rung %r" % rung)


class PetController:
    """Headless controller: the GUI (m77+), the tape deck (m79), the
    monitor (m80), screenshots (m81) and snapshots (m82) all sit on
    THIS api, never on the machine internals."""

    # Fallback frame quantum (steps) for a machine without cycle-timed
    # sync; every machine in the ladder has one (machine._next_sync).
    FRAME_STEPS = 2000

    def __init__(self, rung, roms_dir="roms", verify=True):
        if rung not in RUNGS:
            raise ValueError("unknown rung %r (expected one of %s)" % (rung, RUNGS))
        self.rung = rung
        self.roms_dir = roms_dir
        self.rom_report = None
        if verify:
            self.rom_report = verify_roms(rung, roms_dir)
            if not self.rom_report["__ok__"]:
                bad = [n for n, r in self.rom_report.items()
                       if n != "__ok__" and r["status"] != "ok"]
                raise RomGateError("md5 gate failed for %s: %s"
                                   % (rung, ", ".join(sorted(bad))))
        self.machine = _build(rung, roms_dir)
        self.frame = 0                    # frames run through THIS controller
        self.ledger = []                  # interrupt cadence ledger
        self.tape_latches = None          # mounted tape (milestone 79)
        self.tape_played = False
        self.recorded_tape = []           # every SAVE to tape, as latches
        self.auto_record = True           # a blank tape is always in the deck
        self._tape_state = None           # None | "play" | "record"
        self._auto_rec = False
        self._recording = False
        self.disk_path = None             # mounted D64/D80 image, if any

    # -- frame scheduler ---------------------------------------------------
    def run_frames(self, n, record=True):
        """Run n scheduler frames; optionally append one ledger entry
        per frame.  Driving the machine through machine.step() (not
        machine.run) is what lets the ledger observe the IRQ line."""
        m = self.machine
        for _ in range(n):
            irq_steps = 0
            steps = 0
            if hasattr(m, "_next_sync"):
                # one frame = run until the machine toggles video sync
                target = m._next_sync
                while m._next_sync == target:
                    m.step()
                    steps += 1
                    if getattr(m.cpu, "irq_line", False):
                        irq_steps += 1
            else:
                for _i in range(self.FRAME_STEPS):
                    m.step()
                    steps += 1
                    if getattr(m.cpu, "irq_line", False):
                        irq_steps += 1
            if self.frame % 4 == 0 and self._tape_bus() is not None:
                self._tape_watch()
            self.frame += 1
            if record:
                self.ledger.append({
                    "frame": self.frame,
                    "steps": steps,
                    "irq_steps": irq_steps,
                })

    def run_until(self, predicate, max_frames=12000):
        """Headless event loop: run frames until predicate(self) is
        truthy or the frame budget runs out.  Returns True when the
        predicate fired.  Each frame is ledgered."""
        for _ in range(max_frames):
            self.run_frames(1)
            if predicate(self):
                return True
        return False

    def boot(self, max_frames=12000):
        """Run until the machine shows its READY. prompt (or budget
        out).  2001 boots in ~54 frames (108k steps [C, empirically
        2026-12-08]); 3032 ~196, 4032 ~287, 8032/8096 ~311 frames
        (~0.4-0.6M steps) — the old 20M-step boot figures in the boot
        tests overshoot by an order of magnitude."""
        return self.run_until(
            lambda c: "READY" in c.machine.screen_text(),
            max_frames=max_frames)

    def cadence_summary(self):
        """Empirical interrupt cadence over the ledger: how many frames
        carried IRQ activity and the mean IRQ-active steps in them."""
        if not self.ledger:
            return {"frames": 0, "irq_frames": 0, "mean_irq_steps": None,
                    "irq_frame_ratio": 0.0}
        irq_frames = [e for e in self.ledger if e["irq_steps"] > 0]
        n = len(self.ledger)
        mean = (sum(e["irq_steps"] for e in irq_frames) / len(irq_frames)
                if irq_frames else None)
        return {"frames": n, "irq_frames": len(irq_frames),
                "mean_irq_steps": mean,
                "irq_frame_ratio": len(irq_frames) / n}

    # -- passthrough to the machine (the only surface the GUI touches) --
    def screen_text(self):
        return self.machine.screen_text()

    def type_text(self, text, hold=60000, gap=8000):
        return self.machine.type_text(text, hold=hold, gap=gap)

    def press(self, row, col):
        self.machine.press(row, col)

    def release(self, row, col):
        self.machine.release(row, col)

    # -- tape deck (milestone 79): mount/record + auto-play on loader entry
    def _tape_bus(self):
        bus = getattr(self.machine, "bus", None)
        if bus is not None and hasattr(bus, "play_tape"):
            return bus
        return None

    def mount_tape(self, latches):
        """Arm a captured latch stream (or PTAP-decoded stream) for
        auto-play.  The tape attaches when the ROM enters its loader."""
        if self._tape_bus() is None:
            raise RuntimeError("rung %s has no tape device" % self.rung)
        self.tape_latches = list(latches)
        self.tape_played = False

    def unmount_tape(self):
        self.tape_latches = None
        self.tape_played = False
        if self._tape_state == "play":
            bus = self._tape_bus()
            bus._tape = None
            bus.cassette_sense_1 = False
            self._tape_state = None

    def mount_tape_file(self, path):
        """Mount a tape image: a VICE .TAP (C64-TAPE-RAW, any platform,
        rescaled to the PET clock) or a PTAP container (raw bytes, or
        base64 text as the golden tapes are stored)."""
        import base64
        from pet.cassette import decode_container
        from pet import tapfile
        with open(path, "rb") as f:
            raw = f.read()
        if tapfile.is_tap(raw):
            latches = tapfile.tap_to_latches(raw)
        else:
            if raw[:4] != b"PTAP":
                raw = base64.b64decode(raw, validate=False)
            latches = decode_container(raw)
        self.mount_tape(latches)
        return latches

    # -- disk drive: IEEE-488 device 8 with a mounted D64/D80 image ----------
    BASIC1_NO_DISK = ("the 2001's original BASIC 1 ROMs cannot use disk "
                      "drives (a bug in their IEEE-488 routines; Commodore "
                      "fixed it with upgrade ROMs). Use the 3032 model, "
                      "which has them, or Load PRG on the 2001")
    def _pet_bus(self):
        """The PET (6502-side) bus: the SuperPET wraps its 8032 bus."""
        bus = self.machine.bus
        return getattr(bus, "b", bus)

    def mount_disk(self, path):
        """Attach the IEEE-488 drive as device 8 with a D64 or D80 image.
        The image is read into memory: writes from the PET (SAVE, DSAVE)
        change that copy only.  save_disk() writes it out."""
        if self.rung == "2001":
            # Authentic: the original BASIC 1 ROMs cannot use disk drives.
            # Traced 2026-12-11: the UNTALK/UNLISTEN sender ($F17A-$F180)
            # stores its command byte in $F1, the device-number byte, so
            # the next TALK goes out as $40|$3F = TALK 31; no drive
            # answers and the kernal's read loop times out until STOP.
            # Commodore's fix was the upgrade ROMs: the 3032 rung.
            raise RuntimeError(self.BASIC1_NO_DISK)
        from pet.ieee488 import IEEE488Device, VirtualDrive
        drive = VirtualDrive()
        drive.mount_image(path)
        self._pet_bus().ieee = IEEE488Device(drive)
        self.disk_path = path
        return drive.container

    def new_disk(self, kind="d64", name="BLANK", disk_id="01"):
        """Put a freshly formatted blank D64 (1541, 664 blocks) or D80
        (8050) in device 8.  It exists only in memory until save_disk."""
        if self.rung == "2001":
            raise RuntimeError(self.BASIC1_NO_DISK)
        from pet.ieee488 import IEEE488Device, VirtualDrive
        nm = name.upper().encode("ascii", "replace")[:16]
        did = disk_id.upper().encode("ascii", "replace")[:2].ljust(2, b"0")
        if kind == "d80":
            from pet.d80 import D80, blank_d80
            container = D80(blank_d80(disk_name=nm, disk_id=did))
        else:
            from pet.d64 import D64, blank_d64
            container = D64(blank_d64(disk_name=nm, disk_id=did))
        drive = VirtualDrive()
        drive.container = container
        drive._refresh_from_container()
        drive.mounted = True
        self._pet_bus().ieee = IEEE488Device(drive)
        self.disk_path = None
        return container

    def unmount_disk(self):
        """Detach device 8 (the PET then sees no drive on the bus)."""
        self._pet_bus().ieee = None
        self.disk_path = None

    def disk_image(self):
        """Current bytes of the mounted image (with any PET writes), or
        None when no disk is mounted."""
        dev = getattr(self._pet_bus(), "ieee", None)
        container = getattr(getattr(dev, "drive", None), "container", None)
        return None if container is None else bytes(container.image)

    def save_disk(self, path):
        """Write the mounted image, including the PET's writes, to path."""
        data = self.disk_image()
        if data is None:
            raise RuntimeError("no disk mounted")
        with open(path, "wb") as f:
            f.write(data)

    # -- PRG files: load straight into memory -----------------------------
    # BASIC program pointers: TXTTAB (start), VARTAB, ARYTAB, STREND.
    # BASIC 1 (2001) keeps them at $7A-$81, BASIC 2/4 at $28-$2F
    # [C, read back after typing a program on each rung].
    _BASIC_PTRS = {"basic1": 0x7A, "basic24": 0x28}

    def t64_entries(self, path):
        """The programs in a .T64 archive (name, load address, size)."""
        from pet.t64 import read_t64
        with open(path, "rb") as f:
            return read_t64(f.read())

    def load_prg(self, source, t64_index=0):
        """Load a .prg (path or bytes: 2-byte load address + data), or
        entry t64_index of a .T64 archive.

        A BASIC program (load address $0401, or $0801 from a C64) is placed
        at the start of BASIC, its line links are rebuilt and BASIC's end
        pointers set, as LOAD does: it is ready to LIST or RUN.  Anything
        else is machine code, written at its own load address (start it
        with SYS).  Returns (start, end) of the loaded bytes."""
        if self.rung == "superpet":
            raise RuntimeError("PRG loading is for the PET's 6502 side; "
                               "the SuperPET boots into the Waterloo monitor")
        if isinstance(source, (bytes, bytearray)):
            raw = bytes(source)
        else:
            with open(source, "rb") as f:
                raw = f.read()
        from pet.t64 import is_t64, read_t64
        if is_t64(raw):
            entries = read_t64(raw)
            if not entries:
                raise ValueError("the T64 archive holds no files")
            raw = entries[t64_index].prg()
        if len(raw) < 3:
            raise ValueError("PRG file too short")
        load = raw[0] | (raw[1] << 8)
        body = raw[2:]
        bus = self._pet_bus()
        ptr = self._BASIC_PTRS["basic1" if self.rung == "2001" else "basic24"]
        txttab = bus.read(ptr) | (bus.read(ptr + 1) << 8)
        is_basic = load in (0x0401, 0x0801)
        start = txttab if is_basic else load
        end = start + len(body)
        ram_top = min(getattr(bus, "ram_size", 0x8000) or 0x8000, 0x8000)
        if start < 0x0400 or end > ram_top:
            raise ValueError("PRG ($%04X-$%04X) does not fit in this PET's "
                             "RAM ($0400-$%04X)" % (start, end - 1, ram_top - 1))
        for i, b in enumerate(body):
            bus.write(start + i, b)
        if is_basic:
            end = self._relink_basic(bus, start, end)
            for off in (2, 4, 6):       # VARTAB = ARYTAB = STREND = end
                bus.write(ptr + off, end & 0xFF)
                bus.write(ptr + off + 1, end >> 8)
        return start, end

    @staticmethod
    def _relink_basic(bus, start, limit):
        """Rebuild the next-line links of a BASIC program at start (what
        the ROM's LOAD does after loading, needed when a program moves).
        Returns the address after the program's $0000 end marker."""
        p = start
        while p + 1 < limit and (bus.read(p) | bus.read(p + 1)):
            q = p + 4                   # skip link + line number
            while q < limit and bus.read(q):
                q += 1
            q += 1                      # past the line's $00
            bus.write(p, q & 0xFF)
            bus.write(p + 1, q >> 8)
            p = q
        return p + 2

    def save_tape_file(self, latches, path):
        """Write a latch stream as a tape image: VICE .TAP when the path
        ends in .tap, otherwise a PTAP container (raw)."""
        if path.lower().endswith(".tap"):
            from pet.tapfile import latches_to_tap
            data = latches_to_tap(latches)
        else:
            from pet.cassette import encode_container
            data = encode_container(latches)
        with open(path, "wb") as f:
            f.write(data)

    def ready_prompt(self):
        """True when the screen's last non-empty line is the READY.
        prompt — the loader/SAVE completion signature.  A bare
        "READY." substring test fires on the stale boot prompt; the
        last-line test only fires on a fresh prompt [C, empirical:
        the editor leaves the cursor line empty]."""
        lines = [l for l in self.machine.screen_text().splitlines()
                 if l.strip()]
        return bool(lines) and lines[-1].strip() == "READY."

    def load_tape(self, name="PROG", max_frames=8000):
        """Type LOAD"NAME" and run until the loader finishes; the
        mounted tape auto-plays when "PRESS PLAY ON TAPE" appears.
        Returns the final screen text."""
        self.type_text('LOAD"%s"\r' % name)
        fired = self.run_until(lambda c: c.ready_prompt(),
                               max_frames=max_frames)
        return self.screen_text() if fired else None

    # -- tape deck --------------------------------------------------------
    # The deck presses PLAY when the ROM asks for it (the ROM waits on the
    # sense line with its prompt as the last line on screen) and lets go
    # when the operation ends (READY. or an error).
    #   "PRESS PLAY ON TAPE #1"          -> play the mounted tape from its
    #                                        start (LOAD"NAME" finds any file)
    #   "PRESS PLAY & RECORD ON TAPE #1" -> record the SAVE onto the blank
    #                                        tape (recorded_tape)
    PROMPT_PLAY = "PRESS PLAY ON TAPE #1"
    PROMPT_RECORD = "PRESS PLAY & RECORD ON TAPE #1"
    TAPE_FILE_GAP = 1_000_000          # cycles of silence between SAVEs

    def _last_line(self):
        for line in reversed(self.machine.screen_text().splitlines()):
            if line.strip():
                return line.strip()
        return ""

    def _tape_watch(self):
        """Called every 4th frame by run_frames."""
        bus = self._tape_bus()
        state = self._tape_state
        if state is None:
            if self.tape_latches is None and not self.auto_record:
                return
            last = self._last_line()
            if last == self.PROMPT_PLAY and self.tape_latches is not None:
                bus.play_tape(self.tape_latches)
                bus.cassette_sense_1 = True
                self.tape_played = True
                self._tape_state = "play"
            elif last == self.PROMPT_RECORD and self.auto_record:
                self._auto_rec = not getattr(self, "_recording", False)
                if self._auto_rec:
                    self.record_start()
                bus.cassette_sense_1 = True
                self._tape_state = "record"
            return
        last = self._last_line()
        if last != "READY." and not last.startswith("?"):
            return
        # operation over: STOP the deck
        bus.cassette_sense_1 = False
        if state == "play":
            bus._tape = None
        elif self._auto_rec:
            latches = self.record_stop()
            if latches:
                if self.recorded_tape:
                    from pet.tapfile import silence
                    self.recorded_tape += silence(self.TAPE_FILE_GAP)
                self.recorded_tape += latches
            self._auto_rec = False
        self._tape_state = None

    def _check_autoplay(self):
        """Back-compat name: one deck check now."""
        if self._tape_bus() is not None:
            self._tape_watch()

    def save_recorded_tape(self, path):
        """Write everything saved to tape so far: .tap (VICE raw tape,
        the default) or .ptap (this project's latch container)."""
        if self._tape_state == "record":
            self._tape_watch()          # file a SAVE that has just ended
        if not self.recorded_tape:
            raise RuntimeError("nothing has been saved to tape yet")
        self.save_tape_file(self.recorded_tape, path)

    def clear_recorded_tape(self):
        self.recorded_tape = []

    # -- tape record: capture the SAVE latch stream ($E848/$E849 pairs)
    def record_start(self):
        """Install the T2-latch spy on the bus IO write path (the SAVE
        capture law from the cassette tests: $E848 = T2 low, $E849 =
        T2 high; a pulse is (high << 8) | low)."""
        bus = self._tape_bus()
        if bus is None:
            raise RuntimeError("rung %s has no tape device" % self.rung)
        if getattr(self, "_recording", False):
            return
        self._recording = True
        self._rec_latches = []
        self._rec_t2lo = [0]
        orig = bus._io_write

        def spy(addr, val, _orig=orig, _l=self._rec_latches, _t=self._rec_t2lo):
            if addr == 0xE848:
                _t[0] = val
            elif addr == 0xE849:
                _l.append((val << 8) | _t[0])
            _orig(addr, val)

        bus._io_write = spy
        self._rec_orig_write = orig

    def record_stop(self):
        """Remove the spy; returns the captured latch stream."""
        if not getattr(self, "_recording", False):
            return getattr(self, "_rec_latches", [])
        bus = self._tape_bus()
        bus._io_write = self._rec_orig_write
        self._recording = False
        return self._rec_latches
