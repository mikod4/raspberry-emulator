# Changelog

## 0.1.0 – first public version

Emulator of the Raspberry Pi 4B IoT lab kit (Politechnika Wrocławska, *Podstawy Internetu Rzeczy*).

- **Kit:** blue LED module (LED1–4 on GPIO, LED5/6 power), red/green buttons with contact bounce, rotary
  encoder, SSD1331 RGB OLED, WS2812 stick, buzzer, BME280, DS18B20, RC522 RFID reader with MIFARE Classic 1K
  and NTAG213 virtual cards. The wiring matches the course's connection table and schematic.
- **Unmodified programs:** drop-in `RPi.GPIO`, `spidev`, `smbus`/`smbus2`, `lgpio`, `rpi_ws281x`, `neopixel`
  and Blinka. The real `gpiozero` and device libraries run on top; virtual `/sys/bus/w1`, `/dev`, `/proc` files.
- **Browser GUI:** board drawing, live pin table, sensors, RFID card editor, console, bus sniffer, sound.
- **`rpi-emu check`:** static checks plus a headless run, with scenarios and expectations. Output as text,
  JSON or `file:line` (gcc style).
- **`--os bullseye | bookworm`:** reproduces the differences between the two Raspberry Pi OS releases (Python
  version, gpiozero backend, RPi.GPIO edge detection, sudo for WS2812, SPI chip-select pins).
- **VS Code:** `rpi-emu vscode` (check and run on Cmd/Ctrl+Shift+B, restart on save, F5 debugging,
  completion); `rpi-emu run --watch`.
- **Modular kit:** devices can be removed, added or rewired in `config.toml`; new device types are plug-ins.
- **Docker image and docker-compose demo.**
- Requires Python 3.11+ on the computer running the emulator (lab programs may still target the Pi's Python 3.9 / 3.11 via `--os`).
