"""Local web GUI: a generic page that loads one widget per device kind.

HTTP:      /                      the page
           /api/meta              header, pin functions, the kit's devices (describe())
           /widgets/<kind>.js     GUI widget of a device kind
           /api/device/<name>.png PNG export of a device that has png() (e.g. the OLED)
WebSocket: /ws   server -> page: {"type": "state", ...} 30x/s, binary frames
                 page -> server: {"type": "device", "device": name, "action": ..., ...}
                                 {"type": "config", "key": "section.key", "value": ...}
                                 {"type": "sniffer", "on": bool} / {"type": "power_cycle"}
"""
import asyncio
import inspect
import os
import json
import socket
import threading
import time
from pathlib import Path

from aiohttp import WSMsgType, web

from .. import pinmap

STATIC = Path(__file__).parent / "static"
FRAME_PERIOD = 1 / 30
FRAME_MIN_PERIOD = 1 / 60
GLOBAL_SETTINGS = [
    ["bounce.enabled", "Contact bounce", "bool"],
    ["gpio.floating_model", "Floating input model", ["random", "hold_last", "low", "high"]],
]


def widget_file(cls):
    """A widget next to the device's module (plug-ins) or in static/widgets (built-ins)."""
    explicit = getattr(cls, "widget_path", None)
    if explicit:
        return Path(explicit)
    local = Path(inspect.getfile(cls)).parent / "widgets" / f"{cls.kind}.js"
    return local if local.exists() else STATIC / "widgets" / f"{cls.kind}.js"


