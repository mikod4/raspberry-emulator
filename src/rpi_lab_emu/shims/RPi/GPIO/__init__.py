"""RPi.GPIO 0.7.1 compatible module driving the emulated kit.

Behaviour, argument checks and messages follow RPi.GPIO's C sources (py_gpio.c,
event_gpio.c, soft_pwm.c, py_pwm.c).
"""
import queue as _queue
import threading as _threading
import time as _time
import warnings as _warnings

from rpi_lab_emu.board import get_board as _get_board
from rpi_lab_emu.pinmap import BOARD_TO_BCM as _B2G, BCM_TO_BOARD as _G2B

VERSION = '0.7.1'
RPI_INFO = {'P1_REVISION': 3, 'REVISION': 'c03114', 'TYPE': 'Pi 4 Model B',
            'MANUFACTURER': 'Sony', 'PROCESSOR': 'BCM2711', 'RAM': '4G'}
RPI_REVISION = 3

HIGH = 1
LOW = 0
OUT = 0
IN = 1
HARD_PWM = 43
SERIAL = 40
I2C = 42
SPI = 41
UNKNOWN = -1
BOARD = 10
BCM = 11
PUD_OFF = 20
PUD_DOWN = 21
PUD_UP = 22
RISING = 31
FALLING = 32
BOTH = 33

_MODE_UNKNOWN = -1
_NO_EDGE, _RISING_EDGE, _FALLING_EDGE, _BOTH_EDGE = 0, 1, 2, 3
_PULLS = {PUD_OFF: 'off', PUD_DOWN: 'down', PUD_UP: 'up'}

_gpio_mode = _MODE_UNKNOWN
_gpio_warnings = 1
_gpio_direction = [-1] * 54
_lock = _threading.RLock()
_edge = {}          # gpio -> _Edge
_pwms = {}          # gpio -> PWM
_events = _queue.Queue()
_thread = None
from rpi_lab_emu.board import register_event_sink as _register_sink  # noqa: E402
_register_sink(lambda: _events.unfinished_tasks)


def _i(v):
    """Argument conversion like PyArg_ParseTuple's "i" format."""
    if isinstance(v, int):
        return int(v)
    if hasattr(v, '__index__'):
        return v.__index__()
    raise TypeError(f"'{type(v).__name__}' object cannot be interpreted as an integer")


def _get_gpio_number(channel):
    if _gpio_mode not in (BOARD, BCM):
        raise RuntimeError('Please set pin numbering mode using GPIO.setmode(GPIO.BOARD) or GPIO.setmode(GPIO.BCM)')
    if (_gpio_mode == BCM and not 0 <= channel <= 53) or (_gpio_mode == BOARD and not 1 <= channel <= 40):
        raise ValueError('The channel sent is invalid on a Raspberry Pi')
    if _gpio_mode == BOARD:
        if channel not in _B2G:
            raise ValueError('The channel sent is invalid on a Raspberry Pi')
        return _B2G[channel]
    return channel


def _chan_from_gpio(gpio):
    if _gpio_mode == BCM:
        return gpio
    return _G2B.get(gpio, -1)


def _soc_function(gpio):
    """Raw function as gpio_function() in c_gpio.c: 0 in, 1 out, 4 alt0, 3 alt4, 2 alt5."""
    ln = _get_board().lines[gpio]
    if ln.alt:
        return 3 if 16 <= gpio <= 21 else 4
    return 1 if ln.direction == 'out' else 0


# ------------------------------------------------------------------ basic API
def setmode(mode):
    global _gpio_mode
    mode = _i(mode)
    if _gpio_mode != _MODE_UNKNOWN and mode != _gpio_mode:
        raise ValueError('A different mode has already been set!')
    if mode not in (BOARD, BCM):
        raise ValueError('An invalid mode was passed to setmode()')
    _gpio_mode = mode


def getmode():
    return None if _gpio_mode == _MODE_UNKNOWN else _gpio_mode


