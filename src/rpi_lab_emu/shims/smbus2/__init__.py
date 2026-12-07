"""smbus2 compatible module routed to the emulated I2C1 bus."""
import os as _os

from rpi_lab_emu.board import get_board as _get_board

__version__ = "0.4.3"
I2C_SMBUS_BLOCK_MAX = 32


class i2c_msg(object):
    def __init__(self, addr, flags, buf):
        self.addr, self.flags = addr, flags
        self.buf = bytearray(buf)

    @property
    def len(self):
        return len(self.buf)

    @staticmethod
    def read(address, length):
        return i2c_msg(address, 1, bytes(length))

    @staticmethod
    def write(address, buf):
        if isinstance(buf, str):
            buf = buf.encode()
        return i2c_msg(address, 0, bytes(bytearray(buf)))

    def __iter__(self):
        return iter(self.buf)

    def __len__(self):
        return len(self.buf)

    def __bytes__(self):
        return bytes(self.buf)

    def __repr__(self):
        return "i2c_msg(%d,%d,%r)" % (self.addr, self.flags, bytes(self.buf))

    def __str__(self):
        return bytes(self.buf).decode(errors="replace")


class SMBus(object):
    def __init__(self, bus=None, force=False):
        self.fd = None
        self.funcs = 0
        self.address = None
        self.force = force
        self._bus = None
        if bus is not None:
            self.open(bus)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def open(self, bus):
        if isinstance(bus, int):
            path = "/dev/i2c-%d" % bus
        elif isinstance(bus, str):
            path = bus
        else:
            raise TypeError("Unexpected type(bus)={}".format(type(bus)))
        if path != "/dev/i2c-1" or not _get_board().interface_enabled("i2c"):
            raise FileNotFoundError(2, "No such file or directory", path)
        self.fd = 3
        self._bus = 1

    def close(self):
        self.fd = None

    def _io(self, addr, msgs):
        if self.fd is None:
            raise OSError(9, "Bad file descriptor")
        self.address = addr
        return _get_board().i2c_transfer(addr, msgs)

    def write_quick(self, i2c_addr, force=None):
        self._io(i2c_addr, [("w", b"")])

    def read_byte(self, i2c_addr, force=None):
        return self._io(i2c_addr, [("r", 1)])[0][0]

    def write_byte(self, i2c_addr, value, force=None):
        self._io(i2c_addr, [("w", bytes([value & 0xFF]))])

    def read_byte_data(self, i2c_addr, register, force=None):
        return self._io(i2c_addr, [("w", bytes([register])), ("r", 1)])[0][0]

    def write_byte_data(self, i2c_addr, register, value, force=None):
        self._io(i2c_addr, [("w", bytes([register, value & 0xFF]))])

    def read_word_data(self, i2c_addr, register, force=None):
        d = self._io(i2c_addr, [("w", bytes([register])), ("r", 2)])[0]
        return d[0] | (d[1] << 8)

    def write_word_data(self, i2c_addr, register, value, force=None):
        self._io(i2c_addr, [("w", bytes([register, value & 0xFF, (value >> 8) & 0xFF]))])

    def process_call(self, i2c_addr, register, value, force=None):
        d = self._io(i2c_addr, [("w", bytes([register, value & 0xFF, (value >> 8) & 0xFF])), ("r", 2)])[0]
        return d[0] | (d[1] << 8)

    def read_block_data(self, i2c_addr, register, force=None):
        d = self._io(i2c_addr, [("w", bytes([register])), ("r", I2C_SMBUS_BLOCK_MAX + 1)])[0]
        return list(d[1:1 + min(d[0], I2C_SMBUS_BLOCK_MAX)])

    def write_block_data(self, i2c_addr, register, data, force=None):
        if len(data) > I2C_SMBUS_BLOCK_MAX:
            raise ValueError("Data length cannot exceed %d bytes" % I2C_SMBUS_BLOCK_MAX)
        self._io(i2c_addr, [("w", bytes([register, len(data)]) + bytes(data))])

    def read_i2c_block_data(self, i2c_addr, register, length, force=None):
        if length > I2C_SMBUS_BLOCK_MAX:
            raise ValueError("Desired block length over %d bytes" % I2C_SMBUS_BLOCK_MAX)
        return list(self._io(i2c_addr, [("w", bytes([register])), ("r", length)])[0])

    def write_i2c_block_data(self, i2c_addr, register, data, force=None):
        if len(data) > I2C_SMBUS_BLOCK_MAX:
            raise ValueError("Data length cannot exceed %d bytes" % I2C_SMBUS_BLOCK_MAX)
        self._io(i2c_addr, [("w", bytes([register]) + bytes(data))])

    def i2c_rdwr(self, *i2c_msgs):
        # messages to one address form one combined transaction (repeated start)
        for m in i2c_msgs:
            if m.flags & 1:
                m.buf[:] = self._io(m.addr, [("r", len(m.buf))])[0]
            else:
                self._io(m.addr, [("w", bytes(m.buf))])

    def enable_pec(self, enable=True):
        pass

    pec = 0
