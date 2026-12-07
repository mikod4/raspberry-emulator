# The same OLED through luma.oled
import time
from luma.core.interface.serial import spi
from luma.core.render import canvas
from luma.oled.device import ssd1331

serial = spi(port=1, device=2, gpio_DC=7, gpio_RST=24)
device = ssd1331(serial)
for i in range(30):
    with canvas(device) as draw:
        draw.rectangle(device.bounding_box, outline="white")
        draw.text((8, 10), "luma.oled", fill="cyan")
        draw.text((8, 30), "frame %d" % i, fill="orange")
    time.sleep(0.1)