def setwarnings(state):
    global _gpio_warnings
    _gpio_warnings = _i(state)


def _channels(chanlist, msg='Channel must be an integer or list/tuple of integers'):
    if isinstance(chanlist, int):
        return [int(chanlist)], False
    if isinstance(chanlist, (list, tuple)):
        out = []
        for c in chanlist:
            if not isinstance(c, int):
                raise ValueError('Channel must be an integer')
            out.append(int(c))
        return out, True
    raise ValueError(msg)


def setup(channel, direction, pull_up_down=PUD_OFF, initial=-1):
    direction, pud, initial = _i(direction), _i(pull_up_down), _i(initial)
    if isinstance(channel, int):
        chans = None
    elif isinstance(channel, (list, tuple)):
        chans = channel
    else:
        raise ValueError('Channel must be an integer or list/tuple of integers')
    if direction not in (IN, OUT):
        raise ValueError('An invalid direction was passed to setup()')
    if direction == OUT and pud != PUD_OFF:
        raise ValueError('pull_up_down parameter is not valid for outputs')
    if direction == IN and initial != -1:
        raise ValueError('initial parameter is not valid for inputs')
    if pud not in (PUD_OFF, PUD_DOWN, PUD_UP):
        raise ValueError('Invalid value for pull_up_down - should be either PUD_OFF, PUD_UP or PUD_DOWN')

    def setup_one(ch):
        gpio = _get_gpio_number(ch)
        func = _soc_function(gpio)
        if _gpio_warnings and ((func != 0 and func != 1) or (_gpio_direction[gpio] == -1 and func == 1)):
            _warnings.warn('This channel is already in use, continuing anyway.  Use GPIO.setwarnings(False) to disable warnings.',
                           RuntimeWarning, stacklevel=3)
            b = _get_board()
            what = {3: 'SPI1', 4: 'its ALT0 function (I2C/SPI/UART)'}.get(func, 'an output set by another program')
            b.warn('inuse%d' % gpio, 'GPIO%d (%s) was in use by %s; RPi.GPIO took it over as a plain GPIO. '
                   'That device/bus no longer works on this pin until reboot or reconfiguration.'
                   % (gpio, b.pin_label(gpio), what), level='info', category='wiring')
        if _gpio_warnings and gpio in (2, 3) and pud in (PUD_UP, PUD_DOWN):
            _warnings.warn('A physical pull up resistor is fitted on this channel!', RuntimeWarning, stacklevel=3)
        board = _get_board()
        if direction == OUT:
            board.setup_line(gpio, 'out', value=initial if initial in (LOW, HIGH) else None, owner='RPi.GPIO')
        else:
            board.setup_line(gpio, 'in', pull=_PULLS[pud], owner='RPi.GPIO')
        _gpio_direction[gpio] = direction

    if chans is None:
        setup_one(channel)
    else:
        for c in chans:
            if not isinstance(c, int):
                raise ValueError('Channel must be an integer')
            setup_one(int(c))


def output(channel, value):
    if isinstance(channel, int):
        chans = None
    elif isinstance(channel, (list, tuple)):
        chans = list(channel)
    else:
        raise ValueError('Channel must be an integer or list/tuple of integers')
    if isinstance(value, int):
        values = None
    elif isinstance(value, (list, tuple)):
        values = list(value)
    else:
        raise ValueError('Value must be an integer/boolean or a list/tuple of integers/booleans')
    chancount = -1 if chans is None else len(chans)
    valuecount = -1 if values is None else len(values)
    if (chancount != -1 and chancount != valuecount and valuecount != -1) or (chancount == -1 and valuecount != -1):
        raise RuntimeError('Number of channels != number of values')

    def output_one(ch, v):
        gpio = _get_gpio_number(ch)
        if _gpio_direction[gpio] != OUT:
            raise RuntimeError('The GPIO channel has not been set up as an OUTPUT')
        board = _get_board()
        if gpio in _pwms and _pwms[gpio]._running:
            return      # the PWM thread overwrites the level immediately
        board.write(gpio, 1 if v else 0)

    if chancount == -1:
        output_one(channel, value)
        return
    v = value
    for i, c in enumerate(chans):
        if not isinstance(c, int):
            raise ValueError('Channel must be an integer')
        if valuecount > 0:
            v = values[i]
            if not isinstance(v, int):
                raise ValueError('Value must be an integer or boolean')
        output_one(c, v)


