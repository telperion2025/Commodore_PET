"""IEEE-488 bus abstraction (minimal).

Full device emulation (4040-class drive, container format) is S6. This module
provides the bus-facing interface and a virtual drive stub so the rest of the
emulator can be wired without blocking on the disk protocol.
"""

class VirtualDrive:
    def __init__(self):
        self.image = None
        self.mounted = False

    def mount(self, image_bytes):
        self.image = image_bytes
        self.mounted = True

    def unmount(self):
        self.image = None
        self.mounted = False


class IEEE488Bus:
    def __init__(self):
        self.drives = [VirtualDrive(), VirtualDrive()]
        self.ready = False

    def sample_ready(self):
        # No drive ready by default -> diskless boot path
        return self.ready