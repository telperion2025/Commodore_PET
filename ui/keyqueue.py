# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Host keystrokes -> PET keyboard matrix, one key at a time.

A host keyboard (or a paste, or a fast typist) can deliver several key
events within milliseconds.  Pressed straight into the matrix they would
all be down at once, and the ROM's keyboard scan, which runs once per
video frame, would read a jumble or ghost keys.  KeyQueue plays queued
keys into the matrix strictly one after another, each held long enough
for the editor to take it:

    [SHIFT down, lead frames]  key down, hold frames  key up
    [lead frames, SHIFT up]    gap frames  -> next key

Frames are the controller's scheduler frames (one video-sync toggle,
~8.3 ms on the 2001/3032, ~10 ms on the 4032/8032).  step() is called
once per frame, before the frame runs.  SHIFT is decided per key by the
keysym table, never by the host's own Shift key.
"""

from collections import deque


class KeyQueue:
    # [C, empirical 2026-12-11: hold 2 / gap 1 already types correctly on
    # the 2001 and 8032 ROMs (the editor scans every 2 frames); these
    # values add margin.  tests/test_keyqueue.py types every mapped key.]
    HOLD = 6       # frames the key is held down (3 keyboard scans)
    GAP = 3        # frames with no key down before the next one
    LEAD = 2       # frames SHIFT leads (and trails) a shifted key
    MAX_QUEUE = 256

    def __init__(self, controller, shift_pos):
        self.controller = controller
        self.shift_pos = shift_pos
        self.queue = deque()
        self._steps = deque()      # remaining actions of the current key
        self._down = set()         # matrix keys this queue holds down

    def push(self, row, col, needs_shift=False):
        if len(self.queue) < self.MAX_QUEUE:
            self.queue.append((row, col, needs_shift))

    def busy(self):
        return bool(self.queue or self._steps)

    def _press(self, row, col):
        self.controller.press(row, col)
        self._down.add((row, col))

    def _release(self, row, col):
        self.controller.release(row, col)
        self._down.discard((row, col))

    def _plan(self, row, col, shifted):
        sr, sc = self.shift_pos
        plan = []
        if shifted:
            plan.append(lambda: self._press(sr, sc))
            plan += [None] * self.LEAD
        plan.append(lambda: self._press(row, col))
        plan += [None] * self.HOLD
        plan.append(lambda: self._release(row, col))
        if shifted:
            plan += [None] * self.LEAD
            plan.append(lambda: self._release(sr, sc))
        plan += [None] * self.GAP
        return plan

    def step(self):
        """Advance one frame: perform the action due now, if any.  Each
        list entry is one frame; an action shares its frame with nothing
        else, so press/release edges are always a frame apart."""
        if not self._steps:
            if not self.queue:
                return
            self._steps.extend(self._plan(*self.queue.popleft()))
        action = self._steps.popleft()
        if action is not None:
            action()

    def clear(self):
        """Drop pending keys and let go of anything this queue holds."""
        self.queue.clear()
        self._steps.clear()
        for row, col in list(self._down):
            self._release(row, col)