def input(channel):
    gpio = _get_gpio_number(_i(channel))
    if _gpio_direction[gpio] not in (IN, OUT):
        raise RuntimeError('You must setup() the GPIO channel first')
    return HIGH if _get_board().read(gpio) else LOW


def gpio_function(channel):
    gpio = _get_gpio_number(_i(channel))
    f = _soc_function(gpio)
    if f == 0:
        return IN
    if f == 1:
        return OUT
    if f == 4:
        if gpio in (0, 1, 2, 3):
            return I2C
        if gpio in (7, 8, 9, 10, 11):
            return SPI
        if gpio in (12, 13):
            return HARD_PWM
        if gpio in (14, 15):
            return SERIAL
        return UNKNOWN
    if f == 3:
        return SPI if 16 <= gpio <= 21 else UNKNOWN
    if f == 2:
        return HARD_PWM if gpio in (18, 19) else UNKNOWN
    return UNKNOWN


def cleanup(channel=None):
    global _gpio_mode
    found = False
    board = _get_board()

    def cleanup_one(gpio):
        nonlocal found
        _event_cleanup(gpio)
        if _gpio_direction[gpio] != -1:
            p = _pwms.get(gpio)
            if p is not None:
                p._running = False
            board.release_line(gpio, 'off')
            _gpio_direction[gpio] = -1
            found = True

    if channel is None:
        _event_cleanup(None)
        for i in range(54):
            if _gpio_direction[i] != -1:
                p = _pwms.get(i)
                if p is not None:
                    p._running = False
                board.release_line(i, 'off')
                _gpio_direction[i] = -1
                found = True
        _gpio_mode = _MODE_UNKNOWN
    elif isinstance(channel, int):
        cleanup_one(_get_gpio_number(channel))
    elif isinstance(channel, (list, tuple)):
        for c in channel:
            if not isinstance(c, int):
                raise ValueError('Channel must be an integer')
            cleanup_one(_get_gpio_number(c))
    else:
        raise ValueError('Channel must be an integer or list/tuple of integers')
    if not found and _gpio_warnings:
        _warnings.warn('No channels have been set up yet - nothing to clean up!  Try cleaning up at the end of your program instead!',
                       RuntimeWarning, stacklevel=2)


# ------------------------------------------------------------------ events
class _Edge:
    def __init__(self, gpio, edge, bouncetime):
        self.gpio = gpio
        self.edge = edge
        self.bouncetime = bouncetime
        self.lastcall = 0.0
        self.thread_added = False
        self.callbacks = []
        self.waiter = None
        self.listener = self._on_change
        _get_board().add_listener(gpio, self.listener)

    def matches(self, level):
        return self.edge == _BOTH_EDGE or (self.edge == _RISING_EDGE and level) or \
            (self.edge == _FALLING_EDGE and not level)

    def debounce_ok(self, ts):
        if self.bouncetime == -666 or self.lastcall == 0 or ts - self.lastcall > self.bouncetime / 1000.0 \
                or self.lastcall > ts:
            self.lastcall = ts
            return True
        return False

    def _on_change(self, gpio, level, ts):
        if not self.matches(level):
            return
        if self.thread_added:
            _events.put((self, ts))
        w = self.waiter
        if w is not None and not w.is_set():
            if self.debounce_ok(ts):
                w.set()

    def remove(self):
        _get_board().remove_listener(self.gpio, self.listener)


_event_occurred = [False] * 54


def _poll_thread():
    while True:
        g, ts = _events.get()
        try:
            _handle_event(g, ts)
        finally:
            _events.task_done()


