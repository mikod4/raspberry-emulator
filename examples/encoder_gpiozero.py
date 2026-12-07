# The encoder sets the brightness of LED1
from signal import pause
from gpiozero import PWMLED, RotaryEncoder

led = PWMLED(13)
encoder = RotaryEncoder(17, 27, max_steps=20)

def changed():
    led.value = (encoder.steps + 20) / 40
    print("steps:", encoder.steps, "brightness: %.2f" % led.value)

encoder.when_rotated = changed
changed()
pause()
