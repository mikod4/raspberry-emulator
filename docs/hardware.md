# Hardware reference of the lab kit

This is the hardware description the emulator implements (sections 1-4 of the specification). Items marked **[ASSUMPTION]** are configurable, see the README.

## 1. The physical kit (context)

Each lab station contains:
1. Raspberry Pi 4B in a case. A 40-wire ribbon cable connects it to the peripheral module.
2. Peripheral module: a plastic enclosure with a breadboard and the electronics described below.
3. Keyboard, 4. mouse (plugged into the keyboard), 5. 5 V power supply, 6. HDMI cable, 7. Ethernet cable (RJ45), 8. a wooden stand.

The emulator does **not** emulate the keyboard, mouse, HDMI, Ethernet or the OS. The student's laptop provides those. Network code (MQTT, HTTP, sockets) must run natively and must not be affected.

### 1.1 Peripheral module components (numbering as in the course material)
1. Ribbon connector to the Raspberry Pi 4B.
2. Breakout ("T-cobbler" style) board. It has the same 40-pin layout as the Pi header, with each pin labelled. It does not change any electrical signal.
3. **Green push button** (momentary, normally open, 2 terminals).
4. **Red push button** (momentary, normally open, 2 terminals).
5. **Rotary quadrature encoder** (EC11-style, pins A, C(common), B).
6. **Blue LED module**: 6 blue LEDs, common cathode, on one PCB (brand Gotronik). LED1–LED4 are GPIO-controlled. LED5 = 3.3 V power indicator. LED6 = 5 V power indicator.
7. **OLED display**: Waveshare **0.95 inch RGB OLED**, **96×64 pixels, 65K colours, SSD1331 controller, 4-wire SPI**. Module pins: VCC, GND, NC, DIN, CLK, CS, D/C, RES.
8. LD1117AV33 3.3 V regulator (5 V → 3.3 V), only to power the OLED. It has no logic function.
9. **WS2812 RGB LED stick**: **CJMCU-2812-8, 8 LEDs**, powered and driven at 5 V logic. Pins: GND, DIN, 4–7VDC, GND (and DOUT on the far end).
10. **Buzzer module**: 3-pin module with a sealed buzzer and a driver transistor. Pins are marked `-`, `out`, `+`. It is powered from 5 V.
11. **Logic level shifter**: Pololu 4-channel bidirectional (LV = 3.3 V, HV = 5 V), non-inverting. It drives the WS2812 data line and the buzzer.
12. **BME280 module** (GY-BME280 board, pins VCC, GND, SCL, SDA, CSB, SDO). It measures temperature, humidity and pressure. It is connected over **I²C**.
13. **DS18B20 temperature sensor** (TO-92), on the **1-Wire** bus, externally powered (not parasitic).
14. **RFID reader module RFID-RC522** with the **NXP MFRC522** chip (13.56 MHz, ISO/IEC 14443 A / MIFARE / NTAG), connected over **SPI**.

Physical layout inside the enclosure, seen from above, for the GUI drawing. The ribbon cable and breakout board are on the left. The blue LED module is top-centre. The OLED is centre-right. The vertical WS2812 stick is right of the OLED. The RFID reader stands vertically at the far right edge. The buzzer is bottom-left. The BME280 and DS18B20 are bottom-centre. On the front wall, left to right: **encoder knob, red button, green button**.

---

## 2. Authoritative pin map (BCM GPIO ↔ physical pin ↔ function ↔ device)

This table is the single source of truth. The emulator must wire everything exactly like this.

