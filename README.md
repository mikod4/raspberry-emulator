# rpi-lab-emulator

An emulator of the **Raspberry Pi 4B IoT lab kit** used at Politechnika Wrocławska (*Podstawy Internetu Rzeczy*).
Write and test your lab programs on a laptop. They are the same, unmodified Python programs you run on the real
kit. A browser view shows the board, and you can press its buttons, turn the encoder, set sensor values and hold
RFID cards on the reader.

- **Emulated devices:** 4 LEDs plus the 2 power LEDs, 2 buttons, rotary encoder, SSD1331 OLED, WS2812 strip,
  buzzer, BME280, DS18B20 and the RC522 RFID reader with virtual cards. They are wired exactly as on the kit.
- **Libraries that work:** `RPi.GPIO`, `gpiozero`, `spidev`, `smbus2`, `rpi_ws281x`, `neopixel`/Blinka, `lgpio`,
  and the device libraries `mfrc522`, `bme280`, `adafruit_bme280`, `luma.oled`, `w1thermsensor` and the Waveshare
  OLED driver.
- **`rpi-emu check`** finds problems before you go to the real board. Problems found include crashes, missing
  pull-ups, busy loops, programs that ignore Ctrl-C, and differences between Raspberry Pi OS **Bullseye** and
  **Bookworm**.
- **VS Code:** checks appear in the Problems panel, the program restarts on save, and the debugger works.
- Runs on macOS, Linux and Windows (Python 3.10+), or in Docker.

## Install

```bash
git clone https://github.com/mikod4/raspberry-emulator.git && cd raspberry-emulator
python3 -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e . && pip install --no-deps -r requirements-labs.txt
```

## Use

```bash
rpi-emu run my_program.py            # run it; the board opens at http://localhost:8765/
rpi-emu run --watch my_program.py    # ...and restart it on every save
rpi-emu check my_program.py          # find problems before using the real Pi
```

In the browser:
- **Buttons:** click them or hold **R** / **G**.
- **Encoder:** drag the knob, use the mouse wheel or **← / →**.
- **Sensors and RFID:** use the side tabs. Drag a card onto the reader.
- **Sound:** turn it on in the header.

**Ctrl-C** stops the program; press it again to close the emulator.

Choose the Raspberry Pi OS to behave like:

```bash
rpi-emu run --os bullseye my_program.py
rpi-emu check --os bookworm --sudo my_program.py   # --sudo: as if started with sudo (WS2812 strip)
```

## VS Code

1. Install the **Python** extension.
2. In the folder with your lab programs, run once:
   ```bash
   rpi-emu vscode .
   ```
   For strict checks, use `rpi-emu vscode . --os bookworm --sudo` instead.
3. Open that folder in VS Code, open a `.py` file and press **Cmd/Ctrl+Shift+B**. The file is checked
   (results in the Problems panel), then it runs on the emulator. Saving restarts it.
4. Open http://localhost:8765/ to see the board. **F5** debugs with breakpoints.

## Docker

```bash
docker build -t rpi-lab-emulator .
docker run --rm -it -p 127.0.0.1:8765:8765 -v "$PWD:/work" rpi-lab-emulator run --watch /work/my_program.py
docker run --rm -v "$PWD:/work" rpi-lab-emulator check --os bookworm /work/my_program.py
```

## Kit wiring (BCM)

| Device | Wiring |
|---|---|
| LED1–LED4 (active-HIGH) | GPIO 13, 12, 19, 26 |
| Red / green button (to GND: use the pull-up, pressed = 0) | GPIO 5 / 6 |
| Encoder A / B (to GND) | GPIO 17 / 27 |
| Buzzer | GPIO 23 |
| WS2812 strip, 8 LEDs (GRB) | GPIO 18 |
| BME280 | I²C bus 1, address 0x76 |
| DS18B20 | 1-Wire on GPIO 4 (`/sys/bus/w1/devices/28-*`) |
| OLED SSD1331 96×64 | SPI 1.2 (`spidev(1, 2)`), D/C GPIO 7, RES GPIO 24 |
| RFID MFRC522 | SPI 0.0 (`spidev(0, 0)`), RST GPIO 25 |

`rpi-emu pinout` prints the full 40-pin header. The `examples/` folder has a working program for every device.

## More

- [docs/reference.md](docs/reference.md): all commands, configuration, assumptions and known differences from the real kit
- [docs/checking.md](docs/checking.md): `rpi-emu check`, scenarios, the Bullseye/Bookworm profiles
- [docs/vscode.md](docs/vscode.md): the VS Code workflow in detail
- [docs/devices.md](docs/devices.md): changing the kit and adding your own devices
- [docs/hardware.md](docs/hardware.md): the hardware the emulator reproduces

Tests: `pip install -e ".[test]" && pytest -q`.

## License

[MIT](LICENSE) © 2026 Mikołaj Domaradzki. Bundled third-party code keeps its own notices:
`src/rpi_lab_emu/shims/RPi/GPIO/LICENCE-RPi.GPIO.txt` (RPi.GPIO, MIT) and the Waveshare OLED driver in
`examples/vendor/` (MIT-style, notice in the file headers).

This is an independent student tool: it is not affiliated with Politechnika Wrocławska, the Raspberry Pi
Foundation or the device manufacturers. Students' programs run on the laptop's Python, so timing and
performance differ from a real Pi. Always do a final test on the kit.
