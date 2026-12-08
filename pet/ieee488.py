"""IEEE-488 virtual drive (S6) for the PET/SuperPET machines.

Protocol ground truth was extracted by single-stepping the real Waterloo
microMonitor ROM (see docs/pet/design-spec.md, S6):

* Controller data OUT: PIA2 ORB ($E822) carries the *inverted* byte
  (the ROM computes $FF - byte), gated by CRB bit2.
* Controller DAV OUT: PIA2 CB2 = CRB bit3 (falling edge = data valid,
  rising edge = data released / byte accepted handshake completes).
* Controller NRFD OUT: VIA PB bit1 (1 = ready). Controller ATN OUT:
  VIA PB bit2 (0 = asserted).
* Device -> controller data: PIA2 ORA pins ($E820); the ROM receives with
  SUBB $E820, i.e. the bus carries the inverted byte here too.
* Device handshakes IN to the controller: VIA PB bit0 = NDAC,
  bit6 = NRFD, bit7 = DAV (all active-low, open-collector).
* Controller NDAC OUT: PIA2 CA2 = CRA bit3.
* Presence law: after asserting ATN the controller requires NDAC or NRFD
  LOW ("Device not present" otherwise), then waits NRFD HIGH before
  asserting DAV, and NDAC HIGH after DAV to complete each byte.

Milestone 74 laws [C, empirical, traced on the BASIC 4 kernal of the
booted 8032 — LOAD"PROG",8 and DIRECTORY end to end]:

* EOI: the kernal terminates a LOAD by testing PIA1 PA bit 6
  ($E810, ROM $F1E4 BIT $E810, active low) while the last byte is still
  presented. The device asserts EOI with the final byte of the queue
  and releases it on accept.
* Channel law: UNLISTEN only (re)serves the file when it terminates an
  actual LISTEN that carried a fresh spec (`listen_pending`). The
  BASIC 4 kernal sends bare UNLISTENs between reads (the $F0D7 command
  sender); those must NOT reset the talk position — the channel holds.
* Talker arming: the controller's real read (ROM $F1C0, accept CRA $3C
  at $F1F6) is preceded by an NRFD-low latch step ($F1DC). An NDAC
  release WITHOUT that latch — the $F0D7 command-phase CRA $3C write —
  is a wiggle, not an accept: the talker retracts DAV (byte held, NOT
  consumed) or the stream skews one byte per read pair and DIRECTORY
  prints payload bytes as line numbers.
* ATN retract: on ATN assert a presented byte is retracted (DAV high,
  bus released) WITHOUT advancing the talk position; it is
  re-presented on the next handshake. The pump suspends while ATN is
  asserted.

The device below is synchronous: it reacts to controller register writes
immediately and presents its line states on the next port read, using
small poll counters so the controller's polling loops observe proper
NRFD busy/ready transitions per byte.
"""

import os

LISTEN = 0x20
TALK = 0x40
UNLISTEN = 0x3F
UNTALK = 0x5F


class VirtualDrive:
    """A named file directory served over the IEEE bus (device 8)."""

    def __init__(self, files=None):
        self.files = {}
        for k, v in (files or {}).items():
            self.mount_file(k, v)  # name -> bytes
        self.mounted = True

    def mount_file(self, name, data):
        key = name.encode() if isinstance(name, str) else name
        self.files[key] = bytes(data)
        self.mounted = True

    def mount_image(self, path):
        """Mount a disk container (D64 or D80 [C]; D82 [TBD]) by sniffing
        its size; mounts every directory file under its raw name."""
        size = os.path.getsize(path)
        if size in (174848, 175531):
            from pet.d64 import D64
            disk = D64.from_file(path)
        elif size == 533248:
            from pet.d80 import D80
            disk = D80.from_file(path)
        else:
            raise ValueError("unrecognised container size %d" % size)
        for e in disk.directory():
            # key on the raw name bytes (padded $A0 stripped) so the
            # monitor's spec parsing (which works in raw bytes) matches
            self.mount_file(e.raw_name, e.read())
        self.mounted = True
        return disk

    def mount_d64(self, path):
        from pet.d64 import D64
        disk = D64.from_file(path)
        for e in disk.directory():
            self.mount_file(e.raw_name, e.read())
        return disk

    def mount_d80(self, path):
        from pet.d80 import D80
        disk = D80.from_file(path)
        for e in disk.directory():
            self.mount_file(e.raw_name, e.read())
        return disk

    def unmount(self):
        self.files = {}
        self.mounted = False

    def lookup(self, spec):
        """Parse an IEEE file spec like '1:\\xffsetup,PRG' -> 'setup'."""
        for name in spec.split(b"\x00"):
            s = name
            # strip a drive prefix like '1:' or '0:'
            if b":" in s:
                s = s.split(b":", 1)[1]
            # strip padding bytes
            s = s.strip(b"\xff\x00 ")
            # strip a ',TYPE' suffix
            if b"," in s:
                s = s.split(b",", 1)[0]
            s = s.strip(b"\x00\xff ")
            if s in self.files:
                return self.files[s]
        return None


