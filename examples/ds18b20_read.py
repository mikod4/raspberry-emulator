# DS18B20 through the Linux w1-therm driver. Usage: python ds18b20_read.py [raw|w1thermsensor]
import glob
import os
import sys
import time

if len(sys.argv) > 1 and sys.argv[1] == "w1thermsensor":
    from w1thermsensor import W1ThermSensor
    sensor = W1ThermSensor()
    for _ in range(3):
        print("%s: %.3f C" % (sensor.id, sensor.get_temperature()))
    sys.exit(0)

os.system("modprobe w1-gpio")
os.system("modprobe w1-therm")
device_file = glob.glob("/sys/bus/w1/devices/28*")[0] + "/w1_slave"

def read_temp():
    while True:
        with open(device_file, "r") as f:
            lines = f.readlines()
        if lines[0].strip()[-3:] == "YES":
            break
        time.sleep(0.2)
    pos = lines[1].find("t=")
    return float(lines[1][pos + 2:]) / 1000.0

for _ in range(3):
    print("%.3f C" % read_temp())
