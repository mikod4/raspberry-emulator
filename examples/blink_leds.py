# LED1-LED4 chase (RPi.GPIO, BCM numbering)
import time
import RPi.GPIO as GPIO

LEDS = [13, 12, 19, 26]   # LED1, LED2, LED3, LED4

GPIO.setmode(GPIO.BCM)
GPIO.setwarnings(False)
GPIO.setup(LEDS, GPIO.OUT, initial=GPIO.LOW)
try:
    while True:
        for pin in LEDS:
            GPIO.output(pin, GPIO.HIGH)
            time.sleep(0.15)
            GPIO.output(pin, GPIO.LOW)
except KeyboardInterrupt:
    pass
finally:
    GPIO.cleanup()
