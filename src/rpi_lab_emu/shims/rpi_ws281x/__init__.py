"""rpi_ws281x Python bindings compatible module (PixelStrip / Adafruit_NeoPixel)."""
import atexit as _atexit

from rpi_lab_emu.board import get_board as _get_board
from . import ws

__version__ = "5.0.0"

_ERRORS = {-11: "Selected GPIO not possible"}
_CHANNEL_PINS = {0: {12, 18, 40, 52, 21, 31, 10, 38}, 1: {13, 19, 41, 45, 53}}


def Color(red, green, blue, white=0):
    """Convert the provided red, green, blue color to a 24-bit color value."""
    return (white << 24) | (red << 16) | (green << 8) | blue


class RGBW(int):
    def __new__(self, r, g=None, b=None, w=None):
        if (g, b, w) == (None, None, None):
            return int.__new__(self, r)
        if w is None:
            w = 0
        return int.__new__(self, (w << 24) | (r << 16) | (g << 8) | b)

    @property
    def r(self):
        return (self >> 16) & 0xff

    @property
    def g(self):
        return (self >> 8) & 0xff

    @property
    def b(self):
        return self & 0xff

    @property
    def w(self):
        return (self >> 24) & 0xff


def _root_and_audio_traps(pin, b, lib):
    if b.os_flag("ws281x_requires_root") and not b.os_flag("root"):
        raise RuntimeError('ws2811_init failed with code -5 (mmap() failed)')
    if not b.os_flag("root"):
        b.portability("ws281x_root", f"{lib} needs root on the Raspberry Pi (it maps /dev/mem): run the "
                      "program with sudo there, or it fails with 'ws2811_init failed with code -5 (mmap() "
                      "failed)'. Try --os bookworm.")
    if pin in (12, 13, 18, 19, 40, 41, 45, 52, 53):
        msg = (f"{lib} on GPIO{pin} uses the PWM hardware that the Pi's onboard audio also uses: "
               "set dtparam=audio=off in /boot/firmware/config.txt or the LEDs flicker / show wrong colours.")
        if b.os_flag("audio_on"):
            b.warn("ws281x_audio", msg)
        else:
            b.portability("ws281x_audio", msg)


class PixelStrip:
    def __init__(self, num, pin, freq_hz=800000, dma=10, invert=False,
                 brightness=255, channel=0, strip_type=None, gamma=None):
        if gamma is None:
            gamma = list(range(256))
        if strip_type is None:
            strip_type = ws.WS2811_STRIP_GRB
        self._num, self._pin, self._invert = num, pin, invert
        self._brightness, self._channel_no = brightness, channel
        self._strip_type, self._gamma = strip_type, list(gamma)
        self._leds = [0] * num
        self._started = False
        _atexit.register(self._cleanup)

    def __del__(self):
        pass

    def _cleanup(self):
        self._started = False

    def setGamma(self, gamma):
        if type(gamma) is list and len(gamma) == 256:
            self._gamma = list(gamma)

    def begin(self):
        b = _get_board()
        _root_and_audio_traps(self._pin, b, "rpi_ws281x")
        if self._pin not in _CHANNEL_PINS.get(self._channel_no, ()):
            raise RuntimeError('ws2811_init failed with code {0} ({1})'.format(-11, _ERRORS[-11]))
        ln = b.lines[self._pin]
        ln.alt = "PWM" if self._pin in (12, 13, 18, 19) else "PCM" if self._pin == 21 else "SPI"
        if self._pin in (12, 18):
            b.portability("pwm0conflict", "rpi_ws281x takes over the PWM0 hardware, which GPIO12 (LED 2) and "
                          "GPIO18 (WS2812) share: HARDWARE PWM on GPIO12 (pigpio, dtoverlay=pwm) would stop "
                          "working. Software PWM (RPi.GPIO, gpiozero) is not affected.")
        self._started = True

    def _render(self):
        t = self._strip_type
        wshift, rshift, gshift, bshift = (t >> 24) & 0xff, (t >> 16) & 0xff, (t >> 8) & 0xff, t & 0xff
        scale = (self._brightness & 0xff) + 1
        out = bytearray()
        for c in self._leds:
            vals = [(c >> rshift) & 0xff, (c >> gshift) & 0xff, (c >> bshift) & 0xff]
            if wshift:
                vals.append((c >> wshift) & 0xff)
            out += bytes(self._gamma[(v * scale) >> 8] for v in vals)
        return bytes(out)

    def show(self):
        if not self._started:
            raise RuntimeError("PixelStrip.show() before begin(): on the Raspberry Pi the strip is not "
                               "initialised and nothing lights (the C library is not set up)")
        data = self._render()
        b = _get_board()
        strip = b.device_on_pin(self._pin, "ws2812")
        if strip is not None:
            strip.receive(data, invert=self._invert)
        else:
            # the data still goes out on that pin: show activity on the line, nothing on the stick
            b.setup_line(self._pin, "out", value=1, owner="rpi_ws281x")
            b.write(self._pin, 0)
            b.log(f"rpi_ws281x: data sent on GPIO{self._pin} - no WS2812 strip is connected there", "warning")

    def setPixelColor(self, n, color):
        if 0 <= n < self._num:
            self._leds[n] = int(color) & 0xFFFFFFFF

    def setPixelColorRGB(self, n, red, green, blue, white=0):
        self.setPixelColor(n, Color(red, green, blue, white))

    def getBrightness(self):
        return self._brightness

    def setBrightness(self, brightness):
        self._brightness = brightness

    def getPixels(self):
        return self._leds

    def numPixels(self):
        return self._num

    def getPixelColor(self, n):
        return self._leds[n]

    def getPixelColorRGB(self, n):
        return RGBW(self._leds[n])

    def getPixelColorRGBW(self, n):
        return RGBW(self._leds[n])

    def __len__(self):
        return self._num

    def __getitem__(self, pos):
        return self._leds[pos]

    def __setitem__(self, pos, value):
        if isinstance(pos, slice):
            for i, v in zip(range(*pos.indices(self._num)), value):
                self._leds[i] = v
        else:
            self._leds[pos] = value


# Shim for back-compatibility
class Adafruit_NeoPixel(PixelStrip):
    pass
