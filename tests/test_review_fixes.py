"""Regression tests for the independent review's findings."""
import asyncio
import hashlib
import json
import os
import textwrap
import threading
import time

import pytest

from rpi_lab_emu.checker import check, exit_code, pep701_problems
from rpi_lab_emu.server.app import GuiServer, start_server
from tests.conftest import make_board


def write(tmp_path, name, src):
    p = tmp_path / name
    p.write_text(textwrap.dedent(src))
    return str(p)


def test_loads_are_quiet_after_cleanup(emu):                          # 1
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup([13, 23], GPIO.OUT, initial=1)
    GPIO.cleanup()
    seen = set()
    for _ in range(15):
        seen.add((emu.leds[1].brightness, emu.buzzer.is_sounding))
        time.sleep(0.05)
    assert seen == {(0.0, False)}


@pytest.mark.emu(overrides=['buzzer.active_level="low"'])
def test_active_low_buzzer_silent_at_power_on(emu):                   # 1
    assert not emu.buzzer.is_sounding


def test_vscode_background_matcher(tmp_path):                          # 2 8 9
    from rpi_lab_emu.vscode import generate
    generate(tmp_path, docker=True)
    tasks = json.loads((tmp_path / ".vscode" / "tasks.json").read_text())["tasks"]
    run = [t for t in tasks if t["label"] == "RPi: run"][0]
    bg = run["problemMatcher"]["background"]
    assert set(bg) == {"activeOnStart", "beginsPattern", "endsPattern"}
    check_t = [t for t in tasks if t["label"] == "RPi: check"][0]
    assert check_t["problemMatcher"]["owner"] == run["problemMatcher"]["owner"]
    assert "rpi-emu-config:/config" in run["args"] and "rpi-emu-config:/config" in check_t["args"]
    generate(tmp_path / "s", os_name="bookworm", sudo=True)
    t2 = json.loads((tmp_path / "s" / ".vscode" / "tasks.json").read_text())["tasks"]
    assert all("--sudo" in t["args"] for t in t2 if t["label"] in ("RPi: check", "RPi: run"))


def test_websocket_refuses_other_sites(tmp_path):                      # 3 13
    import aiohttp
    b = make_board(tmp_path)
    url = start_server(b, "127.0.0.1", 8910)
    port = int(url.rstrip("/").rsplit(":", 1)[1])

    async def probe():
        out = {}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
            for origin in ("http://evil.example", f"http://127.0.0.1:{port}"):
                try:
                    async with s.ws_connect(f"http://127.0.0.1:{port}/ws", headers={"Origin": origin}):
                        out[origin] = 101
                except aiohttp.WSServerHandshakeError as e:
                    out[origin] = e.status
            async with s.get(f"http://127.0.0.1:{port}/api/meta", headers={"Host": "rebind.example"}) as r:
                out["host"] = r.status
            async with s.post(f"http://127.0.0.1:{port}/api/shutdown", headers={"X-RPi-Emu": "replace"}) as r:
                out["shutdown"] = r.status
        return out

    out = asyncio.run(probe())
    assert out == {"http://evil.example": 403, f"http://127.0.0.1:{port}": 101, "host": 403, "shutdown": 403}


def test_pep701_fstrings_detected(tmp_path):                            # 5
    import sys
    if sys.version_info < (3, 12):
        pytest.skip("the host Python must understand 3.12 f-strings")
    p = write(tmp_path, "f.py", 'd = {"a": 1}\nprint(f"{d["a"]}")\n')
    r = check(p, timeout=1, overrides=['os.profile="bullseye"'])
    assert exit_code(r) == 1 and any(f["where"] == [p, 2] for f in r["findings"] if f["severity"] == "error")
    assert pep701_problems(b"x = 1\nprint(f'{x}')\n") == []
    from rpi_lab_emu.runner import run_program
    assert run_program(make_board(tmp_path, ['os.profile="bookworm"']), p, []) == 1


def test_pwm_stops_on_new_setup(emu):                                   # 6
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(13, GPIO.OUT)
    p = GPIO.PWM(13, 100)
    p.start(30)
    GPIO._emu_reset()                     # a new program starts; the old PWM thread is gone
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(13, GPIO.OUT)
    GPIO.output(13, 0)
    assert emu.leds[1].brightness == 0 and emu.pin(13).level == 0


