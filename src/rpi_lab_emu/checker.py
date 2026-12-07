"""`rpi-emu check`: find problems in a Raspberry Pi program before it goes to the real board.

Two passes:

1. **Static** (the source is read, not run): imports that won't work, kit inputs set up without
   a pull-up, busy loops, handlers that swallow Ctrl-C, paths that only exist on old images...
2. **Dynamic**: the program runs headless on the emulated kit in a child process, for
   ``--timeout`` seconds, optionally driven by a scenario (button presses, encoder turns,
   cards, sensor values, expectations). Exceptions (also in callback threads), library
   warnings, emulator warnings (floating inputs, shorts...), OS portability notes, CPU use,
   whether Ctrl-C stops it and what it leaves driven are collected with file:line.

Scenario file (TOML)::

    timeout = 6
    [[step]]
    at = 0.5
    press = "red"          # button name; optional hold = 0.1
    [[step]]
    at = 1.0
    rotate = 3             # encoder detents (device = "encoder")
    [[step]]
    at = 1.5
    card = 0               # card index / id on the reader; tap = true for 0.5 s
    [[step]]
    at = 2.0
    set = { device = "bme280", temperature = 31.0 }
    [[step]]
    at = 3.0
    expect = { output = "RED pressed" }            # or { pin = 13, level = 1 }
                                                   # or { led = 1, lit = true }
                                                   # or { device = "buzzer", attr = "is_sounding", value = true }

or a Python file defining ``scenario(emulator, expect)``.

Exit code: 0 = no errors, 1 = errors found (with ``--strict``: also warnings/portability).
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import time

SEVERITY_ORDER = ["error", "warning", "portability", "info"]

# imports the emulator provides (shims) or that run unchanged on top of them
PROVIDED = {"RPi", "gpiozero", "spidev", "smbus", "smbus2", "board", "busio", "digitalio",
            "microcontroller", "micropython", "neopixel", "neopixel_write", "rpi_ws281x", "lgpio"}
KNOWN_UNSUPPORTED = {
    "pigpio": "pigpio talks to the pigpiod daemon; it is not emulated (and pigpiod is not available "
              "on Raspberry Pi 5 / not installed by default on Bookworm). Use gpiozero or lgpio.",
    "picamera": "the camera is not emulated (the legacy picamera library only works on Bullseye with the "
                "legacy camera stack enabled, and does not exist on Bookworm: use picamera2)",
    "picamera2": "the camera is not emulated",
    "serial": "pyserial: the UART (GPIO14/15) is not connected on this kit and not emulated",
    "Adafruit_DHT": "deprecated library, does not work on Raspberry Pi OS Bookworm; no DHT sensor on the kit",
    "adafruit_dht": "no DHT sensor on the kit",
    "RPIO": "unmaintained library, does not run on a Pi 4",
    "wiringpi": "WiringPi is deprecated and not emulated",
    "gpiod": "libgpiod bindings are not emulated; use gpiozero or lgpio",
    "sense_hat": "no Sense HAT on the kit",
    "smbus3": "not emulated; use smbus2",
}
BLOCKING_CALLS = {"sleep", "wait", "pause", "wait_for_edge", "wait_for_press", "wait_for_release",
                  "wait_for_active", "wait_for_inactive", "wait_for_tag", "input", "recv", "accept",
                  "select", "join", "get", "loop_forever", "serve_forever", "readline", "read",
                  "read_id", "readlines", "sample", "get_temperature", "event_detected", "acquire"}


def finding(severity, category, message, where=None, key=None):
    return {"severity": severity, "category": category, "message": message, "where": where,
            "key": key or message[:40]}


# ======================================================================= static pass
class _Static(ast.NodeVisitor):
    def __init__(self, path, board):
        self.path, self.board = path, board
        self.profile = board.os_profile
        self.out = []
        self.consts = {}
        self.gpio_names = set()
        self.mode = None
        self.uses_rpigpio = False
        self.has_cleanup = False
        self.loop_depth = 0

    def at(self, node):
        return [self.path, getattr(node, "lineno", 0)]

    def os_note(self, applies_to, severity, message, node, key):
        """A problem on some Raspberry Pi OS versions: in lenient mode a portability note naming
        them, in an OS profile a real finding if that OS is affected (else nothing)."""
        names = {"bullseye": "Bullseye", "bookworm": "Bookworm"}
        if self.profile == "lenient":
            on = " and ".join(names[o] for o in ("bullseye", "bookworm") if o in applies_to)
            self.out.append(finding("portability", "os", f"[{on}] {message}", self.at(node), key=key))
        elif self.profile in applies_to:
            self.out.append(finding(severity, "os", message, self.at(node), key=key))

    # -- imports
    def _imported(self, name, node):
        top = name.split(".")[0]
        if top == "RPi":
            self.uses_rpigpio = True
        if top in KNOWN_UNSUPPORTED:
            # libraries that exist on Raspberry Pi OS but whose hardware is not on the kit: a warning
            sev = "warning" if top in ("serial", "picamera2") else "error"
            self.out.append(finding(sev, "import", f"import {name}: {KNOWN_UNSUPPORTED[top]}",
                                    self.at(node), key=f"import-{top}"))
            return
        # other imports are checked by the run: a missing module raises ModuleNotFoundError there
        # (a static scan cannot see sys.path changes or optional imports)

    def visit_Import(self, node):
        for a in node.names:
            self._imported(a.name, node)
            if a.name == "RPi.GPIO":
                self.gpio_names.add(a.asname or "GPIO")
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        if node.module and node.level == 0:
            self._imported(node.module, node)
            if node.module == "RPi":
                for a in node.names:
                    if a.name == "GPIO":
                        self.gpio_names.add(a.asname or "GPIO")
        self.generic_visit(node)

    # -- constants (PIN = 5, LEDS = [13, 12])
    def visit_Assign(self, node):
        if self.loop_depth == 0 and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            v = self._literal(node.value)
            if v is not None:
                self.consts[node.targets[0].id] = v
        self.generic_visit(node)

    def visit_Attribute(self, node):
        # GPIO.cleanup passed to atexit.register(...), RPi.GPIO.cleanup(), from RPi import GPIO as G...
        if node.attr == "cleanup":
            v = node.value
            if (isinstance(v, ast.Name) and v.id in (self.gpio_names or {"GPIO"})) or \
                    (isinstance(v, ast.Attribute) and v.attr == "GPIO"):
                self.has_cleanup = True
        self.generic_visit(node)

    def _literal(self, node):
        try:
            return ast.literal_eval(node)
        except (ValueError, SyntaxError, TypeError):
            if isinstance(node, ast.Name):
                return self.consts.get(node.id)
            if isinstance(node, (ast.List, ast.Tuple)):
                vals = [self._literal(e) for e in node.elts]
                return vals if all(isinstance(v, int) for v in vals) else None
            return None

    def _is_gpio_attr(self, node, attr):
        return (isinstance(node, ast.Attribute) and node.attr == attr and isinstance(node.value, ast.Name)
                and node.value.id in (self.gpio_names or {"GPIO"}))

    # -- calls
    def visit_Call(self, node):
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
        is_gpio = isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and \
            f.value.id in (self.gpio_names or {"GPIO"})
        if is_gpio and name == "setmode" and node.args:
            if self._is_gpio_attr(node.args[0], "BOARD"):
                self.mode = "BOARD"
            elif self._is_gpio_attr(node.args[0], "BCM"):
                self.mode = "BCM"
        if is_gpio and name == "cleanup":
            self.has_cleanup = True
        self._check_gpiozero_pull(node, name)
        if is_gpio and name == "setup" and len(node.args) >= 2 and self._is_gpio_attr(node.args[1], "IN"):
            self._check_input_setup(node)
        if name in ("system", "call", "run", "Popen", "check_output", "check_call") and node.args:
            v = self._literal(node.args[0])
            text = " ".join(map(str, v)) if isinstance(v, (list, tuple)) else v
            if isinstance(text, str) and text.strip().startswith("sudo"):
                self.out.append(finding("info", "portability",
                                        f"runs '{text.strip()}': sudo asks for a password unless the user is "
                                        "allowed passwordless sudo (default user on the lab Pis?)", self.at(node)))
        self.generic_visit(node)

    def _check_input_setup(self, node):
        pud = [k for k in node.keywords if k.arg == "pull_up_down"]
        pud_node = node.args[2] if len(node.args) >= 3 else (pud[0].value if pud else None)
        if pud_node is not None and self._is_gpio_attr(pud_node, "PUD_DOWN"):
            for bcm in self._kit_input_pins(node.args[0]):
                self.out.append(finding(
                    "warning", "wiring",
                    f"GPIO{bcm} ({self.board.pin_label(bcm)}) uses a pull-DOWN, but the contact also pulls to "
                    f"GND: the pin reads 0 whether pressed or not. Use pull_up_down=GPIO.PUD_UP.",
                    self.at(node), key=f"pulldown{bcm}"))
            return
        if pud_node is not None and not self._is_gpio_attr(pud_node, "PUD_OFF"):
            return
        for bcm in self._kit_input_pins(node.args[0]):
            if True:
                self.out.append(finding(
                    "warning", "wiring",
                    f"GPIO{bcm} ({self.board.pin_label(bcm)}) is set up as an input without a pull resistor. "
                    f"The contact only pulls to GND, so the pin floats when released and reads random "
                    f"values. Add pull_up_down=GPIO.PUD_UP (pressed = 0).", self.at(node), key=f"float{bcm}"))

    def _kit_input_pins(self, arg, board_numbering=None):
        """BCM numbers among the literal pins in `arg` that have a contact to GND on the kit."""
        from .pinmap import BOARD_TO_BCM
        pins = self._literal(arg)
        pins = pins if isinstance(pins, list) else [pins] if isinstance(pins, int) else []
        mode = self.mode if board_numbering is None else ("BOARD" if board_numbering else "BCM")
        out = []
        for p in pins:
            bcm = BOARD_TO_BCM.get(p) if mode == "BOARD" else p
            dev = self.board.device_on_pin(bcm) if bcm is not None else None
            if dev is not None and dev.kind in ("button", "encoder"):
                out.append(bcm)
        return out

    def _check_gpiozero_pull(self, node, name):
        """Button(5, pull_up=False) on a contact to GND never reads as pressed."""
        if name not in ("Button", "DigitalInputDevice", "InputDevice", "RotaryEncoder"):
            return
        pu = [k for k in node.keywords if k.arg == "pull_up"]
        if not pu or not (isinstance(pu[0].value, ast.Constant) and pu[0].value.value is False):
            return
        for a in node.args[:2] if name == "RotaryEncoder" else node.args[:1]:
            for bcm in self._kit_input_pins(a, board_numbering=False):
                self.out.append(finding(
                    "warning", "wiring",
                    f"GPIO{bcm} ({self.board.pin_label(bcm)}) with pull_up=False gets a pull-down, but the "
                    f"contact also pulls to GND: it never reads as pressed. Leave pull_up=True.",
                    self.at(node), key=f"pulldown{bcm}"))

    # -- loops / handlers
    def visit_While(self, node):
        forever = isinstance(node.test, ast.Constant) and bool(node.test.value)
        if forever and not self._has_blocking(node):
            self.out.append(finding("info", "cpu",
                                    "'while True' loop without sleep()/wait: it may run at 100% CPU on the Pi "
                                    "(see the measured CPU use below)", self.at(node), key="busyloop-static"))
        self.loop_depth += 1
        self.generic_visit(node)
        self.loop_depth -= 1

    def _has_blocking(self, node):
        for n in ast.walk(node):
            if isinstance(n, ast.Call):
                f = n.func
                name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
                if name == "input" and isinstance(f, ast.Attribute):
                    continue                    # GPIO.input() reads a pin, it does not block
                if name in BLOCKING_CALLS:
                    return True
        return False

    def visit_ExceptHandler(self, node):
        reraises = any(isinstance(n, ast.Raise) and (n.exc is None or (
            isinstance(n.exc, ast.Name) and node.name and n.exc.id == node.name)) for n in ast.walk(node))
        if not reraises and (node.type is None or
                             (isinstance(node.type, ast.Name) and node.type.id == "BaseException")):
            self.out.append(finding("warning", "control",
                                    "bare 'except:' also catches KeyboardInterrupt: Ctrl-C may not stop the "
                                    "program, and GPIO cleanup in 'finally' may never run. "
                                    "Use 'except Exception:'.", self.at(node), key="bare-except"))
        self.generic_visit(node)

    def visit_Constant(self, node):
        v = node.value
        if not isinstance(v, str):
            return
        if "/home/pi" in v:
            self.os_note({"bullseye", "bookworm"}, "warning",
                         "path under /home/pi: Raspberry Pi OS images since April 2022 (late Bullseye and "
                         "Bookworm) have no default 'pi' user, so this path may not exist on the lab Pi. "
                         "Build paths from os.path.expanduser('~') or the script's own folder.", node, "home-pi")
        if "/boot/config.txt" in v:
            self.os_note({"bookworm"}, "warning",
                         "/boot/config.txt moved to /boot/firmware/config.txt on Bookworm (the old path is "
                         "only a stub that says so).", node, "boot-config")
        if "/boot/firmware/" in v:
            self.os_note({"bullseye"}, "warning",
                         "/boot/firmware/ is the Bookworm location; on Bullseye the boot partition is "
                         "/boot (config.txt is /boot/config.txt).", node, "boot-firmware")
        if v.startswith("/sys/class/gpio"):
            self.os_note({"bookworm"}, "error",
                         "/sys/class/gpio: on Bookworm (kernel 6.6+) the sysfs GPIO numbers start at 512, so "
                         "exporting \"17\" fails; the interface is deprecated. Use gpiozero or lgpio. "
                         "(sysfs GPIO is not emulated.)", node, "sysfs-gpio")


PY = {"bullseye": (3, 9), "bookworm": (3, 11)}


def pep701_problems(src):
    """f-strings only valid since Python 3.12 (PEP 701); ast's feature_version cannot see them.
    Returns [(line, reason)]. Needs a 3.12+ host (older hosts reject such code themselves)."""
    import io
    import tokenize
    if not hasattr(tokenize, "FSTRING_START"):
        return []
    out = []
    stack = []                                   # quote of each open f-string
    try:
        toks = list(tokenize.tokenize(io.BytesIO(src if isinstance(src, bytes) else src.encode()).readline))
    except (tokenize.TokenError, SyntaxError):
        return []
    for t in toks:
        if t.type == tokenize.FSTRING_START:
            q = t.string.lstrip("rRbBfFuU")
            if stack and q[:1] == stack[-1][:1]:
                out.append((t.start[0], "an f-string inside an f-string uses the same quotes"))
            stack.append(q)
        elif t.type == tokenize.FSTRING_END and stack:
            stack.pop()
        elif stack:
            if t.type == tokenize.STRING:
                q = t.string.lstrip("rRbBuU")
                if q[:1] == stack[-1][:1]:
                    out.append((t.start[0], "a string inside {...} uses the same quotes as the f-string"))
                if "\\" in t.string:
                    out.append((t.start[0], "a backslash inside {...} of an f-string"))
            elif t.type == tokenize.COMMENT:
                out.append((t.start[0], "a comment inside {...} of an f-string"))
    return out


def syntax_line(src, err_line):
    """Python reports version errors at the end of a construct; return the line it starts on."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return err_line
    stmts = [n for n in ast.walk(tree) if isinstance(n, ast.stmt)]
    containing = [n.lineno for n in stmts if n.lineno <= err_line <= (n.end_lineno or n.lineno)]
    if containing:
        return min(containing)                   # the outermost statement around the reported line
    before = [n for n in stmts if (n.end_lineno or n.lineno) < err_line]
    if before:                                   # reported past the construct (e.g. at end of file)
        last = max(n.end_lineno or n.lineno for n in before)
        return min(n.lineno for n in before if (n.end_lineno or n.lineno) == last)
    return err_line


