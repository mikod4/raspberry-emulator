"""python-smbus (C extension) compatible module on top of the emulated I2C1 bus."""
from smbus2 import SMBus as _SMBus2


class SMBus(_SMBus2):
    def __init__(self, bus=-1):
        super().__init__(None if bus == -1 else bus)

    def read_i2c_block_data(self, addr, cmd, len=32):
        return super().read_i2c_block_data(addr, cmd, len)
