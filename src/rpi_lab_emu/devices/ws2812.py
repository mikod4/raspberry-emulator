"""WS2812B stick (CJMCU-2812-8) on GPIO18 through the non-inverting level shifter."""
import random
import threading

from .base import Device, register


@register("ws2812")
class Ws2812Strip(Device):
    """WS2812B strip; data in on a GPIO through the non-inverting level shifter."""
    defaults = {"pin": 18, "count": 8}

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        self.lock = threading.Lock()
        board.lines[self.pin].ext_pull = "down"    # DIN idles low: no random "data" when released
        board.lines[self.pin]._update()
        self.power_on()

    @property
    def pin(self):
        return int(self.p("pin"))

    @property
    def count(self):
        return int(self.p("count"))

    def pins(self):
        return {self.pin: f"WS2812 DIN ({self.count} LEDs)"}

    def power_on(self):
        self.wire = bytearray(self.count * 3)          # GRB bytes as latched by the LEDs
        self.version = 0

    def receive(self, data, invert=False):
        """A data burst on DIN followed by the reset (latch) gap."""
        data = bytes(data)
        if invert:
            # The level shifter is non-inverting: an inverted signal idles HIGH and the
            # LEDs decode garbage.
            self.board.warn("ws_invert", "WS2812 driven with invert=True but the kit's level shifter is "
                            "non-inverting - the strip shows garbage")
            data = bytes(((~b << 1) | (random.getrandbits(1))) & 0xFF for b in data)
        with self.lock:
            n = min(len(data), self.count * 3)
            self.wire[:n] = data[:n]
            self.version += 1
        if len(data) > self.count * 3:
            self.board.warn("ws_extra", f"WS2812: {len(data) // 3} pixels sent, the stick has {self.count} - "
                            "extra data leaves on DOUT and is ignored", level="info")

    @property
    def pixels(self):
        """Displayed colours as (r, g, b) tuples."""
        with self.lock:
            w = bytes(self.wire)
        return [(w[i * 3 + 1], w[i * 3], w[i * 3 + 2]) for i in range(self.count)]

    def snapshot(self):
        return {"pixels": self.pixels, "wire": bytes(self.wire).hex()}
