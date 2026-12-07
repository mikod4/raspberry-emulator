# Writing lab programs in VS Code

## One-time setup

Install the emulator (`pip install -e .` and `pip install --no-deps -r requirements-labs.txt`), then in
the folder where you keep your lab programs:

```bash
rpi-emu vscode                        # default: lenient - everything runs, OS differences are warnings
rpi-emu vscode --os bookworm --sudo   # strict: behave like the lab's Raspberry Pi OS (--sudo for the WS2812)
```

This writes `.vscode/tasks.json`, `launch.json` and `settings.json`. Existing files are kept (use
`--force` to overwrite). Install the **Python** extension in VS Code.

Which `--os`? With `bullseye` / `bookworm` the checks stop on everything that would fail on that OS, e.g.
`rpi_ws281x` without sudo (add `--sudo`, as you would run `sudo python3 ...` on the Pi) and, on Bookworm,
gpiozero on GPIO17 (the encoder) which the SPI1 overlay reserves. The default `lenient` runs everything and
lists those differences as warnings in the Problems panel.

## Daily use

1. Open a program (`.py`) in the editor.
2. Press **Cmd+Shift+B** (Windows/Linux: **Ctrl+Shift+B**) to run **"RPi: check and run"**:
   - The program is **checked** first: static checks plus a short headless run on the emulated kit,
     with the same OS behaviour as the chosen Raspberry Pi OS. Findings appear in the **Problems**
     panel with links to the lines. If there are **errors**, it stops here.
   - Then it **runs on the emulator** in watch mode. Open http://localhost:8765/ (task
     "RPi: open emulator GUI") to press the buttons, turn the encoder and watch the LEDs and OLED.
3. Edit and **save**. The program restarts on the emulator by itself, and the static checks run again
   (Problems panel). The browser tab stays open and keeps the hardware state, as on the real kit
   (an LED a program left on stays on).
4. Stop with the trash-can icon of the task's terminal (or Ctrl-C there).

Other tasks (Terminal → Run Task…): **RPi: check** (checks only), **RPi: run** (run without
checking).

**F5** ("RPi: debug on emulator") runs the open program under the debugger: breakpoints and
stepping work while it drives the emulated hardware. This needs a local install, not Docker.

`import RPi.GPIO`, `spidev`, `smbus2`, `board`, `neopixel`, `rpi_ws281x` and `lgpio` resolve in the
editor (completion, no red underlines), because `settings.json` points Pylance at the emulator's
modules.

## Without VS Code

The same works from any terminal:

```bash
rpi-emu run --os bookworm --watch my_program.py        # restarts on every save
rpi-emu check --os bookworm --format gcc my_program.py # file:line:col: severity: message
```

Starting a new `rpi-emu` on the same port closes the previous one, so the GUI URL stays the same.

## Docker

`rpi-emu vscode --docker` makes the tasks use the `rpi-lab-emulator` image. The program's folder is
mounted on `/work`, and `--map-path /work=<folder>` makes the reported file paths point at your files.
The named volume `rpi-emu-config` keeps the config, the DS18B20 serial and the RFID cards between runs.
Edits on the host restart the program inside the container too. Generating the files (`rpi-emu vscode`) and
editor completion still use a local install; the F5 debugger needs a local install.
