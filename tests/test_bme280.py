import time

import pytest

from rpi_lab_emu.devices import bme280 as model

GRID = [(t, p, h) for t in (-40.0, -5.5, 0.0, 22.0, 37.3, 85.0)
        for p in (300.0, 700.0, 1013.25, 1100.0) for h in (0.0, 45.0, 100.0)]


@pytest.fixture
def quiet(emu):
    cfg = emu.board.config["bme280"]
    cfg["noise_t"] = cfg["noise_p"] = cfg["noise_h"] = 0.0
    return emu


def test_chip_id_and_missing_address(emu):
    from smbus2 import SMBus
    with SMBus(1) as bus:
        assert bus.read_byte_data(0x76, 0xD0) == 0x60
        with pytest.raises(OSError) as e:
            bus.read_byte_data(0x77, 0xD0)
        assert e.value.errno == 121 and "Remote I/O error" in str(e.value)


def test_other_bus_missing(emu):
    from smbus2 import SMBus
    with pytest.raises(FileNotFoundError):
        SMBus(0)


def test_skipped_and_reset_values(emu):
    from smbus2 import SMBus
    bus = SMBus(1)
    d = bus.read_i2c_block_data(0x76, 0xF7, 8)
    assert d == [0x80, 0, 0, 0x80, 0, 0, 0x80, 0]
    bus.write_byte_data(0x76, 0xF4, (1 << 5) | 1)     # T only, forced
    time.sleep(0.02)
    d = bus.read_i2c_block_data(0x76, 0xF7, 8)
    assert d[0:3] == [0x80, 0, 0] and d[6:8] == [0x80, 0]
    assert d[3:6] != [0x80, 0, 0]
    bus.write_byte_data(0x76, 0xE0, 0xB6)
    assert bus.read_byte_data(0x76, 0xF4) == 0


def test_forced_timing_and_ctrl_hum_latch(emu):
    from smbus2 import SMBus
    bus = SMBus(1)
    bus.write_byte_data(0x76, 0xF2, 5)          # x16 humidity - latched only by the F4 write
    bus.write_byte_data(0x76, 0xF4, (5 << 5) | (5 << 2) | 1)
    t0 = time.monotonic()
    assert bus.read_byte_data(0x76, 0xF3) & 0x08
    while bus.read_byte_data(0x76, 0xF3) & 0x08:
        pass
    dt = time.monotonic() - t0
    expected = (1.25 + 2.3 * 16 + 2.3 * 16 + 0.575 + 2.3 * 16 + 0.575) / 1000
    assert expected * 0.9 < dt < expected + 0.03
    assert bus.read_byte_data(0x76, 0xF4) & 3 == 0     # back to sleep
    assert bus.read_i2c_block_data(0x76, 0xFD, 2) != [0x80, 0]


def test_normal_mode_period(emu):
    from smbus2 import SMBus
    bus = SMBus(1)
    bus.write_byte_data(0x76, 0xF5, 0 << 5)     # t_sb 0.5 ms
    bus.write_byte_data(0x76, 0xF4, (1 << 5) | (1 << 2) | 3)
    time.sleep(0.05)
    assert bus.read_i2c_block_data(0x76, 0xF7, 3) != [0x80, 0, 0]


def _ref_read(bus):
    raw = bus.read_i2c_block_data(0x76, 0xF7, 8)
    aP = (raw[0] << 12) | (raw[1] << 4) | (raw[2] >> 4)
    aT = (raw[3] << 12) | (raw[4] << 4) | (raw[5] >> 4)
    aH = (raw[6] << 8) | raw[7]
    c1 = bus.read_i2c_block_data(0x76, 0x88, 26)
    c2 = bus.read_i2c_block_data(0x76, 0xE1, 7)
    import struct
    T1, T2, T3, P1, P2, P3, P4, P5, P6, P7, P8, P9 = struct.unpack("<HhhHhhhhhhhh", bytes(c1[:24]))
    H1 = c1[25]
    H2, H3 = struct.unpack("<hB", bytes(c2[:3]))
    H4 = (struct.unpack("b", bytes([c2[3]]))[0] << 4) | (c2[4] & 0x0F)
    H5 = (struct.unpack("b", bytes([c2[5]]))[0] << 4) | (c2[4] >> 4)
    H6 = struct.unpack("b", bytes([c2[6]]))[0]
    cal = dict(T1=T1, T2=T2, T3=T3, P1=P1, P2=P2, P3=P3, P4=P4, P5=P5, P6=P6, P7=P7, P8=P8, P9=P9,
               H1=H1, H2=H2, H3=H3, H4=H4, H5=H5, H6=H6)
    t, tf = model.comp_t_int(aT, cal)
    return t / 100.0, model.comp_p_int64(aP, tf, cal) / 25600.0, model.comp_h_int(aH, tf, cal) / 1024.0


def test_roundtrip_three_drivers(quiet):
    emu = quiet
    import bme280 as rpi_bme280
    from smbus2 import SMBus
    import board
    from adafruit_bme280 import basic as adafruit_bme280
    bus = SMBus(1)
    cal = rpi_bme280.load_calibration_params(bus, 0x76)
    ada = adafruit_bme280.Adafruit_BME280_I2C(board.I2C(), address=0x76)
    for t, p, h in GRID:
        emu.bme280.set(temperature=t, pressure=p, humidity=h)
        s = rpi_bme280.sample(bus, 0x76, cal)
        assert s.temperature == pytest.approx(t, abs=0.01)
        # RPi.bme280 samples at x1 oversampling: 16-bit pressure (2.62 Pa steps, datasheet 3.5.1)
        assert s.pressure == pytest.approx(p, abs=0.03)
        assert s.humidity == pytest.approx(h, abs=0.1)
        assert ada.temperature == pytest.approx(t, abs=0.01)
        assert ada.pressure == pytest.approx(p, abs=0.011)
        assert ada.relative_humidity == pytest.approx(h, abs=0.1)
        bus.write_byte_data(0x76, 0xF2, 1)
        bus.write_byte_data(0x76, 0xF4, (5 << 5) | (5 << 2) | 1)
        time.sleep(0.12)
        rt, rp, rh = _ref_read(bus)
        assert rt == pytest.approx(t, abs=0.011)
        assert rp == pytest.approx(p, abs=0.011)
        assert rh == pytest.approx(h, abs=0.1)


def test_i2cdetect_table(emu):
    from rpi_lab_emu.cli import i2cdetect_table
    out = i2cdetect_table(emu.board)
    assert out.splitlines()[0] == "     0  1  2  3  4  5  6  7  8  9  a  b  c  d  e  f"
    assert "70: -- -- -- -- -- -- 76 --" in out


def test_fault_absent(emu):
    from smbus2 import SMBus
    emu.bme280.device.fault_absent = True
    with pytest.raises(OSError):
        SMBus(1).read_byte_data(0x76, 0xD0)
