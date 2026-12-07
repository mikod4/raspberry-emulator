# Red / green buttons (active-LOW, internal pull-ups), RPi.GPIO.
# Works on Raspberry Pi OS Bullseye and Bookworm: edge detection where RPi.GPIO
# supports it, otherwise (Bookworm, kernel 6.6+) the pins are polled.
import time
import RPi.GPIO as GPIO

RED, GREEN = 5, 6
NAMES = {RED: "RED", GREEN: "GREEN"}

def pressed(channel):
    print(NAMES[channel] + " pressed")

GPIO.setmode(GPIO.BCM)
GPIO.setup([RED, GREEN], GPIO.IN, pull_up_down=GPIO.PUD_UP)
try:
    try:
        for pin in (RED, GREEN):
            GPIO.add_event_detect(pin, GPIO.FALLING, callback=pressed, bouncetime=200)
        while True:
            time.sleep(1)
    except RuntimeError:
        # "Failed to add edge detection": poll instead, with a 200 ms debounce
        last = {RED: 1, GREEN: 1}
        last_press = {RED: 0.0, GREEN: 0.0}
        while True:
            now = time.monotonic()
            for pin in (RED, GREEN):
                level = GPIO.input(pin)
                if last[pin] == 1 and level == 0 and now - last_press[pin] > 0.2:
                    last_press[pin] = now
                    pressed(pin)
                last[pin] = level
            time.sleep(0.005)
except KeyboardInterrupt:
    pass
finally:
    GPIO.cleanup()
