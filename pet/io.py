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
                # reading ORA clears CA1 flag
                self.cra &= ~0x02
                return v
            return self.ddra
        if reg == 1:
            return self.cra
        if reg == 2:
            if self.crb & 0x04:
                if self.readpb_cb:
                    return self.readpb_cb()
                return self.orb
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
        # cassette read transition sets CA1 flag
        self.cra |= 0x02

    def cb1_w(self, state):
        self.crb |= 0x02

    def irq(self):
        # CA1/CA2/IRQ A and CB1/CB2/IRQ B
        a = (self.cra & 0x01) and (self.cra & 0x02)
        b = (self.crb & 0x01) and (self.crb & 0x02)
        return bool(a or b)


class VIA:
    def __init__(self, readpb=None):
        self.readpb_cb = readpb
        self.ora = 0
        self.orb = 0
        self.ddra = 0
        self.ddrb = 0
        self.t1c = 0xFFFF
        self.t1l = 0xFFFF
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
            return self.t1c & 0xFF
        if reg == 5:
            return (self.t1c >> 8) & 0xFF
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

    def irq(self):
        return bool(self.ifr & self.ier & 0x7F)