class GuiServer:
    def __init__(self, board):
        self.board = board

    # ------------------------------------------------------------ http
    async def index(self, request):
        return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    async def widget(self, request):
        from ..devices import REGISTRY
        cls = REGISTRY.get(request.match_info["kind"])
        path = widget_file(cls) if cls else None
        if path is None or not path.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Cache-Control": "no-store",
                                               "Content-Type": "text/javascript"})

    async def device_png(self, request):
        dev = self.board.devices.get(request.match_info["name"])
        if dev is None or not hasattr(dev, "png"):
            raise web.HTTPNotFound()
        return web.Response(body=dev.png(request.query.get("scale")), content_type="image/png",
                            headers={"Content-Disposition": f'attachment; filename="{dev.name}.png"'})

    async def meta(self, request):
        cfg = self.board.config
        return web.json_response({
            "app": "rpi-emu", "pid": os.getpid(),
            "header": pinmap.HEADER,
            "functions": {k: v[0] for k, v in pinmap.KIT.items()},
            "devices": [d.describe() for d in self.board.devices.values()],
            "settings": GLOBAL_SETTINGS,
            "os": {"profile": self.board.os_profile, "root": bool(self.board.os_flag("root"))},
            "config": {k: v for k, v in cfg.items() if not k.startswith("_") and isinstance(v, dict)},
        })

    async def shutdown(self, request):
        """A newer `rpi-emu` on this port asks this one to make room (local requests only; the
        custom header cannot be sent cross-site by a web page without a CORS preflight)."""
        token = _read_token(request.url.port or 0)
        if request.remote not in ("127.0.0.1", "::1") or not token or \
                request.headers.get("X-RPi-Emu") != "replace " + token:
            raise web.HTTPForbidden()
        print("[rpi-emu] replaced by a newer rpi-emu on this port - exiting", file=__import__("sys").__stderr__,
              flush=True)
        asyncio.get_event_loop().call_later(0.2, os._exit, 0)
        return web.json_response({"ok": True})

    # ------------------------------------------------------------ websocket
    async def ws(self, request):
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        sender = asyncio.ensure_future(self._push(ws))
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    m = {}
                    try:
                        m = json.loads(msg.data)
                        if not isinstance(m, dict):
                            m = {}
                            raise ValueError("messages must be JSON objects")
                        reply = self.handle(m)
                    except Exception as e:  # report input errors back to the page
                        reply = {"type": "error", "msg": f"{type(e).__name__}: {e}", "device": m.get("device")}
                    if reply is not None:
                        reply.setdefault("type", "reply")
                        reply.setdefault("device", m.get("device"))
                        await ws.send_str(json.dumps(reply))
        finally:
            sender.cancel()
        return ws

    async def _push(self, ws):
        last_log = 0
        last_traffic = 0
        versions = {}
        last_frame = {}
        b = self.board
        try:
            while not ws.closed:
                snap = b.snapshot()
                logs = [l for l in list(b.log_lines) if l["seq"] > last_log]
                if logs:
                    last_log = logs[-1]["seq"]
                tr = [t for t in list(b.traffic) if t["seq"] > last_traffic]
                if tr:
                    last_traffic = tr[-1]["seq"]
                snap.update(type="state", log=logs, sniffer=b.sniffer, powered=b.powered, traffic=tr)
                await ws.send_str(json.dumps(snap))
                now = time.monotonic()
                for name, dev in list(b.devices.items()):
                    if not hasattr(dev, "frame_bytes"):
                        continue
                    v = dev.frame_version
                    if v != versions.get(name) and now - last_frame.get(name, 0) >= FRAME_MIN_PERIOD:
                        versions[name], last_frame[name] = v, now
                        tag = name.encode()
                        await ws.send_bytes(bytes([len(tag)]) + tag + dev.frame_bytes())
                await asyncio.sleep(FRAME_PERIOD)
        except (ConnectionResetError, asyncio.CancelledError, RuntimeError):
            pass

    # ------------------------------------------------------------ input
    def _validated(self, sec, key, value):
        """Settings the GUI may change, with their type and range."""
        spec = None
        for k, label, typ, *rng in GLOBAL_SETTINGS:
            if k == f"{sec}.{key}":
                spec = (typ, rng)
        dev = self.board.devices.get(sec)
        if dev is not None:
            for k, label, typ, *rng in dev.settings:
                if k == key:
                    spec = (typ, rng)
        if spec is None:
            raise ValueError("not a setting the GUI may change")
        typ, rng = spec
        if typ == "bool":
            if not isinstance(value, bool):
                raise TypeError("must be true or false")
            return value
        if isinstance(typ, list):
            values = [c[0] if isinstance(c, (list, tuple)) else c for c in typ]
            for choice in values:
                if str(choice) == str(value):
                    return choice
            raise ValueError(f"must be one of {', '.join(map(str, values))}")
        num = int(value) if typ == "int" else float(value)
        if typ == "int" and float(value) != num:
            raise ValueError("must be a whole number")
        lo, hi = (rng + [None, None])[:2]
        if (lo is not None and num < lo) or (hi is not None and num > hi):
            raise ValueError(f"must be between {lo} and {hi}")
        return num

    def handle(self, m):
        b = self.board
        t = m.get("type")
        if t == "device":
            dev = b.devices.get(m.get("device"))
            if dev is None:
                raise KeyError(f"no device {m.get('device')!r}")
            return dev.handle(m)
        if t == "config":
            sec, key = m["key"].split(".", 1)
            try:
                value = self._validated(sec, key, m["value"])
            except (ValueError, TypeError) as e:
                return {"type": "error", "msg": f"{m['key']}: {e}", "config": m["key"]}
            b.config.setdefault(sec, {})[key] = value
            dev = b.devices.get(sec)
            if dev is not None and hasattr(dev, "settings_changed"):
                dev.settings_changed(key)
        elif t == "sniffer":
            b.sniffer = bool(m["on"])
        elif t == "power_cycle":
            b.reset()
        else:
            raise ValueError(f"unknown message type {t!r}")
        return None


