import pytest
"""rpi-emu check: static pass, headless run, scenarios, report and exit codes."""
import os
import textwrap

from rpi_lab_emu.checker import check, exit_code, format_report

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def write(tmp_path, name, src):
    p = tmp_path / name
    p.write_text(textwrap.dedent(src))
    return str(p)


def msgs(report, severity=None, category=None):
    return [f for f in report["findings"] if (severity is None or f["severity"] == severity)
            and (category is None or f["category"] == category)]


def test_good_example_passes():
    r = check(os.path.join(ROOT, "examples", "blink_leds.py"), timeout=1.5)
    assert exit_code(r) == 0 and not msgs(r, "error") and not msgs(r, "warning")
    assert "Result: PASS" in format_report(r)


def test_static_findings(tmp_path):
    p = write(tmp_path, "prog.py", """
        import time
        import pigpio
        import RPi.GPIO as GPIO
        LOG = "/home/pi/data.csv"
        BTN = 6
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(BTN, GPIO.IN)
        try:
            time.sleep(0.1)
        except:
            pass
    """)
    r = check(p, timeout=1)
    by_line = {f["where"][1]: f for f in r["findings"] if f.get("where") and f["where"][0] == p}
    assert by_line[3]["severity"] == "error" and "pigpio" in by_line[3]["message"]
    assert by_line[5]["severity"] == "portability"
    assert by_line[8]["severity"] == "warning" and "PUD_UP" in by_line[8]["message"]
    assert by_line[11]["severity"] == "warning" and "KeyboardInterrupt" in by_line[11]["message"]
    assert any(f["key"] == "no-cleanup" for f in r["findings"])
    assert exit_code(r) == 1


def test_board_mode_pin_numbers(tmp_path):
    p = write(tmp_path, "prog.py", """
        import RPi.GPIO as GPIO
        GPIO.setmode(GPIO.BOARD)
        GPIO.setup(29, GPIO.IN)
        GPIO.cleanup()
    """)
    r = check(p, timeout=1)
    assert any("GPIO5" in f["message"] and f["where"][1] == 4 for f in msgs(r, "warning"))


def test_runtime_exception_with_location(tmp_path):
    p = write(tmp_path, "prog.py", """
        import RPi.GPIO as GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.output(13, 1)
    """)
    r = check(p, timeout=1)
    e = msgs(r, "error")
    assert e and "The GPIO channel has not been set up as an OUTPUT" in e[0]["message"]
    assert e[0]["where"] == [p, 4]


@pytest.mark.realtime
def test_callback_exception_busy_loop_and_ctrl_c(tmp_path):
    p = write(tmp_path, "prog.py", """
        import RPi.GPIO as GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        def cb(ch):
            1 / 0
        GPIO.add_event_detect(5, GPIO.FALLING, callback=cb, bouncetime=100)
        while True:
            try:
                GPIO.input(5)
            except:
                pass
    """)
    scen = write(tmp_path, "s.toml", """
        timeout = 2
        [[step]]
        at = 0.5
        press = "red"
    """)
    r = check(p, scenario=scen)
    text = format_report(r)
    assert "ZeroDivisionError" in text and f"prog.py:6" in text
    assert any(f["key"] == "busyloop" and f["where"] == [p, 8] for f in r["findings"])
    assert any("did not stop" in f["message"] for f in msgs(r, "error"))
    assert r["dynamic"]["stopped"] == "killed"


def test_scenario_expectations(tmp_path):
    p = write(tmp_path, "prog.py", """
        import time
        from gpiozero import Button, LED
        led, b = LED(13), Button(5)
        b.when_pressed = led.on
        while True:
            time.sleep(0.1)
    """)
    scen = write(tmp_path, "s.toml", """
        timeout = 2
        [[step]]
        at = 0.3
        expect = { led = 1, lit = false }
        [[step]]
        at = 0.5
        press = "red"
        [[step]]
        at = 0.9
        expect = { led = 1, lit = true }
        [[step]]
        at = 1.0
        expect = { device = "buzzer", attr = "is_sounding", value = true }
    """)
    r = check(p, scenario=scen)
    met = [f for f in r["findings"] if f["category"] == "scenario" and "met" in f["message"]]
    failed = [f for f in msgs(r, "error", "scenario")]
    assert len(met) == 2 and len(failed) == 1 and "buzzer.is_sounding" in failed[0]["message"]
    assert exit_code(r) == 1


def test_python_scenario(tmp_path):
    p = write(tmp_path, "prog.py", """
        import time
        print("ready")
        time.sleep(3)
    """)
    scen = write(tmp_path, "s.py", """
        import time
        def scenario(emulator, expect):
            time.sleep(0.5)
            expect(emulator.pin(5).level == 1, "red button released reads 1 (pull-up)")
    """)
    r = check(p, scenario=scen, timeout=1)
    assert r["dynamic"]["stopped"] == "ctrl-c"


def test_bookworm_profile_turns_notes_into_errors(tmp_path):
    ex = write(tmp_path, "edges.py", """
        import time
        import RPi.GPIO as GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        GPIO.add_event_detect(5, GPIO.FALLING, bouncetime=200)
        try:
            time.sleep(5)
        finally:
            GPIO.cleanup()
    """)
    lenient = check(ex, timeout=1)
    assert exit_code(lenient) == 0 and msgs(lenient, "info", "portability")
    strict = check(ex, timeout=1, overrides=['os.profile="bookworm"'])
    assert exit_code(strict) == 1
    assert "Failed to add edge detection" in msgs(strict, "error")[0]["message"]
    assert exit_code(lenient, strict=True) == 1


def test_missing_module_reported_by_run(tmp_path):
    p = write(tmp_path, "prog.py", "import definitely_not_a_module_xyz\n")
    r = check(p, timeout=1)
    e = msgs(r, "error")
    assert e and "No module named" in e[0]["message"] and "installed on the Pi" in e[0]["message"]


def test_cli_exit_codes(tmp_path):
    import subprocess
    import sys
    bad = write(tmp_path, "bad.py", "import RPi.GPIO as GPIO\nGPIO.input(5)\n")
    p = subprocess.run([sys.executable, "-m", "rpi_lab_emu.cli", "check", "--timeout", "1", bad],
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 1 and "Please set pin numbering mode" in p.stdout
    p = subprocess.run([sys.executable, "-m", "rpi_lab_emu.cli", "check", "--json", "--timeout", "1",
                        os.path.join(ROOT, "examples", "blink_leds.py")], capture_output=True, text=True, timeout=120)
    import json
    assert p.returncode == 0 and json.loads(p.stdout)["profile"] == "lenient"
