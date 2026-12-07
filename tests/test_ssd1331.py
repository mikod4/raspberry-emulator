import os
import sys
import time

import numpy as np
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "vendor"))


def reference_image():
    img = Image.new("RGB", (96, 64), "black")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 47, 31), fill=(255, 0, 0))
    d.rectangle((48, 0, 95, 31), fill=(0, 255, 0))
    d.rectangle((0, 32, 47, 63), fill=(0, 0, 255))
    d.line((48, 32, 95, 63), fill=(255, 255, 255))
    d.text((52, 40), "Hi", fill=(255, 255, 0))
    return img


def quantised(img):
    a = np.asarray(img.convert("RGB")).astype(np.uint16)
    r, g, b = a[..., 0] >> 3, a[..., 1] >> 2, a[..., 2] >> 3
    r6, b6 = (r << 1) | (r >> 4), (b << 1) | (b >> 4)
    out = np.stack([r6, g, b6], axis=-1) * 255 // 63
    return out.astype(np.uint8)


def _waveshare():
    import spidev
    from waveshare_OLED import OLED_0in95_rgb
    disp = OLED_0in95_rgb.OLED_0in95_rgb(spi=spidev.SpiDev(1, 2), rst=24, dc=7)
    disp.Init()
    return disp


def test_waveshare_driver_pixel_exact(emu):
    disp = _waveshare()
    img = reference_image()
    disp.ShowImage(disp.getbuffer(img))
    fb = emu.oled.framebuffer()
    assert fb.shape == (64, 96, 3)
    assert np.array_equal(fb, quantised(img))
    assert fb[5, 5].tolist() == [255, 0, 0]          # top-left red: upright, not mirrored


def test_display_off_all_on_inverse(emu):
    import spidev
    disp = _waveshare()
    disp.clear()
    disp.command(0xA5)
    assert (emu.oled.framebuffer() == 255).all()
    disp.command(0xA6)
    assert (emu.oled.framebuffer() == 0).all()
    disp.command(0xA7)
    assert (emu.oled.framebuffer() == 255).all()      # inverse of black RAM
    disp.command(0xA4)
    disp.command(0xAE)
    assert (emu.oled.framebuffer() == 0).all()


def test_luma_oled(emu):
    from luma.core.interface.serial import spi
    from luma.oled.device import ssd1331
    serial = spi(port=1, device=2, gpio_DC=7, gpio_RST=24)
    dev = ssd1331(serial)
    img = reference_image()
    dev.display(img)
    assert np.array_equal(emu.oled.framebuffer(), quantised(img))


def test_reset_via_res_and_data_ignored(emu):
    disp = _waveshare()
    disp.command(0xA5)
    disp.digital_write(disp.RST_PIN, False)
    o = emu.oled
    assert not o.display_on and o.mode == 0xA4
    disp.command(0xAF)              # ignored while RES is low
    assert not o.display_on
    disp.digital_write(disp.RST_PIN, True)
    assert o.remap == 0x40


def _cmds(disp, *bs):
    for b in bs:
        disp.command(b)


def test_graphic_acceleration(emu):
    disp = _waveshare()
    disp.clear()
    o = emu.oled
    _cmds(disp, 0x26, 0x01)                                  # fill on
    _cmds(disp, 0x22, 10, 10, 20, 20, 63, 0, 0, 0, 63, 0)   # red outline, green fill
    fb = o.framebuffer()
    assert fb[10, 10].tolist() == [255, 0, 0]
    assert fb[15, 15].tolist() == [0, 255, 0]
    _cmds(disp, 0x21, 0, 63, 95, 63, 0, 0, 63)               # blue line at the bottom row
    assert (o.framebuffer()[63, :, 2] == 255).all()
    _cmds(disp, 0x23, 10, 10, 20, 20, 50, 30)                # copy
    assert o.framebuffer()[35, 55].tolist() == [0, 255, 0]
    _cmds(disp, 0x24, 50, 30, 60, 40)                        # dim
    assert o.framebuffer()[35, 55, 1] < 255
    _cmds(disp, 0x25, 0, 0, 95, 62)                          # clear
    assert (o.framebuffer()[:63] == 0).all()
    _cmds(disp, 0xFD, 0x16, 0xA5)                            # locked: ignored
    assert o.mode == 0xA4
    _cmds(disp, 0xFD, 0x12, 0xA5)
    assert o.mode == 0xA5


def test_remap_bits(emu):
    disp = _waveshare()
    img = reference_image()
    buf = disp.getbuffer(img)
    o = emu.oled
    _cmds(disp, 0xA0, 0x70)          # column remap off -> mirrored
    disp.ShowImage(buf)
    assert np.array_equal(o.framebuffer(), quantised(img)[:, ::-1])
    _cmds(disp, 0xA0, 0x76)          # BGR order: red written as blue
    disp.ShowImage(buf)
    assert o.framebuffer()[5, 5].tolist() == [0, 0, 255]
    _cmds(disp, 0xA0, 0x32)          # 256-colour mode
    _cmds(disp, 0x15, 0, 0, 0x75, 0, 0)
    disp.data(0xE0)
    assert o.framebuffer()[0, 0].tolist() == [255, 0, 0]


def test_vertical_flip(emu):
    disp = _waveshare()
    img = reference_image()
    _cmds(disp, 0xA0, 0x62)
    disp.ShowImage(disp.getbuffer(img))
    assert np.array_equal(emu.oled.framebuffer(), quantised(img)[::-1])


def test_gpio_cs_routing(emu):
    """A driver that opens spidev with no_cs and toggles GPIO16 itself."""
    import RPi.GPIO as GPIO
    import spidev
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup([7, 16, 24], GPIO.OUT, initial=1)
    s = spidev.SpiDev()
    s.open(1, 0)
    s.no_cs = True
    GPIO.output(7, 0)
    s.writebytes([0xAF])            # CS high: not for the OLED
    assert not emu.oled.display_on
    GPIO.output(16, 0)
    s.writebytes([0xAF])
    assert emu.oled.display_on


def test_png_export(emu, tmp_path):
    disp = _waveshare()
    disp.ShowImage(disp.getbuffer(reference_image()))
    p = tmp_path / "oled.png"
    emu.oled.save_png(p)
    assert Image.open(p).size == (384, 256)


@pytest.mark.emu(overrides=["interfaces.spi1=false"])
def test_spi1_disabled(emu):
    import spidev
    with pytest.raises(FileNotFoundError, match=r"\[Errno 2\] No such file or directory"):
        spidev.SpiDev().open(1, 2)
