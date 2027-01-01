# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""6821 PIA and 6522 VIA models (minimal, sufficient for PET boot)."""


class PIA:
    def __init__(self, readpa=None, readpb=None, writepa=None):
        self.readpa_cb = readpa
        self.readpb_cb = readpb
        self.writepa_cb = writepa
        self.ora = 0
        self.orb = 0
        self.ddra = 0
        self.ddrb = 0
        self.cra = 0
        self.crb = 0

    def read(self, reg):
        reg &= 3
        if reg == 0:
            if self.cra & 0x04:
                v = self.readpa_cb() if self.readpa_cb else self.ora
                # reading ORA clears the CA1 flag (bit 7) and IRQA2 (bit 6)
                self.cra &= ~0xC0
                return v
            return self.ddra
        if reg == 1:
            return self.cra
        if reg == 2:
            if self.crb & 0x04:
                v = self.readpb_cb() if self.readpb_cb else self.orb
                # reading ORB clears the CB1 flag (bit 7) and IRQB2 (bit 6)
                self.crb &= ~0xC0
                return v
            return self.ddrb
        return self.crb

    def write(self, reg, val):
        reg &= 3
        val &= 0xFF
        if reg == 0:
            if self.cra & 0x04:
                self.ora = val
                if self.writepa_cb:
                    self.writepa_cb(val)
            else:
                self.ddra = val
        elif reg == 1:
            self.cra = val & 0x3F
        elif reg == 2:
            if self.crb & 0x04:
                self.orb = val
            else:
                self.ddrb = val
        else:
            self.crb = val & 0x3F

    def ca1_w(self, state):
        # 6821 law: bit 1 of CRA selects the active edge (1 = rising).
        # The IRQA1 flag (CRA bit 7) is set on the active edge regardless of
        # the interrupt-enable bit (bit 0 gates only the IRQ output line).
        rising = bool(state)
        if rising == bool(self.cra & 0x02):
            self.cra |= 0x80

    def cb1_w(self, state):
        rising = bool(state)
        if rising == bool(self.crb & 0x02):
            self.crb |= 0x80

    def ca2_w(self, state):
        """CA2 input strobe (milestone 39).

        [S] The 6821 datasheet makes CRA bit 5 the CA2 direction bit
        (0 = output, 1 = input); the PET kernal's $34 CRA leaves bit 5
        set, so CA2 acts as an input line here.  Our model inverts the
        Motorola b5 semantics (b5 = 1 means *input* here) which
        empirically gives the falling-edge capture path the cassette
        load handler needs: the IRQA2 flag (CRA bit 6) is set on the
        active edge selected by CRA bit 4 (1 = falling edge, the
        6821's CA2 input edge-select).  Physically the tape read
        signal reaches the VIA CA2 (IER $A0 = bit 5); the PIA1 path is
        functionally equivalent in the model.
        """
        falling = not bool(state)
        if falling == bool(self.cra & 0x10):
            self.cra |= 0x40

    def irq(self):
        # 6821 law: the IRQA/IRQB output is asserted when an interrupt FLAG
        # (bit 7 = CA1/CB1, bit 6 = CA2/CB2) is set AND its enable bit is set
        # (bit 0 for CA1/CB1, bit 3 for CA2/CB2). Bit 1 is the edge-select,
        # not an enable.
        irqa = ((self.cra & 0x80) and (self.cra & 0x01)) or \
               ((self.cra & 0x40) and (self.cra & 0x08))
        irqb = ((self.crb & 0x80) and (self.crb & 0x01)) or \
               ((self.crb & 0x40) and (self.crb & 0x08))
        return bool(irqa or irqb)


class VIA:
    def __init__(self, readpb=None):
        self.readpb_cb = readpb
        self.ora = 0
        self.orb = 0
        self.ddra = 0
        self.ddrb = 0
        self.t1c = 0xFFFF
        self.t1l = 0xFFFF
        # T2 (S3 cassette timing): timed one-shot by default
        self.t2c = 0
        self.t2l = 0
        self.t2_active = False
        self.acr = 0
        self.pcr = 0      # peripheral control (CA2 high = PET lowercase set)
        self.ifr = 0
        self.ier = 0

    def read(self, reg):
        reg &= 0x0F
        if reg == 0:
            inp = self.readpb_cb() if self.readpb_cb else 0xFF
            return (self.orb & self.ddrb) | (inp & ~self.ddrb)
        if reg == 1:
            return (self.ora & self.ddra) | (0xFF & ~self.ddra)
        if reg == 2:
            return self.ddrb
        if reg == 3:
            return self.ddra
        if reg == 4:
            # reading T1 counter low clears the T1 interrupt flag
            self.ifr &= ~0x40
            return self.t1c & 0xFF
        if reg == 5:
            return (self.t1c >> 8) & 0xFF
        if reg == 6:
            return self.t1l & 0xFF
        if reg == 7:
            return (self.t1l >> 8) & 0xFF
        if reg == 8:
            return self.t2c & 0xFF
        if reg == 9:
            # reading T2 high clears the T2 interrupt flag
            self.ifr &= ~0x20
            return (self.t2c >> 8) & 0xFF
        if reg == 11:
            return self.acr
        if reg == 12:
            return self.pcr
        if reg == 13:
            return self.ifr
        if reg == 14:
            return self.ier | 0x80
        return 0xFF

    def write(self, reg, val):
        reg &= 0x0F
        val &= 0xFF
        if reg == 0:
            self.orb = val
        elif reg == 1:
            self.ora = val
        elif reg == 2:
            self.ddrb = val
        elif reg == 3:
            self.ddra = val
        elif reg == 4:
            self.t1l = (self.t1l & 0xFF00) | val
        elif reg == 5:
            self.t1l = (val << 8) | (self.t1l & 0xFF)
            self.t1c = self.t1l
            self.ifr &= ~0x40
        elif reg == 6:
            # T1 latch-only writes (6522 regs 6/7): latch without reload
            self.t1l = (self.t1l & 0xFF00) | val
        elif reg == 7:
            self.t1l = (self.t1l & 0xFF) | (val << 8)
        elif reg == 8:
            self.t2l = (self.t2l & 0xFF00) | val
        elif reg == 9:
            self.t2l = (self.t2l & 0xFF) | (val << 8)
            if not (self.acr & 0x20):     # timed mode: load and start
                self.t2c = self.t2l
                self.t2_active = True
                self.ifr &= ~0x20
        elif reg == 11:
            self.acr = val
        elif reg == 12:
            self.pcr = val
        elif reg == 13:
            self.ifr &= ~val
        elif reg == 14:
            if val & 0x80:
                self.ier |= val & 0x7F
            else:
                self.ier &= ~(val & 0x7F)

    def tick(self, cycles):
        self.t1c -= cycles
        if self.t1c < 0:
            self.t1c = self.t1l
            self.ifr |= 0x40
        if self.t2_active and not (self.acr & 0x20):
            self.t2c -= cycles
            if self.t2c <= 0:
                # 6522 law: T2 in timed mode is a one-shot — counts down
                # to zero, sets IFR bit 5, and stops until reloaded.
                self.t2c = 0
                self.t2_active = False
                self.ifr |= 0x20

    def irq(self):
        return bool(self.ifr & self.ier & 0x7F)