def _handle_event(g, ts):
    if g is None:
        return
    with _lock:
        if _edge.get(g.gpio) is not g or not g.thread_added:
            return
        ok = g.debounce_ok(ts)
        if ok:
            _event_occurred[g.gpio] = True
        callbacks = list(g.callbacks)
    if ok:
        for cb in callbacks:
            try:
                cb(_chan_from_gpio(g.gpio))
            except BaseException:
                _get_board().callback_error("callback thread")


def _ensure_thread():
    global _thread
    if _thread is None:
        _thread = _threading.Thread(target=_poll_thread, name='RPi.GPIO-events', daemon=True)
        _thread.start()


def _event_cleanup(gpio):
    with _lock:
        for g in list(_edge):
            if gpio is None or g == gpio:
                _edge.pop(g).remove()
                _event_occurred[g] = False


def _bookworm_edge_trap(what):
    b = _get_board()
    if not b.os_flag("rpigpio_edge_detection"):
        raise RuntimeError(what)
    b.portability("rpigpio_edges",
                  "RPi.GPIO edge detection (add_event_detect / wait_for_edge) works here, but RPi.GPIO 0.7.1 "
                  "on Raspberry Pi OS Bookworm (kernel 6.6+) fails with 'RuntimeError: Failed to add edge "
                  "detection'. Use gpiozero, the rpi-lgpio package, or poll GPIO.input(). "
                  "Try --os bookworm.")


def _check_edge(edge):
    edge = _i(edge) - 30
    if edge not in (_RISING_EDGE, _FALLING_EDGE, _BOTH_EDGE):
        raise ValueError('The edge must be set to RISING, FALLING or BOTH')
    return edge


_NO_CALLBACK = object()


def add_event_detect(gpio, edge, callback=_NO_CALLBACK, bouncetime=-666):
    channel, edge_v, bouncetime = _i(gpio), _i(edge), _i(bouncetime)
    if callback is not _NO_CALLBACK and not callable(callback):   # also None, as in the C library
        raise TypeError('Parameter must be callable')
    g = _get_gpio_number(channel)
    if _gpio_direction[g] != IN:
        raise RuntimeError('You must setup() the GPIO channel as an input first')
    edge_v = _check_edge(edge_v)
    if bouncetime <= 0 and bouncetime != -666:
        raise ValueError('Bouncetime must be greater than 0')
    _bookworm_edge_trap('Failed to add edge detection')
    with _lock:
        e = _edge.get(g)
        if e is None:
            e = _Edge(g, edge_v, bouncetime)
            _edge[g] = e
        elif e.edge == edge_v:
            if (bouncetime != -666 and e.bouncetime != bouncetime) or e.thread_added:
                raise RuntimeError('Conflicting edge detection already enabled for this GPIO channel')
        else:
            raise RuntimeError('Conflicting edge detection already enabled for this GPIO channel')
        e.thread_added = True
        if callback is not _NO_CALLBACK:
            e.callbacks.append(callback)
    _ensure_thread()


def remove_event_detect(gpio):
    g = _get_gpio_number(_i(gpio))
    _event_cleanup(g)


def add_event_callback(gpio, callback):
    channel = _i(gpio)
    if not callable(callback):
        raise TypeError('Parameter must be callable')
    g = _get_gpio_number(channel)
    if _gpio_direction[g] != IN:
        raise RuntimeError('You must setup() the GPIO channel as an input first')
    with _lock:
        e = _edge.get(g)
        if e is None or not e.thread_added:
            raise RuntimeError('Add event detection using add_event_detect first before adding a callback')
        e.callbacks.append(callback)


def event_detected(channel):
    g = _get_gpio_number(_i(channel))
    with _lock:
        if _event_occurred[g]:
            _event_occurred[g] = False
            return True
        return False


