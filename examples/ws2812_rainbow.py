# Rainbow on the 8-LED WS2812 stick (rpi_ws281x, GPIO18, GRB)
import time
from rpi_ws281x import PixelStrip, Color, ws

LED_COUNT, LED_PIN = 8, 18
strip = PixelStrip(LED_COUNT, LED_PIN, 800000, 10, False, 64, 0, ws.WS2811_STRIP_GRB)
strip.begin()

def wheel(pos):
    if pos < 85:
        return Color(pos * 3, 255 - pos * 3, 0)
    if pos < 170:
        pos -= 85
        return Color(255 - pos * 3, 0, pos * 3)
    pos -= 170
    return Color(0, pos * 3, 255 - pos * 3)

try:
    j = 0
    while True:
        for i in range(strip.numPixels()):
            strip.setPixelColor(i, wheel((i * 256 // strip.numPixels() + j) & 255))
        strip.show()
        j = (j + 4) % 256
        time.sleep(0.03)
except KeyboardInterrupt:
    for i in range(strip.numPixels()):
        strip.setPixelColor(i, Color(0, 0, 0))
    strip.show()
