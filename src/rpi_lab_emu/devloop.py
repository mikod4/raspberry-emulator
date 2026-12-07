"""Edit-save-run loop: `rpi-emu run --watch`.

The emulator (and its GUI) stays up; the program is restarted whenever a .py file in its
folder changes, as if it were started again on the Pi: the Python side starts fresh
(modules re-imported, RPi.GPIO / gpiozero / lgpio state forgotten) while the hardware keeps
its state (an LED left on stays on, the OLED keeps its picture), exactly like re-running a
program on the real kit. Before every start the static checks run and their findings are
printed in the `file:line:col: severity: message` format VS Code understands.
"""
import os
import signal
import sys
import threading
import time

from . import runner


def _py_files(root):
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("__pycache__", "venv", ".venv")]
        for f in filenames:
            if f.endswith(".py"):
                p = os.path.join(dirpath, f)
                try:
                    out[p] = os.stat(p).st_mtime_ns
                except OSError:
                    pass
        if dirpath.count(os.sep) - root.count(os.sep) >= 3:
            dirnames[:] = []
    return out


def _interrupt_main():
    if hasattr(signal, "pthread_kill"):
        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
    else:
        signal.raise_signal(signal.SIGINT)


def forget_program(board, keep_modules):
    """Make the next run look like a new Python process on the Pi."""
    # stop library threads/listeners that belong to the previous run
    for name in ("RPi.GPIO", "lgpio"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "_emu_reset"):
            try:
                mod._emu_reset()
            except Exception:
                pass
    try:
        from gpiozero.devices import Device
        if Device.pin_factory is not None and not hasattr(Device.pin_factory, "reset"):
            # gpiozero's own factories: drop them without cleanup (a new process would not clean up)
            Device.pin_factory = None
        elif Device.pin_factory is not None:
            Device.pin_factory.reset()
    except Exception:
        pass
    # modules imported by the program (its own files, the shims and pure-Python libraries) are
    # forgotten; packages with compiled extensions (numpy, PIL...) cannot be re-imported safely
    compiled = set()
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None) or ""
        if f.endswith((".so", ".pyd")):
            compiled.add(name.split(".")[0])
    for name in list(sys.modules):
        if name == "rpi_lab_emu.gpiozero_factory":
            del sys.modules[name]          # built on gpiozero's classes: reload it with gpiozero
            continue
        if name in keep_modules or name.split(".")[0] in compiled or name.startswith("rpi_lab_emu"):
            continue
        del sys.modules[name]
    # the previous process's PWM threads are gone: the pins freeze at their current level
    with board.lock:
        for ln in board.lines:
            if ln.pwm and ln.direction == "out":
                ln.out_value = ln.read()
                ln.pwm = None
                ln._update()
    # run-time warnings should be reported again for the new run
    board._warned.clear()
    board.findings.clear()
    keep = getattr(board, "kit_listeners", set())
    for ln in board.lines:
        ln.listeners[:] = [fn for fn in ln.listeners if (ln.num, id(fn)) in keep]
    board.stop_requested = False


def static_report(board, script, map_path=None):
    """Static findings in gcc format (shown in VS Code's Problems panel by the task's matcher)."""
    from .checker import format_gcc, static_pass
    findings = static_pass(script, board)
    text = format_gcc({"script": os.path.abspath(script), "findings": findings}, map_path)
    if text:
        print(text, file=sys.__stderr__, flush=True)
    return findings


def ensure_ctrl_c():
    """Restarts are delivered as Ctrl-C (KeyboardInterrupt). A process started in the
    background by a non-interactive shell, nohup or some CI runners has SIGINT ignored."""
    if signal.getsignal(signal.SIGINT) in (signal.SIG_IGN, None):
        signal.signal(signal.SIGINT, signal.default_int_handler)


def watch(board, script, args, map_path=None, should_stop=lambda: False):
    """Run `script`, restart it on changes; returns the last exit code."""
    ensure_ctrl_c()
    root = os.path.dirname(os.path.abspath(script))
    keep = set(sys.modules)
    state = {"restart": False, "running": False}
    snapshot = _py_files(root)

    def watcher():
        nonlocal snapshot
        while True:
            time.sleep(0.4)
            now = _py_files(root)
            if now != snapshot:
                time.sleep(0.15)               # let the editor finish writing
                snapshot = _py_files(root)
                state["restart"] = True
                if state["running"]:
                    board.stop_requested = True
                    _interrupt_main()

    threading.Thread(target=watcher, name="rpi-emu-watch", daemon=True).start()
    code = 0
    first = True
    while True:
        print(f"[rpi-emu] {'Starting' if first else 'Restarting'} {os.path.basename(script)}",
              file=sys.__stderr__, flush=True)
        board.log(f"{'Starting' if first else 'File changed - restarting'} {os.path.basename(script)}", "info")
        first = False
        state["restart"] = False
        static_report(board, script, map_path)
        print("[rpi-emu] program running", file=sys.__stderr__, flush=True)
        state["running"] = True
        try:
            code = runner.run_program(board, script, args)
        finally:
            state["running"] = False
        if should_stop():
            return code
        if not state["restart"]:
            print("[rpi-emu] program ended - waiting for changes (Ctrl-C to quit)", file=sys.__stderr__, flush=True)
            try:
                while not state["restart"] and not should_stop():
                    time.sleep(0.2)
            except KeyboardInterrupt:
                return code
            if should_stop():
                return code
        forget_program(board, keep)