| BCM GPIO | Phys. pin | Function | Device / net |
|---|---|---|---|
| 0 | 27 | ID_SD | **Do not connect!** (HAT EEPROM) |
| 1 | 28 | ID_SC | **Do not connect!** |
| 2 | 3 | I²C1 SDA | BME280 SDA (through 470 Ω series resistor) |
| 3 | 5 | I²C1 SCL | BME280 SCL |
| 4 | 7 | 1-Wire | DS18B20 DQ (through 1.5 kΩ series; 4.7 kΩ pull-up to 3.3 V) |
| 5 | 29 | Digital IN | **RED button** (through 2.2 kΩ, switch to GND) |
| 6 | 31 | Digital IN | **GREEN button** (through 2.2 kΩ, switch to GND) |
| 7 | 26 | D/C (plain GPIO output) | OLED D/C |
| 8 | 24 | SPI0 CE0_N | RFID SDA (chip select) |
| 9 | 21 | SPI0 MISO | RFID MISO (through 10 kΩ) |
| 10 | 19 | SPI0 MOSI | RFID MOSI |
| 11 | 23 | SPI0 SCLK | RFID SCK |
| 12 | 32 | PWM0 | **LED 2** |
| 13 | 33 | PWM1 | **LED 1** |
| 14 | 8 | TXD0 | UART, not connected |
| 15 | 10 | RXD0 | UART, not connected |
| 16 | 36 | SPI1 CE2_N | OLED CS |
| 17 | 11 | Digital IN | **ENCODER "Left" = encoder pin A** (through 2.2 kΩ) |
| 18 | 12 | WS2812 (PWM0) | WS2812 DIN (through level shifter L3→H3 and a 470 Ω resistor) |
| 19 | 35 | Digital OUT | **LED 3** |
| 20 | 38 | SPI1 MOSI | OLED DIN |
| 21 | 40 | SPI1 SCLK | OLED CLK |
| 22 | 15 | — | **Free** (nothing connected) |
| 23 | 16 | Digital OUT | **Buzzer** (through level shifter L4→H4) |
| 24 | 18 | RESET | OLED RES |
| 25 | 22 | RESET | RFID RST |
| 26 | 37 | Digital OUT | **LED 4** |
| 27 | 13 | Digital IN | **ENCODER "Right" = encoder pin B** (through 2.2 kΩ) |

Encoder common pin C → GND. RFID IRQ → not connected. BME280 CSB and SDO → not connected on the kit wiring.

Full 40-pin header, needed for `GPIO.BOARD` numbering. Power and ground pins must raise the same errors as real RPi.GPIO when a program uses them as GPIO:

```
 1 3V3      2 5V
 3 GPIO2    4 5V
 5 GPIO3    6 GND
 7 GPIO4    8 GPIO14
 9 GND     10 GPIO15
11 GPIO17  12 GPIO18
13 GPIO27  14 GND
15 GPIO22  16 GPIO23
17 3V3     18 GPIO24
19 GPIO10  20 GND
21 GPIO9   22 GPIO25
23 GPIO11  24 GPIO8
25 GND     26 GPIO7
27 GPIO0   28 GPIO1
29 GPIO5   30 GND
31 GPIO6   32 GPIO12
33 GPIO13  34 GND
35 GPIO19  36 GPIO16
37 GPIO26  38 GPIO20
39 GND     40 GPIO21
```

Implied system configuration of the real Pi. The emulator models this as "enabled interfaces" with these defaults. Each one can be switched off to reproduce the real errors (for example `FileNotFoundError: [Errno 2] No such file or directory: '/dev/spidev1.2'`):
- `dtparam=i2c_arm=on` → `/dev/i2c-1`
- `dtparam=spi=on` → `/dev/spidev0.0` (and `/dev/spidev0.1`)
- `dtoverlay=spi1-3cs` → `/dev/spidev1.0`, `/dev/spidev1.1`, `/dev/spidev1.2`. The OLED is on **spidev1.2** (CE2 = GPIO16).
- `dtoverlay=w1-gpio` (default pin GPIO4) → `/sys/bus/w1/devices/28-…`

Note: GPIO7 is normally SPI0 CE1. On this kit it is used as a plain GPIO output (OLED D/C). Do not block it. Optionally show an informational notice, as real RPi.GPIO prints "This channel is already in use" when warnings are enabled.

---

## 3. Electrical behaviour to model (this is what "behaves the same" means)

Implement a small **net resolver** for each GPIO line. Each line has these possible drivers, from strongest to weakest:
1. The SoC pin configured as an OUTPUT (strong, drives 0 or 1).
2. External circuitry: a closed button or encoder contact pulls the line to GND through 2.2 kΩ (medium).
3. The internal pull resistor, about 50 kΩ (weak): PUD_UP, PUD_DOWN or OFF.
4. Nothing: the line is **floating**.

