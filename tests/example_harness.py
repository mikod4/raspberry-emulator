"""Runs one example program in-process with scripted stimuli, then prints the device state.

usage: python example_harness.py <example.py> <scenario> [args...]
"""
import json
import os
import signal
import sys
import threading
import time

from rpi_lab_emu import config
from rpi_lab_emu.board import Board
from rpi_lab_emu.control import emulator as emu
from rpi_lab_emu.runner import run_program


def stop_after(t):
    time.sleep(t)
    if hasattr(signal, "pthread_kill"):      # wake the main thread even inside signal.pause()
        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
    else:
        signal.raise_signal(signal.SIGINT)


SCENARIOS = {
    "blink": lambda: stop_after(1.5),
    "fade": lambda: stop_after(1.0),
    "buttons": lambda: (time.sleep(0.5), emu.click("red", 0.1), time.sleep(0.3),
                        emu.click("green", 0.1), time.sleep(0.3), stop_after(0.1)),
    "encoder": lambda: (time.sleep(1.0), emu.encoder.rotate(5), time.sleep(0.3), stop_after(0.1)),
    "encoder_raw": lambda: (time.sleep(0.5), emu.encoder.rotate(3, interval_ms=40), time.sleep(0.3), stop_after(0.1)),
    "buzzer": lambda: (time.sleep(1.0), emu.press("green"), time.sleep(0.3), record("sounding", emu.buzzer.is_sounding),
                       emu.release("green"), time.sleep(0.3), record("after", emu.buzzer.is_sounding), stop_after(0.1)),
    "strip": lambda: stop_after(1.0),
    "once": lambda: None,
    "rfid_read": lambda: (time.sleep(0.5), emu.rfid.place(0)),
    "rfid_uid": lambda: (time.sleep(0.8), emu.rfid.place(0), time.sleep(0.8), record("strip_known", emu.strip.pixels[0]),
                         stop_after(0.1)),
    "weather": lambda: (time.sleep(2.5), emu.bme280.set(temperature=33.0), time.sleep(1.0),
                        record("buzz_hot", emu.buzzer.is_sounding), emu.click("red", 0.2), time.sleep(0.6),
                        record("buzz_off", emu.buzzer.is_sounding), emu.encoder.rotate(1), time.sleep(0.6),
                        stop_after(0.1)),
}
RESULT = {}


def record(k, v):
    RESULT[k] = v


def main():
    script, scenario, *args = sys.argv[1:]
    board = Board(config.load())
    from rpi_lab_emu.board import set_board
    set_board(board)
    t = threading.Thread(target=SCENARIOS[scenario], daemon=True)
    t.start()
    peak = {"oled_lit": 0, "oled_on": False}

    def sample():
        # the OLED is sampled while the program runs: libraries like luma.oled switch the display
        # off in an atexit handler when the program ends (as on the real Pi)
        while True:
            fb = emu.oled.framebuffer()
            peak["oled_lit"] = max(peak["oled_lit"], int((fb > 0).any(axis=2).sum()))
            peak["oled_on"] = peak["oled_on"] or emu.oled.display_on
            time.sleep(0.1)

    threading.Thread(target=sample, daemon=True).start()
    code = run_program(board, script, args)
    t.join(timeout=5)
    RESULT.update({
        "code": code,
        "leds": [emu.leds[i].brightness for i in range(1, 7)],
        "strip": emu.strip.pixels,
        "oled_on": peak["oled_on"],
        "oled_lit": peak["oled_lit"],
        "oled_on_at_exit": emu.oled.display_on,
        "log": [l["msg"] for l in board.log_lines if l["source"] in ("stdout", "stderr")],
    })
    sys.__stdout__.write("\n@@RESULT@@" + json.dumps(RESULT) + "\n")


if __name__ == "__main__":
    main()
