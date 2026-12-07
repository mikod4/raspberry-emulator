"""The kit is a list of plug-in devices: each can be removed, added or rewired by configuration."""
import glob
import json
import time
import urllib.request
from pathlib import Path

import pytest

from rpi_lab_emu.devices import REGISTRY, Device, register
from rpi_lab_emu.kit import DEFAULT_KIT
from rpi_lab_emu.server.app import GuiServer, start_server, widget_file
from tests.conftest import make_board

NAMES = [s["name"] for s in DEFAULT_KIT]


def kit(*items):
    return ["kit.add=[" + ", ".join(items) + "]"]


@pytest.mark.parametrize("name", NAMES)
def test_each_device_can_be_removed(tmp_path, name):
    b = make_board(tmp_path, [f'kit.disabled=["{name}"]'])
    assert name not in b.devices
    assert len(b.devices) == len(NAMES) - 1
    json.dumps(b.snapshot())                       # the GUI state still serialises
    srv = GuiServer(b)
    with pytest.raises(KeyError):
        srv.handle({"type": "device", "device": name, "action": "x"})
    b.reset()


@pytest.mark.emu(overrides=['kit.disabled=["bme280"]'])
def test_removed_i2c_device_gives_remote_io_error(emu):
    from smbus2 import SMBus
    with pytest.raises(OSError) as e:
        SMBus(1).read_byte_data(0x76, 0xD0)
    assert e.value.errno == 121


@pytest.mark.emu(overrides=['kit.disabled=["ds18b20"]'])
def test_removed_ds18b20_leaves_empty_w1_bus(emu):
    assert glob.glob("/sys/bus/w1/devices/28*") == []
    assert open("/sys/bus/w1/devices/w1_bus_master1/w1_master_slave_count").read() == "0\n"


@pytest.mark.emu(overrides=['kit.disabled=["strip"]'])
def test_removed_strip_nothing_connected(emu):
    from rpi_ws281x import Color, PixelStrip
    s = PixelStrip(8, 18)
    s.begin()
    s.setPixelColor(0, Color(1, 2, 3))
    s.show()
    assert any("no WS2812 strip" in l["msg"] for l in emu.board.log_lines)
    with pytest.raises(AttributeError, match="no device 'strip'"):
        emu.strip


@pytest.mark.emu(overrides=['kit.disabled=["rfid"]'])
def test_removed_rfid_reads_zero(emu):
    from mfrc522 import MFRC522
    assert MFRC522().Read_MFRC522(0x37) == 0x00


@pytest.mark.emu(overrides=['kit.disabled=["red"]'])
def test_removed_button_pin_is_free(emu):
    import RPi.GPIO as GPIO
    assert emu.board.pin_label(5) == "Free"
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    assert GPIO.input(5) == 1
    with pytest.raises(KeyError):
        emu.press("red")


@pytest.mark.realtime
@pytest.mark.emu(overrides=kit('{kind="button", name="blue", title="Blue button", pin=22, color="#3b82f6", key="b", gui={x=610, y=498}}'), bounce=False)
def test_add_a_button(emu):
    import RPi.GPIO as GPIO
    assert emu.board.pin_label(22) == "Blue button (to GND)"
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(22, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    got = []
    GPIO.add_event_detect(22, GPIO.FALLING, callback=got.append, bouncetime=100)
    emu.click("blue", 0.05)
    time.sleep(0.1)
    assert got == [22] and GPIO.input(22) == 1


@pytest.mark.emu(overrides=["red.pin=22"])
def test_rewire_a_button(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup([5, 22], GPIO.IN, pull_up_down=GPIO.PUD_UP)
    emu.press("red")
    time.sleep(0.01)
    assert (GPIO.input(5), GPIO.input(22)) == (1, 0)


@pytest.mark.emu(overrides=kit('{kind="ds18b20", name="outside", pin=4, serial="00000a1b2c3d", temperature=-7.5}'))
def test_second_ds18b20_on_the_bus(emu):
    from w1thermsensor import W1ThermSensor
    sensors = {s.id: s.get_temperature() for s in W1ThermSensor.get_available_sensors()}
    assert sensors["00000a1b2c3d"] == -7.5
    assert len(sensors) == 2
    assert open("/sys/bus/w1/devices/w1_bus_master1/w1_master_slave_count").read() == "2\n"


@pytest.mark.emu(overrides=kit('{kind="led_module", name="bar", channels=[22, "5V"], gui={x=160, y=300}}'))
def test_second_led_module(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(22, GPIO.OUT, initial=1)
    assert emu.bar[1].is_lit and emu.bar[2].is_lit and len(emu.bar) == 2


@register("test_tmp102")
class FakeTmp102(Device):
    """A minimal plug-in: I2C temperature sensor, register 0 = 12-bit temperature."""
    defaults = {"address": 0x48, "temperature": 25.0}

    @property
    def i2c_address(self):
        return int(self.p("address"))

    def pins(self):
        return {2: "TMP102 SDA", 3: "TMP102 SCL"}

    def present(self):
        return True

    def i2c_write(self, data):
        self.ptr = data[0] if data else 0

    def i2c_read(self, n):
        raw = int(self.p("temperature") * 16) << 4
        return [raw >> 8, raw & 0xFF][:n]

    def handle(self, msg):
        self.params["temperature"] = float(msg["temperature"])


@pytest.mark.emu(overrides=kit('{kind="test_tmp102", name="tmp", title="TMP102"}'))
def test_custom_device_kind(emu):
    from smbus2 import SMBus
    with SMBus(1) as bus:
        d = bus.read_i2c_block_data(0x48, 0, 2)
        assert ((d[0] << 4) | (d[1] >> 4)) / 16 == 25.0
        assert bus.read_byte_data(0x76, 0xD0) == 0x60          # BME280 still there
    GuiServer(emu.board).handle({"type": "device", "device": "tmp", "temperature": 30})
    assert emu.tmp.params["temperature"] == 30.0
    assert "TMP102 SDA" in emu.board.pin_label(2)
    from rpi_lab_emu.cli import i2cdetect_table
    assert " 48 " in i2cdetect_table(emu.board)


def test_unknown_kind_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="unknown device kind 'nope'"):
        make_board(tmp_path, kit('{kind="nope", name="x"}'))


def test_every_builtin_kind_has_a_widget():
    for kind, cls in REGISTRY.items():
        if kind.startswith("test_"):
            continue
        assert widget_file(cls).exists(), kind


def test_gui_endpoints_follow_the_kit(tmp_path):
    b = make_board(tmp_path, ['kit.disabled=["buzzer", "strip"]'] +
                   kit('{kind="button", name="blue", pin=22, gui={x=610, y=498}}'))
    url = start_server(b, "127.0.0.1", 8900)
    meta = json.loads(urllib.request.urlopen(url + "api/meta", timeout=15).read())
    names = [d["name"] for d in meta["devices"]]
    assert "buzzer" not in names and "strip" not in names and "blue" in names
    for kind in {d["kind"] for d in meta["devices"]}:
        assert urllib.request.urlopen(url + f"widgets/{kind}.js", timeout=15).status == 200
    assert urllib.request.urlopen(url + "api/device/oled.png", timeout=15).headers["Content-Type"] == "image/png"
