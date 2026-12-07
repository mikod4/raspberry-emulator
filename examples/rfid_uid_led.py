# Known card -> WS2812 green, unknown -> red
import sys
import time
from mfrc522 import SimpleMFRC522
from rpi_ws281x import PixelStrip, Color

KNOWN = set(int(x) for x in sys.argv[1:])
strip = PixelStrip(8, 18)
strip.begin()
reader = SimpleMFRC522()

def show(color):
    for i in range(8):
        strip.setPixelColor(i, color)
    strip.show()

misses = 0
while True:
    uid = reader.read_id_no_block()
    if uid is None:
        # A card that was just read sits in the READY state and ignores the next REQA,
        # so every other poll misses it (real MFRC522 behaviour). Clear after 2 misses.
        misses += 1
        if misses >= 2:
            show(Color(0, 0, 0))
    else:
        misses = 0
        print("UID:", uid)
        show(Color(0, 255, 0) if uid in KNOWN else Color(255, 0, 0))
    time.sleep(0.2)
