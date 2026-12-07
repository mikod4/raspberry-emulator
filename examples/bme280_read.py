# BME280 on I2C bus 1, address 0x76 - three ways to read it.
# Usage: python bme280_read.py [rpi|adafruit|raw]
import struct
import sys
import time

ADDR = 0x76
variant = sys.argv[1] if len(sys.argv) > 1 else "rpi"

if variant == "rpi":
    import smbus2
    import bme280
    bus = smbus2.SMBus(1)
    cal = bme280.load_calibration_params(bus, ADDR)
    for _ in range(3):
        d = bme280.sample(bus, ADDR, cal)
        print("%.2f C  %.2f hPa  %.1f %%RH" % (d.temperature, d.pressure, d.humidity))
        time.sleep(1)

elif variant == "adafruit":
    import board
    from adafruit_bme280 import basic as adafruit_bme280
    sensor = adafruit_bme280.Adafruit_BME280_I2C(board.I2C(), address=ADDR)
    for _ in range(3):
        print("%.2f C  %.2f hPa  %.1f %%RH" % (sensor.temperature, sensor.pressure, sensor.relative_humidity))
        time.sleep(1)

else:
    from smbus2 import SMBus
    bus = SMBus(1)
    print("chip id: 0x%02x" % bus.read_byte_data(ADDR, 0xD0))
    c = bytes(bus.read_i2c_block_data(ADDR, 0x88, 24))
    T1, T2, T3, P1, P2, P3, P4, P5, P6, P7, P8, P9 = struct.unpack("<HhhHhhhhhhhh", c)
    H1 = bus.read_byte_data(ADDR, 0xA1)
    e = bus.read_i2c_block_data(ADDR, 0xE1, 7)
    H2 = struct.unpack("<h", bytes(e[0:2]))[0]
    H3 = e[2]
    H4 = (struct.unpack("b", bytes([e[3]]))[0] << 4) | (e[4] & 0x0F)
    H5 = (struct.unpack("b", bytes([e[5]]))[0] << 4) | (e[4] >> 4)
    H6 = struct.unpack("b", bytes([e[6]]))[0]
    bus.write_byte_data(ADDR, 0xF2, 0x01)            # humidity x1
    for _ in range(3):
        bus.write_byte_data(ADDR, 0xF4, 0x25)        # T x1, P x1, forced mode
        while bus.read_byte_data(ADDR, 0xF3) & 0x08:
            time.sleep(0.002)
        d = bus.read_i2c_block_data(ADDR, 0xF7, 8)
        adc_p = (d[0] << 12) | (d[1] << 4) | (d[2] >> 4)
        adc_t = (d[3] << 12) | (d[4] << 4) | (d[5] >> 4)
        adc_h = (d[6] << 8) | d[7]
        v1 = (adc_t / 16384.0 - T1 / 1024.0) * T2
        v2 = ((adc_t / 131072.0 - T1 / 8192.0) ** 2) * T3
        t_fine = v1 + v2
        t = t_fine / 5120.0
        v1 = t_fine / 2.0 - 64000.0
        v2 = v1 * v1 * P6 / 32768.0 + v1 * P5 * 2.0
        v2 = v2 / 4.0 + P4 * 65536.0
        v1 = (P3 * v1 * v1 / 524288.0 + P2 * v1) / 524288.0
        v1 = (1.0 + v1 / 32768.0) * P1
        p = 1048576.0 - adc_p
        p = (p - v2 / 4096.0) * 6250.0 / v1
        p = p + (P9 * p * p / 2147483648.0 + p * P8 / 32768.0 + P7) / 16.0
        h = t_fine - 76800.0
        h = (adc_h - (H4 * 64.0 + H5 / 16384.0 * h)) * (H2 / 65536.0 * (1.0 + H6 / 67108864.0 * h * (1.0 + H3 / 67108864.0 * h)))
        h = max(0.0, min(100.0, h * (1.0 - H1 * h / 524288.0)))
        print("%.2f C  %.2f hPa  %.1f %%RH" % (t, p / 100, h))
        time.sleep(1)
