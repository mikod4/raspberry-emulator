"""A gpiozero pin factory backed by the emulated board.

The real gpiozero package runs unmodified on top of it. Debounce follows the
lgpio factory (the default on Raspberry Pi OS Bookworm): a level must stay
stable for ``bounce_time`` before it is reported.
"""
import queue
import threading

from gpiozero.exc import (PinFixedPull, PinInvalidBounce, PinInvalidFunction, PinInvalidPull,
                          PinInvalidState, PinSetInput)
from gpiozero.pins.local import LocalPiFactory, LocalPiPin

from .board import get_board, register_event_sink

_events = queue.Queue()
_thread = None
register_event_sink(lambda: _events.unfinished_tasks)


def _dispatch():
    while True:
        pin, ticks, state = _events.get()
        try:
            if pin._when_changed is not None:
                pin._call_when_changed(ticks, state)
        except Exception:
            get_board().callback_error("callback thread")
        finally:
            _events.task_done()


def _ensure_thread():
    global _thread
    if _thread is None:
        _thread = threading.Thread(target=_dispatch, name="gpiozero-emu-events", daemon=True)
        _thread.start()


class EmulatorPin(LocalPiPin):
    def __init__(self, factory, info):
        super().__init__(factory, info)
        self._pull = info.pull or "floating"
        self._frequency = None
        self._duty = None
        self._bounce = None
        self._edges = "both"
        self._listening = False
        self._reported = None
        claimed = self._board.kernel_claimed_pins()
        if self._number in claimed:
            self._board.portability(
                f"busy{self._number}",
                f"GPIO{self._number} is requested by the kernel ({claimed[self._number]}) on Raspberry Pi OS "
                f"Bookworm: gpiozero (lgpio) raises 'lgpio.error: GPIO busy' there. Use another pin or "
                f"change the overlay (e.g. dtoverlay=spi0-1cs / spi1-1cs). Try --os bookworm.")
        self._board.setup_line(self._number, "in", pull=self._pull_name(self._pull), owner="gpiozero")

    @property
    def _board(self):
        return get_board()

    @staticmethod
    def _pull_name(p):
        return {"up": "up", "down": "down", "floating": "off"}[p]

    def close(self):
        self.frequency = None
        self.when_changed = None
        self._board.release_line(self._number, "off")

    def output_with_state(self, state):
        self._pull = "floating"
        self._board.setup_line(self._number, "out", value=bool(state), owner="gpiozero")

    def input_with_pull(self, pull):
        if self.info.pull and pull != self.info.pull:
            raise PinFixedPull(f"{self!r} has a fixed pull resistor")
        if pull not in ("up", "down", "floating"):
            raise PinInvalidPull(f'invalid pull "{pull}" for pin {self!r}')
        self._pull = pull
        self._board.setup_line(self._number, "in", pull=self._pull_name(pull), owner="gpiozero")

    def _get_function(self):
        ln = self._board.lines[self._number]
        return "output" if ln.direction == "out" else "input"

    def _set_function(self, value):
        if value not in ("input", "output"):
            raise PinInvalidFunction(f'invalid function "{value}" for pin {self!r}')
        if value == "input":
            self._board.setup_line(self._number, "in", pull=self._pull_name(self._pull), owner="gpiozero")
        else:
            self._pull = "floating"
            self._board.setup_line(self._number, "out", owner="gpiozero")

    def _get_state(self):
        if self._frequency is not None:
            return self._duty
        return self._board.read(self._number)

    def _set_state(self, value):
        if self._frequency is not None:
            if not 0 <= value <= 1:
                raise PinInvalidState(f'invalid state "{value}" for pin {self!r}')
            self._duty = value
            self._board.set_pwm(self._number, self._frequency, value)
            return
        if self._get_function() != "output":
            raise PinSetInput(f"cannot set state of pin {self!r}")
        if not 0 <= value <= 1:
            raise PinInvalidState(f'invalid state "{value}" for pin {self!r}')
        self._board.write(self._number, bool(value))

    def _get_pull(self):
        return self._pull

    def _set_pull(self, value):
        if self.function != "input":
            raise PinFixedPull(f"cannot set pull on non-input pin {self!r}")
        self.input_with_pull(value)

    def _get_frequency(self):
        return self._frequency

    def _set_frequency(self, value):
        if self._frequency is None and value is not None:
            if self._get_function() != "output":
                self._set_function("output")
            self._frequency = value
            self._duty = 0
            self._board.set_pwm(self._number, value, 0)
        elif self._frequency is not None and value is not None:
            self._frequency = value
            self._board.set_pwm(self._number, value, self._duty or 0)
        elif self._frequency is not None and value is None:
            self._frequency = None
            self._duty = None
            self._board.set_pwm(self._number, None)

    def _get_bounce(self):
        return self._bounce

    def _set_bounce(self, value):
        if value is not None and value < 0:
            raise PinInvalidBounce("bounce must be 0 or greater")
        self._bounce = None if value is None else float(value)

    def _get_edges(self):
        return self._edges

    def _set_edges(self, value):
        self._edges = value

    # -- events
    def _on_change(self, n, level, ts):
        if self._bounce:
            self._board.scheduler.at(ts + self._bounce, self._debounced, level, ts)
            return
        self._report(level, ts)

    def _debounced(self, level, ts):
        ln = self._board.lines[self._number]
        if ln.level == level and ln.last_change <= ts:
            self._report(level, ts + self._bounce)

    def _report(self, level, ts):
        if self._reported == level and self._bounce:
            return
        self._reported = level
        if self._edges == "both" or (self._edges == "rising" and level) or \
                (self._edges == "falling" and not level):
            _events.put((self, ts, level))

    def _enable_event_detect(self):
        if not self._listening:
            self._reported = self._board.lines[self._number].level
            self._board.add_listener(self._number, self._on_change)
            self._listening = True
            _ensure_thread()

    def _disable_event_detect(self):
        if self._listening:
            self._board.remove_listener(self._number, self._on_change)
            self._listening = False

    def _call_when_changed(self, ticks=None, state=None):
        super()._call_when_changed(ticks, state)


class EmulatorFactory(LocalPiFactory):
    def __init__(self):
        super().__init__()
        self.pin_class = EmulatorPin

    def _get_revision(self):
        return 0xC03114

    def reset(self):
        """Forget all pins and reservations (used between test cases)."""
        for pin in list(self.pins.values()):
            try:
                pin.when_changed = None
            except Exception:
                pass
        self.pins.clear()
        self._reservations.clear()
