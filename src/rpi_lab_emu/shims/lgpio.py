"""lgpio (python3-lgpio) compatible subset on the emulated board.

Enough for gpiozero's real LGPIOFactory (the default on Raspberry Pi OS Bookworm)
and for programs that use lgpio directly: gpiochip_open/close, gpio_claim_input/
output, gpio_free, gpio_read/write, gpio_get_mode, gpio_claim_alert, callback,
gpio_set_debounce_micros, tx_pwm, spi_open/close/read/write/xfer.
"""
import queue as _queue
import threading as _threading
import time as _time

from rpi_lab_emu.board import get_board as _get_board

LGPIO_PY_VERSION = 0x00020200
exceptions = True

SET_ACTIVE_LOW = 4
SET_OPEN_DRAIN = 8
SET_OPEN_SOURCE = 16
SET_PULL_UP = 32
SET_PULL_DOWN = 64
SET_PULL_NONE = 128
RISING_EDGE = 1
FALLING_EDGE = 2
BOTH_EDGES = 3
TIMEOUT = 2

_MODE_KERNEL, _MODE_OUT, _MODE_LG_INPUT, _MODE_LG_OUTPUT, _MODE_LG_ALERT = 1, 2, 256, 512, 1024


class error(Exception):
    """lgpio module exception."""


_ERRORS = {-1: "initialisation failed", -2: "bad gpiochip", -3: "can not open gpiochip",
           -4: "bad handle", -5: "GPIO not allocated", -8: "GPIO busy", -13: "bad gpio",
           -24: "bad PWM frequency", -25: "bad PWM duty cycle", -28: "bad SPI channel"}


def error_text(errnum):
    return _ERRORS.get(errnum, "unknown error")


class _Fail(Exception):
    """Internal: carries an error code when lgpio.exceptions is False."""

    def __init__(self, code):
        self.code = code


def _guard(fn):
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except _Fail as f:
            return f.code
    return wrapper


def _raise(code):
    if exceptions:
        raise error(error_text(code))
    raise _Fail(code)




_chips = {}           # handle -> {"chip": n, "claims": {gpio: flags}}
_next_handle = [0]
_lock = _threading.RLock()


@_guard
def gpiochip_open(gpiochip):
    if gpiochip != 0:
        _raise(-3)          # Pi 4: the 40-pin GPIOs are on /dev/gpiochip0
    with _lock:
        h = _next_handle[0]
        _next_handle[0] += 1
        _chips[h] = {"chip": gpiochip, "claims": {}}
        return h


@_guard
def gpiochip_close(handle):
    with _lock:
        chip = _chips.pop(handle, None)
    if chip is None:
        _raise(-4)
    for g in list(chip["claims"]):
        _release(g)
    return 0


def _chip(handle):
    c = _chips.get(handle)
    if c is None:
        _raise(-4)
    return c


def _check_gpio(gpio, handle=None):
    if not 0 <= gpio <= 53:
        _raise(-13)
    for h, c in _chips.items():             # another handle (or process) owns the line
        if h != handle and gpio in c["claims"]:
            _raise(-8)
    b = _get_board()
    claimed = b.kernel_claimed_pins()
    if gpio in claimed:
        if b.os_flag("kernel_claims_cs_pins"):
            _raise(-8)
        b.portability(f"busy{gpio}",
                      f"GPIO{gpio} is requested by the kernel ({claimed[gpio]}) on Raspberry Pi OS Bookworm: "
                      f"lgpio and gpiozero raise 'GPIO busy' there. Use another pin or change the "
                      f"overlay (e.g. dtoverlay=spi0-1cs / spi1-1cs).")


def _pull(flags):
    return "up" if flags & SET_PULL_UP else "down" if flags & SET_PULL_DOWN else "off"


@_guard
def gpio_claim_input(handle, gpio, lFlags=0):
    c = _chip(handle)
    _check_gpio(gpio, handle)
    c["claims"][gpio] = (lFlags & 0xFF) | _MODE_LG_INPUT
    _get_board().setup_line(gpio, "in", pull=_pull(lFlags) if lFlags & 0xE0 else "off", owner="lgpio")
    return 0


@_guard
def gpio_claim_output(handle, gpio, level=0, lFlags=0):
    c = _chip(handle)
    _check_gpio(gpio, handle)
    c["claims"][gpio] = (lFlags & 0xFF) | _MODE_LG_OUTPUT | _MODE_OUT
    _get_board().setup_line(gpio, "out", value=bool(level), owner="lgpio")
    return 0


def _release(gpio):
    _cancel_alerts(gpio)
    _get_board().release_line(gpio, "off")


@_guard
def gpio_free(handle, gpio):
    c = _chip(handle)
    if c["claims"].pop(gpio, None) is None:
        _raise(-5)
    _release(gpio)
    return 0


@_guard
def gpio_get_mode(handle, gpio):
    c = _chip(handle)
    mode = c["claims"].get(gpio)
    b = _get_board()
    if mode is None:
        ln = b.lines[gpio]
        mode = (_MODE_OUT if ln.direction == "out" else 0)
        if gpio in b.kernel_claimed_pins() and b.os_flag("kernel_claims_cs_pins"):
            mode |= _MODE_KERNEL
    return mode


@_guard
def gpio_read(handle, gpio):
    c = _chip(handle)
    if gpio not in c["claims"]:
        _raise(-5)
    return _get_board().read(gpio)


@_guard
def gpio_write(handle, gpio, level):
    c = _chip(handle)
    if not c["claims"].get(gpio, 0) & _MODE_OUT:
        _raise(-5)
    b = _get_board()
    if b.lines[gpio].pwm:
        b.set_pwm(gpio, None)
    b.write(gpio, bool(level))
    return 0


