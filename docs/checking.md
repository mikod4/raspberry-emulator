# Checking a program before it goes to the real Pi

```bash
rpi-emu check my_program.py                       # default: lenient profile
rpi-emu check --os bookworm my_program.py         # against Raspberry Pi OS Bookworm (or bullseye)
rpi-emu check --scenario test.toml --timeout 8 my_program.py
rpi-emu check --json my_program.py                # machine-readable (CI)
```

With Docker:

```bash
docker run --rm -v "$PWD:/work" rpi-lab-emulator check /work/my_program.py
```

`check` makes two passes:

1. **Static** (the source is read, not run).
   - Pi-only libraries that are not emulated (`pigpio`, `picamera`, `serial`, `Adafruit_DHT`, `wiringpi`, ...).
   - Kit buttons/encoder set up as inputs without a pull resistor (BCM and BOARD numbering).
   - `while True` loops without `sleep()`.
   - Bare `except:` that swallows Ctrl-C.
   - Paths under `/home/pi`.
   - `sudo` calls.
   - RPi.GPIO used without `GPIO.cleanup()`.
2. **Run**: the program runs headless on the emulated kit in a separate process for `--timeout`
   seconds (default 5), then gets Ctrl-C, like a student stopping it. Collected:
   - **Exceptions.** Also exceptions in GPIO callback threads, with file:line.
   - **Library warnings.** For example RPi.GPIO's "channel already in use", explained (which bus owned the pin).
   - **Emulator warnings.** Inputs that stay floating, an output fighting a pressed button, use of GPIO0/1,
     PWM channel conflicts, SPI pins reconfigured.
   - **Portability notes.** Things that work here but fail or behave differently on Raspberry Pi OS (see below).
   - **CPU use.** A busy loop at 100% is reported, pointing at the loop.
   - **Ctrl-C.** Whether the program stops on Ctrl-C (a program that ignores it is an error: on the Pi
     its cleanup never runs).
   - **Leftover outputs.** Outputs left driven when it ends.

Exit code: 0 if there are no errors, 1 otherwise. `--strict` also fails on warnings and
portability notes. `-v` shows the program's output.

## Scenarios: drive the program and check what it does

A scenario presses buttons, turns the encoder, holds cards, changes sensor values, and
checks results at given times (seconds from the start).

```toml
timeout = 6

[[step]]
at = 0.5
press = "red"            # a button by name; hold = 0.1 (s)

[[step]]
at = 1.0
rotate = 3               # encoder detents (+ clockwise)

[[step]]
at = 1.5
card = 0                 # card index or id; tap = true to remove it after 0.5 s

[[step]]
at = 2.0
set = { device = "bme280", temperature = 31.0 }

[[step]]
at = 3.0
expect = { output = "RED pressed" }                  # text the program printed
# expect = { pin = 13, level = 1 }                   # a GPIO level
# expect = { led = 1, lit = true }                   # an LED of the LED module
# expect = { device = "buzzer", attr = "is_sounding", value = true }
```

A failed expectation is an error. A scenario can also be Python:

```python
def scenario(emulator, expect):
    import time
    time.sleep(0.5)
    emulator.click("red")
    time.sleep(0.3)
    expect(emulator.leds[1].is_lit, "LED1 lights after the red button")
    expect(emulator.strip.pixels[0] == (255, 0, 0), "first pixel red")
```

## Choosing the Raspberry Pi OS: `--os`

```bash
rpi-emu run --os bullseye my_program.py
rpi-emu run --os bookworm --sudo ws2812_rainbow.py      # --sudo = as if started with sudo
rpi-emu check --os bookworm my_program.py
rpi-emu --os bullseye gui
```

`--os` works on `run`, `check` and `gui` (also before the command), or set `[os] profile` in config.toml.
The active OS is shown in the GUI header.

| | `lenient` (default) | `bullseye` | `bookworm` |
|---|---|---|---|
| What it is | the emulator: nothing OS-specific fails | Raspberry Pi OS 11 (Debian 11) | Raspberry Pi OS 12 (Debian 12, kernel 6.6+) |
| Python syntax accepted by `run` | the laptop's Python | 3.9 (`match` etc. → SyntaxError) | 3.11 |
| gpiozero backend | emulator's own factory | gpiozero's real `RPiGPIOFactory` on RPi.GPIO: switches RPi.GPIO to **BCM** mode on first use | gpiozero's real `LGPIOFactory` on lgpio |
| gpiozero on SPI chip-select / 1-Wire pins | works (note) | works (RPi.GPIO ignores the kernel) | `lgpio.error: GPIO busy` |
| `lgpio` on those pins | works (note) | `GPIO busy` | `GPIO busy` |
| RPi.GPIO `add_event_detect` / `wait_for_edge` | works (note) | works | `Failed to add edge detection` / `Error waiting for edge` |
| `rpi_ws281x` / Blinka `neopixel` without sudo | works (note) | `ws2811_init failed with code -5 (mmap() failed)` | same |
| Onboard audio vs. WS2812 on a PWM pin | note | warning | warning |
| `check`: `/boot/config.txt` | note | - | warning: moved to `/boot/firmware/config.txt` |
| `check`: `/boot/firmware/...` | note | warning: Bullseye uses `/boot` | - |
| `check`: `/sys/class/gpio` | note | - | error: GPIO numbers start at 512 |
| `check`: `/home/pi` paths | note | warning | warning |

In `lenient`, everything marked "note" works and `check` lists it as a portability note naming the OS
it would break on. In `bullseye` / `bookworm` the behaviour itself is reproduced and no notes are made.

Each behaviour is also a separate switch in `[os]`, e.g. a Bookworm station whose RPi.GPIO was replaced
by `rpi-lgpio`:

```toml
[os]
profile = "bookworm"
rpigpio_edge_detection = true
```

Keys: `rpigpio_edge_detection`, `ws281x_requires_root`, `kernel_claims_cs_pins`, `audio_on`,
`gpiozero_factory` (`emulator` | `rpigpio` | `lgpio`), `root`, `python` (e.g. `"3.9"`, or empty),
`portability_notes`.

These profiles reproduce documented behaviour of the two releases; they were not measured on the lab's
own stations.

Note for this kit: with `dtoverlay=spi1-3cs`, GPIO17 (encoder A) and GPIO16/18 are SPI1 chip
selects. With `dtparam=spi=on`, GPIO7 (OLED D/C) is SPI0 CE1. On Bookworm, gpiozero cannot claim
these pins unless the overlays are changed (e.g. `spi0-1cs`, `spi1-1cs`).
