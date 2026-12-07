# Changing the kit and writing device plug-ins

The emulated kit is a list of **devices**. Each device is a plug-in: a Python class (the
chip/component model) plus an optional GUI widget (one JavaScript file). The board, the buses,
the GUI page, the control API and the library shims never name a concrete device, so devices can
be removed, added or rewired without touching the rest of the code.

## 1. Change the kit from config.toml (no code)

The default kit is `DEFAULT_KIT` in `src/rpi_lab_emu/kit.py`. Every entry has a `kind` (device
type), a unique `name`, its wiring and its position in the drawing (`gui = {x, y}`).

```toml
[kit]
disabled = ["buzzer", "strip"]      # remove devices by name

[[kit.add]]                         # add a device
kind = "button"
name = "blue"
title = "Blue button"
pin = 22
color = "#3b82f6"
key = "b"                           # keyboard shortcut in the GUI
gui = { x = 610, y = 498 }          # front wall is y > 462

[red]                               # rewire / reconfigure a device: any key of its spec
pin = 16
```

The same works on the command line, e.g.
`rpi-emu --set red.pin=16 --set 'kit.disabled=["buzzer"]' run prog.py`.

A removed device behaves like an empty socket on the real kit: its pins are free (floating
unless pulled), I²C reads give `OSError: [Errno 121]`, SPI reads return zeros, the 1-Wire bus
lists no sensor, `rpi_ws281x` logs that nothing is connected.

### Built-in device kinds

| kind | parameters |
|---|---|
| `button` | `pin`, `color`, `key` |
| `encoder` | `a`, `b`, `swap_direction`, `edges_per_detent`, `detents_per_rev`, `edge_interval_ms` |
| `led_module` | `channels`: list of BCM numbers (active-HIGH) or rail names (`"3V3"`, `"5V"`, always on) |
| `buzzer` | `pin`, `active_level`, `type`, `tone_hz` |
| `ws2812` | `pin`, `count` |
| `ssd1331` | `spi_bus`, `cs`, `dc`, `rst` |
| `mfrc522` | `spi_bus`, `cs`, `rst`, `version`, `wallet_path`, `allow_two_cards` |
| `bme280` | `address`, `temperature`, `pressure`, `humidity`, `noise_t/p/h` |
| `ds18b20` | `pin` (must be `interfaces.w1_pin` to appear in sysfs), `serial`, `resolution`, `temperature` |

All kinds also take `title` and `gui = {x, y}`.

## 2. Write a new device kind

A device is a subclass of `rpi_lab_emu.devices.Device` registered with `@register("kind")`.
Implement only the hooks it needs (full list in `devices/base.py`):

```python
from rpi_lab_emu.devices import Device, register

@register("tmp102")
class Tmp102(Device):
    """TI TMP102 I2C temperature sensor."""
    defaults = {"address": 0x48, "temperature": 25.0}
    settings = (("address", "I2C address", [0x48, 0x49]),)   # shown in the GUI Settings tab

    @property
    def i2c_address(self):             # the board routes I2C bus 1 traffic for this address here
        return int(self.p("address"))

    def pins(self):                    # labels in the header view
        return {2: "TMP102 SDA", 3: "TMP102 SCL"}

    def present(self):
        return True

    def i2c_write(self, data):
        if data:                       # an empty write is an address probe (i2cdetect)
            self.ptr = data[0]

    def i2c_read(self, n):
        raw = int(self.p("temperature") * 16) << 4
        return [raw >> 8, raw & 0xFF][:n]

    def snapshot(self):                # state for the GUI widget, 30x per second
        return {"temperature": self.p("temperature")}

    def handle(self, msg):             # input from the GUI widget
        self.params["temperature"] = float(msg["temperature"])
```

`self.params` is the device's live config section (`[name]` in config.toml, merged with
`defaults` and the kit spec); the GUI Settings tab edits it in place.

Other hooks: `spi = (bus, cs_gpio)` + `spi_transfer(data)`; `w1_family` for 1-Wire sysfs
devices; `board.add_listener(pin, fn)` to react to GPIO edges (e.g. a reset or D/C line);
`board.set_contact(pin, name, closed)` to pull a line to GND like a switch;
`claim_pull_up(pin)` for a module's pull-up resistor; `power_on()`; `frame_version` +
`frame_bytes()` for a display; `api(emulator)` for what `emulator.<name>` returns.

### Where to put it

- **In this repository:** a module under `src/rpi_lab_emu/devices/` imported in
  `devices/__init__.py`, and the widget in `server/static/widgets/<kind>.js`.
- **As a separate package:** declare an entry point, and put the widget in a `widgets/`
  folder next to the module (or set `widget_path` on the class):

  ```toml
  [project.entry-points."rpi_lab_emu.devices"]
  tmp102 = "my_kit_extras.tmp102"
  ```

Then add it to the kit with `[[kit.add]] kind = "tmp102" ...`.

## 3. The GUI widget

`widgets/<kind>.js` registers a factory. It draws into an SVG group already translated to the
device's `gui.x / gui.y`, and returns callbacks:

```js
EMU.widget("tmp102", function (dev, ctx) {
  ctx.el("rect", {x: 0, y: 0, width: 40, height: 30, rx: 3, fill: "#0e7490"}, ctx.g);
  const label = ctx.el("text", {x: 20, y: -4, "text-anchor": "middle", "font-size": 9}, ctx.g);
  const box = ctx.panel("Sensors");                       // a fieldset in the "Sensors" tab
  const input = document.createElement("input"); input.type = "number"; box.appendChild(input);
  input.onchange = () => ctx.send("set", {temperature: +input.value});
  return {
    update(state) { label.textContent = state.temperature.toFixed(2) + " °C"; },
    // frame(bytes) {}  binary frames, reply(msg) {}  replies of handle()
  };
});
```

`ctx` also offers `headerButton(text, fn)` and `key(key, down, up, hint)`. A device without a
widget still appears in the drawing as a grey placeholder with its name, and in the header view.

## 4. Tests

`tests/test_modularity.py` removes every device in turn, adds and rewires devices, registers a
custom kind, and checks that the GUI endpoints follow the kit. Copy its patterns for a new device.
