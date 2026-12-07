"""VS Code workflow: rpi-emu run --watch, check --format gcc, rpi-emu vscode."""
import json
import os
import re
import subprocess
import sys
import threading
import time

from rpi_lab_emu import devloop
from rpi_lab_emu.checker import _map
from tests.conftest import make_board

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_watch_restarts_on_save_and_keeps_hardware_state(tmp_path):
    prog = tmp_path / "prog.py"
    prog.write_text("import time\nimport RPi.GPIO as GPIO\nGPIO.setmode(GPIO.BCM)\n"
                    "GPIO.setup(13, GPIO.OUT)\nGPIO.output(13, 1)\nprint('v1')\n"
                    "while True:\n    time.sleep(0.05)\n")
    b = make_board(tmp_path)
    stop = threading.Event()
    seen = []

    def editor():
        time.sleep(1.0)
        seen.append(b.read(13))
        # version 2 does not touch GPIO13: the LED stays lit, as on a real Pi
        prog.write_text("import time\nprint('v2')\nwhile True:\n    time.sleep(0.05)\n")
        time.sleep(1.5)
        seen.append(b.read(13))
        stop.set()
        devloop._interrupt_main()

    threading.Thread(target=editor, daemon=True).start()
    devloop.watch(b, str(prog), [], should_stop=stop.is_set)
    out = [l["msg"] for l in b.log_lines if l["source"] == "stdout"]
    assert out[:2] == ["v1", "v2"]
    assert seen == [1, 1]
    import RPi.GPIO as GPIO
    assert GPIO.getmode() is None            # the Python side started fresh


def test_gcc_format_and_path_map(tmp_path):
    p = tmp_path / "bad.py"
    p.write_text("import RPi.GPIO as GPIO\nGPIO.setmode(GPIO.BCM)\nGPIO.setup(5, GPIO.IN)\n")
    r = subprocess.run([sys.executable, "-m", "rpi_lab_emu.cli", "check", "--format", "gcc", "--timeout", "1",
                        str(p)], capture_output=True, text=True, timeout=120)
    lines = [l for l in r.stdout.splitlines() if l.strip()]
    pat = re.compile(r"^(.*?):(\d+):(\d+): (error|warning|info): (.*)$")
    assert lines and all(pat.match(l) for l in lines)
    assert any(l.startswith(f"{p}:3:1: warning:") for l in lines)
    assert _map("/work/a/b.py", "/work=/Users/me/lab") == "/Users/me/lab/a/b.py"
    assert _map("/workshop/x.py", "/work=/h") == "/workshop/x.py"


def test_vscode_generator(tmp_path):
    from rpi_lab_emu.vscode import MATCHER_PATTERN, generate
    written, skipped = generate(tmp_path, "bullseye")
    assert {p.name for p in written} == {"tasks.json", "launch.json", "settings.json"}
    tasks = json.loads((tmp_path / ".vscode" / "tasks.json").read_text())["tasks"]
    build = [t for t in tasks if isinstance(t.get("group"), dict) and t["group"].get("isDefault")]
    assert build[0]["label"] == "RPi: check and run" and build[0]["dependsOrder"] == "sequence"
    check = [t for t in tasks if t["label"] == "RPi: check"][0]
    assert "bullseye" in check["args"] and "gcc" in check["args"]
    settings = json.loads((tmp_path / ".vscode" / "settings.json").read_text())
    assert os.path.isdir(settings["python.analysis.extraPaths"][0])
    written, skipped = generate(tmp_path, "bookworm")
    assert not written and len(skipped) == 3          # never overwrites without --force
    written, _ = generate(tmp_path / "d", "bookworm", docker=True)
    tasks = json.loads((tmp_path / "d" / ".vscode" / "tasks.json").read_text())["tasks"]
    run = [t for t in tasks if t["label"] == "RPi: run"][0]
    assert run["command"] == "docker" and "--watch" in run["args"] and "/work=${fileDirname}" in run["args"]
    assert re.match(MATCHER_PATTERN["regexp"], "/a b/c.py:12:1: error: x").groups()[0] == "/a b/c.py"


def test_watch_restart_with_gpiozero(tmp_path):
    prog = tmp_path / "prog.py"
    src = ("import time\nfrom gpiozero import Button, LED\nled = LED(13)\nb = Button(5)\n"
           "b.when_pressed = led.toggle\nprint('{v}')\nwhile True:\n    time.sleep(0.05)\n")
    prog.write_text(src.format(v="v1"))
    b = make_board(tmp_path, bounce=False)   # toggle() without debounce would count bounces
    stop = threading.Event()
    seen = []

    def editor():
        time.sleep(1.0)
        prog.write_text(src.format(v="v2"))
        time.sleep(1.5)
        before = b.read(13)
        b.devices["red"].click(0.1)
        time.sleep(0.2)
        seen.append((before, b.read(13)))
        stop.set()
        devloop._interrupt_main()

    threading.Thread(target=editor, daemon=True).start()
    devloop.watch(b, str(prog), [], should_stop=stop.is_set)
    out = [l["msg"] for l in b.log_lines if l["source"] in ("stdout", "stderr")]
    assert "v2" in out and not any("Error" in l for l in out), out
    assert seen and seen[0][1] != seen[0][0]          # the button works in the restarted program
