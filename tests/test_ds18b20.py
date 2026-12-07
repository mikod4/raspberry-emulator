import glob
import os
import pathlib
import time

import pytest

from rpi_lab_emu.devices.ds18b20 import crc8_maxim


def crc8_independent(data):
    # table-driven Dallas/Maxim CRC-8 (poly x^8+x^5+x^4+1)
    table = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0x8C if c & 1 else c >> 1
        table.append(c)
    crc = 0
    for b in data:
        crc = table[crc ^ b]
    return crc


def test_format_and_crc(emu):
    emu.ds18b20.set(temperature=23.125)
    devs = glob.glob("/sys/bus/w1/devices/28*")
    assert len(devs) == 1
    with open(devs[0] + "/w1_slave") as f:
        lines = f.readlines()
    assert len(lines) == 2
    assert lines[0] == "72 01 4b 46 7f ff 0e 10 57 : crc=57 YES\n"
    assert lines[1] == "72 01 4b 46 7f ff 0e 10 57 t=23125\n"
    sp = bytes.fromhex(lines[0].split(":")[0])
    assert crc8_independent(sp[:8]) == sp[8] == crc8_maxim(sp[:8])
    rom = emu.ds18b20.device.rom
    assert crc8_independent(rom[:7]) == rom[7]


@pytest.mark.parametrize("res,t,expected", [(12, -10.125, -10125), (12, 21.53, 21500), (11, 21.53, 21500),
                                            (10, 21.6, 21500), (9, 21.6, 21500), (9, 21.8, 22000),
                                            (12, -0.5, -500), (12, 125.0, 125000), (12, -55.0, -55000)])
def test_quantisation(emu, res, t, expected):
    emu.ds18b20.device.resolution = res
    emu.ds18b20.set(temperature=t)
    d = emu.ds18b20.device
    text = open(f"/sys/bus/w1/devices/{d.dirname}/w1_slave").read()
    assert text.endswith(f"t={expected}\n")


def test_conversion_time_blocks(emu):
    d = emu.ds18b20.device
    p = f"/sys/bus/w1/devices/{d.dirname}/w1_slave"
    t0 = time.monotonic()
    open(p).read()
    assert 0.74 < time.monotonic() - t0 < 1.0
    d.resolution = 9
    t0 = time.monotonic()
    open(p).read()
    assert 0.09 < time.monotonic() - t0 < 0.3


def test_sysfs_listing_and_attrs(emu):
    d = emu.ds18b20.device
    base = "/sys/bus/w1/devices"
    assert sorted(os.listdir(base)) == sorted([d.dirname, "w1_bus_master1"])
    assert os.path.isdir(base) and os.path.exists(base + "/" + d.dirname + "/w1_slave")
    assert pathlib.Path(base, d.dirname, "name").read_text() == d.dirname + "\n"
    assert open(base + "/w1_bus_master1/w1_master_slave_count").read() == "1\n"
    assert open(base + "/" + d.dirname + "/ext_power").read() == "1\n"
    with open(base + "/" + d.dirname + "/resolution", "w") as f:
        f.write("10")
    assert d.resolution == 10
    names = [e.name for e in os.scandir(base)]
    assert d.dirname in names
    assert [p.name for p in pathlib.Path(base).glob("28-*")] == [d.dirname]
    emu.ds18b20.set(temperature=19.5)
    assert open(base + "/" + d.dirname + "/temperature").read() == "19500\n"


def test_crc_fault(emu):
    d = emu.ds18b20.device
    d.fault_crc = True
    d.resolution = 9
    text = open(f"/sys/bus/w1/devices/{d.dirname}/w1_slave").read()
    assert text.splitlines()[0].endswith("NO")


@pytest.mark.emu(overrides=["interfaces.w1=false"])
def test_w1_disabled(emu):
    assert not os.path.exists("/sys/bus/w1/devices")
    assert os.system("sudo modprobe w1-gpio") == 0
    assert glob.glob("/sys/bus/w1/devices/28*") == []


def test_w1thermsensor(emu):
    emu.ds18b20.set(temperature=19.5)
    from w1thermsensor import W1ThermSensor, Unit
    s = W1ThermSensor()
    assert s.id == emu.ds18b20.device.dirname[3:]
    assert s.get_temperature() == pytest.approx(19.5)
    assert s.get_temperature(Unit.DEGREES_F) == pytest.approx(67.1)
    assert len(W1ThermSensor.get_available_sensors()) == 1
    s.set_resolution(9)
    assert emu.ds18b20.device.resolution == 9
    assert s.get_resolution() == 9


def test_untouched_regular_io(tmp_path):
    p = tmp_path / "x.txt"
    with open(p, "w") as f:
        f.write("hello")
    assert open(p).read() == "hello"
    assert os.listdir(tmp_path) == ["x.txt"]
    assert os.path.exists(p) and os.path.isfile(p) and not os.path.isdir(p)
    assert pathlib.Path(p).read_text() == "hello"
    assert glob.glob(str(tmp_path / "*.txt")) == [str(p)]
    assert os.stat(p).st_size == 5


def test_proc_and_dev(emu):
    assert open("/proc/device-tree/model").read() == "Raspberry Pi 4 Model B Rev 1.4\x00"
    assert "Revision\t: c03114" in open("/proc/cpuinfo").read()
    assert os.path.exists("/dev/spidev1.2") and os.path.exists("/dev/i2c-1")
    assert not os.path.exists("/dev/i2c-0")
