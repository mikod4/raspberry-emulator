"""The default kit must match the course PDF ("Zestawy laboratoryjne z Raspberry Pi 4 - Wprowadzenie"),
page 35 (connection table) and page 34 (schematic)."""
from rpi_lab_emu import pinmap
from tests.conftest import make_board

# page 35: GPIO -> (RPi pin, function, device)
PDF_TABLE = {
    0: (27, "", "Do not connect !"), 1: (28, "", "Do not connect !"),
    2: (3, "SDA1", "BME280"), 3: (5, "SCL1", "BME280"), 4: (7, "1Wire", "DS18B20"),
    5: (29, "Digital IN", "RED Button"), 6: (31, "Digital IN", "GREEN Button"),
    7: (26, "D/C", "OLED"), 8: (24, "SPI0 CE0_N", "RFID"), 9: (21, "SPI0 MISO", "RFID"),
    10: (19, "SPI0 MOSI", "RFID"), 11: (23, "SPI0 CLK", "RFID"), 12: (32, "PWM", "LED 2"),
    13: (33, "PWM", "LED 1"), 14: (8, "TXD0", "UART - not connected"), 15: (10, "RXD0", "UART - not connected"),
    16: (36, "SPI1 CE2_N", "OLED"), 17: (11, "Digital IN", "ENCODER Left"), 18: (12, "WS2812", "LED WS2812"),
    19: (35, "Digital OUT", "LED 3"), 20: (38, "SPI1 MOSI", "OLED"), 21: (40, "SPI1 CLK", "OLED"),
    22: (15, "", "Free"), 23: (16, "Digital OUT", "Buzzer"), 24: (18, "RESET", "OLED"),
    25: (22, "RESET", "RFID"), 26: (37, "Digital OUT", "LED 4"), 27: (13, "Digital IN", "ENCODER Right"),
}
DEVICE_OF = {"BME280": "bme280", "DS18B20": "ds18b20", "RED Button": "red", "GREEN Button": "green",
             "OLED": "oled", "RFID": "rfid", "LED 1": "leds", "LED 2": "leds", "LED 3": "leds", "LED 4": "leds",
             "ENCODER Left": "encoder", "ENCODER Right": "encoder", "LED WS2812": "strip", "Buzzer": "buzzer"}


def test_physical_pins_match_pdf():
    for gpio, (phys, _, _) in PDF_TABLE.items():
        assert pinmap.BCM_TO_BOARD[gpio] == phys


def test_every_wired_gpio_belongs_to_the_right_device(tmp_path):
    b = make_board(tmp_path)
    for gpio, (_, _, device) in PDF_TABLE.items():
        owner = b.device_on_pin(gpio)
        if device in DEVICE_OF:
            assert owner is not None and owner.name == DEVICE_OF[device], (gpio, device, owner)
        else:
            assert owner is None, (gpio, device, owner.name)


def test_led_numbering_and_power_leds(tmp_path):
    b = make_board(tmp_path)
    leds = b.devices["leds"]
    assert [leds.p("channels")[i] for i in range(4)] == [13, 12, 19, 26]       # LED1..LED4
    assert leds[5].is_lit and leds[6].is_lit                                   # 3.3 V and 5 V indicators


def test_schematic_details(tmp_path):
    b = make_board(tmp_path)
    # buttons and encoder contacts close to GND (through 2.2 k): active-LOW with the pull-up
    b.set_pull(5, "up")
    b.devices["red"].press()
    import time
    time.sleep(0.01)
    assert b.read(5) == 0
    # DS18B20 bus has the 4.7 k pull-up, RFID RST and OLED RES are inputs pulled high on the modules
    assert b.lines[4].ext_pull == "up"
    # BME280 CSB/SDO not wired -> one fixed address; RFID IRQ not wired
    assert b.devices["bme280"].address == 0x76
    assert b.devices["oled"].spi == (1, 16) and b.devices["rfid"].spi == (0, 8)