Resolution rules:
- Output configured → level = output value. If an external contact to GND is closed while the output drives HIGH, the level stays HIGH. Log a warning (a short through 2.2 kΩ, about 1.5 mA, harmless).
- Input + external contact closed → LOW, whatever the pull setting. With PUD_DOWN the line is LOW all the time, so the button never "changes". This matches the real hardware.
- Input + contact open + pull-up → HIGH. With pull-down → LOW.
- Input + contact open + no pull → **floating**. Default model: the read value is random, with a bias towards the last level, and changes now and then. The GUI shows a warning badge on that pin: "GPIO5 floating – enable the pull-up". Make the model configurable (`random` | `hold_last` | `low` | `high`).
- At "power-on" (emulator start), the BCM2711 default pulls are: GPIO0–8 pull-up, GPIO9–27 pull-down. Pins start as inputs. **RPi.GPIO `setup()` with the default `pull_up_down=PUD_OFF` really turns the pull OFF**, so the line floats. gpiozero `Button` defaults to `pull_up=True`.

Consequences students must see:
- **Buttons are active-LOW**: pressed = 0, released = 1, but only with the pull-up enabled.
- **Encoder A/B are active-LOW** with the pull-up enabled.
- **LED1–LED4 are active-HIGH** (GPIO → LED anode → resistor → GND).
- **LED5 and LED6 are always on** while the emulated board is "powered".
- **Buzzer**: GPIO23 → non-inverting level shifter → module `out` pin. **[ASSUMPTION]** Default **active-HIGH** (GPIO=1 → sound). Make the polarity configurable (`buzzer.active_level = high|low`), because 3-pin modules with a PNP driver are active-LOW.
- **WS2812**: non-inverting level shifter, so `invert=False` is correct. If the user sets `invert=True`, the strip must show garbage or nothing, as on real hardware.
- **GPIO0/1**: allow use, but always show a prominent "Do not connect! (HAT ID EEPROM pins)" warning. **GPIO14/15/22**: allowed, nothing is attached. Show the level on the header view.
- **Contact bounce**: buttons and encoder contacts bounce. Default ON, configurable: on each press or release, 0–4 extra transitions within 0.2–3 ms. This makes `bouncetime=` in RPi.GPIO and `bounce_time=` in gpiozero matter, as on the real kit.

---

## 4. Device-by-device functional specification

### 4.1 Push buttons (GPIO5 = red, GPIO6 = green)
- GUI: two round buttons (red and green) on the front wall. Mouse down = pressed, mouse up = released. Keyboard shortcuts: `R` = red, `G` = green (hold to keep pressed). Add a "latch" option (toggle-press) so the user can hold both buttons at once.
- Edge events (rising and falling) must reach `GPIO.add_event_detect`, `GPIO.wait_for_edge`, `GPIO.event_detected` and gpiozero `when_pressed`/`when_released`, with correct timing.

### 4.2 Rotary encoder (GPIO17 = A / "ENCODER Left", GPIO27 = B / "ENCODER Right", C = GND)
- Quadrature: the A and B contacts each close to GND. One detent produces a full Gray-code cycle, 4 edges (`11→01→00→10→11` or the reverse). Make "edges per detent" configurable (4 default; 2 and 1 optional). Default 20 detents per revolution.
- Direction: by default, **clockwise in the GUI** must make `gpiozero.RotaryEncoder(a=17, b=27)` **increment** `steps`. Verify this with a test against real gpiozero. Provide a config flag `encoder.swap_direction` **[ASSUMPTION – real physical direction not documented]**.
- Each edge is spaced in time according to the rotation speed (default about 2 ms between edges at a moderate speed). Add per-contact bounce as described in §3.
- GUI: a knob you can drag in a circle, or turn with the mouse wheel over it. Keyboard: `←`/`→` = one detent CCW/CW. Show a detent counter.
- The encoder has **no push switch** on this kit (only A, B, C are wired).

