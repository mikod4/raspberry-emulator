# rpi-lab-emulator – full reference

An emulator of the **Raspberry Pi 4B IoT laboratory kit** (Politechnika Wrocławska, *Podstawy Internetu Rzeczy*).
The same, unmodified Python program a student writes for the real kit runs on a laptop (macOS, Linux, Windows)
or in a container. It sees the same GPIO pins, buses, device files and chip behaviour as on the real kit.
A browser GUI shows what the hardware does and lets you press the buttons, turn the encoder, change the sensor
readings and hold RFID cards on the reader.

## Quick start

### With Docker (nothing to install but Docker)

```bash
docker build -t rpi-lab-emulator .
docker run --rm -it -p 127.0.0.1:8765:8765 -v "$PWD/examples:/work" rpi-lab-emulator run /work/blink_leds.py
```

Open <http://localhost:8765/>. Your own program: mount its folder on `/work` and give its path. Or run the
integration demo with compose:

```bash
docker compose up
```

- Ctrl-C stops the program (it gets `KeyboardInterrupt`, as on the Pi). After it ends the GUI keeps showing the final
  hardware state until you press Ctrl-C again; add `--exit-on-finish` after `run` to quit immediately.
- `docker run ... rpi-lab-emulator gui` starts only the GUI and the simulated kit.
- The named volume / mount on `/config` keeps `config.toml`, the DS18B20 serial and the RFID card memory between runs:
  add `-v rpi-emu-config:/config`.
- The GUI has no authentication. Publish it on `127.0.0.1` only (as above), not on all interfaces.
- Sound plays in your browser (WebAudio), so it works from a container too. Click **Enable sound** once.

### With pip / pipx

Python ≥ 3.10.

```bash
pip install -e .                                    # or: pipx install .
pip install --no-deps -r requirements-labs.txt      # real device libraries used by lab programs
rpi-emu run examples/blink_leds.py
```

`--no-deps` matters: those libraries depend on `RPi.GPIO`, `spidev`, `smbus2` and Blinka, which the emulator
replaces. Nothing needs root.

## Commands

| Command | What it does |
|---|---|
| `rpi-emu run script.py [args...]` | runs the program as `python script.py` would (`__main__`, `sys.argv`, cwd, exit code), with the GUI |
| `rpi-emu run -m module` | runs a module |
| `rpi-emu repl` | Python REPL with the emulator active; `emulator` controls the kit |
| `rpi-emu gui` | GUI and simulation only |
| `rpi-emu i2cdetect -y 1` | the `i2cdetect` table (`76` = BME280) |
| `rpi-emu pinout` | the 40-pin header with kit labels |
| `rpi-emu check script.py` | find problems before the program goes to the Pi (see below) |
| `rpi-emu run --watch script.py` | restart the program on every save (the GUI stays open) |
| `rpi-emu vscode [folder]` | set up VS Code tasks, debugger and completion for a folder |

Global options (before the command): `--config PATH`, `--set key=value` (repeatable), `--host`, `--port`,
`--no-browser`, `--no-gui`, `--os lenient|bullseye|bookworm`, `--sudo` (`--os` / `--sudo` also work after
`run`, `check` and `gui`).

## How a program reaches the emulated hardware

`rpi-emu run` puts a directory of drop-in modules at the front of `sys.path`:

