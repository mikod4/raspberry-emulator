"""Path redirection layer: only the exact virtual prefixes are intercepted."""
import builtins
import errno
import io
import os
import posixpath
import re
import stat as stat_mod
import subprocess
import time

from .sysfs import MISSING, Dir, File, VirtualFS

_vfs = None
_orig = {}


def _norm(path):
    if isinstance(path, int):
        return None
    try:
        p = os.fspath(path)
    except TypeError:
        return None
    if isinstance(p, bytes):
        p = p.decode("utf-8", "ignore")
    if not p:
        return None
    p = p.replace("\\", "/")
    if len(p) >= 2 and p[1] == ":":
        p = p[2:]
    if not p.startswith("/"):
        return None
    p = posixpath.normpath(p)
    if p.startswith("//"):
        p = p[1:]
    # fast reject: everything else passes through untouched
    if not (p.startswith("/sys") or p.startswith("/proc") or p.startswith("/dev/spidev")
            or p.startswith("/dev/i2c-")):
        return None
    return p


def _node(path):
    p = _norm(path)
    if p is None or _vfs is None:
        return None, None
    return _vfs.lookup(p), p


def _enoent(p):
    return FileNotFoundError(errno.ENOENT, "No such file or directory", p)


class _VText(io.StringIO):
    def __init__(self, initial, writer, name):
        super().__init__(initial)
        self._writer, self.name = writer, name

    def close(self):
        if self._writer is not None and not self.closed:
            self._writer(self.getvalue())
            self._writer = None
        super().close()


class _VBytes(io.BytesIO):
    def __init__(self, initial, writer, name):
        super().__init__(initial)
        self._writer, self.name = writer, name

    def close(self):
        if self._writer is not None and not self.closed:
            self._writer(self.getvalue().decode())
            self._writer = None
        super().close()


def _vopen(node, p, mode):
    if isinstance(node, Dir):
        raise IsADirectoryError(errno.EISDIR, "Is a directory", p)
    writing = any(c in mode for c in "wa+x")
    if writing and node.write is None:
        raise PermissionError(errno.EACCES, "Permission denied", p)
    if writing:
        return (_VBytes(b"", node.write, p) if "b" in mode else _VText("", node.write, p))
    data = node.read() if node.read else ""
    if "b" in mode:
        return _VBytes(data if isinstance(data, bytes) else data.encode(), None, p)
    return _VText(data if isinstance(data, str) else data.decode("latin-1"), None, p)


def _open(file, mode="r", *args, **kwargs):
    node, p = _node(file)
    if node is None:
        return _orig["open"](file, mode, *args, **kwargs)
    if node is MISSING:
        if any(c in mode for c in "wax"):
            raise PermissionError(errno.EACCES, "Permission denied", p)
        raise _enoent(p)
    return _vopen(node, p, mode)


def _virtual_dev_entries():
    out = []
    for name in ("spidev0.0", "spidev0.1", "spidev1.0", "spidev1.1", "spidev1.2", "i2c-1"):
        if _vfs is not None and _vfs.lookup("/dev/" + name) not in (None, MISSING):
            out.append(name)
    return out


def _is_dev(path):
    try:
        p = os.fspath(path)
    except TypeError:
        return False
    if isinstance(p, bytes):
        p = p.decode("utf-8", "ignore")
    return posixpath.normpath(p.replace("\\", "/")) == "/dev"


def _listdir(path="."):
    if _is_dev(path):
        try:
            real = _orig["listdir"](path)
        except OSError:
            real = []
        return real + [n for n in _virtual_dev_entries() if n not in real]
    node, p = _node(path)
    if node is None:
        return _orig["listdir"](path)
    if node is MISSING:
        raise _enoent(p)
    if not isinstance(node, Dir):
        raise NotADirectoryError(errno.ENOTDIR, "Not a directory", p)
    return list(node.entries)


def _fake_stat(node):
    now = time.time()
    if isinstance(node, Dir):
        mode, size = stat_mod.S_IFDIR | 0o755, 0
    else:
        mode, size = stat_mod.S_IFREG | (0o644 if node.write else 0o444), 4096
    return os.stat_result((mode, 0, 0, 1, 0, 0, size, int(now), int(now), int(now)))


def _stat(path, *args, **kwargs):
    node, p = _node(path)
    if node is None:
        return _orig["stat"](path, *args, **kwargs)
    if node is MISSING:
        raise _enoent(p)
    return _fake_stat(node)