### 4.3 Blue LEDs (LED1=GPIO13, LED2=GPIO12, LED3=GPIO19, LED4=GPIO26; LED5=3.3 V, LED6=5 V)
- Draw 6 blue LEDs in a row labelled 1–6.
- Brightness follows the pin level. With PWM (RPi.GPIO software PWM, gpiozero PWMLED, hardware PWM on GPIO12/13 via pigpio or lgpio if supported), compute the duty cycle:
  - frequency ≥ about 50 Hz → render steady brightness ∝ duty cycle (apply a perceptual gamma so 50 % looks like a real 50 %-PWM LED).
  - frequency < about 50 Hz → render the real on/off blinking in real time.
- GPIO12 = PWM0 and GPIO13 = PWM1 are hardware-PWM capable. GPIO18 (the WS2812 line) is also PWM0. If a program uses hardware PWM on GPIO12 **and** drives the WS2812 through rpi_ws281x (which takes over the PWM0 channel), warn about the channel conflict.

### 4.4 OLED – Waveshare 0.95" RGB OLED, SSD1331, 96×64, RGB565
Wiring: SPI1, **CE2 → spidev bus 1, device 2**. MOSI=GPIO20, SCLK=GPIO21, CS=GPIO16, D/C=GPIO7, RES=GPIO24. MISO is not used.

Implement the **SSD1331 at command level**, fed by the SPI byte stream plus the D/C and RES pin levels:
- **D/C LOW = command byte. For the SSD1331, command parameters are also sent with D/C LOW.** D/C HIGH = display RAM data.
- **RES LOW** holds the controller in reset: display off, RAM keeps its content but registers return to reset defaults. Programs pulse RES low then high during init. Data received while RES is low is ignored.
- Chip select: route a transfer to the OLED when it goes through `spidev` (1,2). Also support drivers that open spidev with `no_cs=True` (or another device number on bus 1) and toggle **GPIO16 manually as CS**. In that case, route SPI1 bytes to the OLED while GPIO16 is LOW.
- Display RAM: 96×64. Colour depth from remap register 0xA0 bits [7:6]: `00` = 256 colours (RRRGGGBB, 1 byte/pixel), `01` = 65k (RGB565, 2 bytes/pixel, high byte first), `10` = 65k format 2 (3 bytes/pixel, 6-bit each, if you support it). The default after reset is 65k.
- Commands to implement, with their parameter counts:
  - `0x15 a b` set column address (start, end); `0x75 a b` set row address (start, end). The write pointer auto-increments within the window and wraps, honouring horizontal or vertical address increment (0xA0 bit 0).
  - `0xA0 x` remap and colour depth. bit0 address increment (0 = horizontal, 1 = vertical); bit1 column remap (0→95 or 95→0); bit2 colour order RGB/BGR swap; bit3 left-right swap of COM; bit4 COM scan direction (vertical flip); bit5 odd/even COM split; bits7:6 colour depth. The image the GUI shows must match the real panel for the Waveshare demo init sequence. Verify against Waveshare's own `OLED_0in95_rgb` / SSD1331 demo code (it uses `0x72`).
  - `0xA1 x` display start line; `0xA2 x` display offset.
  - `0xA4` normal, `0xA5` all on (all pixels white), `0xA6` all off (black), `0xA7` inverse.
  - `0xA8 x` multiplex ratio; `0xAD x` master configuration; `0xAB`/`0xB0 x` power save; `0xB1 x` phase period; `0xB3 x` clock divider; `0xBB x` precharge level; `0xBE x` VCOMH; `0x8A/0x8B/0x8C x` second precharge (A, B, C). Accept and store all of these. They don't change the image, but bytes must be consumed correctly.
  - `0x81 x`, `0x82 x`, `0x83 x` contrast for colour A, B, C (scale displayed R, G, B intensity proportionally); `0x87 x` master current (scale overall brightness, 0x0F = full).
  - `0xAE` display off (GUI shows black, RAM kept); `0xAF` display on.
  - Graphic acceleration: `0x21` draw line (c1,r1,c2,r2, colour C,B,A as 6-bit values); `0x22` draw rectangle (c1,r1,c2,r2, outline C,B,A, fill C,B,A); `0x26 x` fill enable (bit0) and reverse copy (bit4); `0x23` copy window (c1,r1,c2,r2,c3,r3); `0x24` dim window (c1,r1,c2,r2); `0x25` clear window (c1,r1,c2,r2); `0x27` continuous scroll setup (5 params); `0x2E` deactivate scroll; `0x2F` activate scroll (animate in the GUI); `0xFD x` command lock (0x12 unlock, 0x16 lock; while locked, ignore every command except 0xFD).
  - Treat unknown command bytes as no-ops and log them (debug level).
