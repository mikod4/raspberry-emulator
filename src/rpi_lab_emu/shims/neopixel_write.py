"""Blinka `neopixel_write` for the Raspberry Pi (rpi_ws281x backend)."""
from rpi_lab_emu.board import get_board as _get_board


def neopixel_write(gpio, buf):
    pin = getattr(gpio, "_pin", gpio)       # Blinka passes a DigitalInOut, the neopixel module a Pin
    n = pin.id
    if n not in (10, 12, 18, 21):
        raise RuntimeError("Only pins 10, 12, 18 and 21 are supported for NeoPixels on the Raspberry Pi")
    b = _get_board()
    from rpi_ws281x import _root_and_audio_traps
    _root_and_audio_traps(n, b, "neopixel (Blinka, via rpi_ws281x)")
    strip = b.device_on_pin(n, "ws2812")
    if strip is not None:
        strip.receive(bytes(buf))
    else:
        b.log(f"neopixel: data sent on GPIO{n} - no WS2812 strip is connected there", "warning")
