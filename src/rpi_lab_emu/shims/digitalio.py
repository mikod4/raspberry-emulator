"""Blinka `digitalio` on top of the emulated GPIO lines."""
from rpi_lab_emu.board import get_board as _get_board


class _Enum:
    def __init__(self, name):
        self._name = name

    def __repr__(self):
        return self._name


class Direction:
    INPUT = _Enum("digitalio.Direction.INPUT")
    OUTPUT = _Enum("digitalio.Direction.OUTPUT")


class Pull:
    UP = _Enum("digitalio.Pull.UP")
    DOWN = _Enum("digitalio.Pull.DOWN")


class DriveMode:
    PUSH_PULL = _Enum("digitalio.DriveMode.PUSH_PULL")
    OPEN_DRAIN = _Enum("digitalio.DriveMode.OPEN_DRAIN")


class DigitalInOut:
    def __init__(self, pin):
        self._pin = pin
        self._n = pin.id
        self._direction = Direction.INPUT
        self._pull = None
        self._drive = DriveMode.PUSH_PULL
        _get_board().setup_line(self._n, "in", pull="off", owner="digitalio")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def deinit(self):
        _get_board().release_line(self._n, "off")

    def switch_to_output(self, value=False, drive_mode=DriveMode.PUSH_PULL):
        self._direction = Direction.OUTPUT
        self._drive = drive_mode
        _get_board().setup_line(self._n, "out", value=bool(value), owner="digitalio")

    def switch_to_input(self, pull=None):
        self._direction = Direction.INPUT
        self.pull = pull

    @property
    def direction(self):
        return self._direction

    @direction.setter
    def direction(self, d):
        if d is Direction.OUTPUT:
            self.switch_to_output()
        elif d is Direction.INPUT:
            self.switch_to_input()
        else:
            raise AttributeError("Not a Direction")

    @property
    def value(self):
        return bool(_get_board().read(self._n))

    @value.setter
    def value(self, v):
        if self._direction is not Direction.OUTPUT:
            raise AttributeError("Not an output")
        _get_board().write(self._n, bool(v))

    @property
    def pull(self):
        if self._direction is Direction.OUTPUT:
            raise AttributeError("Not an input")
        return self._pull

    @pull.setter
    def pull(self, p):
        if self._direction is Direction.OUTPUT:
            raise AttributeError("Not an input")
        self._pull = p
        name = "up" if p is Pull.UP else "down" if p is Pull.DOWN else "off"
        _get_board().setup_line(self._n, "in", pull=name, owner="digitalio")

    @property
    def drive_mode(self):
        if self._direction is Direction.INPUT:
            raise AttributeError("Not an output")
        return self._drive

    @drive_mode.setter
    def drive_mode(self, m):
        self._drive = m