- GUI: render 96×64 scaled up (default ×4) with visible pixel structure and a dark panel bezel matching the module. Refresh at ≥ 30 fps. Also provide a "save screenshot" PNG export and a programmatic `emu.oled.framebuffer()` (numpy array or bytes) for tests.

### 4.5 WS2812 RGB stick – 8 LEDs on GPIO18
- 8 pixels, **wire byte order GRB** (WS2812B). Store what goes "over the wire" and convert to RGB for display. If the program picks the wrong strip type or pixel order, colours must swap, as on real hardware.
- Ways a student program can drive it. Support all of them:
  - `rpi_ws281x`: `PixelStrip(num, pin, freq_hz=800000, dma=10, invert=False, brightness=255, channel=0, strip_type=ws.WS2811_STRIP_GRB)`, plus its alias `Adafruit_NeoPixel`, `Color(r,g,b,w=0)` = `(w<<24)|(r<<16)|(g<<8)|b`, `.begin()`, `.show()`, `.setPixelColor(n,c)`, `.setPixelColorRGB(n,r,g,b[,w])`, `.getPixelColor(n)`, `.getPixelColorRGB(n)`, `.numPixels()`, `.setBrightness(b)`, `.getBrightness()`, `.getPixels()`, the module `ws` with the strip-type constants, and `_cleanup()`. Pixels change **only on `show()`**. Brightness scaling is applied on show, as in the C library: `(value * (brightness+1)) >> 8`.
  - Adafruit CircuitPython `neopixel` + `board`: `neopixel.NeoPixel(board.D18, 8, bpp=3, brightness=1.0, auto_write=True, pixel_order=neopixel.GRB)`, indexing and slicing, `fill()`, `show()`, `deinit()`, context manager, and the constants `RGB, GRB, RGBW, GRBW`.
  - Validate the pin. Real rpi_ws281x only supports GPIO 12, 18, 40, 52 (PWM0), 13, 19, 41, 45, 53 (PWM1), 21, 31 (PCM), 10, 38 (SPI). Only GPIO18 is connected to the strip. If a program selects another valid pin, the strip shows nothing, and that pin's line toggles instead.
  - Writing more than 8 pixels: extra data is passed on to DOUT and ignored. Show a notice.
- GUI: 8 square LEDs in a vertical stick (CJMCU-2812-8 look). Add a glow effect proportional to intensity.

### 4.6 Buzzer – GPIO23 (digital out)
- Active buzzer model (default): while the module input is at its active level, play a continuous tone (default about 2.3 kHz, configurable) through the laptop speaker (WebAudio or a cross-platform audio library). If the pin is toggled by PWM, the sound is gated by the PWM waveform. At low PWM frequency you hear beeps. At audio frequencies, play the result faithfully, or at least a modulated tone.
- Optional passive mode (`buzzer.type = active|passive`): the sound frequency = the toggling or PWM frequency of the pin.
- GUI: a buzzer icon that animates while sounding, plus a mute toggle. Muting does not change the logic state.

### 4.7 BME280 – I²C bus 1, address **0x76** **[ASSUMPTION]**
SDO is not wired by the kit, so the board's own resistor decides the address. 0x76 is the usual one for GY-BME280 boards. Make the address configurable (0x76/0x77). Nothing must answer at the other address.

