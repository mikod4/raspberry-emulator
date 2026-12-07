"""Blinka `board` for the Raspberry Pi 4 Model B (40-pin header)."""
import microcontroller as _mc

board_id = "RASPBERRY_PI_4B"

for _n in range(28):
    globals()["D%d" % _n] = getattr(_mc.pin, "D%d" % _n)

SDA, SCL = D2, D3
CE1, CE0 = D7, D8
MISO, MOSI, SCLK, SCK = D9, D10, D11, D11
TXD, RXD, TX, RX = D14, D15, D14, D15
MISO_1, MOSI_1, SCLK_1, SCK_1 = D19, D20, D21, D21
CE0_1, CE1_1, CE2_1 = D18, D17, D16
ID_SD, ID_SC = D0, D1

_i2c = None
_spi = None


def I2C():
    global _i2c
    import busio
    if _i2c is None:
        _i2c = busio.I2C(SCL, SDA)
    return _i2c


def SPI():
    global _spi
    import busio
    if _spi is None:
        _spi = busio.SPI(SCLK, MOSI, MISO)
    return _spi
