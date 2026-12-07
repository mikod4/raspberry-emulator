import time

import pytest


def test_factory_board_info(emu):
    from gpiozero import Device
    info = Device.pin_factory.board_info
    assert info.model == "4B"
    assert "GPIO17" in str(info.headers["J8"].pins[11])


def test_button_and_led(emu):
    from gpiozero import LED, Button
    b = Button(5)          # pull_up=True by default
    led = LED(13)
    pressed = []
    b.when_pressed = lambda: pressed.append(1)
    assert not b.is_pressed
    emu.press("red")
    time.sleep(0.05)
    assert b.is_pressed
    emu.release("red")
    time.sleep(0.05)
    assert len(pressed) >= 1
    led.on()
    assert emu.leds[1].brightness == 1
    led.off()
    assert emu.leds[1].brightness == 0
    b.close()
    led.close()


@pytest.mark.realtime
def test_button_bounce_time(emu):
    import random
    random.seed(1)
    from gpiozero import Button
    b = Button("GPIO6", bounce_time=0.01)
    got = []
    b.when_pressed = lambda: got.append("p")
    for _ in range(5):
        emu.click("green", 0.05)
        time.sleep(0.05)
    time.sleep(0.05)
    assert got == ["p"] * 5


def test_pin_names(emu):
    from gpiozero import LED
    for name in (19, "GPIO19", "BOARD35", "J8:35"):
        led = LED(name)
        led.on()
        assert emu.leds[3].is_lit
        led.close()


def test_pwmled(emu):
    from gpiozero import PWMLED
    led = PWMLED(12)
    led.value = 0.4
    assert emu.leds[2].brightness == pytest.approx(0.4)
    led.close()


@pytest.mark.realtime
@pytest.mark.parametrize("n", [1, 5, 12])
def test_rotary_encoder_counts_with_bounce(emu, n):
    from gpiozero import RotaryEncoder
    enc = RotaryEncoder(17, 27, max_steps=0)
    emu.encoder.rotate(n)
    time.sleep(0.05)
    assert enc.steps == n
    emu.encoder.rotate(-n)
    emu.encoder.rotate(-n)
    time.sleep(0.05)
    assert enc.steps == -n
    enc.close()


@pytest.mark.realtime
@pytest.mark.emu(overrides=["encoder.swap_direction=true"], bounce=False)
def test_encoder_swap(emu):
    from gpiozero import RotaryEncoder
    enc = RotaryEncoder(17, 27, max_steps=0)
    emu.encoder.rotate(3)
    time.sleep(0.05)
    assert enc.steps == -3
    enc.close()


def test_buzzer(emu):
    from gpiozero import Buzzer
    bz = Buzzer(23)
    assert not emu.buzzer.is_sounding
    bz.on()
    assert emu.buzzer.is_sounding
    assert emu.buzzer.frequency == pytest.approx(2300)
    bz.off()
    assert not emu.buzzer.is_sounding
    bz.close()


@pytest.mark.emu(overrides=['buzzer.active_level="low"'])
def test_buzzer_active_low(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(23, GPIO.OUT, initial=GPIO.LOW)
    assert emu.buzzer.is_sounding
    GPIO.output(23, 1)
    assert not emu.buzzer.is_sounding


@pytest.mark.emu(overrides=['buzzer.type="passive"'])
def test_passive_buzzer_pwm_frequency(emu):
    from gpiozero import TonalBuzzer
    from gpiozero.tones import Tone
    tb = TonalBuzzer(23)
    tb.play(Tone(440.0))
    assert emu.buzzer.frequency == pytest.approx(440.0)
    tb.stop()
    assert emu.buzzer.frequency == 0
    tb.close()