def _lstat(path, *args, **kwargs):
    node, p = _node(path)
    if node is None:
        return _orig["lstat"](path, *args, **kwargs)
    if node is MISSING:
        raise _enoent(p)
    return _fake_stat(node)


def _exists(path):
    node, _ = _node(path)
    if node is None:
        return _orig["exists"](path)
    return node is not MISSING


def _lexists(path):
    node, _ = _node(path)
    if node is None:
        return _orig["lexists"](path)
    return node is not MISSING


def _isdir(path):
    node, _ = _node(path)
    if node is None:
        return _orig["isdir"](path)
    return isinstance(node, Dir)


def _isfile(path):
    node, _ = _node(path)
    if node is None:
        return _orig["isfile"](path)
    return isinstance(node, File)


def _access(path, mode, *args, **kwargs):
    node, _ = _node(path)
    if node is None:
        return _orig["access"](path, mode, *args, **kwargs)
    return node is not MISSING


class _DirEntry:
    def __init__(self, parent, name, node):
        self.name = name
        self.path = posixpath.join(parent, name)
        self._node = node

    def is_dir(self, follow_symlinks=True):
        return isinstance(self._node, Dir)

    def is_file(self, follow_symlinks=True):
        return isinstance(self._node, File)

    def is_symlink(self):
        return False

    def is_junction(self):
        return False

    def stat(self, follow_symlinks=True):
        return _fake_stat(self._node)

    def inode(self):
        return 0

    def __fspath__(self):
        return self.path

    def __repr__(self):
        return f"<DirEntry {self.name!r}>"


class _ScandirIter:
    def __init__(self, entries):
        self._it = iter(entries)

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._it)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def close(self):
        self._it = iter(())


def _scandir(path="."):
    if _is_dev(path):
        try:
            with _orig["scandir"](path) as it:
                real = list(it)
        except OSError:
            real = []
        names = {e.name for e in real}
        extra = [_DirEntry("/dev", n, _vfs.lookup("/dev/" + n)) for n in _virtual_dev_entries() if n not in names]
        return _ScandirIter(real + extra)
    node, p = _node(path)
    if node is None:
        return _orig["scandir"](path)
    if node is MISSING:
        raise _enoent(p)
    if not isinstance(node, Dir):
        raise NotADirectoryError(errno.ENOTDIR, "Not a directory", p)
    shown = os.fspath(path)
    if isinstance(shown, bytes):
        shown = shown.decode()
    return _ScandirIter([_DirEntry(shown, n, _vfs.lookup(posixpath.join(p, n))) for n in node.entries])


# ------------------------------------------------------------ commands
_MODPROBE = re.compile(r"^\s*(sudo\s+)?modprobe\s+(w1[-_]gpio|w1[-_]therm)(\s+[^;&|]*)?"
                       r"(\s*>\s*/dev/null)?(\s*2>&1)?\s*$")
_ECHO = re.compile(r"^\s*(sudo\s+)?echo\s+(\S+)\s*>\s*((?:[A-Za-z]:)?[\\/]sys[\\/]bus[\\/]w1[\\/]\S+)\s*$")


def _intercept_cmd(cmd):
    """Return an exit code for intercepted commands, or None."""
    if isinstance(cmd, (list, tuple)):
        cmd = " ".join(str(c) for c in cmd)
    if not isinstance(cmd, str):
        return None
    if _MODPROBE.match(cmd):
        return 0
    m = _ECHO.match(cmd)
    if m:
        try:
            with _open(m.group(3), "w") as f:
                f.write(m.group(2) + "\n")
            return 0
        except OSError:
            return 1
    return None


def _system(cmd):
    rc = _intercept_cmd(cmd)
    return _orig["system"](cmd) if rc is None else rc


def _wrap_sub(name):
    orig = getattr(subprocess, name)
    _orig["sub_" + name] = orig

    def wrapper(*args, **kwargs):
        cmd = args[0] if args else kwargs.get("args")
        rc = _intercept_cmd(cmd)
        if rc is None:
            return orig(*args, **kwargs)
        if name == "run":
            return subprocess.CompletedProcess(cmd, rc, b"" if not kwargs.get("text") else "", b"")
        if name == "check_output":
            return b"" if not kwargs.get("text") else ""
        if name == "check_call" and rc:
            raise subprocess.CalledProcessError(rc, cmd)
        return rc

    wrapper.__wrapped__ = orig
    setattr(subprocess, name, wrapper)


