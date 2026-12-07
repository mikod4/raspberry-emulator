import pytest


def test_rpi_ws281x_grb_and_show(emu):
    from rpi_ws281x import Color, PixelStrip, ws
    strip = PixelStrip(8, 18, 800000, 10, False, 255, 0, ws.WS2811_STRIP_GRB)
    strip.begin()
    strip.setPixelColor(0, Color(255, 0, 0))
    strip.setPixelColorRGB(1, 0, 0, 255)
    assert emu.strip.pixels[0] == (0, 0, 0)          # nothing until show()
    strip.show()
    assert bytes(emu.strip.wire[:6]) == bytes([0, 255, 0, 0, 0, 255])
    assert emu.strip.pixels[0] == (255, 0, 0) and emu.strip.pixels[1] == (0, 0, 255)
    assert strip.getPixelColorRGB(0).r == 255
    assert strip.numPixels() == 8


def test_default_strip_type_is_grb_and_brightness(emu):
    from rpi_ws281x import Color, PixelStrip
    strip = PixelStrip(8, 18, brightness=127)
    strip.begin()
    strip.setPixelColor(2, Color(200, 100, 50))
    strip.show()
    s = 128
    assert emu.strip.pixels[2] == ((200 * s) >> 8, (100 * s) >> 8, (50 * s) >> 8)


def test_wrong_strip_type_swaps_colours(emu):
    from rpi_ws281x import Color, PixelStrip, ws
    strip = PixelStrip(8, 18, strip_type=ws.WS2811_STRIP_RGB)
    strip.begin()
    strip.setPixelColor(0, Color(255, 0, 0))
    strip.show()
    assert emu.strip.pixels[0] == (0, 255, 0)


def test_wrong_pin(emu):
    from rpi_ws281x import Color, PixelStrip
    strip = PixelStrip(8, 12)
    strip.begin()
    strip.setPixelColor(0, Color(255, 255, 255))
    strip.show()
    assert emu.strip.pixels[0] == (0, 0, 0)
    bad = PixelStrip(8, 17)
    with pytest.raises(RuntimeError, match=r"ws2811_init failed with code -11 \(Selected GPIO not possible\)"):
        bad.begin()


def test_invert_gives_garbage(emu):
    from rpi_ws281x import Color, PixelStrip
    strip = PixelStrip(8, 18, invert=True)
    strip.begin()
    for i in range(8):
        strip.setPixelColor(i, Color(0, 0, 0))
    strip.show()
    assert emu.strip.pixels != [(0, 0, 0)] * 8


def test_neopixel(emu):
    import board
    import neopixel
    px = neopixel.NeoPixel(board.D18, 8, brightness=1.0, auto_write=False, pixel_order=neopixel.GRB)
    px[0] = (255, 0, 0)
    px[1:3] = [(0, 255, 0), (0, 0, 255)]
    assert emu.strip.pixels[0] == (0, 0, 0)
    px.show()
    assert emu.strip.pixels[:3] == [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
    px.auto_write = True
    px.fill(0x0000FF)
    assert emu.strip.pixels == [(0, 0, 255)] * 8
    px.brightness = 0.5
    assert emu.strip.pixels[0] == (0, 0, 128)
    with neopixel.NeoPixel(board.D18, 8) as p2:
        p2[0] = (1, 2, 3)
    assert emu.strip.pixels[0] == (0, 0, 0)


def test_extra_pixels_notice(emu):
    from rpi_ws281x import Color, PixelStrip
    strip = PixelStrip(30, 18)
    strip.begin()
    strip.setPixelColor(7, Color(9, 9, 9))
    strip.setPixelColor(20, Color(255, 255, 255))
    strip.show()
    assert emu.strip.pixels[7] == (9, 9, 9)
    assert any("DOUT" in l["msg"] for l in emu.board.log_lines)
