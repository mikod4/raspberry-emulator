"""Programmatic control API: `from rpi_lab_emu import emulator`.

Every device of the kit is reachable by its name: ``emulator.<name>`` (or
``emulator.device(name)``) returns what the device's ``api()`` hook returns.
"""
import time

from . import pinmap


class _Pin:
    def __init__(self, board, n):
        self._b, self.n = board, n

    @property
    def level(self):
        return self._b.read(self.n)

    @property
    def mode(self):
        return self._b.lines[self.n].mode_name()

    @property
    def floating(self):
        return self._b.lines[self.n].floating

    @property
    def pull(self):
        return self._b.lines[self.n].pull

    @property
    def label(self):
        return self._b.pin_label(self.n)


class _Facade:
    """Default api: the device itself, plus `.device` for symmetry with special facades."""

    def __init__(self, dev):
        object.__setattr__(self, "device", dev)

    def __getattr__(self, item):
        return getattr(self.device, item)

    def __setattr__(self, key, value):
        setattr(self.device, key, value)

    def __getitem__(self, i):
        return self.device[i]

    def __len__(self):
        return len(self.device)


class Emulator:
    """Thin facade over the board for tests and automation."""

    @property
    def board(self):
        from .board import get_board
        return get_board()

    @property
    def devices(self):
        return dict(self.board.devices)

    def device(self, name):
        try:
            dev = self.board.devices[name]
        except KeyError:
            raise KeyError(f"the kit has no device {name!r} (devices: {', '.join(self.board.devices)})") from None
        api = dev.api(self)
        return _Facade(dev) if api is dev else api

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self.device(name)
        except KeyError as e:
            raise AttributeError(str(e)) from None

    # -- buttons by name
    def press(self, button):
        self.board.devices[button].press()

    def release(self, button):
        self.board.devices[button].release()

    def click(self, button, duration=0.1):
        self.press(button)
        time.sleep(duration)
        self.release(button)

    def pin(self, n):
        return _Pin(self.board, n)

    def board_pin(self, physical):
        return _Pin(self.board, pinmap.BOARD_TO_BCM[physical])

    def reset(self):
        self.board.reset()


emulator = Emulator()
