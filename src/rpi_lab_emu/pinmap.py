"""Authoritative pin map of the kit (spec section 2) and the 40-pin header."""

# physical pin -> header name. GPIO pins are "GPIOn".
HEADER = {
    1: "3V3", 2: "5V", 3: "GPIO2", 4: "5V", 5: "GPIO3", 6: "GND", 7: "GPIO4", 8: "GPIO14",
    9: "GND", 10: "GPIO15", 11: "GPIO17", 12: "GPIO18", 13: "GPIO27", 14: "GND", 15: "GPIO22",
    16: "GPIO23", 17: "3V3", 18: "GPIO24", 19: "GPIO10", 20: "GND", 21: "GPIO9", 22: "GPIO25",
    23: "GPIO11", 24: "GPIO8", 25: "GND", 26: "GPIO7", 27: "GPIO0", 28: "GPIO1", 29: "GPIO5",
    30: "GND", 31: "GPIO6", 32: "GPIO12", 33: "GPIO13", 34: "GND", 35: "GPIO19", 36: "GPIO16",
    37: "GPIO26", 38: "GPIO20", 39: "GND", 40: "GPIO21",
}

# identical to RPi.GPIO's pin_to_gpio_rev3 table
BOARD_TO_BCM = {p: int(n[4:]) for p, n in HEADER.items() if n.startswith("GPIO")}
BCM_TO_BOARD = {v: k for k, v in BOARD_TO_BCM.items()}

# Labels of pins no device claims (devices label their own pins, see devices/base.py)
STATIC_LABELS = {0: "Do not connect! (HAT ID EEPROM)", 1: "Do not connect! (HAT ID EEPROM)",
                 14: "UART (not connected)", 15: "UART (not connected)"}

# Reference wiring of the default kit: BCM -> (function, device label). Documentation only;
# the live wiring comes from the device specs in kit.py.
KIT = {
    0: ("ID_SD", "Do not connect! (HAT ID EEPROM)"),
    1: ("ID_SC", "Do not connect! (HAT ID EEPROM)"),
    2: ("I2C1 SDA", "BME280 SDA"),
    3: ("I2C1 SCL", "BME280 SCL"),
    4: ("1-Wire", "DS18B20 DQ"),
    5: ("Digital IN", "RED button"),
    6: ("Digital IN", "GREEN button"),
    7: ("GPIO OUT", "OLED D/C"),
    8: ("SPI0 CE0", "RFID SDA (CS)"),
    9: ("SPI0 MISO", "RFID MISO"),
    10: ("SPI0 MOSI", "RFID MOSI"),
    11: ("SPI0 SCLK", "RFID SCK"),
    12: ("PWM0", "LED 2"),
    13: ("PWM1", "LED 1"),
    14: ("TXD0", "UART (not connected)"),
    15: ("RXD0", "UART (not connected)"),
    16: ("SPI1 CE2", "OLED CS"),
    17: ("Digital IN", "ENCODER Left (A)"),
    18: ("PWM0", "WS2812 DIN"),
    19: ("Digital OUT", "LED 3"),
    20: ("SPI1 MOSI", "OLED DIN"),
    21: ("SPI1 SCLK", "OLED CLK"),
    22: ("-", "Free"),
    23: ("Digital OUT", "Buzzer"),
    24: ("RESET", "OLED RES"),
    25: ("RESET", "RFID RST"),
    26: ("Digital OUT", "LED 4"),
    27: ("Digital IN", "ENCODER Right (B)"),
}

LED_PINS = {1: 13, 2: 12, 3: 19, 4: 26}
BUTTON_PINS = {"red": 5, "green": 6}
ENCODER_A, ENCODER_B = 17, 27
BUZZER_PIN = 23
WS2812_PIN = 18
OLED_DC, OLED_RST, OLED_CS = 7, 24, 16
RFID_RST, RFID_CS = 25, 8
W1_PIN = 4


def label(bcm):
    return KIT.get(bcm, ("", ""))[1]


def pinout_text(label=label):
    """The header with kit labels (used by `rpi-emu pinout`)."""
    lines = ["Raspberry Pi 4 Model B - PWr IoT lab kit header", ""]
    for p in range(1, 41, 2):
        a, b = HEADER[p], HEADER[p + 1]
        la = label(int(a[4:])) if a.startswith("GPIO") else ""
        lb = label(int(b[4:])) if b.startswith("GPIO") else ""
        lines.append(f"{la:>32} {a:>7} ({p:2d}) ({p+1:2d}) {b:<7} {lb}")
    return "\n".join(lines)
