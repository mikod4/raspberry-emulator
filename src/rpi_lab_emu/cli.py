"""`rpi-emu` command line interface."""
import argparse
import os
import sys
import time
import webbrowser

from . import __version__


def i2cdetect_table(board):
    lines = ["     0  1  2  3  4  5  6  7  8  9  a  b  c  d  e  f"]
    for row in range(0, 128, 16):
        cells = []
        for addr in range(row, row + 16):
            if addr < 0x03 or addr > 0x77:
                cells.append("   ")
                continue
            try:
                board.i2c_transfer(addr, [("r", 1)])
                cells.append(" %02x" % addr)
            except OSError:
                cells.append(" --")
        lines.append("%02x:" % row + "".join(cells))
    return "\n".join(lines)


def _build_board(args):
    from . import config
    from .board import Board, set_board
    cfg = config.load(args.config, args.set)
    b = Board(cfg)
    set_board(b)
    return b


OS_CHOICES = ["lenient", "bullseye", "bookworm"]


def _start_gui(board, args):
    from .server.app import start_server
    host = board.config["gui"]["host"] if args.host is None else args.host
    port = board.config["gui"]["port"] if args.port is None else args.port
    url = start_server(board, host, port)
    from .config import OS_NAMES
    if host in ("0.0.0.0", "") and os.path.exists("/.dockerenv"):
        # inside a container we cannot know which host port `docker run -p` mapped
        print(f"[rpi-emu] GUI listening on port {url.rsplit(':', 1)[1].rstrip('/')} inside the container: open "
              f"http://localhost:<host port>/ using the host port from your -p option "
              f"(e.g. -p 127.0.0.1:8766:8765 -> http://localhost:8766/)  (OS: {OS_NAMES[board.os_profile]})",
              file=sys.__stderr__)
    else:
        print(f"[rpi-emu] GUI: {url}  (OS: {OS_NAMES[board.os_profile]})", file=sys.__stderr__)
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    return url


_terminating = False


def _install_sigterm():
    """SIGTERM (e.g. `docker stop`) interrupts the program like Ctrl-C, then quits."""
    import signal

    def handler(signum, frame):
        global _terminating
        if _terminating:
            raise SystemExit(143)
        _terminating = True
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, handler)
    except (ValueError, OSError):
        pass


def _hold(board):
    print("[rpi-emu] Program finished - the GUI shows the final hardware state. Press Ctrl-C to quit.",
          file=sys.__stderr__)
    try:
        while not _terminating:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


