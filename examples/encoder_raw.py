# Manual quadrature decoder with RPi.GPIO.
# Works on Raspberry Pi OS Bullseye and Bookworm: edge callbacks where RPi.GPIO
# supports them, otherwise (Bookworm, kernel 6.6+) the pins are polled.
import time
import RPi.GPIO as GPIO

A, B = 17, 27
TABLE = {(0b11, 0b01): 1, (0b01, 0b00): 1, (0b00, 0b10): 1, (0b10, 0b11): 1,
         (0b11, 0b10): -1, (0b10, 0b00): -1, (0b00, 0b01): -1, (0b01, 0b11): -1}
position = 0
last = None
shown = 0

def edge(channel=None):
    global position, last, shown
    state = (GPIO.input(A) << 1) | GPIO.input(B)
    if state == last:
        return
    position += TABLE.get((last, state), 0)   # bounce = back-and-forth steps, they cancel out
    last = state
    if state == 0b11 and position // 4 != shown:
        shown = position // 4
        print("detent", shown)

GPIO.setmode(GPIO.BCM)
GPIO.setwarnings(False)        # GPIO17 is also SPI1 CE1 on this kit (dtoverlay=spi1-3cs)
GPIO.setup([A, B], GPIO.IN, pull_up_down=GPIO.PUD_UP)
last = (GPIO.input(A) << 1) | GPIO.input(B)
try:
    try:
        GPIO.add_event_detect(A, GPIO.BOTH, callback=edge)
        GPIO.add_event_detect(B, GPIO.BOTH, callback=edge)
        while True:
            time.sleep(1)
    except RuntimeError:
        # "Failed to add edge detection": poll both contacts every 0.5 ms
        while True:
            edge()
            time.sleep(0.0005)
except KeyboardInterrupt:
    pass
finally:
    GPIO.cleanup()
