"""The 'bookworm' OS profile and the lgpio shim (with gpiozero's real LGPIOFactory)."""
import time

import pytest

from rpi_lab_emu import runtime
from tests.conftest import make_board

BOOKWORM = ['os.profile="bookworm"']


@pytest.fixture
def lg(tmp_path, request):
    """Board + gpiozero's real LGPIOFactory on the lgpio shim (default: lenient pins)."""
    marker = request.node.get_closest_marker("emu")
    over = list(marker.kwargs.get("overrides", ())) if marker else []
    b = make_board(tmp_path, over + ['os.gpiozero_factory="lgpio"'])
    runtime.activate(b)
    import RPi.GPIO as GPIO
    GPIO._emu_reset()
    import os
    from gpiozero import Device
    assert Device.pin_factory is None and os.environ["GPIOZERO_PIN_FACTORY"] == "lgpio"   # created on first use
    from rpi_lab_emu import emulator
    yield emulator
    if Device.pin_factory is not None:
        Device.pin_factory.close()
        Device.pin_factory = None


@pytest.mark.realtime
def test_real_lgpio_factory_button_led_pwm(lg):
    from gpiozero import Button, PWMLED
    b, led = Button(5, bounce_time=0.01), PWMLED(13)
    got = []
    b.when_pressed = lambda: got.append(1)
    for _ in range(3):
        lg.click("red", 0.05)
        time.sleep(0.05)
    assert got == [1, 1, 1]
    led.value = 0.25
    assert lg.leds[1].brightness == pytest.approx(0.25)
    b.close()
    led.close()


@pytest.mark.realtime
def test_real_lgpio_factory_encoder(lg):
    from gpiozero import RotaryEncoder
    enc = RotaryEncoder(17, 27, max_steps=0)
    lg.encoder.rotate(6)
    time.sleep(0.05)
    assert enc.steps == 6
    enc.close()


@pytest.mark.emu(overrides=BOOKWORM)
def test_bookworm_gpio_busy_on_cs_pins(lg):
    import lgpio
    from gpiozero import LED, RotaryEncoder
    with pytest.raises(lgpio.error, match="GPIO busy"):
        RotaryEncoder(17, 27)          # GPIO17 = SPI1 CE1 (dtoverlay=spi1-3cs)
    with pytest.raises(lgpio.error, match="GPIO busy"):
        LED(7)                         # GPIO7 = SPI0 CE1
    LED(13).close()                    # an ordinary pin is fine


@pytest.mark.emu(overrides=BOOKWORM + ["interfaces.spi1=false"])
def test_bookworm_pin_free_without_overlay(lg):
    from gpiozero import RotaryEncoder
    RotaryEncoder(17, 27).close()


def test_lgpio_direct_api(lg):
    import lgpio
    h = lgpio.gpiochip_open(0)
    lgpio.gpio_claim_output(h, 26, 1)
    assert lg.leds[4].is_lit
    lgpio.gpio_claim_input(h, 6, lgpio.SET_PULL_UP)
    assert lgpio.gpio_read(h, 6) == 1
    seen = []
    lgpio.gpio_claim_alert(h, 6, lgpio.FALLING_EDGE, lgpio.SET_PULL_UP)
    cb = lgpio.callback(h, 6, lgpio.FALLING_EDGE, lambda c, g, lvl, t: seen.append((g, lvl)))
    lgpio.gpio_set_debounce_micros(h, 6, 5000)
    lg.click("green", 0.05)
    time.sleep(0.05)
    assert seen == [(6, 0)]
    cb.cancel()
    lgpio.tx_pwm(h, 26, 100, 40)
    assert lg.leds[4].brightness == pytest.approx(0.4)
    with pytest.raises(lgpio.error, match="bad PWM duty cycle"):
        lgpio.tx_pwm(h, 26, 100, 140)
    with pytest.raises(lgpio.error, match="GPIO not allocated"):
        lgpio.gpio_read(h, 22)
    with pytest.raises(lgpio.error, match="can not open gpiochip"):
        lgpio.gpiochip_open(4)
    lgpio.gpiochip_close(h)


@pytest.mark.emu(overrides=BOOKWORM)
def test_bookworm_rpigpio_edge_detection_fails(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    with pytest.raises(RuntimeError, match="^Failed to add edge detection$"):
        GPIO.add_event_detect(5, GPIO.FALLING)
    with pytest.raises(RuntimeError, match="^Error waiting for edge$"):
        GPIO.wait_for_edge(5, GPIO.FALLING, timeout=10)
    GPIO.input(5)                        # polling still works


@pytest.mark.emu(overrides=BOOKWORM)
def test_bookworm_ws281x_needs_root(emu):
    from rpi_ws281x import PixelStrip
    with pytest.raises(RuntimeError, match=r"ws2811_init failed with code -5 \(mmap\(\) failed\)"):
        PixelStrip(8, 18).begin()
    import board
    import neopixel
    with pytest.raises(RuntimeError, match="code -5"):
        neopixel.NeoPixel(board.D18, 8)


@pytest.mark.emu(overrides=BOOKWORM + ["os.root=true"])
def test_bookworm_ws281x_with_sudo(emu):
    from rpi_ws281x import Color, PixelStrip
    s = PixelStrip(8, 18)
    s.begin()
    s.setPixelColor(0, Color(9, 8, 7))
    s.show()
    assert emu.strip.pixels[0] == (9, 8, 7)
    assert any("audio" in f["message"] for f in emu.board.findings)


def test_lenient_profile_records_portability_notes(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.add_event_detect(5, GPIO.FALLING)
    notes = [f for f in emu.board.findings if f["category"] == "portability"]
    assert notes and "Failed to add edge detection" in notes[0]["message"]
    assert notes[0]["where"][0].endswith("test_bookworm.py")