def _python_version_check(src, path, board, v):
    """Syntax the Pi's Python would reject (ast feature_version: best effort)."""
    pyflag = board.os_flag("python")
    if board.os_profile in PY or pyflag:
        targets = [board.os_profile]
    else:
        targets = ["bullseye", "bookworm"]
    for os_name in targets:
        ver = tuple(int(x) for x in str(pyflag).split(".")) if pyflag else PY[os_name]
        if ver < (3, 12):
            for line, why in pep701_problems(src):
                osdesc = f"Raspberry Pi OS {os_name.title()}" if os_name in PY else "the configured Python"
                msg = (f"uses syntax that Python {ver[0]}.{ver[1]} ({osdesc}) does not have: {why} "
                       f"(allowed only since Python 3.12). The program will not even start on that Pi.")
                sev = "error" if (board.os_profile in PY or pyflag) else "portability"
                v.out.append(finding(sev, "python", msg if sev == "error" else f"[{os_name.title()}] {msg}",
                                     [os.path.abspath(path), line], key=f"py-{os_name}-{line}"))
        try:
            ast.parse(src, filename=path, feature_version=ver)
        except SyntaxError as e:
            osdesc = f"Raspberry Pi OS {os_name.title()}" if os_name in PY else "the configured Python"
            msg = (f"uses syntax that Python {ver[0]}.{ver[1]} ({osdesc}) does not "
                   f"have: {e.msg}. The program will not even start on that Pi.")
            if board.os_profile in PY or pyflag:
                v.out.append(finding("error", "python", msg,
                                     [os.path.abspath(path), syntax_line(src, e.lineno or 0)],
                                     key=f"py-{os_name}"))
            else:
                v.out.append(finding("portability", "python", f"[{os_name.title()}] {msg}",
                                     [os.path.abspath(path), syntax_line(src, e.lineno or 0)],
                                     key=f"py-{os_name}"))


