"""Regression tests for defects found in the review of the emulator."""
import glob
import os
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from rpi_lab_emu import config
from rpi_lab_emu.checker import check, exit_code
from rpi_lab_emu.server.app import GuiServer
from tests.conftest import make_board


def write(tmp_path, name, src, raw=None):
    p = tmp_path / name
    if raw is not None:
        p.write_bytes(raw)
    else:
        p.write_text(textwrap.dedent(src))
    return str(p)


@pytest.mark.realtime
@pytest.mark.emu(bounce=True)
def test_fast_press_release_never_sticks(emu):                       # 1
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    stuck = 0
    for _ in range(40):
        emu.press("red")
        emu.release("red")
        time.sleep(0.05)              # the release's own bounce (<= 3 ms) is over by then, also on slow timers
        stuck += GPIO.input(5) == 0
    assert stuck == 0


def test_error_location_skips_project_venv(tmp_path):                # 2
    proj = tmp_path / "proj"
    lib = proj / ".venv" / "lib" / "site-packages" / "mylib"
    lib.mkdir(parents=True)
    (lib / "__init__.py").write_text("def boom():\n    raise RuntimeError('inside a library')\n")
    main = write(proj, "main.py", f"""
        import sys
        sys.path.insert(0, {str(lib.parent)!r})
        import mylib
        mylib.boom()
    """)
    r = check(main, timeout=1)
    e = [f for f in r["findings"] if f["severity"] == "error"]
    assert e and e[0]["where"] == [main, 5]


def test_bom_and_coding_declaration(tmp_path):                       # 3
    bom = write(tmp_path, "bom.py", None, raw=b'\xef\xbb\xbfprint("hello")\n')
    latin = write(tmp_path, "latin.py", None, raw=b'# -*- coding: latin-1 -*-\nprint("\xe9")\n')
    for p in (bom, latin):
        r = check(p, timeout=1, overrides=['os.profile="bullseye"'])
        assert exit_code(r) == 0, r["findings"]
        b = make_board(tmp_path, ['os.profile="bookworm"'])
        from rpi_lab_emu.runner import run_program
        assert run_program(b, p, []) == 0


def test_config_values_are_validated(tmp_path):                      # 4 5 17 24
    load = lambda *o: config.load(tmp_path / "c.toml", list(o))
    with pytest.raises(config.ConfigError, match="os.python must be a string"):
        load("os.python=3.9")
    assert load('os.python="3.9"')["os"]["python"] == "3.9"
    assert load("ds18b20.serial=0x1234")["ds18b20"]["serial"] == "000000001234"
    assert load('ds18b20.serial="28-0123456789ab"')["ds18b20"]["serial"] == "0123456789ab"
    with pytest.raises(config.ConfigError, match="12 hex digits"):
        load('ds18b20.serial="xyz"')
    with pytest.raises(config.ConfigError, match="resolution must be 9, 10, 11 or 12"):
        load("ds18b20.resolution=8")
    assert load('kit.disabled="buzzer"')["kit"]["disabled"] == ["buzzer"]
    with pytest.raises(ValueError, match="no device named buzer"):
        make_board(tmp_path, ['kit.disabled=["buzer"]'])
    with pytest.raises(config.ConfigError, match="section.key=value"):
        load("nonsense")
    bad = tmp_path / "bad.toml"
    bad.write_text("[gpio\n")
    with pytest.raises(config.ConfigError, match="bad.toml"):
        config.load(bad)


def test_serial_is_stable_without_a_serial_key(tmp_path):           # 5
    p = tmp_path / "hand.toml"
    p.write_text("[bme280]\naddress = 0x76\n")
    assert config.load(p)["ds18b20"]["serial"] == config.load(p)["ds18b20"]["serial"]


def test_check_pull_down_and_reraise_and_atexit(tmp_path):           # 6 7 8
    p = write(tmp_path, "p.py", """
        import atexit
        import RPi.GPIO as GPIO
        from gpiozero import Button
        GPIO.setmode(GPIO.BCM)
        atexit.register(GPIO.cleanup)
        GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)
        b = Button(6, pull_up=False)
        GPIO.setup(13, GPIO.OUT, initial=1)
        try:
            pass
        except:
            GPIO.cleanup()
            raise
    """)
    r = check(p, timeout=1)
    keys = {f["key"] for f in r["findings"]}
    assert {"pulldown5", "pulldown6"} <= keys
    assert "bare-except" not in keys and "no-cleanup" not in keys
    assert not any(f["key"] == "left13" for f in r["findings"])     # atexit cleanup ran


def test_program_that_never_exits(tmp_path):                         # 9
    p = write(tmp_path, "t.py", """
        import threading, time
        threading.Thread(target=lambda: time.sleep(60)).start()
    """)
    t0 = time.monotonic()
    r = check(p, timeout=1)
    assert time.monotonic() - t0 < 15
    assert any("does not exit" in f["message"] for f in r["findings"])
    assert exit_code(r) == 1


