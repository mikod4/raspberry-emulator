"""py-spidev compatible module routed to the emulated SPI0/SPI1 controllers."""
from rpi_lab_emu.board import get_board as _get_board

__version__ = "3.6"
_MAX = 4096
_ENABLED = {(0, 0): "spi0", (0, 1): "spi0", (1, 0): "spi1", (1, 1): "spi1", (1, 2): "spi1"}


def _bytes(values):
    out = bytearray()
    for v in values:
        if not isinstance(v, int) or not 0 <= v <= 255:
            raise TypeError("Non-Int/Long value in arguments: %x." % (id(v) & 0xFFFFFFFF))
        out.append(v)
    return out


class SpiDev(object):
    def __init__(self, bus=None, client=None):
        self._bus = self._dev = None
        self._open = False
        self._mode = 0
        self._bpw = 8
        self._speed = 125000000
        self.lsbfirst = False
        self.cshigh = False
        self.threewire = False
        self.loop = False
        self.no_cs = False
        if bus is not None:
            self.open(bus, client if client is not None else 0)

    def open(self, bus, device):
        key = (int(bus), int(device))
        name = _ENABLED.get(key)
        if name is None or not _get_board().interface_enabled(name):
            raise FileNotFoundError(2, "No such file or directory")
        self._bus, self._dev = key
        self._open = True
        self._speed = 125000000

    def close(self):
        self._open = False

    def fileno(self):
        return 3 + (self._bus or 0) * 4 + (self._dev or 0) if self._open else -1

    def _check(self):
        if not self._open:
            raise OSError(9, "Bad file descriptor")

    # -- attributes
    @property
    def mode(self):
        return self._mode

    @mode.setter
    def mode(self, v):
        if not isinstance(v, int) or not 0 <= v <= 3:
            raise TypeError("The mode attribute must be an integer between 0 and 3.")
        self._mode = v

    @property
    def bits_per_word(self):
        return self._bpw

    @bits_per_word.setter
    def bits_per_word(self, v):
        if not isinstance(v, int) or not 8 <= v <= 16:
            raise TypeError("The bits_per_word attribute must be an integer between 8 and 16.")
        self._bpw = v

    @property
    def max_speed_hz(self):
        return self._speed

    @max_speed_hz.setter
    def max_speed_hz(self, v):
        if not isinstance(v, int):
            raise TypeError("The max_speed_hz attribute must be an integer")
        self._speed = v

    # -- transfers
    def _xfer(self, data):
        self._check()
        return _get_board().spi_transfer(self._bus, self._dev, bytes(data), no_cs=self.no_cs)

    def xfer(self, values, speed_hz=0, delay_usecs=0, bits_per_word=0):
        values = list(values)
        if len(values) > _MAX:
            raise OverflowError("Argument list size exceeds %d bytes." % _MAX)
        return list(self._xfer(_bytes(values)))

    xfer2 = xfer

    def xfer3(self, values, speed_hz=0, delay_usecs=0, bits_per_word=0):
        data = _bytes(list(values))
        out = bytearray()
        for i in range(0, len(data), _MAX):
            out += self._xfer(data[i:i + _MAX])
        return tuple(out)

    def writebytes(self, values):
        values = list(values)
        if len(values) > _MAX:
            raise OverflowError("Argument list size exceeds %d bytes." % _MAX)
        self._xfer(_bytes(values))

    def writebytes2(self, values):
        try:
            data = bytes(memoryview(values).cast("B"))
        except TypeError:
            data = _bytes(list(values))
        for i in range(0, len(data), _MAX):
            self._xfer(data[i:i + _MAX])

    def readbytes(self, length):
        if length > _MAX:
            raise OverflowError("Argument list size exceeds %d bytes." % _MAX)
        return list(self._xfer(bytes(length)))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False