def static_pass(path, board):
    try:
        with open(path, "rb") as f:
            src = f.read()                 # bytes: ast honours a BOM and '# -*- coding: ... -*-'
        tree = ast.parse(src, filename=path)
    except SyntaxError as e:
        return [finding("error", "syntax", f"SyntaxError: {e.msg}", [path, e.lineno or 0])]
    except (UnicodeDecodeError, ValueError) as e:
        return [finding("error", "syntax", f"cannot decode the source file: {e}", [path, 1])]
    except OSError as e:
        return [finding("error", "syntax", f"cannot read the program: {e}", [path, 1])]
    v = _Static(os.path.abspath(path), board)
    v.visit(tree)
    _python_version_check(src, path, board, v)
    if v.uses_rpigpio and not v.has_cleanup:
        v.out.append(finding("info", "cleanup",
                             "RPi.GPIO is used but GPIO.cleanup() is never called: outputs stay as they are "
                             "when the program ends (an LED stays lit), and the next program gets "
                             "'channel already in use' warnings.", [v.path, 1], key="no-cleanup"))
    return v.out


# ======================================================================= dynamic pass (child)
def _load_scenario(path):
    if not path:
        return None, {}
    if path.endswith(".py"):
        ns = {}
        exec(compile(open(path, encoding="utf-8").read(), path, "exec"), ns)
        return ns.get("scenario"), {}
    try:
        import tomllib
    except ImportError:
        import tomli as tomllib
    with open(path, "rb") as f:
        data = tomllib.load(f)
    return None, data


