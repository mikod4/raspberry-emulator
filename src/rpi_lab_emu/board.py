"""The hardware model of the whole kit (spec 5.4)."""
import collections
import threading
import time

from . import config as config_mod
from . import pinmap
from .gpio_net import ALT, INPUT, OUTPUT, Line
from .timing import Scheduler

SPI_PINS = {0: (7, 8, 9, 10, 11), 1: (16, 17, 18, 19, 20, 21)}
SPI_DATA_PINS = {0: (10, 11), 1: (20, 21)}           # MOSI, SCLK
SPI_HW_CS = {(0, 0): 8, (0, 1): 7, (1, 0): 18, (1, 1): 17, (1, 2): 16}


class Board:
    def __init__(self, cfg=None):
        self.config = cfg if cfg is not None else config_mod.load()
        self.lock = threading.RLock()
        self.scheduler = Scheduler()
        self.log_lines = collections.deque(maxlen=500)
        self.log_seq = 0
        self.traffic_seq = 0
        self.traffic = collections.deque(maxlen=300)
        self.sniffer = False
        self._warned = set()
        self.findings = []          # for `rpi-emu check`: warnings with source locations
        self.user_root = None       # directory of the program under test (for locations)
        self.powered = True
        self.devices = {}
        self.lines = [Line(self, n) for n in range(54)]
        self._apply_interfaces()
        from .devices import build_devices
        build_devices(self)
        # listeners the kit's devices registered: kept when a program is restarted (watch mode)
        self.kit_listeners = {(ln.num, id(fn)) for ln in self.lines for fn in ln.listeners}
        threading.Thread(target=self._float_loop, name="rpi-emu-float", daemon=True).start()

    # ------------------------------------------------------------ logging
    def log(self, msg, level="info", source="emu"):
        with self.lock:
            self.log_seq += 1
            self.log_lines.append({"seq": self.log_seq, "t": time.time(), "level": level,
                                   "source": source, "msg": msg})

    def warn(self, key, msg, level="warning", category="hardware", where=None):
        if key in self._warned:
            return
        self._warned.add(key)
        self.log(msg, level)
        self.findings.append({"severity": level, "category": category, "key": key, "message": msg,
                              "where": where or self.user_location()})

    def callback_error(self, source="callback"):
        """An exception escaped a callback thread: print it as the library would, and record it."""
        import sys
        import traceback
        etype, exc, tb = sys.exc_info()
        traceback.print_exception(etype, exc, tb)
        self.program_error(exc, tb, f"in a {source}")

    def program_error(self, exc, tb, context="", stopped=False):
        import os.path
        import traceback
        where = None
        for fr in traceback.extract_tb(tb):
            if self.is_user_file(fr.filename):
                where = [os.path.abspath(fr.filename), fr.lineno]
        text = "".join(traceback.format_exception_only(type(exc), exc)).strip()
        self.findings.append({"severity": "error", "category": "exception", "key": type(exc).__name__,
                              "message": (f"{text} ({context})" if context else text), "where": where})

    def portability(self, key, msg):
        """Works here, but differs on a real Raspberry Pi OS (lenient profile only: in an OS
        profile the behaviour itself is reproduced)."""
        if self.os_flag("portability_notes"):
            self.warn(key, msg, level="info", category="portability")

    @property
    def os_profile(self):
        return self.config.get("os", {}).get("profile", "lenient")

    def is_user_file(self, fn):
        """True for the student's own source files (not libraries, not the emulator)."""
        import os.path
        import sysconfig
        if not fn or fn.startswith("<"):
            return False
        fn = os.path.abspath(fn)
        parts = set(fn.replace("\\", "/").split("/"))
        if parts & {"site-packages", "dist-packages", ".venv", "venv", "__pypackages__"}:
            return False
        pkg = os.path.dirname(os.path.abspath(__file__))
        system = [os.path.abspath(p) for p in {sysconfig.get_paths()["stdlib"],
                                                sysconfig.get_paths()["purelib"],
                                                sysconfig.get_paths()["platlib"]}]
        for root in [pkg] + system:
            try:
                if os.path.commonpath([fn, root]) == root:
                    return False
            except ValueError:              # different drives on Windows
                pass
        if self.user_root is None:
            return True
        try:
            return os.path.commonpath([fn, self.user_root]) == os.path.abspath(self.user_root)
        except ValueError:
            return False

    def user_location(self):
        """[file, line] of the innermost frame in the user's program, if any."""
        import os.path
        import sys
        f = sys._getframe(1)
        while f is not None:
            if self.is_user_file(f.f_code.co_filename):
                return [os.path.abspath(f.f_code.co_filename), f.f_lineno]
            f = f.f_back
        return None

    # ------------------------------------------------------------ OS profile
    def os_flag(self, name):
        from .config import PROFILES
        osc = self.config.get("os", {})
        if osc.get("profile", "lenient") not in PROFILES:
            raise ValueError(f"unknown OS profile {osc.get('profile')!r} (choose {', '.join(PROFILES)})")
        prof = PROFILES[osc.get("profile", "lenient")]
        return osc.get(name, prof[name])

    def kernel_claimed_pins(self):
        """GPIOs a Bookworm kernel requests for itself (SPI cs-gpios, w1-gpio)."""
        out = {}
        if self.interface_enabled("spi0"):
            out.update({8: "SPI0 CE0", 7: "SPI0 CE1"})
        if self.interface_enabled("spi1"):
            out.update({18: "SPI1 CE0", 17: "SPI1 CE1", 16: "SPI1 CE2"})
        if self.interface_enabled("w1"):
            out[int(self.config["interfaces"].get("w1_pin", 4))] = "w1-gpio"
        return out

    def sniff(self, bus, text):
        if self.sniffer:
            with self.lock:
                self.traffic_seq += 1
                self.traffic.append({"seq": self.traffic_seq, "t": time.time(), "bus": bus, "msg": text})

    # ------------------------------------------------------------ interfaces
    def _apply_interfaces(self):
        ifc = self.config["interfaces"]
        if ifc.get("i2c"):
            for n in (2, 3):
                self.lines[n].alt = "I2C"
        if ifc.get("spi0"):
            for n in SPI_PINS[0]:
                self.lines[n].alt = "SPI"
        if ifc.get("spi1"):
            for n in SPI_PINS[1]:
                self.lines[n].alt = "SPI"
        if ifc.get("w1"):
            self.lines[int(ifc.get("w1_pin", 4))].owner = "w1-gpio"

    def interface_enabled(self, name):
        return bool(self.config["interfaces"].get(name))

    # ------------------------------------------------------------ line API
    def _notify(self, notes):
        for note in notes:
            if note is None:
                continue
            for fn in list(self.lines[note[0]].listeners):
                try:
                    fn(*note)
                except Exception:
                    import traceback
                    traceback.print_exc()

    def setup_line(self, n, direction, pull=None, value=None, owner=None):
        with self.lock:
            ln = self.lines[n]
            if n in (0, 1):
                self.warn(f"idpin{n}", f"GPIO{n} is an ID EEPROM pin - Do not connect! (HAT ID EEPROM pins)",
                          level="error")
            ln.alt = None
            ln.owner = owner
            if direction == OUTPUT:
                if ln.pwm:                      # a new setup ends any PWM on the pin
                    ln.out_value = ln.read()
                    ln.pwm = None
                if value is not None:
                    ln.out_value = 1 if value else 0
                ln.direction = OUTPUT
            else:
                ln.direction = INPUT
                ln.pwm = None
                if pull is not None:
                    ln.pull = pull
            note = ln._update()
        self._notify([note])

    def release_line(self, n, pull="off"):
        """Back to input (as RPi.GPIO cleanup / gpiozero close)."""
        with self.lock:
            ln = self.lines[n]
            ln.direction = INPUT
            ln.pwm = None
            ln.pull = pull
            ln.owner = None
            note = ln._update()
        self._notify([note])

    def write(self, n, value):
        with self.lock:
            ln = self.lines[n]
            ln.out_value = 1 if value else 0
            note = ln._update() if not ln.pwm else None
        self._notify([note])

    def set_pull(self, n, pull):
        with self.lock:
            self.lines[n].pull = pull
            note = self.lines[n]._update()
        self._notify([note])

    def set_pwm(self, n, freq=None, duty=None):
        with self.lock:
            ln = self.lines[n]
            if freq is None:
                ln.pwm = None
                ln.out_value = 0
            else:
                ln.pwm = (float(freq), float(duty))
                ln.out_value = 1 if duty >= 1 else 0 if duty <= 0 else ln.out_value
            note = ln._update()
        self._notify([note])

    def read(self, n):
        return self.lines[n].read()

    def set_contact(self, n, name, closed):
        with self.lock:
            self.lines[n].contacts[name] = bool(closed)
            note = self.lines[n]._update()
        self._notify([note])

    def add_listener(self, n, fn):
        with self.lock:
            self.lines[n].listeners.append(fn)

    def remove_listener(self, n, fn):
        with self.lock:
            try:
                self.lines[n].listeners.remove(fn)
            except ValueError:
                pass

    def close(self):
        """Stop the board's background threads (tests, REPL, `check`)."""
        self._closed = True
        self.scheduler.stop()

    def wait_events_idle(self, timeout=0.1):
        """Wait (up to `timeout`) until the program's GPIO callbacks have handled every edge so far.

        A real contact changes at its own pace while the Pi's callback thread keeps up; on a busy
        laptop or CI machine the emulator's callback threads can fall behind, and a program that
        reads the pins inside a callback would then see later edges early. Waiting here keeps the
        edges of a burst (an encoder turn) in step with the program."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if not any(fn() for fn in list(EVENT_SINKS)):
                    return True
            except Exception:
                return True
            time.sleep(0.0002)
        return False

    def _float_loop(self):
        while not getattr(self, "_closed", False):
            time.sleep(0.12)
            with self.lock:
                notes = [ln.float_tick() for ln in self.lines[:28]]
            self._notify(notes)

    # ------------------------------------------------------------ buses
    def spi_bus_ok(self, bus):
        mosi, sclk = SPI_DATA_PINS[bus]
        ok = self.lines[mosi].alt == "SPI" and self.lines[sclk].alt == "SPI"
        if not ok:
            self.warn(f"spipins{bus}", f"SPI{bus} transfer while GPIO{mosi}/GPIO{sclk} are not in SPI mode "
                      "(reconfigured as GPIO) - the device receives nothing")
        return ok

    def spi_transfer(self, bus, dev, data, no_cs=False):
        """Full-duplex transfer; returns the MISO bytes."""
        if not self.spi_bus_ok(bus):
            return bytes(len(data))
        target = None
        hw_cs = SPI_HW_CS.get((bus, dev))
        if not no_cs and hw_cs is not None and self.lines[hw_cs].alt == "SPI":
            target = self.spi_devices.get((bus, hw_cs))
        else:
            # chip select driven manually as a GPIO
            for (b, cs), d in self.spi_devices.items():
                if b == bus and self.lines[cs].direction == OUTPUT and self.lines[cs].read() == 0:
                    target = d
                    break
        if target is None:
            return bytes(len(data))
        return target.spi_transfer(bytes(data))

    @property
    def spi_devices(self):
        return {d.spi: d for d in self.devices.values() if getattr(d, "spi", None)}

    def i2c_transfer(self, addr, msgs):
        """msgs: list of ('w', bytes) / ('r', n). Returns list of read results.
        Raises OSError(121) when no device ACKs (as the Linux i2c-bcm2835 driver)."""
        if self.lines[2].alt != "I2C" or self.lines[3].alt != "I2C":
            self.warn("i2cpins", "I2C1 used while GPIO2/GPIO3 are not in I2C mode")
            raise OSError(121, "Remote I/O error")
        dev = next((d for d in self.devices.values() if getattr(d, "i2c_address", None) == addr), None)
        if dev is None or not dev.present():
            raise OSError(121, "Remote I/O error")
        out = []
        for kind, payload in msgs:
            if kind == "w":
                dev.i2c_write(bytes(payload))
            else:
                out.append(bytes(dev.i2c_read(payload)))
        return out

    # ------------------------------------------------------------ power
    def reset(self):
        """Power cycle the board."""
        self.scheduler.clear()
        with self.lock:
            for ln in self.lines:
                ln.power_on()
            self._warned.clear()
            self._apply_interfaces()
        for d in self.all_devices():
            if hasattr(d, "power_on"):
                d.power_on()
        self.log("Board power-cycled")

    def all_devices(self):
        return list(self.devices.values())

    # ------------------------------------------------------------ device lookup
    def devices_of(self, kind):
        return [d for d in self.devices.values() if d.kind == kind]

    def contact_pins(self):
        """GPIOs with a switch contact to GND (buttons, encoder): they need the pull-up."""
        if getattr(self, "_contact_pins", None) is None:
            self._contact_pins = {p for d in self.devices.values() if d.kind in ("button", "encoder")
                                  for p in d.pins()}
        return self._contact_pins

    def device_on_pin(self, pin, kind=None):
        """The device wired to a GPIO (optionally of one kind), or None."""
        for d in self.devices.values():
            if (kind is None or d.kind == kind) and pin in d.pins():
                return d
        return None

    def pin_label(self, n):
        labels = [lbl for d in self.devices.values() for p, lbl in d.pins().items() if p == n]
        if labels:
            return " + ".join(labels)
        return pinmap.STATIC_LABELS.get(n, "Free")

    def snapshot(self):
        with self.lock:
            pins = [ln.snapshot() for ln in self.lines[:28]]
        return {"pins": pins, "devices": {name: d.snapshot() for name, d in self.devices.items()}}


# Libraries that deliver GPIO events from their own thread (RPi.GPIO, gpiozero, lgpio) register a
# callable returning how many events they still have to process.
EVENT_SINKS = []


def register_event_sink(fn):
    if fn not in EVENT_SINKS:
        EVENT_SINKS.append(fn)


_board = None
_board_lock = threading.Lock()


def get_board():
    global _board
    with _board_lock:
        if _board is None:
            _board = Board()
        return _board


def set_board(b):
    global _board
    _board = b
