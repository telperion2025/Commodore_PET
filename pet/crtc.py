# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""MOS 6545 CRTC (PET 4032/8032 variant) — real register model (milestone 53).

[C, empirical boot capture 2026-12-05] Both CRTC editors program the full
register file through the $E880/$E881 pair at power-up (36 writes each,
byte-at-a-time, R0..R17):

  4032 (edit-4-40-n-50Hz.901498-01, 1K screen):
    R0=$31 R1=$28 R2=$29 R3=$0F R4=$31 R5=$00 R6=$19 R7=$25
    R8=$00 R9=$07 R10=$00 R11=$00 R12=$10 R13=$00 R14=$00 R15=$00
  8032 (edit-4-80-b-50Hz.901474-04, 2K screen):
    R0=$3F R1=$28 R2=$32 R3=$08 R4=$20 R5=$10 R6=$19 R7=$1D
    R8=$00 R9=$08 R10=$00 R11=$00 R12=$10 R13=$00 R14=$00 R15=$00

Two laws the model must honour:

  1. THE 40-COLUMN TRAP [S, PETdoc / board curation; confirmed by the
     capture above]: the 8032 achieves 80 columns by SHIFTED video address
     lines + an extra latch + a doubled pixel clock — the CRTC itself
     still reports R1=40 displayed characters.  Effective display
     columns are therefore 2 x R1 on an 8032 board (two_byte_fetch).

  2. THE START-ADDRESS MAP [C, capture]: both editors program R12/R13 =
     $10/$00 while the video window sits at screen-RAM offset 0, i.e.
     CRTC memory address $1000 == screen offset 0.  With the shifted
     address lines on the 8032 the byte offset is scaled by the same
     factor 2: offset = (start - $1000) x (2 if two_byte_fetch else 1).
     Scrolling one editor row = start += R1 = +40 → +40 bytes (4032) /
     +80 bytes (8032) = one display row either way.

The PET "killer poke" (hostile R0/R2/R3 programming that could destroy
some monitors) is harmless by construction here: this is a register
model, no monitor is attached.

Readback law [C, tests/test_ports.py]: the data-register read returns
the selected register's value (full readback, matching the current PET
port behaviour the port tests pin).
"""

# CRTC memory address that maps to screen-RAM offset 0 [C, capture].
CRTC_START_BASE = 0x1000


class CRTC6545:
    """6545 register file + derived geometry (address/data pair style)."""

    def __init__(self, two_byte_fetch=False):
        # [S] PETdoc 8032 board law: shifted video address lines double
        # the bytes fetched per CRTC character position.
        self.two_byte_fetch = two_byte_fetch
        self.regs = [0] * 18
        self.addr = 0

    # ---- register interface (the $E880/$E881 pair) ----
    def select(self, value):
        """Address register write: select the register (5 bits)."""
        self.addr = value & 0x1F

    # per-register write masks (6545 widths; wider bits read back as 0)
    _MASKS = {
        0: 0xFF, 1: 0xFF, 2: 0xFF, 3: 0x0F, 4: 0x7F, 5: 0x1F,
        6: 0x7F, 7: 0x7F, 8: 0xE3, 9: 0x1F, 10: 0x7F, 11: 0x1F,
        12: 0x3F, 13: 0xFF, 14: 0x3F, 15: 0xFF, 16: 0x3F, 17: 0xFF,
    }

    def write(self, value):
        """Data register write: store into the selected register."""
        if self.addr < 18:
            self.regs[self.addr] = value & self._MASKS.get(self.addr, 0xFF)

    def read(self):
        """Data register read: selected register readback."""
        return self.regs[self.addr] if self.addr < 18 else 0

    # ---- derived geometry (the program, honoured) ----
    @property
    def horizontal_total(self):
        return self.regs[0]

    @property
    def columns(self):
        """RAW displayed columns — still 40 on an 8032 (the trap)."""
        return self.regs[1]

    @property
    def display_columns(self):
        """Columns actually on screen: R1 x 2 on an 8032 board."""
        return self.regs[1] * (2 if self.two_byte_fetch else 1)

    @property
    def rows(self):
        return self.regs[6]

    @property
    def scanlines_per_char(self):
        return (self.regs[9] & 0x1F) + 1

    @property
    def start_address(self):
        return ((self.regs[12] & 0x3F) << 8) | self.regs[13]

    @property
    def cursor_address(self):
        return ((self.regs[14] & 0x3F) << 8) | self.regs[15]

    def _scaled(self, crtc_address):
        off = crtc_address - CRTC_START_BASE
        return off * (2 if self.two_byte_fetch else 1)

    def video_start_offset(self):
        """Screen-RAM byte offset of the display window (row 0, col 0)."""
        return self._scaled(self.start_address)

    def cursor_offset(self):
        """Screen-RAM byte offset of the cursor position."""
        return self._scaled(self.cursor_address)

    def display_bytes(self):
        """Bytes of screen RAM the display window covers."""
        return self.display_columns * self.rows

    def frame_cycles(self):
        """CPU cycles per video frame as programmed, or 0 if unprogrammed.

        One CRTC character clock is one 1 MHz CPU cycle on both PET boards
        (the 8032 doubles the pixel clock, not CCLK).  Frame length is
        (R0+1) character clocks per scanline x ((R4+1) x (R9+1) + R5)
        scanlines.  The captured power-up programs give 20000 (4032) and
        20032 (8032) cycles: the 50 Hz editors' ~50 Hz frame rate.
        """
        r = self.regs
        if not r[0] or not r[4]:
            return 0
        lines = (r[4] + 1) * ((r[9] & 0x1F) + 1) + (r[5] & 0x1F)
        return (r[0] + 1) * lines