class IEEE488Device:
    """Device 8 on the IEEE-488 bus: listener + talker state machine.

    Wired by the host bus (pet/bus_2001.py) via io_read/io_write hooks.
    """

    def __init__(self, drive=None):
        self.drive = drive or VirtualDrive()
        # line state seen from the controller (driven by us, active-low)
        self.nrfd_low = 0     # poll counter: hold NRFD low (busy)
        self.ndac_low = 0     # poll counter: hold NDAC low (not accepted)
        self.dav_low = False  # talker: we assert DAV while data is valid
        self.eoi_low = False  # talker: EOI asserted with the final byte [C, m74]
        self.byte_armed = False  # talker: NRFD-low latch step seen [C, m74]
        self.data_pins = 0xFF  # inverted data we drive on PIA2 ORA pins
        # controller state observed from register writes
        self.ctl_orb = 0xFF   # PIA2 ORB (inverted controller data out)
        self.ctl_crb = 0x04
        self.ctl_cra = 0x04
        self.ctl_atn = False
        self.ctl_nrfd_out = True   # VIA PB bit1
        # protocol state
        self.listening = False
        self.listen_pending = False  # LISTEN carrying a fresh spec [C, m74]
        self.talking = False
        self.atn_command = False    # last byte went under ATN
        self.name_buf = bytearray()
        self.talk_queue = None
        self.talk_pos = 0
        self.talk_started = False
        # observability for tests
        self.log = []
        self.rx_bytes = []      # bytes we received (listener role)
        self.tx_count = 0       # bytes handed to controller (talker role)

    # ---- host bus hooks ----------------------------------------------

    def io_read(self, offset, data):
        """Bus calls this on every I/O read; returns patched data."""
        if offset & 0x40 and (offset & 0x0F) == 0:
            # VIA port B: overlay device-driven bits NDAC/NRFD/DAV
            if self.nrfd_low > 0:
                self.nrfd_low -= 1
                data &= ~0x40
            if self.ndac_low > 0:
                self.ndac_low -= 1
                data &= ~0x01
            if self.dav_low:
                data &= ~0x80
        if offset & 0x20 and (offset & 3) == 0:
            # PIA2 ORA pins: we drive the (inverted) byte while talking
            data = self.data_pins
        if offset & 0x10 and (offset & 3) == 0:
            # PIA1 ORA: EOI in = bit 6, active low, asserted with the
            # final byte of the queue (kernal $F1E4 BIT $E810) [C, m74]
            if self.eoi_low:
                data &= ~0x40
        return data

    def io_write(self, offset, value):
        """Bus calls this after every I/O write."""
        if offset & 0x40 and (offset & 0x0F) == 0:
            was_atn = self.ctl_atn
            self.ctl_atn = not (value & 0x04)
            self.ctl_nrfd_out = bool(value & 0x02)
            if self.ctl_atn and not was_atn:
                self._atn_asserted()
            elif not self.ctl_atn and was_atn:
                self._atn_released()
            if self.talking:
                self._talk_pump()
        if offset & 0x20:
            reg = offset & 3
            if reg == 2 and (self.ctl_crb & 0x04):
                self.ctl_orb = value
            elif reg == 3:
                was = self.ctl_crb
                self.ctl_crb = value
                if (was & 0x08) and not (value & 0x08):
                    self._dav_asserted()
                elif not (was & 0x08) and (value & 0x08):
                    self._dav_released()
            elif reg == 1:
                was = self.ctl_cra
                self.ctl_cra = value
                ndac_out = not (value & 0x08)
                if self.talking and not ndac_out and not self.talk_started:
                    self._talk_maybe_start()
                if self.talking and was is not None:
                    self._talk_pump()

    def tick(self):
        pass

    # ---- listener role (controller -> device) -------------------------

    def _atn_asserted(self):
        self.log.append("ATN+")
        self.nrfd_low = 250   # respond to ATN: busy while decoding
        self.ndac_low = 0
        # ATN retract [C, m74]: a presented byte is retracted (DAV high,
        # bus released) WITHOUT advancing the talk position; it is
        # re-presented on the next handshake.
        if self.dav_low:
            self.dav_low = False
            self.eoi_low = False
            self.byte_armed = False
            self.data_pins = 0xFF
        # a fresh ATN command sequence cancels previous roles
        self.listening = False
        self.talking = False

    def _atn_released(self):
        self.log.append("ATN-")
        if self.talk_started:
            return
        # a TALK sec received under ATN starts the talker once ATN drops
        self._talk_maybe_start()

    def _dav_asserted(self):
        byte = (~self.ctl_orb) & 0xFF
        self.rx_bytes.append(byte)
        self.ndac_low = 40    # pulse NDAC low, then release (accepted)
        self.nrfd_low = 250   # busy processing the byte
        if self.ctl_atn:
            self._decode_atn_byte(byte)
        elif self.listening:
            self.name_buf.append(byte)
            self.log.append("RCV %02x %s" % (byte, chr(byte) if 32 <= byte < 127 else ""))

    def _dav_released(self):
        self.nrfd_low = 250   # busy, then ready for the next byte

    def _decode_atn_byte(self, b):
        if b == UNLISTEN:
            self.listening = False
            if self.listen_pending:
                # UNLISTEN terminating an actual LISTEN with a fresh
                # spec: look the file up and queue it [C, m74]
                self.listen_pending = False
                self.log.append("UNLISTEN")
                self._serve_request()
            else:
                # bare UNLISTEN between reads (the $F0D7 command
                # sender): the channel holds, nothing is re-served
                # and the talk position is NOT reset [C, m74]
                self.log.append("UNLISTEN (no spec; channel holds)")
        elif b == UNTALK:
            self.talking = False
            self.log.append("UNTALK")
        elif (b & 0xE0) == LISTEN and (b & 0x1F) == 8:
            self.listening = True
            self.listen_pending = True   # a fresh spec is coming [C, m74]
            self.name_buf = bytearray()
            self.log.append("LISTEN 8")
        elif (b & 0xE0) == TALK and (b & 0x1F) == 8:
            self.talking = True
            self.log.append("TALK 8")
        elif (b & 0xE0) == 0x60:
            self.log.append("SEC %02x" % b)
        else:
            self.log.append("ATN %02x" % b)

    # ---- talker role (device -> controller) ---------------------------

    def _talk_maybe_start(self):
        if self.talking and not self.talk_started and self.talk_queue is not None \
                and not self.ctl_atn:
            self.talk_started = True
            self.log.append("TALK start (%d bytes)" % len(self.talk_queue))

    def _talk_pump(self):
        """Advance the talker handshake; called on CRA/PB writes and polls.

        Controller read sequence (ROM $F1C0, BASIC 4 kernal [C, m74]):
        entry CRA $34 (NDAC out low) -> we present the byte (DAV low,
        EOI low with the final byte) -> NRFD-low latch step $F1DC
        (arms the byte) -> $F1E4 EOI test -> latch ~ORA ($F1F1) ->
        accept CRA $3C ($F1F6). An NDAC release without the arm is
        the $F0D7 command-phase wiggle: retract, do not consume.
        The pump suspends while ATN is asserted (command phase).
        """
        if not self.talk_started:
            return
        if self.ctl_atn:
            return   # talker suspended under ATN [C, m74]
        while True:
            if self.dav_low and not self.ctl_nrfd_out:
                # the controller's NRFD-low latch step: the byte is armed
                self.byte_armed = True
            byte = None
            if self.talk_queue is not None and self.talk_pos < len(self.talk_queue):
                byte = self.talk_queue[self.talk_pos]
            if byte is None:
                if self.dav_low:
                    self.dav_low = False
                    self.data_pins = 0xFF
                return
            if self.dav_low:
                # data is out; only an ARMED NDAC release (bit3 set)
                # counts as an accept [C, m74]
                if self.ctl_cra & 0x08:
                    if self.byte_armed:
                        self.dav_low = False
                        self.eoi_low = False
                        self.byte_armed = False
                        self.data_pins = 0xFF
                        self.talk_pos += 1
                        self.tx_count += 1
                        continue
                    else:
                        # unarmed release: command-phase wiggle.
                        # Retract DAV, hold the SAME byte (not consumed)
                        self.dav_low = False
                        self.byte_armed = False
                        return
                return
            # controller ready? NRFD released (bit1 high) and NDAC asserted
            if self.ctl_nrfd_out and not (self.ctl_cra & 0x08):
                self.data_pins = (~byte) & 0xFF
                self.dav_low = True
                self.byte_armed = False
                # EOI with the final byte of the queue [C, m74]
                self.eoi_low = (self.talk_pos + 1 == len(self.talk_queue))
                continue
            return

    def _serve_request(self):
        """Look up the received file spec in the drive, queue the bytes."""
        spec = bytes(self.name_buf)
        self.log.append("SPEC %r" % spec)
        data = self.drive.lookup(spec) if self.drive.mounted else None
        if data is None:
            self.talk_queue = b""
            self.log.append("FILE not found (virtual drive)")
        else:
            self.talk_queue = data
            self.log.append("FILE %r (%d bytes)" % (spec, len(data)))
        self.talk_pos = 0
        self.talk_started = False   # a fresh spec restarts the talker [C, m74]
        self.dav_low = False
        self.eoi_low = False
        self.byte_armed = False
        self.data_pins = 0xFF