Emulate the chip at **register level** (Bosch BME280 datasheet):
- `0xD0` chip_id = **0x60**. `0xE0` reset: writing 0xB6 → soft reset (registers return to defaults, status.im_update briefly set).
- `0xF2` ctrl_hum (osrs_h[2:0]). **It only takes effect after the next write to 0xF4.**
- `0xF3` status: bit3 `measuring`, bit0 `im_update`.
- `0xF4` ctrl_meas: osrs_t[7:5], osrs_p[4:2], mode[1:0] (00 sleep, 01/10 forced, 11 normal).
- `0xF5` config: t_sb[7:5], filter[4:2], spi3w_en[0].
- Data `0xF7–0xFE`: press_msb, press_lsb, press_xlsb[7:4], temp_msb, temp_lsb, temp_xlsb[7:4], hum_msb, hum_lsb. 20-bit T/P, 16-bit H. A measurement skipped (oversampling = 0) reads **0x80000** (T/P) or **0x8000** (H).
- Calibration (trimming) parameters at `0x88–0xA1` (dig_T1..T3, dig_P1..P9, 0xA1 = dig_H1) and `0xE1–0xE7` (dig_H2..H6 with the datasheet's packed 12-bit layout for H4/H5). Use one fixed, realistic set of trimming values that a real chip could have. The values must give correct results with the datasheet's integer (int32/int64) and floating-point compensation formulas.
- Converting the "true" physical values (set by the GUI) into raw ADC values: compute the raw `adc_T`, `adc_P`, `adc_H` such that the **official Bosch compensation formulas give back the set values** (within 0.01 °C, 0.01 hPa, 0.1 %RH). The compensation is monotonic, so use binary search over the raw ADC range. The order matters: T first, because `t_fine` feeds P and H.
- Timing: forced mode → `measuring` = 1 for the real measurement time (datasheet formula: 1.25 + 2.3·osr_t + (2.3·osr_p + 0.575) + (2.3·osr_h + 0.575) ms), then the data registers update and mode returns to sleep. Normal mode → periodic measurements with period t_measure + t_standby (t_sb codes: 0.5, 62.5, 125, 250, 500, 1000, 10, 20 ms). In sleep, the data registers keep their last values. The value right after reset is 0x80000/0x8000.
- IIR filter: apply the datasheet filter on T and P when filter ≠ 0.
- Auto-increment on burst reads. The register address pointer works as on the real chip (write the address, then repeated-start read).
- Noise: add small configurable Gaussian noise (default ±0.02 °C, ±0.5 Pa, ±0.05 %RH), reduced by oversampling.
- Valid ranges: T −40…+85 °C, P 300…1100 hPa, RH 0…100 %.
- GUI: sliders and number inputs for temperature (default 22.0 °C), pressure (default 1013.25 hPa) and humidity (default 45 %). Option: "drift" mode (slow random walk) and "breathe on sensor" button (+RH, +T for a few seconds).

### 4.8 DS18B20 – 1-Wire on GPIO4, Linux w1 sysfs interface
Real students read it through the Linux kernel driver (`w1-gpio` + `w1-therm`), not by bit-banging. Emulate the **sysfs tree**:
- `/sys/bus/w1/devices/` contains `w1_bus_master1` and `28-XXXXXXXXXXXX`. The id is the family code 0x28 plus a 48-bit serial in lowercase hex, 12 hex digits. Use a configurable serial; the default is random but fixed per installation and written to config. The 8-bit CRC of the 64-bit ROM must be valid if anything exposes it.
- `/sys/bus/w1/devices/28-…/w1_slave`. Reading it triggers a conversion. The read **blocks for the conversion time** (93.75/187.5/375/750 ms for 9/10/11/12-bit resolution; default 12-bit, 750 ms). The content is exactly two lines, in the real kernel format:
  ```
  72 01 4b 46 7f ff 0e 10 57 : crc=57 YES
  72 01 4b 46 7f ff 0e 10 57 t=23125
  ```
  The 9 bytes are the real scratchpad: temp LSB, temp MSB, TH, TL, config register, 0xFF, reserved, 0x10, CRC-8/MAXIM. `t=` is in millidegrees. Encode the temperature in the scratchpad as two's complement with 1/16 °C resolution, and quantise it to the configured resolution (9-bit: 0.5 °C, 10-bit: 0.25, 11-bit: 0.125, 12-bit: 0.0625). The value right after power-on, before the first conversion, is **85.000 °C** (the power-on reset value 0x0550). Show it if "simulate first-read 85 °C glitch" is enabled (default off).
- Also provide the newer-kernel attribute files: `temperature` (millidegrees, one integer + newline), `resolution` (read/write 9–12), `alarms` (TH TL, read/write), `ext_power` (1 = externally powered), `name`, `id`. At bus master level: `w1_master_slaves`, `w1_master_slave_count`, `therm_bulk_read`.
- Provide a "CRC error" fault-injection option (`crc=xx NO` line) to test students' retry logic.
- Make these paths readable by unmodified code that uses `open('/sys/bus/w1/devices/28-.../w1_slave')`, `glob.glob('/sys/bus/w1/devices/28*')`, `os.listdir`, `os.path.exists`, `pathlib.Path`. See §5.3 for how.
- If `w1-gpio` is "disabled" in the emulator config, the directory does not exist. Also handle `os.system('modprobe w1-gpio')` and `os.system('modprobe w1-therm')` calls (common in tutorials): treat them as no-ops that succeed.
- Range −55…+125 °C. The GUI slider defaults to 21.5 °C. Option: "pinch sensor" (heats towards 33 °C with a thermal time constant of about 10 s).

### 4.9 RFID-RC522 (MFRC522) – SPI0 CE0 → spidev(0,0); RST = GPIO25; IRQ not connected
Emulate the **MFRC522 at register and command level**, plus the virtual cards in the field. The host never sees MIFARE Crypto1 because the chip does it internally. So emulate authentication as success or failure by comparing keys, then set `Status2Reg.MFCrypto1On`.
- SPI framing: first byte = address byte `((reg << 1) & 0x7E) | (0x80 if read else 0)`. Then read multi-byte transfers as repeated address bytes. Reads return the register value in the byte position after each address byte (as in the datasheet's SPI timing).
- RST (GPIO25) LOW → hard power-down/reset; going HIGH → reset defaults. Bytes sent while RST is LOW get no answer (MISO reads 0x00). The usual Python libraries pull RST HIGH in their constructor.
- Registers (implement all of the following; give the rest reset defaults from the datasheet): CommandReg 0x01, ComIEnReg 0x02, DivIEnReg 0x03, ComIrqReg 0x04, DivIrqReg 0x05, ErrorReg 0x06, Status1Reg 0x07, Status2Reg 0x08, FIFODataReg 0x09, FIFOLevelReg 0x0A (bit7 FlushBuffer), WaterLevelReg 0x0B, ControlReg 0x0C (RxLastBits[2:0]), BitFramingReg 0x0D (StartSend bit7, RxAlign, TxLastBits[2:0]), CollReg 0x0E, ModeReg 0x11, TxModeReg 0x12, RxModeReg 0x13, TxControlReg 0x14 (antenna on = bits 0–1), TxASKReg 0x15, CRCResultRegH 0x21 / L 0x22, RFCfgReg 0x26, TModeReg 0x2A, TPrescalerReg 0x2B, TReloadRegH/L 0x2C/0x2D, TCounterValReg 0x2E/0x2F, **VersionReg 0x37 = 0x92** (MFRC522 v2.0; make 0x91 selectable).
- Commands (CommandReg): Idle 0x00, Mem 0x01, GenerateRandomID 0x02, **CalcCRC 0x03** (CRC_A: ISO 14443-A, preset 0x6363, reflected polynomial 0x8408, result in CRCResultReg; set DivIrqReg.CRCIRq 0x04), Transmit 0x04, NoCmdChange 0x07, Receive 0x08, **Transceive 0x0C** (transmission starts when BitFramingReg.StartSend is set), **MFAuthent 0x0E**, **SoftReset 0x0F**.
- After Transceive: if a card answers → put the response in the FIFO, set ComIrqReg RxIRq (0x20) and IdleIRq (0x10), set ControlReg.RxLastBits for partial bytes (for example a 4-bit ACK), ErrorReg = 0. If no card answers or the antenna is off → set TimerIRq (0x01) after the timer period (TMode/TPrescaler/TReload give the timeout; about 25 ms with the common library settings). Apply real CollErr, ParityErr and CRCErr bits only in fault-injection mode.
- ISO 14443-A / MIFARE card behaviour (the virtual card answers what the chip transmits):
  - Card states: IDLE → READY → ACTIVE → AUTHENTICATED; HALT.
  - **REQA 0x26** (7 bits, TxLastBits=7) answers only from IDLE. **WUPA 0x52** answers from IDLE or HALT. Answer ATQA = `0x04 0x00` for MIFARE Classic 1K (4-byte UID), `0x44 0x00` for NTAG213 / Ultralight (7-byte UID).
  - **Anticollision CL1** `0x93 0x20` → UID0..UID3 + BCC (XOR of the 4 bytes). For 7-byte UIDs: CT 0x88 + UID0..2 + BCC, then cascade level 2 `0x95 0x20`.
  - **SELECT** `0x93 0x70` + 4 UID bytes + BCC + CRC_A → SAK + CRC_A (SAK 0x08 = Classic 1K; 0x04 = UID not complete (cascade); 0x00 = NTAG/Ultralight at CL2).
  - **AUTH** via MFAuthent (FIFO: 0x60 = key A or 0x61 = key B, block address, 6 key bytes, 4 UID bytes) → if the key matches that sector's trailer: Status2Reg bit3 MFCrypto1On = 1, IdleIRq set. Otherwise the timer runs out (TimerIRq), as with a real card.
  - **READ** `0x30 blk` + CRC → 16 bytes + CRC_A (Classic: must be authenticated for that sector, and access bits must allow it). NTAG: READ returns 4 pages = 16 bytes, no auth.
  - **WRITE** `0xA0 blk` + CRC → 4-bit ACK `0x0A` → then 16 data bytes + CRC → 4-bit ACK `0x0A`. Answer NAK (0x04 or 0x05, 4 bits) on access violation. Block 0 (manufacturer block) is read-only on a normal card.
  - **HALT** `0x50 0x00` + CRC → no answer (the host sees a timeout); the card goes to HALT and clears its auth state.
  - Also support `StopCrypto1` (the host clears Status2Reg bit 3).
- Virtual cards:
  - Default card set (editable, saved in config): two **MIFARE Classic 1K** cards with distinct 4-byte UIDs and one **NTAG213** tag (7-byte UID, 45 pages). Users can add, delete, rename cards and set UID and memory.
  - Classic 1K memory: 16 sectors × 4 blocks × 16 bytes. Block 0 = UID + BCC + SAK + ATQA + manufacturer data. Sector trailers = key A `FF FF FF FF FF FF`, access bits `FF 07 80`, GPB `69`, key B `FF FF FF FF FF FF` (factory transport configuration). Implement access-condition decoding for data blocks and trailers (key A reads, key B reads only if allowed, and so on). On a trailer read, key A always reads back as zeros.
  - Store card memory persistently, so a write survives restarting the emulator. A "factory reset card" button restores it.
- GUI: a reader graphic with a "card slot". Drag a card onto the reader, or click a card → "hold on reader" (stays in the field until removed), or "tap" (in the field for about 0.5 s). Only one card in the field at a time by default. Optional: allow 2 cards for collision testing (then CollReg / anticollision with bit collisions must be correct).
- Must work unmodified with the popular Python libraries: **`mfrc522` (pimylifeup: `SimpleMFRC522().read()`, `.read_id()`, `.write(text)`, and the low-level `MFRC522` class)**, `pi-rc522` (`RFID` class with `wait_for_tag`, `request`, `anticoll`, `select_tag`, `card_auth`, `read`, `write`), and the original `MFRC522-python` (mxgxw) code. Note: `SimpleMFRC522` uses spidev bus 0 device 0 and, by default, physical pin **22 (BOARD) = GPIO25** for RST. It calls `GPIO.setmode(GPIO.BOARD)` unless a mode is already set. This must work, and it must coexist with student code that already set BCM (RPi.GPIO raises `ValueError: A different mode has already been set!` when setmode is called with a different mode. Replicate that exactly, as the real kit behaves the same way. Do **not** quietly fix it).

---