def main(argv=None):
    from .config import ConfigError
    try:
        return _main(argv)
    except ConfigError as e:
        print(f"rpi-emu: configuration error: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        if "kit." in str(e) or "device kind" in str(e) or "duplicate device" in str(e):
            print(f"rpi-emu: configuration error: {e}", file=sys.stderr)
            return 2
        raise


def _main(argv=None):
    p = argparse.ArgumentParser(prog="rpi-emu", description="Raspberry Pi 4 IoT lab kit emulator")
    p.add_argument("--version", action="version", version=f"rpi-lab-emulator {__version__}")
    p.add_argument("--config", help="path to config.toml")
    p.add_argument("--set", action="append", metavar="KEY=VALUE", help="override a config value, e.g. bme280.address=0x77")
    p.add_argument("--host", default=None, help="GUI host (default 127.0.0.1, use 0.0.0.0 in a container)")
    p.add_argument("--port", type=int, default=None, help="GUI port (default 8765)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.add_argument("--no-gui", action="store_true", help="run without the GUI server")
    p.add_argument("--os", "--profile", dest="profile", choices=OS_CHOICES,
                   help="Raspberry Pi OS to behave like: bullseye, bookworm, or lenient (default: "
                        "nothing OS-specific fails, differences are reported as notes)")
    p.add_argument("--sudo", action="store_true", help="behave as if the program runs as root (sudo)")
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="run a student program on the emulated kit")
    r.add_argument("-m", dest="module", help="run a module as a script")
    r.add_argument("--os", "--profile", dest="sub_profile", choices=OS_CHOICES,
                   help="Raspberry Pi OS to behave like (bullseye | bookworm | lenient)")
    r.add_argument("--sudo", dest="sub_sudo", action="store_true", help="as if started with sudo")
    r.add_argument("--exit-on-finish", action="store_true", help="quit when the program ends")
    r.add_argument("--watch", action="store_true",
                   help="restart the program whenever a .py file in its folder is saved (the GUI stays open)")
    r.add_argument("--map-path", metavar="FROM=TO",
                   help="report paths under FROM as TO (e.g. /work=/home/me/lab for Docker + VS Code)")
    r.add_argument("script", nargs="?")
    r.add_argument("args", nargs=argparse.REMAINDER)
    sub.add_parser("repl", help="Python REPL with the emulator active")
    g = sub.add_parser("gui", help="only the GUI and the device simulation")
    g.add_argument("--os", "--profile", dest="sub_profile", choices=OS_CHOICES)
    g.add_argument("--sudo", dest="sub_sudo", action="store_true", help="as if started with sudo")
    d = sub.add_parser("i2cdetect", help="print the i2cdetect table")
    d.add_argument("-y", action="store_true")
    d.add_argument("bus", nargs="?", default="1")
    sub.add_parser("pinout", help="print the 40-pin header with kit labels")
    v = sub.add_parser("vscode", help="set up a folder for VS Code (tasks, debugger, completion)")
    v.add_argument("folder", nargs="?", default=".")
    v.add_argument("--os", dest="sub_profile", choices=OS_CHOICES, default=None,
                   help="OS the tasks check and run against (default lenient: everything runs, OS "
                        "differences are listed as warnings)")
    v.add_argument("--sudo", dest="sub_sudo", action="store_true",
                   help="run as if with sudo (needed for rpi_ws281x / neopixel under --os bullseye|bookworm)")
    v.add_argument("--docker", action="store_true", help="tasks use the rpi-lab-emulator Docker image")
    v.add_argument("--image", default="rpi-lab-emulator", help="Docker image name (with --docker)")
    v.add_argument("--force", action="store_true", help="overwrite existing .vscode files")
    c = sub.add_parser("check", help="find problems in a program before it goes to the real Pi",
                       description="Static checks plus a headless run on the emulated kit. "
                                   "Exit code 1 when errors are found.")
    c.add_argument("--scenario", help="scenario file (.toml steps or .py with scenario(emulator, expect))")
    c.add_argument("--timeout", type=float, help="seconds to run before Ctrl-C (default 5)")
    c.add_argument("--os", "--profile", dest="sub_profile", choices=OS_CHOICES,
                   help="Raspberry Pi OS to check against (bullseye | bookworm | lenient)")
    c.add_argument("--sudo", dest="sub_sudo", action="store_true", help="as if started with sudo")
    c.add_argument("--strict", action="store_true", help="also fail on warnings and portability notes")
    c.add_argument("--json", action="store_true", help="print the report as JSON (same as --format json)")
    c.add_argument("--format", choices=["text", "json", "gcc"], default="text",
                   help="gcc = file:line:col: severity: message, one per line (VS Code / editors / CI)")
    c.add_argument("--map-path", metavar="FROM=TO", help="report paths under FROM as TO (Docker + VS Code)")
    c.add_argument("-v", "--verbose", action="store_true", help="show the program's output")
    c.add_argument("script")
    c.add_argument("args", nargs=argparse.REMAINDER)
    args = p.parse_args(argv)
    args.set = list(args.set or [])
    profile = getattr(args, "sub_profile", None) or args.profile
    if profile:
        args.set.append(f'os.profile="{profile}"')
    if args.sudo or getattr(args, "sub_sudo", False):
        args.set.append("os.root=true")

    if args.cmd == "vscode":
        from .vscode import generate
        port = args.port or 8765
        written, skipped = generate(args.folder, args.sub_profile or args.profile or "lenient",
                                    args.docker, args.image, port, args.force,
                                    sudo=bool(args.sudo or getattr(args, "sub_sudo", False)))
        for f in written:
            print(f"wrote   {f}")
        for f in skipped:
            print(f"kept    {f} (exists; --force to overwrite)")
        print(f"Open the folder in VS Code, open a program, press Cmd/Ctrl+Shift+B: it is checked, then runs "
              f"on the emulator and restarts on every save. GUI: http://localhost:{port}/  F5 = debugger.")
        return 0

    if args.cmd == "check" and not os.path.isfile(args.script):
        print(f"rpi-emu check: can't open file {os.path.abspath(args.script)!r}: No such file", file=sys.stderr)
        return 2
    if args.cmd == "check":
        from .checker import check, exit_code, format_report
        import json
        report = check(args.script, args.args, args.config, args.set, args.scenario, args.timeout)
        fmt = "json" if args.json else args.format
        if fmt == "json":
            print(json.dumps(report, indent=2))
        elif fmt == "gcc":
            from .checker import format_gcc
            out = format_gcc(report, args.map_path)
            if out:
                print(out)
            n = sum(1 for f in report["findings"] if f["severity"] == "error")
            print(f"[rpi-emu] check: {'FAIL' if n else 'PASS'} ({n} error(s))", file=sys.stderr)
        else:
            print(format_report(report, verbose=args.verbose))
        return exit_code(report, args.strict)
    if args.cmd == "pinout":
        from .pinmap import pinout_text
        board = _build_board(args)
        print(pinout_text(board.pin_label))
        return 0
    if args.cmd == "i2cdetect":
        board = _build_board(args)
        if args.bus != "1" or not board.interface_enabled("i2c"):
            print(f"Error: Could not open file `/dev/i2c-{args.bus}' or `/dev/i2c/{args.bus}': "
                  "No such file or directory", file=sys.stderr)
            return 1
        print(i2cdetect_table(board))
        return 0
    if args.cmd is None:
        p.print_help()
        return 0

    board = _build_board(args)
    _install_sigterm()
    if not args.no_gui:
        _start_gui(board, args)
    if args.cmd == "gui":
        _hold(board)
        return 0
    if args.cmd == "repl":
        import code
        from .runtime import activate
        activate(board)
        from .control import emulator
        code.interact(banner="rpi-emu REPL - the emulated kit is active (`emulator` controls it)",
                      local={"emulator": emulator})
        return 0
    # run
    if not args.script and not args.module:
        p.error("run: give a script path or -m module")
    from .runner import run_program
    if not args.module and not os.path.isfile(args.script):
        # as `python missing.py` does
        print(f"{sys.executable}: can't open file {os.path.abspath(args.script)!r}: "
              f"[Errno 2] No such file or directory", file=sys.stderr)
        return 2
    if args.watch:
        if args.module:
            p.error("run: --watch needs a script path, not -m")
        from .devloop import watch
        code = watch(board, args.script, args.args, args.map_path, should_stop=lambda: _terminating)
        return code
    if args.module:
        extra = ([args.script] if args.script else []) + list(args.args)
        code = run_program(board, args.module, extra, module=True)
    else:
        code = run_program(board, args.script, args.args)
    if not args.no_gui and not args.exit_on_finish and not _terminating:
        _hold(board)
    return code


if __name__ == "__main__":
    sys.exit(main())