| Import | Provided by |
|---|---|
| `lgpio` | subset of python3-lgpio: enough for gpiozero's real `LGPIOFactory` (used in the `bookworm` profile) and direct use |
| `RPi.GPIO` | shim matching RPi.GPIO 0.7.1 (same constants, argument checks, error and warning texts, one callback thread, software bouncetime, soft PWM) |
| `gpiozero` | the **real** gpiozero, with the emulator's pin factory (`GPIOZERO_PIN_FACTORY=emulator`); bounce works like the lgpio factory |
| `spidev` | shim: (0,0) → MFRC522, (1,2) → SSD1331; 4096-byte limit on `xfer*`/`writebytes`, not on `writebytes2`; `no_cs` + GPIO chip select |
| `smbus`, `smbus2` | shim on I²C bus 1; missing address → `OSError: [Errno 121] Remote I/O error` |
| `board`, `busio`, `digitalio`, `microcontroller`, `micropython`, `neopixel_write` | minimal Blinka for the Pi 4 (enough for the real `adafruit_bme280`) |
| `neopixel`, `rpi_ws281x` | shims driving the WS2812 stick on GPIO18 |
| `/sys/bus/w1/...`, `/dev/spidev*`, `/dev/i2c-*`, `/proc/cpuinfo`, `/proc/device-tree/...` | a virtual file system: `open`, `os.listdir/scandir/stat`, `os.path.*`, `glob` and `pathlib` see these paths; all other paths are untouched. `modprobe w1-gpio/w1-therm` (also with `sudo`) succeed as no-ops. |

Device libraries run unmodified on top: `mfrc522` (SimpleMFRC522), `pi-rc522`, `RPi.bme280`, `adafruit-circuitpython-bme280`,
`luma.oled` (`ssd1331`), `w1thermsensor`, and the Waveshare 0.95" OLED driver (bundled in `examples/vendor`).

## The kit as emulated

| Device | Wiring | Behaviour |
|---|---|---|
| Red / green button | GPIO5 / GPIO6, switch to GND | active-LOW, needs the pull-up; contact bounce |
| Rotary encoder | A = GPIO17, B = GPIO27, C = GND | active-LOW quadrature, 4 edges/detent, 20 detents/rev, bounce; clockwise increments `RotaryEncoder(17, 27).steps` |
| LED1..LED4 | GPIO13, 12, 19, 26 | active-HIGH; PWM ≥ 50 Hz shown as brightness, slower PWM blinks |
| LED5 / LED6 | 3.3 V / 5 V | always on |
| OLED 0.95" SSD1331 96×64 | SPI1 CE2 (`spidev` 1.2), D/C GPIO7, RES GPIO24 | command-level SSD1331: windows, remap, 256/65k colours, graphic acceleration, scrolling, lock, reset |
| WS2812 ×8 | GPIO18 via non-inverting level shifter | GRB on the wire; `invert=True` gives garbage; other pins: nothing on the stick |
| Buzzer | GPIO23 via level shifter | active buzzer, active-HIGH, 2.3 kHz |
| BME280 | I²C1 0x76 | register-level: chip id 0x60, reset, forced/normal timing, IIR filter, oversampling resolution, skipped = 0x80000 |
| DS18B20 | 1-Wire GPIO4 (w1-gpio) | kernel sysfs files, 750 ms conversion at 12 bit, real scratchpad + CRC |
| RFID-RC522 | SPI0 CE0 (`spidev` 0.0), RST GPIO25 | register/command-level MFRC522, MIFARE Classic 1K and NTAG213 cards |

See [docs/hardware.md](hardware.md) for the full pin map and device details.

## Writing programs in VS Code

```bash
rpi-emu vscode                    # once, in the folder with your lab programs (--os bookworm --sudo: strict)
```

Then press **Cmd/Ctrl+Shift+B** on a program:
1. It is checked first; problems appear in VS Code's Problems panel.
2. Then it runs on the emulator, and every save restarts it.

**F5** debugs it, and `RPi.GPIO` & co. get autocompletion. Details: [docs/vscode.md](vscode.md).
Without VS Code: `rpi-emu run --watch my_program.py`.

## Choosing the Raspberry Pi OS

```bash
rpi-emu run --os bullseye my_program.py    # Raspberry Pi OS 11: Python 3.9, gpiozero via RPi.GPIO
rpi-emu run --os bookworm my_program.py    # Raspberry Pi OS 12: Python 3.11, gpiozero via lgpio
rpi-emu run my_program.py                  # lenient: nothing OS-specific fails, differences are noted
```

