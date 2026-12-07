# Beep while the green button is pressed
from signal import pause
from gpiozero import Button, Buzzer

buzzer = Buzzer(23)
green = Button(6)
green.when_pressed = buzzer.on
green.when_released = buzzer.off
pause()
