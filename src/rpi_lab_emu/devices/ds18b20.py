"""DS18B20 on the w1-gpio bus, as seen through the Linux w1-therm driver."""
import hashlib
import math
import threading
import time

from .base import Device, register

CONV_MS = {9: 93.75, 10: 187.5, 11: 375.0, 12: 750.0}
CFG_REG = {9: 0x1F, 10: 0x3F, 11: 0x5F, 12: 0x7F}


def crc8_maxim(data):
    crc = 0
    for byte in data:
        for _ in range(8):
            mix = (crc ^ byte) & 1
            crc >>= 1
            if mix:
                crc ^= 0x8C
            byte >>= 1
    return crc


@register("ds18b20")
class Ds18b20(Device):
    """DS18B20 on the w1-gpio bus master pin (externally powered, 4.7 kOhm pull-up)."""
    w1_family = 0x28
    defaults = {"pin": 4, "serial": "", "resolution": 12, "temperature": 21.5, "first_read_85": False}

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        serial = self.p("serial") or hashlib.sha1(name.encode()).hexdigest()[:12]   # stable per name
        self.serial = int(serial, 16) & 0xFFFFFFFFFFFF
        self.temperature = float(self.p("temperature"))
        self.claim_pull_up(int(self.p("pin")))
        self.fault_absent = False
        self.fault_crc = False
        self.pinch = False
        self._lock = threading.Lock()
        self.power_on()

    def pins(self):
        return {int(self.p("pin")): f"{self.title or 'DS18B20'} DQ (1-Wire)"}

    def handle(self, msg):
        self.set(temperature=msg.get("temperature"), pinch=msg.get("pinch"))
        if "absent" in msg:
            self.fault_absent = bool(msg["absent"])
        if "crc_error" in msg:
            self.fault_crc = bool(msg["crc_error"])
        if "resolution" in msg:
            if int(msg["resolution"]) not in CONV_MS:
                raise ValueError("resolution must be 9, 10, 11 or 12")
            self.resolution = int(msg["resolution"])

    def power_on(self):
        cfg = self.params
        self.resolution = int(cfg["resolution"])
        self.th, self.tl = 0x4B, 0x46
        self.raw = 0x0550 if cfg.get("first_read_85") else None   # power-on value 85 degC
        self._glitched = False
        self._sensor_t = self.temperature
        self._t_last = time.monotonic()

    # ------------------------------------------------------------ model
    @property
    def rom(self):
        body = bytes([0x28]) + self.serial.to_bytes(6, "little")
        return body + bytes([crc8_maxim(body)])

    @property
    def dirname(self):
        return "28-%012x" % self.serial

    def set(self, temperature=None, pinch=None):
        if temperature is not None:
            self.temperature = max(-55.0, min(125.0, float(temperature)))
            if not self.pinch:
                self._sensor_t = self.temperature     # the slider sets the ambient = body temperature
                self._t_last = time.monotonic()
        if pinch is not None:
            self.pinch = bool(pinch)

    def sensor_temperature(self):
        """Temperature of the TO-92 body (thermal time constant ~10 s when pinched)."""
        now = time.monotonic()
        target = 33.0 if self.pinch else self.temperature
        dt = now - self._t_last
        self._t_last = now
        if not self.pinch and abs(self._sensor_t - target) < 0.01:
            self._sensor_t = target
        else:
            self._sensor_t = target + (self._sensor_t - target) * math.exp(-dt / 10.0)
        return self._sensor_t

    def convert(self, block=True):
        with self._lock:
            if block:
                time.sleep(CONV_MS[self.resolution] / 1000.0)
            t = self.sensor_temperature()
            step = 1 << (12 - self.resolution)
            raw = int(math.floor(t * 16 / step + 0.5)) * step
            self.raw = max(-55 * 16, min(125 * 16, raw)) & 0xFFFF

    def scratchpad(self):
        raw = 0x0550 if self.raw is None else self.raw
        sp = bytes([raw & 0xFF, raw >> 8, self.th & 0xFF, self.tl & 0xFF,
                    CFG_REG[self.resolution], 0xFF, (0x10 - (raw & 0x0F)) & 0xFF, 0x10])
        return sp + bytes([crc8_maxim(sp)])

    @staticmethod
    def millideg(raw):
        v = raw - 0x10000 if raw & 0x8000 else raw
        return int(v * 1000 / 16)      # C integer division (truncates toward zero)

    def _read_convert(self):
        """A read triggers a conversion - except the 'first read returns 85 degC' glitch."""
        if self.raw == 0x0550 and self.params.get("first_read_85") and not getattr(self, "_glitched", False):
            self._glitched = True
            time.sleep(CONV_MS[self.resolution] / 1000.0)
            return
        self.convert(block=True)

    def w1_slave(self):
        self._read_convert()
        sp = bytearray(self.scratchpad())
        crc = sp[8]
        verdict = "YES"
        if self.fault_crc:
            sp[1] ^= 0x01
            verdict = "NO"
        hexs = " ".join("%02x" % b for b in sp)
        t = self.millideg(sp[0] | (sp[1] << 8))
        return f"{hexs} : crc={crc:02x} {verdict}\n{hexs} t={t}\n"

    def temperature_file(self):
        self._read_convert()
        return f"{self.millideg(self.raw)}\n"

    def write_w1_slave(self, text):
        """Kernel w1_therm: writing 9..12 sets the resolution, 0 stores to EEPROM."""
        v = int(text.strip() or 0)
        if 9 <= v <= 12:
            self.resolution = v
        elif v not in (0, 1):
            raise OSError(22, "Invalid argument")

    def snapshot(self):
        return {"temperature": self.temperature, "sensor": round(self._sensor_t, 3),
                "resolution": self.resolution, "id": self.dirname, "pinch": self.pinch,
                "absent": self.fault_absent, "crc_error": self.fault_crc}
