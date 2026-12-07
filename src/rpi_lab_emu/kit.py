"""Composition of the lab kit: which devices exist, how they are wired, where they are drawn.

Change the kit from config.toml without touching code:

    [kit]
    disabled = ["buzzer"]            # remove devices by name

    [[kit.add]]                      # add devices
    kind = "button"
    name = "blue"
    pin = 22
    color = "#3b82f6"
    key = "b"
    gui = { x = 610, y = 498 }

    [red]                            # modify a device (any spec key)
    pin = 16

Each spec key can also be set with ``--set <name>.<key>=<value>``.
"""
import copy

DEFAULT_KIT = [
    {"kind": "led_module", "name": "leds", "title": "Blue LED module (Gotronik)",
     "channels": [13, 12, 19, 26, "3V3", "5V"], "gui": {"x": 210, "y": 36}},
    {"kind": "ssd1331", "name": "oled", "title": 'Waveshare 0.95" RGB OLED (SSD1331)',
     "spi_bus": 1, "cs": 16, "dc": 7, "rst": 24, "gui": {"x": 370, "y": 140}},
    {"kind": "ws2812", "name": "strip", "title": "WS2812 stick (CJMCU-2812-8)",
     "pin": 18, "count": 8, "gui": {"x": 595, "y": 104}},
    {"kind": "mfrc522", "name": "rfid", "title": "RFID-RC522 (MFRC522)",
     "spi_bus": 0, "cs": 8, "rst": 25, "gui": {"x": 650, "y": 40}},
    {"kind": "buzzer", "name": "buzzer", "title": "Buzzer module", "pin": 23,
     "gui": {"x": 170, "y": 370}},
    {"kind": "bme280", "name": "bme280", "title": "BME280", "gui": {"x": 300, "y": 380}},
    {"kind": "ds18b20", "name": "ds18b20", "title": "DS18B20", "pin": 4, "gui": {"x": 392, "y": 384}},
    {"kind": "encoder", "name": "encoder", "title": "Rotary encoder", "a": 17, "b": 27,
     "gui": {"x": 250, "y": 498}},
    {"kind": "button", "name": "red", "title": "Red button", "pin": 5, "color": "#ef4444", "key": "r",
     "gui": {"x": 390, "y": 498}},
    {"kind": "button", "name": "green", "title": "Green button", "pin": 6, "color": "#22c55e", "key": "g",
     "gui": {"x": 500, "y": 498}},
]


def kit_specs(cfg):
    """The device specs for a configuration (defaults + kit.disabled / kit.add)."""
    kit = cfg.get("kit", {})
    disabled = kit.get("disabled", [])
    disabled = {disabled} if isinstance(disabled, str) else set(disabled)
    unknown = disabled - {s["name"] for s in DEFAULT_KIT}
    if unknown:
        raise ValueError(f"kit.disabled: no device named {', '.join(sorted(unknown))} "
                         f"(devices: {', '.join(s['name'] for s in DEFAULT_KIT)})")
    specs = [copy.deepcopy(s) for s in DEFAULT_KIT if s["name"] not in disabled]
    names = {s["name"] for s in specs}
    for extra in kit.get("add", []):
        if "kind" not in extra or "name" not in extra:
            raise ValueError(f"kit.add entry needs 'kind' and 'name': {extra}")
        if extra["name"] in names:
            raise ValueError(f"duplicate device name {extra['name']!r}")
        names.add(extra["name"])
        specs.append(copy.deepcopy(extra))
    return specs