def _run_steps(steps, emu, board, t0, record):
    for i, st in enumerate(sorted(steps, key=lambda s: s.get("at", 0))):
        delay = t0 + float(st.get("at", 0)) - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        try:
            if "press" in st:
                emu.click(st["press"], float(st.get("hold", 0.1)))
            if "rotate" in st:
                emu.device(st.get("device", "encoder")).rotate(int(st["rotate"]))
            if "card" in st:
                api = emu.device(st.get("device", "rfid"))
                api.tap(st["card"]) if st.get("tap") else api.place(st["card"])
            if "remove_card" in st:
                emu.device(st.get("device", "rfid")).remove()
            if "set" in st:
                args = dict(st["set"])
                emu.device(args.pop("device")).set(**args)
            if "expect" in st:
                _expect(st["expect"], emu, board, record, st.get("at", 0))
        except Exception as e:
            record(finding("error", "scenario", f"scenario step {i + 1} (t={st.get('at', 0)}s) failed: "
                                                f"{type(e).__name__}: {e}"))


def _expect(e, emu, board, record, at):
    ok, what = True, ""
    if "pin" in e:
        level = board.read(int(e["pin"]))
        ok, what = level == int(e["level"]), f"GPIO{e['pin']} level {level}, expected {e['level']}"
    elif "led" in e:
        lit = emu.device(e.get("device", "leds"))[int(e["led"])].is_lit
        ok, what = lit == bool(e.get("lit", True)), f"LED{e['led']} lit={lit}, expected {e.get('lit', True)}"
    elif "output" in e:
        out = "\n".join(l["msg"] for l in board.log_lines if l["source"] == "stdout")
        ok, what = e["output"] in out, f"program output should contain {e['output']!r}"
    elif "device" in e:
        val = getattr(emu.device(e["device"]), e["attr"])
        ok, what = val == e["value"], f"{e['device']}.{e['attr']} = {val!r}, expected {e['value']!r}"
    record(finding("info" if ok else "error", "scenario",
                   f"expectation at t={at}s {'met' if ok else 'FAILED'}: {what}", key=f"expect{at}{what}"))