def test_check_does_not_write_the_wallet(tmp_path):                    # 7
    b = make_board(tmp_path)
    wallet = b.devices["rfid"].wallet.path
    b.close()
    before = hashlib.md5(open(wallet, "rb").read()).hexdigest()
    prog = write(tmp_path, "w.py", """
        from mfrc522 import SimpleMFRC522
        SimpleMFRC522().write("changed by check")
    """)
    scen = write(tmp_path, "s.toml", "timeout = 3\n[[step]]\nat = 0.3\ncard = 0\n")
    check(prog, config_path=str(tmp_path / "config.toml"), scenario=scen)
    assert hashlib.md5(open(wallet, "rb").read()).hexdigest() == before


def test_gui_input_validation(tmp_path):                                # 12
    srv = GuiServer(make_board(tmp_path))
    rfid = srv.board.devices["rfid"]
    with pytest.raises(ValueError, match="4-byte UID"):
        srv.handle({"type": "device", "device": "rfid", "action": "card_add", "kind": "classic1k",
                    "uid": "01020304050607"})
    with pytest.raises(ValueError, match="kind"):
        srv.handle({"type": "device", "device": "rfid", "action": "card_add", "kind": "nope"})
    r = srv.handle({"type": "device", "device": "rfid", "action": "card_add", "kind": "ntag213",
                    "uid": "04112233445566"})
    assert r["card"]["uid"] == "04112233445566"
    with pytest.raises(ValueError, match="block must be"):
        srv.handle({"type": "device", "device": "rfid", "action": "card_write_block",
                    "card": rfid.wallet.cards[0].id, "block": 64, "hex": "00" * 16})
    assert len(rfid.wallet.cards[0].memory) == 1024
    assert len(srv.board.devices["oled"].png("abc")) > 100
    srv.handle({"type": "device", "device": "encoder", "action": "rotate", "detents": 10 ** 9})
    assert srv.board.devices["encoder"].detents == 100


def test_check_import_severity_and_buzzer_polarity(tmp_path):          # 14 15
    p = write(tmp_path, "s.py", """
        try:
            import serial
        except ImportError:
            pass
        import RPi.GPIO as GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(23, GPIO.OUT, initial=GPIO.HIGH)
    """)
    r = check(p, timeout=1, overrides=['buzzer.active_level="low"'])
    imp = [f for f in r["findings"] if f["key"] == "import-serial"]
    assert imp and imp[0]["severity"] == "warning"
    assert not any(f["key"] == "left23" for f in r["findings"])          # HIGH = off for active-low


def test_rfid_fault_injection_version_and_receive(emu):                # 23
    from mfrc522 import MFRC522
    emu.board.config["rfid"]["fault"] = "parity"
    emu.board.config["rfid"]["version"] = 0x91
    emu.rfid.place(0)
    r = MFRC522()
    assert r.Read_MFRC522(0x37) == 0x91
    assert r.MFRC522_Request(r.PICC_REQIDL)[0] == r.MI_ERR             # answer arrives with ParityErr
    emu.board.config["rfid"]["fault"] = "crc"
    emu.rfid.remove()
    emu.rfid.place(0)                                 # fresh card: it answers the next REQA
    r.MFRC522_Request(r.PICC_REQIDL)
    assert r.Read_MFRC522(r.ErrorReg) & 0x04      # CRCErr (the mfrc522 library ignores this bit: ErrorReg & 0x1B)
    emu.board.config["rfid"]["fault"] = "none"
    emu.rfid.remove()
    emu.rfid.place(0)
    assert r.MFRC522_Request(r.PICC_REQIDL)[0] == r.MI_OK


def test_reset_warning_when_data_sent_in_reset(emu):                    # 23
    import spidev
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(24, GPIO.OUT, initial=0)
    spidev.SpiDev(1, 2).writebytes([0xAF])
    assert any("held in reset" in f["message"] for f in emu.board.findings)


def test_watch_reports_warnings_again(tmp_path):                       # 20
    from rpi_lab_emu import devloop
    import sys
    b = make_board(tmp_path)
    b.warn("x", "first run")
    devloop.forget_program(b, set(sys.modules))
    assert not b.findings and "x" not in b._warned
