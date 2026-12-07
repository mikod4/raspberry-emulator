import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(ROOT, "examples")


def run(example, scenario, *args, timeout=60):
    env = dict(os.environ)
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "example_harness.py"),
                        os.path.join(EX, example), scenario, *args],
                       capture_output=True, text=True, timeout=timeout, env=env, cwd=EX)
    marker = "@@RESULT@@"
    assert marker in p.stdout, p.stdout + p.stderr
    res = json.loads(p.stdout.split(marker)[1])
    res["stderr"] = p.stderr
    return res


def test_blink_leds():
    r = run("blink_leds.py", "blink")
    assert r["code"] in (0, 130), r["stderr"]
    assert r["leds"][4:] == [1.0, 1.0]


def test_pwm_fade():
    r = run("pwm_fade.py", "fade")
    assert "Traceback" not in r["stderr"].replace("KeyboardInterrupt", "")


def test_buttons_events():
    r = run("buttons_events.py", "buttons")
    assert r["log"][:2] == ["RED pressed", "GREEN pressed"], r


@pytest.mark.realtime
def test_encoder_gpiozero():
    r = run("encoder_gpiozero.py", "encoder")
    assert any(l.startswith("steps: 5") for l in r["log"]), r["log"]


@pytest.mark.realtime
def test_encoder_raw():
    r = run("encoder_raw.py", "encoder_raw")
    detents = [l for l in r["log"] if l.startswith("detent")]
    assert detents and detents[-1] == "detent 3", r["log"]


def test_buzzer_beep():
    r = run("buzzer_beep.py", "buzzer")
    assert r["sounding"] is True and r["after"] is False


@pytest.mark.parametrize("ex", ["ws2812_rainbow.py", "ws2812_neopixel.py"])
def test_ws2812(ex):
    r = run(ex, "strip")
    assert "Error" not in r["stderr"], r["stderr"]
    assert len({tuple(p) for p in r["strip"]}) >= 1


@pytest.mark.parametrize("variant", ["rpi", "adafruit", "raw"])
def test_bme280_read(variant):
    r = run("bme280_read.py", "once", variant)
    assert r["code"] == 0, r["stderr"]
    assert len(r["log"]) >= 3 and "C" in r["log"][-1]


@pytest.mark.parametrize("variant", [[], ["w1thermsensor"]])
def test_ds18b20_read(variant):
    r = run("ds18b20_read.py", "once", *variant)
    assert r["code"] == 0, r["stderr"]
    assert r["log"][-1].endswith("21.500 C")


def test_rfid_read():
    r = run("rfid_read.py", "rfid_read")
    assert r["code"] == 0, r["stderr"]
    assert any(l.startswith("ID: ") for l in r["log"])


def test_rfid_write():
    r = run("rfid_write.py", "rfid_read", "hello card")
    assert r["code"] == 0 and "Written" in r["log"], r["stderr"]


def test_rfid_uid_led():
    r = run("rfid_uid_led.py", "rfid_uid")
    assert r["strip_known"] == [255, 0, 0]       # not in the known list -> red


@pytest.mark.parametrize("ex", ["oled_hello.py", "oled_luma.py"])
def test_oled(ex):
    r = run(ex, "once")
    assert r["code"] == 0, r["stderr"]
    assert r["oled_on"] and r["oled_lit"] > 100


def test_weather_station():
    r = run("weather_station.py", "weather", timeout=90)
    assert r["buzz_hot"] is True and r["buzz_off"] is False, r
    assert "alarm OFF" in r["log"]
    assert r["oled_lit"] > 100