def child_main(spec_path):
    import signal
    import threading
    import warnings

    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    from .devloop import ensure_ctrl_c
    ensure_ctrl_c()
    from . import config
    from .board import Board, set_board
    from .control import emulator as emu
    from .runner import run_program

    cfg = config.load(spec["config"], spec["overrides"])
    # a check is a dry run: work on a copy of the RFID card wallet
    import shutil
    wallet = cfg["rfid"].get("wallet_path")
    copy = os.path.join(os.path.dirname(spec["result"]), "cards.json")
    if wallet and os.path.exists(wallet):
        shutil.copyfile(wallet, copy)
    cfg["rfid"]["wallet_path"] = copy
    board = Board(cfg)
    set_board(board)
    script = os.path.abspath(spec["script"])
    board.user_root = os.path.dirname(script)
    extra = []
    record = extra.append

    orig_show = warnings.showwarning

    def showwarning(message, category, filename, lineno, file=None, line=None):
        fn = os.path.abspath(filename)
        if board.is_user_file(fn):
            record(finding("warning", "library-warning", f"{category.__name__}: {message}", [fn, lineno],
                           key=f"w-{message}"))
        orig_show(message, category, filename, lineno, file, line)

    warnings.showwarning = showwarning
    threading.excepthook = lambda a: (board.program_error(a.exc_value, a.exc_traceback,
                                                          f"in thread {a.thread.name}"),
                                      sys.__excepthook__(a.exc_type, a.exc_value, a.exc_traceback))

    scen_func, scen = _load_scenario(spec.get("scenario"))
    timeout = float(spec.get("timeout") or scen.get("timeout") or 5.0)
    result = {"timeout": timeout}
    done = threading.Event()

    def write_and_exit_if_stuck():
        if not done.wait(timeout + 3.0):
            record(finding("error", "control",
                           "the program did not stop within 3 s of Ctrl-C (KeyboardInterrupt is caught "
                           "and ignored, or it is stuck in a blocking call): on the Pi it can only be "
                           "killed, and its GPIO cleanup never runs."))
            result.update(exit_code=None, stopped="killed")
            _finish(board, extra, result, spec, t0)
            os._exit(3)

    def stopper():
        if not done.wait(timeout):
            board.stop_requested = True
            if hasattr(signal, "pthread_kill"):
                signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
            else:
                signal.raise_signal(signal.SIGINT)

    t0 = time.monotonic()
    threading.Thread(target=stopper, daemon=True).start()
    threading.Thread(target=write_and_exit_if_stuck, daemon=True).start()
    if scen_func or scen.get("step"):
        def drive():
            try:
                if scen_func:
                    def expect(cond, message="expectation failed"):
                        record(finding("info" if cond else "error", "scenario",
                                       ("expectation met: " if cond else "expectation FAILED: ") + message,
                                       key=message))
                    scen_func(emu, expect)
                else:
                    _run_steps(scen.get("step", []), emu, board, t0, record)
            except Exception as e:
                record(finding("error", "scenario", f"scenario raised {type(e).__name__}: {e}"))
        threading.Thread(target=drive, name="scenario", daemon=True).start()

    result["cpu0"] = time.process_time()
    code = run_program(board, script, spec.get("args", []))
    done.set()
    stuck = [t for t in threading.enumerate()
             if t is not threading.main_thread() and t.is_alive() and not t.daemon]
    if stuck:
        record(finding("error", "control",
                       f"the program does not exit: thread(s) {', '.join(t.name for t in stuck)} still "
                       f"running (not daemon). On the Pi it hangs until killed; use daemon=True or join/stop "
                       f"them before the end."))
        result.update(exit_code=code, stopped="hung")
        _finish(board, extra, result, spec, t0)
        sys.stdout.flush()
        os._exit(0)
    result.update(exit_code=code, stopped="ctrl-c" if getattr(board, "stop_requested", False) else "exit")
    _finish(board, extra, result, spec, t0)


