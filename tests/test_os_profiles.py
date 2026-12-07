"""--os lenient | bullseye | bookworm."""
import json
import os
import subprocess
import sys
import textwrap
import time

import pytest

from rpi_lab_emu.checker import check, exit_code
from rpi_lab_emu.runner import run_program
from tests.conftest import make_board

BULLSEYE = ['os.profile="bullseye"']
BOOKWORM = ['os.profile="bookworm"']
MATCH_PROGRAM = """
    cmd = "go"
    match cmd:
        case "go":
            print("going")
"""


@pytest.mark.emu(overrides=BULLSEYE)
def test_bullseye_gpiozero_uses_rpigpio_and_sets_bcm(emu):
    import RPi.GPIO as GPIO
    from gpiozero import Button, Device
    assert GPIO.getmode() is None              # the factory is created only when gpiozero is used
    b = Button(5)
    assert type(Device.pin_factory).__name__ == "RPiGPIOFactory"
    assert GPIO.getmode() == GPIO.BCM          # as on a real Bullseye Pi
    with pytest.raises(ValueError, match="^A different mode has already been set!$"):
        GPIO.setmode(GPIO.BOARD)
    emu.press("red")
    time.sleep(0.05)
    assert b.is_pressed
    b.close()


@pytest.mark.realtime
@pytest.mark.emu(overrides=BULLSEYE, bounce=False)
def test_bullseye_encoder_through_rpigpio(emu):
    from gpiozero import RotaryEncoder
    enc = RotaryEncoder(17, 27, max_steps=0)     # no 'GPIO busy': RPi.GPIO ignores kernel claims
    # RPi.GPIO-based gpiozero reads the pin when the callback runs: turn slowly (as a hand does) so
    # a slow CI machine keeps up
    emu.encoder.rotate(4, interval_ms=30)
    time.sleep(0.2)
    assert enc.steps == 4
    enc.close()


@pytest.mark.emu(overrides=BULLSEYE)
def test_bullseye_os_behaviour(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(6, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.add_event_detect(6, GPIO.FALLING)       # works on Bullseye
    from rpi_ws281x import PixelStrip
    with pytest.raises(RuntimeError, match="code -5"):
        PixelStrip(8, 18).begin()                # sudo is needed on every Raspberry Pi OS
    import lgpio
    h = lgpio.gpiochip_open(0)
    with pytest.raises(lgpio.error, match="GPIO busy"):
        lgpio.gpio_claim_input(h, 8)            # the kernel owns SPI0 CE0 on Bullseye too
    assert not [f for f in emu.board.findings if f["category"] == "portability"]


@pytest.mark.emu(overrides=BOOKWORM)
def test_bookworm_factory_is_lgpio(emu):
    from gpiozero import Device, LED
    LED(13).close()
    assert type(Device.pin_factory).__name__ == "LGPIOFactory"


@pytest.mark.emu()
def test_lenient_factory_is_emulator(emu):
    from gpiozero import Device, LED
    LED(13).close()
    assert type(Device.pin_factory).__name__ == "EmulatorFactory"


@pytest.mark.parametrize("profile,code", [("bullseye", 1), ("bookworm", 0), ("lenient", 0)])
def test_run_uses_the_os_python_version(tmp_path, profile, code):
    p = tmp_path / "prog.py"
    p.write_text(textwrap.dedent(MATCH_PROGRAM))
    b = make_board(tmp_path, [f'os.profile="{profile}"'])
    assert run_program(b, str(p), []) == code
    if code:
        assert "Python 3.9" in b.findings[-1]["message"] and b.findings[-1]["where"][1] == 3     # the "match" line


def test_check_static_findings_per_os(tmp_path):
    p = tmp_path / "prog.py"
    p.write_text('CFG = "/boot/config.txt"\nFW = "/boot/firmware/cmdline.txt"\n' + textwrap.dedent(MATCH_PROGRAM))
    keys = {}
    for profile in ("lenient", "bullseye", "bookworm"):
        r = check(str(p), timeout=1, overrides=[f'os.profile="{profile}"'])
        keys[profile] = {(f["key"], f["severity"]) for f in r["findings"] if f["category"] in ("os", "python")}
    assert keys["lenient"] == {("boot-config", "portability"), ("boot-firmware", "portability"),
                               ("py-bullseye", "portability")}
    assert keys["bullseye"] == {("boot-firmware", "warning"), ("py-bullseye", "error")}
    assert keys["bookworm"] == {("boot-config", "warning")}


def test_unknown_os_profile(tmp_path):
    with pytest.raises(ValueError, match="os.profile must be one of lenient, bullseye, bookworm"):
        make_board(tmp_path, ['os.profile="jessie"'])


def test_cli_os_option_everywhere(tmp_path):
    ex = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "blink_leds.py")
    run = lambda *a: subprocess.run([sys.executable, "-m", "rpi_lab_emu.cli", *a], capture_output=True, text=True, timeout=120)
    r = run("check", "--os", "bullseye", "--json", "--timeout", "1", ex)
    assert json.loads(r.stdout)["profile"] == "bullseye"
    r = run("--os", "bookworm", "check", "--json", "--timeout", "1", ex)
    assert json.loads(r.stdout)["profile"] == "bookworm"
    r = run("--no-gui", "run", "--os", "bullseye", "--exit-on-finish", "-m", "this")
    assert r.returncode == 0