def _rebind_cached(*mods):
    import importlib
    swap = {}
    for name in ("listdir", "scandir", "stat", "lstat", "exists", "lexists", "isdir", "isfile", "access"):
        new = {"listdir": _listdir, "scandir": _scandir, "stat": _stat, "lstat": _lstat, "exists": _exists,
               "lexists": _lexists, "isdir": _isdir, "isfile": _isfile, "access": _access}[name]
        swap[id(_orig[name])] = new
    names = ["glob", "pathlib", "pathlib._local", "pathlib._abc", "pathlib._os"]
    for mname in names:
        try:
            mod = importlib.import_module(mname)
        except ImportError:
            continue
        for owner in [mod] + [v for v in vars(mod).values() if isinstance(v, type) and v.__module__ == mname]:
            for attr, val in list(vars(owner).items()):
                fn = val.__func__ if isinstance(val, staticmethod) else val
                new = swap.get(id(fn))
                if new is not None:
                    _cached.append((owner, attr, val))
                    setattr(owner, attr, staticmethod(new) if isinstance(val, staticmethod) else new)


_cached = []


def install(board):
    global _vfs
    _vfs = VirtualFS(board)
    if _orig:
        return
    _orig.update(open=builtins.open, listdir=os.listdir, scandir=os.scandir, stat=os.stat,
                 lstat=os.lstat, exists=os.path.exists, lexists=os.path.lexists,
                 isdir=os.path.isdir, isfile=os.path.isfile, access=os.access, system=os.system)
    builtins.open = _open
    io.open = _open
    os.listdir = _listdir
    os.scandir = _scandir
    os.stat = _stat
    os.lstat = _lstat
    os.access = _access
    os.path.exists = _exists
    os.path.lexists = _lexists
    os.path.isdir = _isdir
    os.path.isfile = _isfile
    os.system = _system
    for name in ("run", "call", "check_call", "check_output"):
        _wrap_sub(name)
    # glob / pathlib (3.13+) keep their own references to these functions (class attributes or
    # staticmethods set at import): point every such reference at the patched function
    import glob as _glob
    _rebind_cached(_glob)
    # virtual paths found by glob keep the Pi's "/" separators (Windows joins with "\\")
    _orig["glob"], _orig["iglob"] = _glob.glob, _glob.iglob

    def _fix(p):
        if isinstance(p, str) and "\\" in p and _norm(p) is not None and _vfs and _vfs.is_virtual(_norm(p)):
            return _norm(p)
        return p

    def glob_(*a, **k):
        return [_fix(p) for p in _orig["glob"](*a, **k)]

    def iglob_(*a, **k):
        return (_fix(p) for p in _orig["iglob"](*a, **k))

    _glob.glob, _glob.iglob = glob_, iglob_
    # pathlib on Python 3.10 copies these functions into its accessor class at import time
    import pathlib
    acc = getattr(pathlib, "_NormalAccessor", None)
    if acc is not None:
        for name, fn in (("open", _open), ("stat", _stat), ("lstat", _lstat), ("listdir", _listdir),
                         ("scandir", _scandir)):
            if name in acc.__dict__:
                _orig["acc_" + name] = acc.__dict__[name]
                setattr(acc, name, staticmethod(fn))


def uninstall():
    if not _orig:
        return
    builtins.open = io.open = _orig["open"]
    os.listdir, os.scandir, os.stat, os.lstat = (_orig["listdir"], _orig["scandir"], _orig["stat"],
                                                 _orig["lstat"])
    os.access, os.system = _orig["access"], _orig["system"]
    os.path.exists, os.path.lexists = _orig["exists"], _orig["lexists"]
    os.path.isdir, os.path.isfile = _orig["isdir"], _orig["isfile"]
    for name in ("run", "call", "check_call", "check_output"):
        setattr(subprocess, name, _orig["sub_" + name])
    import glob as _glob
    for owner, attr, val in reversed(_cached):
        setattr(owner, attr, val)
    _cached.clear()
    if "glob" in _orig:
        _glob.glob, _glob.iglob = _orig["glob"], _orig["iglob"]
    import pathlib
    for key in [k for k in _orig if k.startswith("acc_")]:
        setattr(pathlib._NormalAccessor, key[4:], _orig[key])
    _orig.clear()
