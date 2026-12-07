# Integration demo: BME280 + DS18B20 on the OLED, encoder switches pages,
# red button toggles the buzzer alarm, WS2812 shows a temperature bar.
import glob
import threading
import time

import bme280
import smbus2
from gpiozero import Button, Buzzer, RotaryEncoder
from luma.core.interface.serial import spi
from luma.core.render import canvas
from luma.oled.device import ssd1331
from rpi_ws281x import Color, PixelStrip

ALARM_C = 30.0
bus = smbus2.SMBus(1)
cal = bme280.load_calibration_params(bus, 0x76)
oled = ssd1331(spi(port=1, device=2, gpio_DC=7, gpio_RST=24))
strip = PixelStrip(8, 18, brightness=40)
strip.begin()
encoder = RotaryEncoder(17, 27, max_steps=0)
red = Button(5, bounce_time=0.05)
buzzer = Buzzer(23)
alarm_enabled = True
ds_temp = None


def toggle_alarm():
    global alarm_enabled
    alarm_enabled = not alarm_enabled
    print("alarm", "ON" if alarm_enabled else "OFF")


red.when_pressed = toggle_alarm


def ds_reader():
    global ds_temp
    files = glob.glob("/sys/bus/w1/devices/28*/w1_slave")
    while files:
        with open(files[0]) as f:
            lines = f.readlines()
        if lines[0].strip().endswith("YES"):
            ds_temp = int(lines[1].split("t=")[1]) / 1000.0


threading.Thread(target=ds_reader, daemon=True).start()


def bar(temp):
    lit = max(0, min(8, int((temp - 10) / 3)))
    for i in range(8):
        c = Color(0, 0, 0)
        if i < lit:
            c = Color(0, 0, 255) if i < 3 else Color(0, 255, 0) if i < 6 else Color(255, 0, 0)
        strip.setPixelColor(i, c)
    strip.show()


try:
    while True:
        d = bme280.sample(bus, 0x76, cal)
        page = encoder.steps % 3
        with canvas(oled) as draw:
            draw.text((2, 0), "Weather %d/3" % (page + 1), fill="yellow")
            if page == 0:
                draw.text((2, 20), "T  %.1f C" % d.temperature, fill="white")
                draw.text((2, 34), "RH %.0f %%" % d.humidity, fill="cyan")
            elif page == 1:
                draw.text((2, 20), "p %.1f" % d.pressure, fill="white")
                draw.text((2, 34), "hPa", fill="white")
            else:
                draw.text((2, 20), "DS18B20", fill="white")
                draw.text((2, 34), "-" if ds_temp is None else "%.2f C" % ds_temp, fill="orange")
            draw.text((2, 52), "alarm " + ("on" if alarm_enabled else "off"), fill="red" if alarm_enabled else "gray")
        bar(d.temperature)
        if alarm_enabled and d.temperature > ALARM_C:
            buzzer.on()
        else:
            buzzer.off()
        time.sleep(0.2)
except KeyboardInterrupt:
    pass
