# Waveshare 0.95" RGB OLED (SSD1331) on SPI1 CE2, D/C = GPIO7, RES = GPIO24
import os
import sys
import time

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import spidev
from PIL import Image, ImageDraw, ImageFont
from waveshare_OLED import OLED_0in95_rgb

disp = OLED_0in95_rgb.OLED_0in95_rgb(spi=spidev.SpiDev(1, 2), rst=24, dc=7)
disp.Init()
disp.clear()

image = Image.new("RGB", (disp.width, disp.height), "BLACK")
draw = ImageDraw.Draw(image)
font = ImageFont.load_default()
draw.rectangle((0, 0, 95, 63), outline="WHITE")
draw.text((6, 4), "Hello, IoT!", fill="YELLOW", font=font)
draw.ellipse((8, 22, 38, 52), fill="RED")
draw.rectangle((44, 22, 70, 52), fill="GREEN")
draw.polygon([(76, 52), (90, 52), (83, 22)], fill="BLUE")
disp.ShowImage(disp.getbuffer(image))
time.sleep(2)