def wait_for_edge(channel, edge, bouncetime=-666, timeout=-1):
    channel, edge_v, bouncetime, timeout = _i(channel), _i(edge), _i(bouncetime), _i(timeout)
    g = _get_gpio_number(channel)
    if _gpio_direction[g] != IN:
        raise RuntimeError('You must setup() the GPIO channel as an input first')
    edge_v = _check_edge(edge_v)
    if bouncetime <= 0 and bouncetime != -666:
        raise ValueError('Bouncetime must be greater than 0')
    if timeout <= 0 and timeout != -1:
        raise ValueError('Timeout must be greater than 0')
    _bookworm_edge_trap('Error waiting for edge')
    with _lock:
        e = _edge.get(g)
        if e is not None and e.callbacks:
            raise RuntimeError('Conflicting edge detection events already exist for this GPIO channel')
        if e is None:
            e = _Edge(g, edge_v, bouncetime)
            _edge[g] = e
        elif e.edge == edge_v:
            if e.bouncetime != -666 and e.bouncetime != bouncetime:
                raise RuntimeError('Conflicting edge detection events already exist for this GPIO channel')
        else:
            e.edge, e.bouncetime = edge_v, bouncetime
        ev = _threading.Event()
        e.waiter = ev
    deadline = None if timeout == -1 else _time.monotonic() + timeout / 1000.0
    try:
        while True:
            remaining = 0.05 if deadline is None else min(0.05, deadline - _time.monotonic())
            if remaining <= 0:
                return None
            if ev.wait(remaining):
                return channel
    finally:
        e.waiter = None


# ------------------------------------------------------------------ software PWM
class PWM(object):
    """Software PWM (soft_pwm.c). Timing is modelled analytically by the emulator."""

    def __init__(self, channel, frequency):
        channel = _i(channel)
        frequency = float(frequency)
        gpio = _get_gpio_number(channel)
        if gpio in _pwms and _pwms[gpio]._alive:
            raise RuntimeError('A PWM object already exists for this GPIO channel')
        if _gpio_direction[gpio] != OUT:
            raise RuntimeError('You must setup() the GPIO channel as an output first')
        if frequency <= 0.0:
            raise ValueError('frequency must be greater than 0.0')
        self._gpio = gpio
        self._freq = frequency
        self._dc = 0.0
        self._running = False
        self._alive = True
        _pwms[gpio] = self

    def _apply(self):
        if self._running:
            _get_board().set_pwm(self._gpio, self._freq, self._dc / 100.0)

    def start(self, dutycycle):
        dutycycle = float(dutycycle)
        if dutycycle < 0.0 or dutycycle > 100.0:
            raise ValueError('dutycycle must have a value from 0.0 to 100.0')
        self._dc = dutycycle
        if not self._running:
            self._running = True
        self._apply()

    def ChangeDutyCycle(self, dutycycle):
        dutycycle = float(dutycycle)
        if dutycycle < 0.0 or dutycycle > 100.0:
            raise ValueError('dutycycle must have a value from 0.0 to 100.0')
        self._dc = dutycycle
        self._apply()

    def ChangeFrequency(self, frequency):
        frequency = float(frequency)
        if frequency <= 0.0:
            raise ValueError('frequency must be greater than 0.0')
        self._freq = frequency
        self._apply()

    def stop(self):
        if self._running:
            self._running = False
            b = _get_board()
            if b.lines[self._gpio].direction == 'out':
                b.set_pwm(self._gpio, None)
        self._alive = False
        if _pwms.get(self._gpio) is self:
            del _pwms[self._gpio]

    def __del__(self):
        try:
            self.stop()
        except Exception:
            pass


def _emu_reset():
    """Emulator helper (not part of RPi.GPIO): forget all state, as a new process would."""
    global _gpio_mode, _gpio_warnings
    _event_cleanup(None)
    for p in list(_pwms.values()):
        p._running = False
    _pwms.clear()
    _gpio_mode = _MODE_UNKNOWN
    _gpio_warnings = 1
    for i in range(54):
        _gpio_direction[i] = -1
        _event_occurred[i] = False