def _can_bind(host, port):
    """Same socket options as the server (SO_REUSEADDR on POSIX: a just-closed port in
    TIME_WAIT is free for it; on Windows that option would allow stealing a used port)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def _free_port(host, port):
    for p in range(port, port + 20):
        if _can_bind(host, p):
            return p
    raise OSError(f"no free port from {port}")


def _tick_loop(board):
    """Once a second: devices with a tick() hook (e.g. BME280 drift)."""
    while True:
        time.sleep(1.0)
        for dev in list(board.devices.values()):
            if hasattr(dev, "tick"):
                try:
                    dev.tick()
                except Exception:
                    pass


LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


def _hostname(value):
    v = (value or "").strip().lower()
    if v.startswith("["):
        return v[:v.find("]") + 1]
    return v.rsplit(":", 1)[0] if v.count(":") == 1 else v


def _origin_middleware(extra_hosts=()):
    """Only pages served by this GUI may talk to it: the Host must be a local name (no DNS
    rebinding) and a browser-sent Origin must be this same host (no cross-site requests)."""
    allowed = LOCAL_HOSTS | {h.lower() for h in extra_hosts if h and h not in ("0.0.0.0", "")}

    @web.middleware
    async def mw(request, handler):
        host = _hostname(request.headers.get("Host"))
        if host not in allowed:
            raise web.HTTPForbidden(text="rpi-emu: unexpected Host header")
        origin = request.headers.get("Origin")
        if origin and origin != "null":
            from urllib.parse import urlparse
            o = urlparse(origin)
            if _hostname(o.netloc) != host and not (_hostname(o.netloc) in LOCAL_HOSTS and host in LOCAL_HOSTS):
                raise web.HTTPForbidden(text="rpi-emu: cross-site request refused")
        return await handler(request)
    return mw


def make_app(board, host="127.0.0.1"):
    srv = GuiServer(board)
    # local names only (also in Docker: open the published port as localhost); other names or
    # addresses, e.g. to reach the GUI from another computer, must be listed in gui.allowed_hosts
    extra = {host} | {str(h).lower() for h in board.config.get("gui", {}).get("allowed_hosts", [])}
    app = web.Application(middlewares=[_origin_middleware(extra)])
    app.add_routes([web.get("/", srv.index), web.get("/ws", srv.ws), web.get("/api/meta", srv.meta),
                    web.get("/widgets/{kind}.js", srv.widget),
                    web.get("/api/device/{name}.png", srv.device_png),
                    web.post("/api/shutdown", srv.shutdown),
                    web.static("/static", STATIC)])
    return app, srv


def _token_path(port):
    from ..config import config_dir
    return config_dir() / f"gui-{port}.token"


def _write_token(port):
    """A per-run secret in the user's own config folder: only the same user can replace this run."""
    import secrets
    p = _token_path(port)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets.token_hex(16), encoding="utf-8")
        os.chmod(p, 0o600)
    except OSError:
        pass


def _read_token(port):
    try:
        return _token_path(port).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _replace_previous(host, port):
    """If an older rpi-emu holds the port, ask it to exit so this run keeps the same URL
    (the open browser tab reconnects by itself)."""
    import json as _json
    import urllib.request
    probe = "127.0.0.1" if host in ("0.0.0.0", "", "localhost") else host
    try:
        with urllib.request.urlopen(f"http://{probe}:{port}/api/meta", timeout=0.5) as r:
            if _json.load(r).get("app") != "rpi-emu":
                return
        token = _read_token(port)
        if not token:
            return                          # another user's instance (or none): leave it alone
        req = urllib.request.Request(f"http://{probe}:{port}/api/shutdown", data=b"", method="POST",
                                     headers={"X-RPi-Emu": "replace " + token})
        urllib.request.urlopen(req, timeout=1).read()
    except Exception:
        return
    for _ in range(30):
        time.sleep(0.1)
        if _can_bind(host, port):
            return


def start_server(board, host="127.0.0.1", port=8765, replace=True):
    """Start the GUI in a background thread; returns its URL."""
    if replace:
        _replace_previous(host, port)
    port = _free_port(host, port)
    app, _ = make_app(board, host)
    started = threading.Event()

    def run():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        runner = web.AppRunner(app, access_log=None)
        loop.run_until_complete(runner.setup())
        loop.run_until_complete(web.TCPSite(runner, host, port).start())
        started.set()
        loop.run_forever()

    _write_token(port)
    threading.Thread(target=run, name="rpi-emu-gui", daemon=True).start()
    threading.Thread(target=_tick_loop, args=(board,), name="rpi-emu-tick", daemon=True).start()
    started.wait(10)
    shown = "127.0.0.1" if host in ("0.0.0.0", "") else host
    return f"http://{shown}:{port}/"
