# Write text to a MIFARE Classic card
import sys
import RPi.GPIO as GPIO
from mfrc522 import SimpleMFRC522

reader = SimpleMFRC522()
try:
    text = sys.argv[1] if len(sys.argv) > 1 else "PWr IoT lab"
    print("Now place your tag to write")
    reader.write(text)
    print("Written")
finally:
    GPIO.cleanup()
