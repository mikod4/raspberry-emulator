"""adafruit-circuitpython-neopixel compatible module (Blinka API)."""
from neopixel_write import neopixel_write

__version__ = "6.3.11"

RGB = "RGB"
GRB = "GRB"
RGBW = "RGBW"
GRBW = "GRBW"


class NeoPixel:
    def __init__(self, pin, n, *, bpp=3, brightness=1.0, auto_write=True, pixel_order=None):
        if not pixel_order:
            pixel_order = GRB if bpp == 3 else GRBW
        elif isinstance(pixel_order, tuple):
            pixel_order = "".join("RGBW"[i] for i in pixel_order)
        self.pin = pin
        self.n = n
        self._bpp = len(pixel_order)
        self._order = pixel_order
        self._brightness = min(max(brightness, 0.0), 1.0)
        self.auto_write = auto_write
        self._pixels = [(0,) * self._bpp] * n
        self._deinit = False
        if auto_write:
            self.show()

    # -- helpers
    def _parse(self, value):
        if isinstance(value, int):
            if self._bpp == 4:
                w = (value >> 24) & 0xFF
                return ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF, w)
            return ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF)
        value = tuple(int(v) for v in value)
        if len(value) == 3 and self._bpp == 4:
            value = value + (0,)
        if len(value) != self._bpp:
            raise ValueError("Expected tuple of length {}, got {}".format(self._bpp, len(value)))
        return value

    def __len__(self):
        return self.n

    def __setitem__(self, index, value):
        if isinstance(index, slice):
            idx = range(*index.indices(self.n))
            value = list(value)
            if len(idx) != len(value):
                raise ValueError("Slice and input sequence size do not match.")
            for i, v in zip(idx, value):
                self._pixels[i] = self._parse(v)
        else:
            if index < 0:
                index += self.n
            if not 0 <= index < self.n:
                raise IndexError
            self._pixels[index] = self._parse(value)
        if self.auto_write:
            self.show()

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self._pixels[i] for i in range(*index.indices(self.n))]
        if index < 0:
            index += self.n
        if not 0 <= index < self.n:
            raise IndexError
        return self._pixels[index]

    def __repr__(self):
        return "[" + ", ".join(str(p) for p in self._pixels) + "]"

    @property
    def brightness(self):
        return self._brightness

    @brightness.setter
    def brightness(self, value):
        self._brightness = min(max(value, 0.0), 1.0)
        if self.auto_write:
            self.show()

    @property
    def byteorder(self):
        return self._order

    def fill(self, color):
        c = self._parse(color)
        self._pixels = [c] * self.n
        if self.auto_write:
            self.show()

    def show(self):
        buf = bytearray()
        for p in self._pixels:
            rgbw = dict(zip("RGBW", p))
            for ch in self._order:
                buf.append(int(rgbw.get(ch, 0) * self._brightness + 0.5) & 0xFF)
        neopixel_write(self.pin, buf)

    def deinit(self):
        self._pixels = [(0,) * self._bpp] * self.n
        self.show()
        self._deinit = True

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()
