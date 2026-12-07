# Rainbow with Adafruit CircuitPython neopixel (Blinka)
import time
import board
import neopixel

pixels = neopixel.NeoPixel(board.D18, 8, brightness=0.25, auto_write=False, pixel_order=neopixel.GRB)

def wheel(pos):
    if pos < 85:
        return (pos * 3, 255 - pos * 3, 0)
    if pos < 170:
        pos -= 85
        return (255 - pos * 3, 0, pos * 3)
    pos -= 170
    return (0, pos * 3, 255 - pos * 3)

try:
    j = 0
    while True:
        for i in range(8):
            pixels[i] = wheel((i * 32 + j) & 255)
        pixels.show()
        j = (j + 4) % 256
        time.sleep(0.03)
except KeyboardInterrupt:
    pixels.deinit()
