"""`rpi-emu vscode [folder]`: set up a VS Code folder for lab programs.

Writes .vscode/tasks.json, launch.json and settings.json:

* Cmd/Ctrl+Shift+B  "RPi: check and run"  - checks the open file (findings in the Problems
  panel), then runs it on the emulator in watch mode: every save restarts it.
* "RPi: check"   - only the checks (also the full run-time check, `rpi-emu check`).
* "RPi: run"     - run without checking first.
* F5 "RPi: debug on emulator" - breakpoints in the program while it drives the emulated kit.
* settings: the editor resolves `import RPi.GPIO`, `spidev`, `smbus2`, `board`... (completion).

With --docker the tasks use the rpi-lab-emulator image instead of a local install.
"""
import json
import os
import sys
from pathlib import Path

from .runtime import SHIMS_DIR

MATCHER_PATTERN = {
    "regexp": r"^(.*?):(\d+):(\d+): (error|warning|info): (.*)$",
    "file": 1, "line": 2, "column": 3, "severity": 4, "message": 5,
}


def _matcher(owner="rpi-emu", background=False):
    # one owner for check and run: a restart of the watched program clears the old markers
    m = {"owner": owner, "source": "rpi-emu", "fileLocation": "absolute", "pattern": MATCHER_PATTERN}
    if background:
        m["background"] = {"activeOnStart": True,
                           "beginsPattern": r"^\[rpi-emu\] (Starting|Restarting) ",
                           "endsPattern": r"^\[rpi-emu\] program running"}
    return m


def _commands(os_name, docker, image, port, sudo=False):
    """(check_cmd, run_cmd) as VS Code task (command, args) pairs."""
    su = ["--sudo"] if sudo else []
    if not docker:
        exe = sys.executable
        base = ["-m", "rpi_lab_emu.cli"]
        check = (exe, base + ["check", "--os", os_name] + su + ["--format", "gcc", "${file}"])
        run = (exe, base + ["--port", str(port), "run", "--os", os_name] + su + ["--watch", "${file}"])
        return check, run
    # the named volume keeps config.toml, the DS18B20 serial and the RFID cards between runs
    common = ["run", "--rm", "-i", "-v", "${fileDirname}:/work", "-v", "rpi-emu-config:/config"]
    mp = ["--map-path", "/work=${fileDirname}"]
    check = ("docker", common + [image, "check", "--os", os_name] + su + ["--format", "gcc"] + mp +
             ["/work/${fileBasename}"])
    run = ("docker", common + ["--name", "rpi-emu-vscode", "-p", f"127.0.0.1:{port}:8765", image,
                               "run", "--os", os_name] + su + ["--watch"] + mp + ["/work/${fileBasename}"])
    return check, run


def generate(folder, os_name="lenient", docker=False, image="rpi-lab-emulator", port=8765, force=False,
             sudo=False):
    folder = Path(folder).resolve()
    vs = folder / ".vscode"
    vs.mkdir(parents=True, exist_ok=True)
    (check_cmd, check_args), (run_cmd, run_args) = _commands(os_name, docker, image, port, sudo)
    tasks = [
        {"label": "RPi: check", "type": "process", "command": check_cmd, "args": check_args,
         "group": "test", "presentation": {"reveal": "always", "panel": "dedicated", "clear": True},
         "problemMatcher": _matcher()},
        {"label": "RPi: run", "type": "process", "command": run_cmd, "args": run_args,
         "isBackground": True,
         "presentation": {"reveal": "always", "panel": "dedicated", "clear": True},
         "problemMatcher": _matcher(background=True)},
        {"label": "RPi: check and run", "dependsOn": ["RPi: check", "RPi: run"], "dependsOrder": "sequence",
         "group": {"kind": "build", "isDefault": True}, "problemMatcher": []},
        {"label": "RPi: open emulator GUI", "type": "shell",
         "command": f"{'open' if sys.platform == 'darwin' else 'start' if os.name == 'nt' else 'xdg-open'} "
                    f"http://localhost:{port}/", "problemMatcher": []},
    ]
    if docker:
        tasks[1]["dependsOn"] = "RPi: stop emulator"
        tasks.append({"label": "RPi: stop emulator", "type": "process", "command": "docker",
                      "args": ["rm", "-f", "rpi-emu-vscode"], "presentation": {"reveal": "silent"},
                      "problemMatcher": []})
    files = {"tasks.json": {"version": "2.0.0", "tasks": tasks}}
    settings = {
        # completion for RPi.GPIO & co. from the emulator's modules (a local install is needed for this
        # path even when the tasks use Docker)
        "python.analysis.extraPaths": [SHIMS_DIR],
        "python.analysis.diagnosticSeverityOverrides": {"reportMissingModuleSource": "none"},
    }
    if not docker:
        settings["python.defaultInterpreterPath"] = sys.executable
        files["launch.json"] = {"version": "0.2.0", "configurations": [{
            "name": "RPi: debug on emulator", "type": "debugpy", "request": "launch",
            "module": "rpi_lab_emu.cli",
            "args": ["--port", str(port), "run", "--os", os_name] + (["--sudo"] if sudo else []) + ["${file}"],
            "python": sys.executable, "console": "integratedTerminal", "justMyCode": True,
        }]}
    files["settings.json"] = settings
    written, skipped = [], []
    for name, data in files.items():
        p = vs / name
        if p.exists() and not force:
            skipped.append(p)
            continue
        p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        written.append(p)
    return written, skipped
