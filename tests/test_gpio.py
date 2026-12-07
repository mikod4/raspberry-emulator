import time
import warnings

import pytest

from rpi_lab_emu import pinmap


def test_pinmap_rows():
    expected = {0: 27, 1: 28, 2: 3, 3: 5, 4: 7, 5: 29, 6: 31, 7: 26, 8: 24, 9: 21, 10: 19, 11: 23,
                12: 32, 13: 33, 14: 8, 15: 10, 16: 36, 17: 11, 18: 12, 19: 35, 20: 38, 21: 40,
                22: 15, 23: 16, 24: 18, 25: 22, 26: 37, 27: 13}
    for bcm, phys in expected.items():
        assert pinmap.BCM_TO_BOARD[bcm] == phys
        assert pinmap.BOARD_TO_BCM[phys] == bcm
    assert pinmap.LED_PINS == {1: 13, 2: 12, 3: 19, 4: 26}
    assert pinmap.BUTTON_PINS == {"red": 5, "green": 6}


@pytest.mark.parametrize("phys", [1, 2, 4, 6, 9, 14, 17, 20, 25, 30, 34, 39])
def test_power_pins_rejected(emu, phys):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BOARD)
    with pytest.raises(ValueError, match="^The channel sent is invalid on a Raspberry Pi$"):
        GPIO.setup(phys, GPIO.IN)


def test_board_numbering_maps_to_bcm(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BOARD)
    GPIO.setup(33, GPIO.OUT, initial=GPIO.HIGH)   # LED1 = GPIO13
    assert emu.pin(13).level == 1
    assert emu.leds[1].brightness == 1.0


def test_messages(emu):
    import RPi.GPIO as GPIO
    with pytest.raises(RuntimeError, match=r"^Please set pin numbering mode using GPIO.setmode\(GPIO.BOARD\) or GPIO.setmode\(GPIO.BCM\)$"):
        GPIO.setup(5, GPIO.IN)
    GPIO.setmode(GPIO.BCM)
    with pytest.raises(ValueError, match="^A different mode has already been set!$"):
        GPIO.setmode(GPIO.BOARD)
    GPIO.setmode(GPIO.BCM)
    with pytest.raises(ValueError, match="^An invalid mode was passed to setmode\\(\\)$"):
        GPIO.cleanup()
        GPIO.setmode(5)
    GPIO.setmode(GPIO.BCM)
    with pytest.raises(ValueError, match="^The channel sent is invalid on a Raspberry Pi$"):
        GPIO.setup(54, GPIO.IN)
    with pytest.raises(RuntimeError, match="^You must setup\\(\\) the GPIO channel first$"):
        GPIO.input(22)
    GPIO.setup(22, GPIO.IN)
    with pytest.raises(RuntimeError, match="^The GPIO channel has not been set up as an OUTPUT$"):
        GPIO.output(22, 1)
    with pytest.raises(ValueError, match="^pull_up_down parameter is not valid for outputs$"):
        GPIO.setup(22, GPIO.OUT, pull_up_down=GPIO.PUD_UP)
    with pytest.raises(ValueError, match="^initial parameter is not valid for inputs$"):
        GPIO.setup(22, GPIO.IN, initial=1)
    with pytest.raises(ValueError, match="^An invalid direction was passed to setup\\(\\)$"):
        GPIO.setup(22, 7)
    with pytest.raises(ValueError, match="^Invalid value for pull_up_down"):
        GPIO.setup(22, GPIO.IN, pull_up_down=99)
    with pytest.raises(RuntimeError, match="^Number of channels != number of values$"):
        GPIO.output(22, [1, 0])


def test_constants_and_info():
    import RPi.GPIO as GPIO
    assert (GPIO.HIGH, GPIO.LOW, GPIO.OUT, GPIO.IN) == (1, 0, 0, 1)
    assert (GPIO.BOARD, GPIO.BCM, GPIO.PUD_OFF, GPIO.PUD_DOWN, GPIO.PUD_UP) == (10, 11, 20, 21, 22)
    assert (GPIO.RISING, GPIO.FALLING, GPIO.BOTH) == (31, 32, 33)
    assert (GPIO.HARD_PWM, GPIO.SERIAL, GPIO.I2C, GPIO.SPI, GPIO.UNKNOWN) == (43, 40, 42, 41, -1)
    assert GPIO.RPI_INFO["TYPE"] == "Pi 4 Model B" and GPIO.RPI_INFO["P1_REVISION"] == 3
    assert GPIO.VERSION == "0.7.1"
    from RPi import GPIO as G2
    assert G2 is GPIO


