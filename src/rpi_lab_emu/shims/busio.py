"""Blinka `busio` (I2C, SPI) on top of the emulated buses."""
import threading as _threading

from rpi_lab_emu.board import get_board as _get_board


class _Lockable:
    def __init__(self):
        self._locked = False
        self._mutex = _threading.Lock()

    def try_lock(self):
        with self._mutex:
            if self._locked:
                return False
            self._locked = True
            return True

    def unlock(self):
        with self._mutex:
            if self._locked:
                self._locked = False
            else:
                raise ValueError("Not locked")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()


class I2C(_Lockable):
    def __init__(self, scl, sda, frequency=100000):
        super().__init__()
        if (scl.id, sda.id) != (3, 2):
            raise ValueError("No Hardware I2C on (scl,sda)={}\nValid I2C ports: ((1, SCL, SDA),)".format((scl, sda)))
        if not _get_board().interface_enabled("i2c"):
            raise FileNotFoundError(2, "No such file or directory", "/dev/i2c-1")

    def deinit(self):
        pass

    def scan(self):
        found = []
        for addr in range(0x03, 0x78):
            try:
                _get_board().i2c_transfer(addr, [("r", 1)])
                found.append(addr)
            except OSError:
                pass
        return found

    def writeto(self, address, buffer, *, start=0, end=None):
        if isinstance(buffer, str):
            buffer = bytes(ord(x) for x in buffer)
        end = len(buffer) if end is None else end
        _get_board().i2c_transfer(address, [("w", bytes(buffer[start:end]))])

    def readfrom_into(self, address, buffer, *, start=0, end=None):
        end = len(buffer) if end is None else end
        data = _get_board().i2c_transfer(address, [("r", end - start)])[0]
        buffer[start:end] = data

    def writeto_then_readfrom(self, address, buffer_out, buffer_in, *, out_start=0, out_end=None,
                              in_start=0, in_end=None, stop=False):
        out_end = len(buffer_out) if out_end is None else out_end
        in_end = len(buffer_in) if in_end is None else in_end
        res = _get_board().i2c_transfer(address, [("w", bytes(buffer_out[out_start:out_end])),
                                                  ("r", in_end - in_start)])
        buffer_in[in_start:in_end] = res[0]


class SPI(_Lockable):
    def __init__(self, clock, MOSI=None, MISO=None):
        super().__init__()
        ports = {11: 0, 21: 1}
        if clock.id not in ports:
            raise ValueError("No Hardware SPI on (SCLK, MOSI, MISO)={}".format((clock, MOSI, MISO)))
        import spidev
        self._port = ports[clock.id]
        self._spi = spidev.SpiDev()
        self._spi.open(self._port, 0)
        self._spi.no_cs = True          # Blinka toggles chip select itself (DigitalInOut)
        self._spi.max_speed_hz = 100000
        self.baudrate = 100000
        self.polarity = self.phase = 0
        self.bits = 8

    @property
    def frequency(self):
        return self.baudrate

    def configure(self, *, baudrate=100000, polarity=0, phase=0, bits=8):
        self.baudrate, self.polarity, self.phase, self.bits = baudrate, polarity, phase, bits
        self._spi.max_speed_hz = int(baudrate)
        self._spi.mode = (polarity << 1) | phase

    def deinit(self):
        self._spi.close()

    def write(self, buf, start=0, end=None):
        end = len(buf) if end is None else end
        self._spi.writebytes2(bytes(buf[start:end]))

    def readinto(self, buf, start=0, end=None, write_value=0):
        end = len(buf) if end is None else end
        data = self._spi.xfer3([write_value] * (end - start))
        buf[start:end] = bytes(data)

    def write_readinto(self, buffer_out, buffer_in, out_start=0, out_end=None, in_start=0, in_end=None):
        out_end = len(buffer_out) if out_end is None else out_end
        in_end = len(buffer_in) if in_end is None else in_end
        data = self._spi.xfer3(list(bytes(buffer_out[out_start:out_end])))
        buffer_in[in_start:in_end] = bytes(data)[: in_end - in_start]


class UART:
    def __init__(self, *a, **k):
        raise RuntimeError("UART is not connected on the lab kit (GPIO14/15 are free)")