def _finish(board, extra, result, spec, t0):
    result["duration"] = time.monotonic() - t0
    result["cpu"] = (time.process_time() - result.pop("cpu0", time.process_time())) / max(1e-6, result["duration"])
    findings = list(board.findings) + extra
    # what the program leaves behind
    for ln in board.lines[:28]:
        load = board.device_on_pin(ln.num)
        if load is None or load.kind not in ("led_module", "buzzer"):
            continue                     # control lines (D/C, reset, CS) are not loads left on
        if load.kind == "buzzer":
            on = ln.direction == "out" and (load._active(ln.read()) or bool(ln.pwm))
        else:
            on = ln.direction == "out" and (ln.out_value or ln.pwm)
        if on and ln.owner in ("RPi.GPIO", "gpiozero", "lgpio", "digitalio"):
            findings.append(finding("info", "cleanup",
                                    f"GPIO{ln.num} ({board.pin_label(ln.num)}) is still switched on when the "
                                    f"program ends: the load stays on (no cleanup / off())",
                                    key=f"left{ln.num}"))
    cpu = result.get("cpu")
    if cpu is not None and cpu > 0.8 and result.get("duration", 0) > 1.0:
        findings.append(finding("warning", "cpu",
                                f"the program used {cpu * 100:.0f}% of a CPU core: a busy loop without "
                                f"sleep(). On the Pi this makes everything else slow and the board hot; "
                                f"add time.sleep() or use events/callbacks. (The loop can also be inside a "
                                f"library call that polls, e.g. SimpleMFRC522.read().)", key="busyloop"))
    result["findings"] = findings
    result["log"] = [l["msg"] for l in board.log_lines if l["source"] in ("stdout", "stderr")][-30:]
    with open(spec["result"], "w", encoding="utf-8") as f:
        json.dump(result, f)


