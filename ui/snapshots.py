# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""State snapshots (milestone 82): save/restore the FULL machine state.

The snapshot law: a snapshot is a deep copy of the live object
dictionaries of the CPU, the bus and every device the bus owns (PIA,
VIA, CRTC, cassette, drive) — taken and restored GENERICALLY so the
snapshot cannot drift from the emulator's internals (a new device
attribute is captured automatically).  Restoring writes the saved
dictionaries back IN PLACE, so existing references (the machine's cpu,
the GUI's controller.machine) stay valid.

Determinism contract (verified by the milestone-83 test): snapshot at
frame T, run to T+n; restore the snapshot into a second machine that
reached T by the same path, run to T+n — the two machines must be
byte-identical (RAM, screen, CPU state) and their screens identical.
"""

import copy


def _device_dicts(bus):
    """Every attribute dict on the bus that looks like a device
    (has a __dict__ and is not the bus itself).  Ordered by name for a
    stable snapshot layout."""
    out = []
    for name in sorted(vars(bus)):
        if name.startswith("_"):
            continue
        obj = getattr(bus, name)
        if obj is not None and hasattr(obj, "__dict__") and \
                not isinstance(obj, (bytes, bytearray, int, bool, str,
                                    list, dict)):
            out.append(name)
    return out


def _is_plain(v):
    return not hasattr(v, "__dict__")


def snapshot(machine):
    """Capture the full machine state.  Returns a plain (pickle-able)
    dict."""
    cpu = machine.cpu
    bus = machine.bus
    snap = {
        "cpu": copy.deepcopy(vars(cpu)),
        "bus": copy.deepcopy({k: v for k, v in vars(bus).items()
                               if _is_plain(v)}),
        "devices": {name: copy.deepcopy(vars(getattr(bus, name)))
                    for name in _device_dicts(bus)},
        "machine": {k: copy.deepcopy(v) for k, v in vars(machine).items()
                     if _is_plain(v)},
    }
    return snap


def restore(machine, snap):
    """Restore a snapshot IN PLACE (references stay valid)."""
    cpu = machine.cpu
    bus = machine.bus
    cpu.__dict__.update(snap["cpu"])
    for k, v in snap["bus"].items():
        setattr(bus, k, copy.deepcopy(v))
    for name, dev_snap in snap["devices"].items():
        dev = getattr(bus, name, None)
        if dev is not None:
            dev.__dict__.update(copy.deepcopy(dev_snap))
    for k, v in snap["machine"].items():
        setattr(machine, k, copy.deepcopy(v))
    return machine


def _picklable(snap):
    """Drop entries pickle cannot carry (e.g. the CPU core's
    stateless instruction-table closures, rebuilt at CPU init)."""
    import pickle
    clean = {}
    for section, data in snap.items():
        if isinstance(data, dict):
            sub = {}
            for k, v in data.items():
                try:
                    pickle.dumps(v)
                    sub[k] = v
                except Exception:
                    pass
            clean[section] = sub
        else:
            clean[section] = data
    return clean


def save_snapshot(machine, path):
    """Snapshot to a file (pickle; unpicklable stateless values like
    the CPU's closure-built instruction wrappers are dropped — they are
    rebuilt by the CPU constructor on load)."""
    import pickle
    with open(path, "wb") as f:
        pickle.dump(_picklable(snapshot(machine)), f)


def load_snapshot(machine, path):
    """Restore from a snapshot file."""
    import pickle
    with open(path, "rb") as f:
        return restore(machine, pickle.load(f))