@_guard
def tx_pwm(handle, gpio, pwm_frequency, pwm_duty_cycle, pulse_offset=0, pulse_cycles=0):
    c = _chip(handle)
    if not c["claims"].get(gpio, 0) & _MODE_OUT:
        _raise(-5)
    if pwm_frequency and not 0.1 <= pwm_frequency <= 10000:
        _raise(-24)
    if not 0 <= pwm_duty_cycle <= 100:
        _raise(-25)
    b = _get_board()
    if pwm_frequency == 0:
        b.set_pwm(gpio, None)
    else:
        b.set_pwm(gpio, pwm_frequency, pwm_duty_cycle / 100.0)
    return 0


# ------------------------------------------------------------------ alerts
_debounce = {}        # gpio -> seconds
_alerts = {}          # gpio -> (edges, listener)
_callbacks = []       # [_callback]
_events = _queue.Queue()
_thread = []
from rpi_lab_emu.board import register_event_sink as _register_sink  # noqa: E402
_register_sink(lambda: _events.unfinished_tasks)


@_guard
def gpio_set_debounce_micros(handle, gpio, debounce_micros):
    _chip(handle)
    _debounce[gpio] = debounce_micros / 1e6
    return 0


@_guard
def gpio_claim_alert(handle, gpio, eFlags, lFlags=0, notify_handle=None):
    c = _chip(handle)
    _check_gpio(gpio, handle)
    c["claims"][gpio] = (lFlags & 0xFF) | _MODE_LG_ALERT | _MODE_LG_INPUT
    b = _get_board()
    if lFlags & 0xE0:
        b.setup_line(gpio, "in", pull=_pull(lFlags), owner="lgpio")
    elif b.lines[gpio].direction != "in":
        b.setup_line(gpio, "in", owner="lgpio")
    _cancel_alerts(gpio)
    state = {"reported": b.lines[gpio].level}

    def on_change(n, level, ts):
        deb = _debounce.get(gpio, 0)
        if deb:
            # lgpio debounce: the level must stay stable for the debounce time
            def later():
                ln = b.lines[gpio]
                if ln.level == level and ln.last_change <= ts and state["reported"] != level:
                    state["reported"] = level
                    _emit(gpio, level, ts + deb, eFlags)
            b.scheduler.at(ts + deb, later)
        else:
            state["reported"] = level
            _emit(gpio, level, ts, eFlags)

    b.add_listener(gpio, on_change)
    _alerts[gpio] = on_change
    return 0


def _cancel_alerts(gpio):
    fn = _alerts.pop(gpio, None)
    if fn is not None:
        _get_board().remove_listener(gpio, fn)


def _emit(gpio, level, ts, edges):
    if edges == BOTH_EDGES or (edges == RISING_EDGE and level) or (edges == FALLING_EDGE and not level):
        _events.put((gpio, level, int(ts * 1e9)))


def _dispatch():
    while True:
        gpio, level, tick = _events.get()
        try:
            _deliver(gpio, level, tick)
        finally:
            _events.task_done()


def _deliver(gpio, level, tick):
    if True:
        for cb in list(_callbacks):
            if cb._gpio == gpio and (cb._edge == BOTH_EDGES or (cb._edge == RISING_EDGE and level) or
                                     (cb._edge == FALLING_EDGE and not level)):
                try:
                    cb._func(cb._chip, gpio, level, tick)
                except Exception:
                    _get_board().callback_error("callback thread")


class _callback:
    def __init__(self, handle, gpio, edge=RISING_EDGE, func=None):
        self._chip = _chips.get(handle, {}).get("chip", 0)
        self._gpio, self._edge = gpio, edge
        self.count = 0
        self._func = func if func is not None else self._tally
        _callbacks.append(self)
        if not _thread:
            t = _threading.Thread(target=_dispatch, name="lgpio-alerts", daemon=True)
            t.start()
            _thread.append(t)

    def _tally(self, chip, gpio, level, tick):
        self.count += 1

    def cancel(self):
        if self in _callbacks:
            _callbacks.remove(self)

    def tally(self):
        return self.count

    def reset_tally(self):
        self.count = 0


def callback(handle, gpio, edge=RISING_EDGE, func=None):
    return _callback(handle, gpio, edge, func)


# ------------------------------------------------------------------ SPI
_spi = {}


@_guard
def spi_open(spi_device, spi_channel, baud, spi_flags=0):
    import spidev
    dev = spidev.SpiDev()
    try:
        dev.open(spi_device, spi_channel)
    except FileNotFoundError:
        _raise(-28)
    with _lock:
        h = _next_handle[0]
        _next_handle[0] += 1
    _spi[h] = dev
    return h


@_guard
def spi_close(handle):
    dev = _spi.pop(handle, None)
    if dev is None:
        _raise(-4)
    dev.close()
    return 0


@_guard
def _spidev(handle):
    dev = _spi.get(handle)
    if dev is None:
        _raise(-4)
    return dev


@_guard
def spi_xfer(handle, data):
    out = bytearray(_spidev(handle).xfer3(list(bytes(data))))
    return len(out), out


@_guard
def spi_write(handle, data):
    _spidev(handle).writebytes2(bytes(data))
    return len(data)


@_guard
def spi_read(handle, count):
    out = bytearray(_spidev(handle).readbytes(count))
    return len(out), out


def get_internals(what):
    return 0


def get_module_version():
    return LGPIO_PY_VERSION


def _emu_reset():
    """Emulator helper (not part of lgpio): forget handles, alerts and callbacks (new process)."""
    for h in list(_chips):
        for g in list(_chips[h]["claims"]):
            _cancel_alerts(g)
        del _chips[h]
    _callbacks.clear()
    _debounce.clear()
    for dev in _spi.values():
        dev.close()
    _spi.clear()
