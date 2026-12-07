"""Minimal Blinka `microcontroller` for the Raspberry Pi 4 (BCM2711)."""


class Pin:
    def __init__(self, bcm):
        self.id = bcm

    def __repr__(self):
        return "D%d" % self.id

    def __eq__(self, other):
        return isinstance(other, Pin) and other.id == self.id

    def __hash__(self):
        return hash(self.id)


class _PinModule:
    pass


pin = _PinModule()
for _n in range(28):
    setattr(pin, "D%d" % _n, Pin(_n))
    setattr(pin, "GPIO%d" % _n, getattr(pin, "D%d" % _n))


class _Cpu:
    frequency = 1500000000
    temperature = 45.0
    voltage = None
    uid = bytes.fromhex("a3c4e5f6")


cpu = _Cpu()