# ======================================================================= parent
def check(script, args=(), config_path=None, overrides=(), scenario=None, timeout=None):
    """Run both passes; returns the report dict."""
    from . import config
    from .board import Board
    cfg = config.load(config_path, list(overrides))
    board = Board(cfg)
    try:
        static = static_pass(script, board)
    finally:
        board.close()
    report = {"script": os.path.abspath(script), "profile": cfg["os"]["profile"], "static": static}
    if any(f["severity"] == "error" and f["category"] in ("syntax", "python") for f in static):
        report.update(findings=static, dynamic=None)
        return report
    with tempfile.TemporaryDirectory(prefix="rpi-emu-check-") as tmp:
        spec = {"script": script, "args": list(args), "config": config_path, "overrides": list(overrides),
                "scenario": scenario, "timeout": timeout, "result": os.path.join(tmp, "result.json")}
        spec_path = os.path.join(tmp, "spec.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        limit = float(timeout or 5.0) + 20.0
        if scenario and scenario.endswith(".toml"):
            _, data = _load_scenario(scenario)
            limit = float(timeout or data.get("timeout", 5.0)) + 20.0
        try:
            p = subprocess.run([sys.executable, "-m", "rpi_lab_emu.checker", "--child", spec_path],
                               capture_output=True, text=True, timeout=limit, env=env,
                               cwd=os.getcwd())
            stderr = p.stderr
        except subprocess.TimeoutExpired:
            stderr = ""
        try:
            with open(spec["result"], encoding="utf-8") as f:
                dyn = json.load(f)
        except (OSError, ValueError):
            dyn = {"findings": [finding("error", "control", "the checker could not complete the run "
                                                             "(the program hung or crashed the interpreter)")],
                   "exit_code": None, "stopped": "killed", "log": []}
        dyn["stderr_tail"] = stderr.strip().splitlines()[-15:]
    report["dynamic"] = dyn
    for f in dyn["findings"]:
        if f.get("key") == "ModuleNotFoundError":
            f["message"] += (" - install it here to test; it must also be installed on the Pi "
                             "(pip / apt), or it is a Pi-only library the emulator does not provide.")
    busy = [f for f in dyn["findings"] if f.get("key") == "busyloop"]
    loops = [f for f in static if f.get("key") == "busyloop-static"]
    cpu = dyn.get("cpu")
    if not busy and loops and cpu is not None and cpu > 0.3 and dyn.get("duration", 0) > 1.0:
        # on a loaded machine a busy loop gets only part of a core: with a 'while True' loop
        # without sleep in the source, a third of a core is enough evidence
        busy = [finding("warning", "cpu",
                        f"the program used {cpu * 100:.0f}% of a CPU core on this (loaded) machine, in a loop "
                        f"without sleep(): a busy loop. On the Pi it takes a whole core; add time.sleep() "
                        f"or use events/callbacks.", key="busyloop")]
        dyn["findings"].extend(busy)
    if busy and loops:                      # measured high CPU: point at the loop(s) without sleep
        busy[0]["where"] = loops[0]["where"]
        static = [f for f in static if f.get("key") != "busyloop-static"]
    report["findings"] = _merge(static + dyn["findings"])
    return report


def _merge(findings):
    """Drop duplicates; a static finding and a run-time one with the same key and line are one."""
    seen, out = set(), []
    for f in findings:
        where = tuple(f["where"]) if f.get("where") else None
        k1 = (f["severity"], f["message"], where)
        k2 = (f.get("key"), where)
        if k1 in seen or (f.get("key") and k2 in seen):
            continue
        seen.update({k1, k2})
        out.append(f)
    out.sort(key=lambda f: (SEVERITY_ORDER.index(f["severity"]) if f["severity"] in SEVERITY_ORDER else 9,
                            f["where"] or ["", 0]))
    return out


TITLES = {"error": "ERRORS - will fail or misbehave",
          "warning": "WARNINGS - likely bugs",
          "portability": "PORTABILITY - works here, differs on the real Pi / Raspberry Pi OS",
          "info": "NOTES"}


def _rel(path):
    try:
        rel = os.path.relpath(path)
    except ValueError:                      # Windows: another drive
        return path
    return path if rel.startswith("..") else rel


def format_report(r, verbose=False):
    lines = []
    rel = _rel(r["script"])
    d = r.get("dynamic") or {}
    run = ""
    if d:
        how = {"ctrl-c": "stopped with Ctrl-C after the timeout", "exit": f"exited with code {d.get('exit_code')}",
               "killed": "had to be killed", "hung": "main code ended but threads kept it running"
               }.get(d.get("stopped"), "")
        run = f", ran {d.get('duration', 0):.1f} s, {how}"
        if d.get("cpu") is not None and d.get("duration", 0) >= 1.0:
            run += f", CPU {d['cpu'] * 100:.0f}%"
    lines.append(f"rpi-emu check {rel}  (profile: {r['profile']}{run})")
    # info-level "portability" notes from the board are reported in their own section
    groups = {k: [] for k in SEVERITY_ORDER}
    for f in r["findings"]:
        sev = "portability" if f.get("category") == "portability" and f["severity"] == "info" else f["severity"]
        groups.setdefault(sev, []).append(f)
    for sev in SEVERITY_ORDER:
        items = groups.get(sev, [])
        if not items:
            continue
        lines.append("")
        lines.append(f"{TITLES[sev]} ({len(items)})")
        for f in items:
            loc = ""
            if f.get("where"):
                loc = f"{_rel(f['where'][0])}:{f['where'][1]}  "
            lines.append(f"  {loc}{f['message']}")
    if d and d.get("log") and verbose:
        lines += ["", "Program output (last lines):"] + ["  " + l for l in d["log"][-15:]]
    errors = len(groups.get("error", []))
    lines.append("")
    lines.append("Result: " + ("FAIL" if errors else "PASS") +
                 f" - {errors} error(s), {len(groups.get('warning', []))} warning(s), "
                 f"{len(groups.get('portability', []))} portability note(s)")
    return "\n".join(lines)


def _map(path, map_path):
    """Rewrite a path reported inside a container (/work/x.py) to the host path."""
    if map_path and path:
        src, _, dst = map_path.partition("=")
        if path == src or path.startswith(src.rstrip("/") + "/"):
            return dst.rstrip("/\\") + path[len(src.rstrip("/")):]
    return path


def format_gcc(report, map_path=None):
    """One line per finding: file:line:col: error|warning|info: message (VS Code, editors, CI)."""
    lines = []
    for f in report["findings"]:
        sev = f["severity"]
        sev = {"portability": "warning"}.get(sev, sev)
        if f.get("category") == "portability" and f["severity"] == "info":
            sev = "warning"
            msg = "[portability] " + f["message"]
        else:
            msg = f["message"]
        where = f.get("where") or [report["script"], 1]
        lines.append(f"{_map(where[0], map_path)}:{max(1, where[1] or 1)}:1: {sev}: {msg.replace(chr(10), ' ')}")
    return "\n".join(lines)


def exit_code(report, strict=False):
    sev = {f["severity"] if not (f.get("category") == "portability" and f["severity"] == "info")
           else "portability" for f in report["findings"]}
    if "error" in sev:
        return 1
    if strict and (sev & {"warning", "portability"}):
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        child_main(sys.argv[2])
