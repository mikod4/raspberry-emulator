"""Runs a student program inside the emulator with `python script.py` semantics."""
import os
import runpy
import sys
import threading
import traceback


class _Tee:
    """Mirror stdout/stderr into the GUI console while the terminal still gets everything."""

    def __init__(self, stream, board, source):
        self._s, self._b, self._src = stream, board, source
        self._buf = ""
        self._lock = threading.Lock()

    def write(self, text):
        n = self._s.write(text)
        with self._lock:
            self._buf += text
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                self._b.log(line, "info" if self._src == "stdout" else "error", self._src)
        return n

    def flush(self):
        self._s.flush()

    def __getattr__(self, name):
        return getattr(self._s, name)


def run_program(board, target, args, module=False):
    """Returns the exit code the program would have had."""
    from .runtime import activate
    if module:
        sys.argv = [target] + list(args)
        home = os.getcwd()
    else:
        path = os.path.abspath(target)
        sys.argv = [target] + list(args)
        home = os.path.dirname(path)
    if home in sys.path:
        sys.path.remove(home)
    sys.path.insert(0, home)
    board.user_root = os.getcwd() if module else os.path.dirname(path)
    activate(board, position=1)
    sys.stdout = _Tee(sys.__stdout__, board, "stdout")
    sys.stderr = _Tee(sys.__stderr__, board, "stderr")
    board.log(f"Running {target} {' '.join(args)}".strip(), "info", "emu")
    code = 0
    pyver = board.os_flag("python")
    if pyver and not module:
        # the Pi's Python would reject newer syntax before running anything
        import ast
        with open(path, "rb") as f:
            src = f.read()
        ver = tuple(int(x) for x in str(pyver).split("."))
        try:
            ast.parse(src, filename=path, feature_version=ver)
            if ver < (3, 12):
                from .checker import pep701_problems
                bad = pep701_problems(src)
                if bad:
                    err = SyntaxError(f"f-string: {bad[0][1]} (only allowed since Python 3.12)")
                    err.lineno = bad[0][0]
                    raise err
        except (UnicodeDecodeError, ValueError):
            pass                            # Python itself reports these when it runs the file
        except SyntaxError as e:
            from .checker import syntax_line
            line = syntax_line(src, e.lineno or 0) if "f-string:" not in str(e.msg) else e.lineno
            msg = f"{e.msg} (Python {pyver} on Raspberry Pi OS {board.os_profile.title()})"
            print(f'  File "{path}", line {line}\nSyntaxError: {msg}', file=sys.stderr)
            board.program_error(SyntaxError(msg), None)
            board.findings[-1]["where"] = [path, line]
            board.log("Program finished with exit code 1", "warning", "emu")
            return 1
    try:
        if module:
            runpy.run_module(target, run_name="__main__", alter_sys=True)
        else:
            runpy.run_path(path, run_name="__main__")
    except SystemExit as e:
        if e.code is None:
            code = 0
        elif isinstance(e.code, int):
            code = e.code
        else:
            print(e.code, file=sys.stderr)
            code = 1
    except KeyboardInterrupt as e:
        traceback.print_exc()
        code = 130
        board.program_interrupted = True
        if not getattr(board, "stop_requested", False):
            board.program_error(e, e.__traceback__)
    except BaseException as e:
        traceback.print_exc()
        code = 1
        board.program_error(e, e.__traceback__)
    finally:
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
    # on the Pi the interpreter now runs atexit handlers (e.g. atexit.register(GPIO.cleanup))
    import atexit
    try:
        atexit._run_exitfuncs()
    except BaseException:
        traceback.print_exc()
    board.log(f"Program finished with exit code {code}", "info" if code == 0 else "warning", "emu")
    return code