def test_sniffer_keeps_streaming_when_full(tmp_path):               # 10
    b = make_board(tmp_path)
    b.sniffer = True
    for i in range(400):
        b.sniff("i2c", f"m{i}")
    seqs = [t["seq"] for t in b.traffic]
    assert seqs[-1] == 400 and len(seqs) == 300
    b.sniff("i2c", "new")
    assert [t for t in b.traffic if t["seq"] > 400][0]["msg"] == "new"


def test_ssd1331_lock_blocks_ram(tmp_path):                          # 11
    b = make_board(tmp_path)
    o = b.devices["oled"]
    o._on_res(24, 1, 0)
    before = o.ram.copy()
    b.setup_line(7, "out", value=0)
    o.spi_transfer(bytes([0xAF, 0xFD, 0x16]))
    b.write(7, 1)
    o.spi_transfer(bytes([0xFF, 0xFF] * 10))
    assert (o.ram == before).all()


def test_neopixel_write_with_digitalinout(emu):                     # 12
    import board
    import digitalio
    from neopixel_write import neopixel_write
    neopixel_write(digitalio.DigitalInOut(board.D18), bytes([0, 255, 0]))
    assert emu.strip.pixels[0] == (255, 0, 0)


def test_ws281x_show_needs_begin(emu):                               # 13
    from rpi_ws281x import PixelStrip
    with pytest.raises(RuntimeError, match="before begin"):
        PixelStrip(8, 18).show()


def test_lgpio_busy_and_error_codes(emu):                            # 14
    import lgpio
    h1, h2 = lgpio.gpiochip_open(0), lgpio.gpiochip_open(0)
    lgpio.gpio_claim_output(h1, 26)
    with pytest.raises(lgpio.error, match="GPIO busy"):
        lgpio.gpio_claim_input(h2, 26)
    with pytest.raises(lgpio.error, match="bad handle"):
        lgpio.spi_xfer(99, b"\x00")
    lgpio.exceptions = False
    try:
        assert lgpio.gpio_read(1234, 5) == -4
        assert lgpio.gpio_claim_input(h2, 26) == -8
    finally:
        lgpio.exceptions = True
        lgpio._emu_reset()


def test_watch_keeps_plugin_listeners(tmp_path):                    # 15
    from rpi_lab_emu import devloop
    b = make_board(tmp_path)
    n = sum(len(ln.listeners) for ln in b.lines)
    b.add_listener(22, lambda *a: None)          # added by the program, not by the kit
    devloop.forget_program(b, set(sys.modules))
    assert sum(len(ln.listeners) for ln in b.lines) == n


@pytest.mark.emu(overrides=["ds18b20.first_read_85=true", "ds18b20.resolution=9"])
def test_first_read_85(emu):                                          # 16
    d = emu.ds18b20.device
    p = f"/sys/bus/w1/devices/{d.dirname}/w1_slave"
    assert open(p).read().endswith("t=85000\n")
    assert open(p).read().endswith("t=21500\n")


def test_key_b_readable_auth_then_refused(emu):                      # 18
    from mfrc522 import MFRC522
    card = emu.rfid.cards[0]
    emu.rfid.place(card)
    r = MFRC522()
    r.MFRC522_Request(r.PICC_REQIDL)
    _, uid = r.MFRC522_Anticoll()
    r.MFRC522_SelectTag(uid)
    assert r.MFRC522_Auth(r.PICC_AUTHENT1B, 4, [0xFF] * 6, uid) == r.MI_OK
    assert r.MFRC522_Read(4) is None                  # transport config: key B is readable -> no access


def test_reader_reset_powers_cards_down(emu):                        # 19
    from mfrc522 import MFRC522
    emu.rfid.place(0)
    r = MFRC522()
    r.MFRC522_Request(r.PICC_REQIDL)
    _, uid = r.MFRC522_Anticoll()
    r.MFRC522_SelectTag(uid)
    r.MFRC522_Init()                                  # soft reset + antenna on again
    assert r.MFRC522_Request(r.PICC_REQIDL)[0] == r.MI_OK


def test_dev_listing_has_virtual_devices(emu):                       # 20
    assert "/dev/spidev1.2" in glob.glob("/dev/spidev*")
    assert "i2c-1" in os.listdir("/dev")
    assert "spidev0.0" in {e.name for e in os.scandir("/dev")}


def test_add_event_detect_callback_none(emu):                        # 21a
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(5, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    with pytest.raises(TypeError, match="^Parameter must be callable$"):
        GPIO.add_event_detect(5, GPIO.FALLING, callback=None)


def test_board_close_stops_threads(tmp_path):                        # 22
    before = threading.active_count()
    boards = [make_board(tmp_path) for _ in range(5)]
    for b in boards:
        b.close()
    time.sleep(0.5)
    assert threading.active_count() <= before + 1


def test_cli_errors(tmp_path):                                       # 24
    cli = [sys.executable, "-m", "rpi_lab_emu.cli"]
    r = subprocess.run(cli + ["--no-gui", "run", str(tmp_path / "missing.py")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 2 and "can't open file" in r.stderr
    r = subprocess.run(cli + ["gui", "--sudo", "--help"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0
    r = subprocess.run(cli + ["--set", "os.python=3.9", "pinout"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 2 and "configuration error" in r.stderr and "Traceback" not in r.stderr