def test_already_in_use_warning(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    with pytest.warns(RuntimeWarning, match=r"^This channel is already in use, continuing anyway\.  Use GPIO\.setwarnings\(False\) to disable warnings\.$"):
        GPIO.setup(7, GPIO.OUT)   # SPI0 CE1 used as OLED D/C
    assert GPIO.gpio_function(10) == GPIO.SPI
    assert GPIO.gpio_function(2) == GPIO.I2C
    GPIO.setwarnings(False)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        GPIO.setup(8, GPIO.OUT)


def test_cleanup_semantics(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup([13, 12], GPIO.OUT, initial=1)
    GPIO.setup(19, GPIO.OUT, initial=1)
    GPIO.cleanup(13)
    assert emu.pin(13).mode == "IN" and emu.pin(13).pull == "off"
    assert emu.pin(19).level == 1
    GPIO.cleanup()
    assert GPIO.getmode() is None
    assert emu.pin(19).mode == "IN"
    assert emu.pin(26).pull == "down"     # never used: power-on default kept
    with pytest.warns(RuntimeWarning, match="^No channels have been set up yet"):
        GPIO.cleanup()


def test_list_output(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    leds = (13, 12, 19, 26)
    GPIO.setup(leds, GPIO.OUT)
    GPIO.output(leds, (1, 0, 1, 0))
    assert [emu.leds[i].brightness for i in range(1, 5)] == [1, 0, 1, 0]
    GPIO.output(list(leds), GPIO.HIGH)
    assert all(emu.leds[i].is_lit for i in range(1, 7))


def test_buttons_pull_up_active_low(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    assert GPIO.input(5) == 1
    emu.press("red")
    time.sleep(0.01)
    assert GPIO.input(5) == 0
    emu.release("red")
    time.sleep(0.01)
    assert GPIO.input(5) == 1


def test_button_pull_down_stuck_low(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(6, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)
    assert GPIO.input(6) == 0
    emu.press("green")
    time.sleep(0.01)
    assert GPIO.input(6) == 0


def test_floating_warning(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN)   # PUD_OFF really turns the pull off
    assert emu.pin(5).floating
    # reported once it stays floating for 50 ms (allow a slow machine up to 2 s)
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and not any(
            "GPIO5" in l["msg"] and "floating" in l["msg"] for l in emu.board.log_lines):
        time.sleep(0.02)
    assert any("GPIO5" in l["msg"] and "floating" in l["msg"] for l in emu.board.log_lines)
    emu.press("red")
    time.sleep(0.01)
    assert not emu.pin(5).floating and GPIO.input(5) == 0


def test_output_wins_against_contact(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.OUT, initial=1)
    emu.press("red")
    time.sleep(0.01)
    assert GPIO.input(5) == 1
    assert any("short" in l["msg"] or "2.2 kOhm" in l["msg"] for l in emu.board.log_lines)


@pytest.mark.realtime
@pytest.mark.emu(bounce=True)
def test_event_detect_with_bouncetime(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    got = []
    GPIO.add_event_detect(5, GPIO.FALLING, callback=got.append, bouncetime=200)
    for _ in range(3):
        emu.click("red", 0.05)
        time.sleep(0.25)
    assert got == [5, 5, 5]
    assert GPIO.event_detected(5)
    assert not GPIO.event_detected(5)
    with pytest.raises(RuntimeError, match="^Conflicting edge detection already enabled for this GPIO channel$"):
        GPIO.add_event_detect(5, GPIO.RISING)
    GPIO.remove_event_detect(5)
    GPIO.add_event_detect(5, GPIO.RISING)


@pytest.mark.realtime
def test_bounce_without_bouncetime_gives_extra_events(emu):
    import random
    random.seed(4)
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(6, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    got = []
    GPIO.add_event_detect(6, GPIO.BOTH, callback=got.append)
    for _ in range(10):
        emu.click("green", 0.03)
        time.sleep(0.03)
    time.sleep(0.05)
    assert len(got) > 20      # 20 clean edges + bounce


@pytest.mark.realtime
def test_board_mode_callback_channel(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BOARD)
    GPIO.setup(31, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    got = []
    GPIO.add_event_detect(31, GPIO.FALLING, callback=got.append, bouncetime=100)
    emu.click("green", 0.05)
    time.sleep(0.1)
    assert got == [31]


@pytest.mark.realtime
def test_wait_for_edge(emu):
    import threading
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    t0 = time.monotonic()
    assert GPIO.wait_for_edge(5, GPIO.FALLING, timeout=100) is None
    assert 0.09 < time.monotonic() - t0 < 0.5
    threading.Timer(0.05, emu.press, args=("red",)).start()
    assert GPIO.wait_for_edge(5, GPIO.FALLING, timeout=1000) == 5
    with pytest.raises(ValueError, match="^Timeout must be greater than 0$"):
        GPIO.wait_for_edge(5, GPIO.FALLING, timeout=0)


def test_pwm(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    with pytest.raises(RuntimeError, match="^You must setup\\(\\) the GPIO channel as an output first$"):
        GPIO.PWM(13, 50)
    GPIO.setup(13, GPIO.OUT)
    with pytest.raises(ValueError, match="^frequency must be greater than 0.0$"):
        GPIO.PWM(13, 0)
    p = GPIO.PWM(13, 100)
    with pytest.raises(RuntimeError, match="^A PWM object already exists for this GPIO channel$"):
        GPIO.PWM(13, 100)
    with pytest.raises(ValueError, match="^dutycycle must have a value from 0.0 to 100.0$"):
        p.start(101)
    p.start(25)
    assert emu.leds[1].brightness == pytest.approx(0.25)
    p.ChangeDutyCycle(75)
    assert emu.leds[1].brightness == pytest.approx(0.75)
    with pytest.raises(ValueError):
        p.ChangeDutyCycle(-1)
    with pytest.raises(ValueError):
        p.ChangeFrequency(-5)
    p.stop()
    assert emu.leds[1].brightness == 0


def test_id_pins_warning(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(0, GPIO.OUT)
    assert any("Do not connect" in l["msg"] for l in emu.board.log_lines)