Things that differ between the two releases then fail exactly as on that Pi:
- Python syntax.
- gpiozero's backend, e.g. "GPIO busy" on SPI chip-select pins on Bookworm, and RPi.GPIO switched to
  BCM mode by gpiozero on Bullseye.
- RPi.GPIO edge detection.
- `rpi_ws281x` needing sudo; add `--sudo` to simulate it.

The full table is in [docs/checking.md](checking.md#choosing-the-raspberry-pi-os---os).

## Checking a program before it goes to the Pi

```bash
rpi-emu check my_program.py                      # static checks + a headless run, report with file:line
rpi-emu check --os bookworm my_program.py        # against Raspberry Pi OS Bookworm (or --os bullseye)
rpi-emu check --scenario test.toml my_program.py # press buttons, turn the encoder, check the LEDs...
```

It reports, with file and line:
- **Crashes**, including those in callback threads.
- **Wrong wiring assumptions**, such as a missing pull-up.
- **Busy loops**, as measured CPU use.
- **Programs that ignore Ctrl-C.**
- **Outputs left on** when the program ends.
- **Pi-only libraries** that are not available.
- **Bookworm differences**: RPi.GPIO edge detection, `rpi_ws281x` needing sudo, SPI chip-select pins
  being "GPIO busy" for gpiozero/lgpio, onboard audio vs. the WS2812.

Exit code 1 when there are errors, so it fits CI or a pre-upload step.
Details: [docs/checking.md](checking.md).

## Changing the kit (modularity)

Every component is a plug-in device. The kit is a list of them (`src/rpi_lab_emu/kit.py`), so
config alone can remove, add or rewire components. For example, a kit without the buzzer and with
a third button:

```toml
[kit]
disabled = ["buzzer"]

[[kit.add]]
kind = "button"
name = "blue"
pin = 22
color = "#3b82f6"
key = "b"
gui = { x = 610, y = 498 }
```

The drawing, the header labels, the GUI tabs and settings, the control API (`emulator.blue`) and
the buses all follow. A new component type is one Python class plus one GUI widget file, either in
this repository or as a separate package (entry point `rpi_lab_emu.devices`). See
[docs/devices.md](devices.md).

## Control API (tests and automation)

```python
from rpi_lab_emu import emulator
emulator.press("red"); emulator.release("red"); emulator.click("green", duration=0.1)
emulator.encoder.rotate(+3)
emulator.bme280.set(temperature=25.0, pressure=1000.0, humidity=60)
emulator.ds18b20.set(temperature=19.5)
emulator.rfid.place(0); emulator.rfid.remove()
emulator.leds[1].brightness; emulator.strip.pixels; emulator.oled.framebuffer()
emulator.buzzer.is_sounding; emulator.pin(17).level; emulator.reset()
emulator.device("red"); emulator.devices          # any device of the kit, by name
```

## Configuration

`~/.config/rpi-lab-emu/config.toml` (Windows: `%APPDATA%\rpi-lab-emu\config.toml`; override the folder with
`RPI_EMU_CONFIG_DIR`). It is created with commented defaults on first run. `--set section.key=value` overrides
any value, for example `--set bme280.address=0x77 --set interfaces.spi1=false`.

| Key | Default | Meaning |
|---|---|---|
| `interfaces.i2c / spi0 / spi1 / w1` | `true` | switch off to get the real "No such file or directory" errors |
| `gpio.floating_model` | `random` | `random`, `hold_last`, `low`, `high` |
| `bounce.enabled`, `max_extra`, `min_ms`, `max_ms` | on, 4, 0.2, 3.0 | contact bounce |
| `encoder.swap_direction`, `edges_per_detent`, `detents_per_rev`, `edge_interval_ms` | false, 4, 20, 2.0 | |
| `buzzer.active_level`, `type`, `tone_hz` | `high`, `active`, 2300 | |
| `bme280.address` | `0x76` | |
| `ds18b20.serial`, `resolution`, `first_read_85` | random (fixed per install), 12, false | |
| `rfid.version`, `wallet_path`, `allow_two_cards` | `0x92`, `cards.json` next to the config, false | |
| `kit.disabled`, `kit.add` | `[]`, `[]` | remove / add devices, see [docs/devices.md](devices.md) |
| `<device>.<key>` | from `kit.py` | any device parameter, e.g. `red.pin = 16` |
| `gui.host`, `port`, `allowed_hosts` | `127.0.0.1`, 8765, `[]` | the GUI answers only `localhost`/`127.0.0.1` pages it served itself (Host and Origin checked); list other names in `allowed_hosts` to open it from another computer |

### Assumptions (not documented for the real kit, configurable)

1. BME280 address 0x76 (alternative 0x77).
2. Buzzer: active buzzer, active-HIGH, about 2.3 kHz (alternatives: active-LOW, passive).
3. Encoder: clockwise in the GUI increments `gpiozero.RotaryEncoder(17, 27).steps`; 4 edges/detent; 20 detents/rev.
4. MFRC522 VersionReg 0x92.
5. Default cards and DS18B20 serial are generated once and persisted.
6. Contact bounce on.
7. Loads keep a released pin at a defined level: the LED + resistor pulls GPIO13/12/19/26 low (LEDs dark after
   `GPIO.cleanup()`), the buzzer module holds GPIO23 at its *inactive* level (silent), WS2812 DIN idles low.
8. The RC522 module and the OLED module pull their reset pins up, so a reset pin that is left as an input reads HIGH
   and the chip runs. (This is why `SimpleMFRC522` in BCM mode, which drives GPIO15 instead of GPIO25, still works.)
9. SSD1331 COM split/left-right remap bits (0xA0 bits 3 and 5) are modelled as line interleaving: only the Waveshare
   value `0x72` (and the mirror/flip variants of it) is checked against real panels.

## Known differences from the real kit

- Student code runs on the host's Python, not on ARM Linux. Speed differs, `os.uname()` shows the host, and
  root (`sudo`, which `rpi_ws281x` needs on the Pi) is not needed.
- By default (`lenient`) RPi.GPIO edge detection works and `rpi_ws281x` needs no sudo. `--os bullseye` /
  `--os bookworm` reproduce the real releases; `rpi-emu check` reports the differences in any mode.
- The program runs on the laptop's Python. With `--os`, newer syntax is rejected as the Pi's Python would,
  but newer standard-library functions are not.
- PWM is modelled analytically: a PWM pin does not produce edge events for callbacks on the same pin.
- MIFARE Crypto1 is not emulated on the air interface (the MFRC522 does it internally on the real kit too): keys are
  compared. Two-card anticollision reports the collision (CollErr) but does not run the bit-level loop.
- The SSD1331 scroll animation and dim window are approximations.
- Not emulated: UART, HAT EEPROM, camera, audio jack, HDMI, the `pigpio` Python module, and hardware PWM
  through `pigpio`. `lgpio` covers GPIO, alerts, PWM and SPI, not its I2C/serial/notification functions. The "separated mode" (`RPI_EMU_CONNECT`, attaching a program to an already
  running emulator) is not implemented: each `rpi-emu run` starts its own simulated kit. If the port is busy the
  GUI uses the next free port.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]" && pip install --no-deps -r requirements-labs.txt
pytest -q
```

The test suite runs headless (no browser, no sound) and covers the pin map, RPi.GPIO conformance, the net
resolver, gpiozero with the encoder, the three BME280 drivers over a value grid, the DS18B20 sysfs format and
CRC, the MFRC522 with the real `mfrc522` and `pi-rc522` packages, the SSD1331 against the Waveshare driver and
luma.oled, the WS2812, the buzzer, path virtualisation and every example program.
