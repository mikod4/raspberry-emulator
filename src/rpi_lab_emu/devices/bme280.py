"""Bosch BME280 at register level (I2C)."""
import math
import random
import struct
import time

from .base import Device, register

# One fixed, realistic set of trimming values (as read from a real GY-BME280 board).
CAL = dict(T1=28309, T2=26426, T3=50, P1=37755, P2=-10514, P3=3024, P4=7025, P5=-130,
           P6=-7, P7=9900, P8=-10230, P9=4285, H1=75, H2=362, H3=0, H4=313, H5=50, H6=30)

OSR = [0, 1, 2, 4, 8, 16, 16, 16]
T_SB_MS = [0.5, 62.5, 125, 250, 500, 1000, 10, 20]
FILTER_COEF = [1, 2, 4, 8, 16, 16, 16, 16]


def calib_bytes(c=CAL):
    """Registers 0x88..0xA1 (26 bytes) and 0xE1..0xE7 (7 bytes)."""
    b1 = struct.pack("<HhhHhhhhhhhh", c["T1"], c["T2"], c["T3"], c["P1"], c["P2"], c["P3"],
                     c["P4"], c["P5"], c["P6"], c["P7"], c["P8"], c["P9"])
    b1 += bytes([0x00, c["H1"]])     # 0xA0 reserved, 0xA1 = dig_H1
    h4, h5 = c["H4"] & 0xFFF, c["H5"] & 0xFFF
    b2 = struct.pack("<hB", c["H2"], c["H3"]) + bytes([
        (h4 >> 4) & 0xFF, ((h4 & 0x0F) | ((h5 & 0x0F) << 4)) & 0xFF, (h5 >> 4) & 0xFF,
        c["H6"] & 0xFF])
    return b1, b2


# ---------------------------------------------------------------- datasheet compensation
def comp_t_float(adc_T, c=CAL):
    var1 = (adc_T / 16384.0 - c["T1"] / 1024.0) * c["T2"]
    var2 = ((adc_T / 131072.0 - c["T1"] / 8192.0) ** 2) * c["T3"]
    t_fine = int(var1 + var2)
    return (var1 + var2) / 5120.0, t_fine


def comp_p_float(adc_P, t_fine, c=CAL):
    var1 = t_fine / 2.0 - 64000.0
    var2 = var1 * var1 * c["P6"] / 32768.0
    var2 = var2 + var1 * c["P5"] * 2.0
    var2 = var2 / 4.0 + c["P4"] * 65536.0
    var1 = (c["P3"] * var1 * var1 / 524288.0 + c["P2"] * var1) / 524288.0
    var1 = (1.0 + var1 / 32768.0) * c["P1"]
    if var1 == 0:
        return 0.0
    p = 1048576.0 - adc_P
    p = (p - var2 / 4096.0) * 6250.0 / var1
    var1 = c["P9"] * p * p / 2147483648.0
    var2 = p * c["P8"] / 32768.0
    return p + (var1 + var2 + c["P7"]) / 16.0   # Pa


def comp_h_float(adc_H, t_fine, c=CAL):
    h = t_fine - 76800.0
    h = (adc_H - (c["H4"] * 64.0 + c["H5"] / 16384.0 * h)) * (
        c["H2"] / 65536.0 * (1.0 + c["H6"] / 67108864.0 * h * (1.0 + c["H3"] / 67108864.0 * h)))
    h = h * (1.0 - c["H1"] * h / 524288.0)
    return max(0.0, min(100.0, h))


def comp_t_int(adc_T, c=CAL):
    var1 = ((((adc_T >> 3) - (c["T1"] << 1))) * c["T2"]) >> 11
    var2 = (((((adc_T >> 4) - c["T1"]) * ((adc_T >> 4) - c["T1"])) >> 12) * c["T3"]) >> 14
    t_fine = var1 + var2
    return (t_fine * 5 + 128) >> 8, t_fine          # 0.01 degC


def comp_p_int64(adc_P, t_fine, c=CAL):
    var1 = t_fine - 128000
    var2 = var1 * var1 * c["P6"]
    var2 = var2 + ((var1 * c["P5"]) << 17)
    var2 = var2 + (c["P4"] << 35)
    var1 = ((var1 * var1 * c["P3"]) >> 8) + ((var1 * c["P2"]) << 12)
    var1 = (((1 << 47) + var1) * c["P1"]) >> 33
    if var1 == 0:
        return 0
    p = 1048576 - adc_P
    p = int((((p << 31) - var2) * 3125) / var1)
    var1 = (c["P9"] * (p >> 13) * (p >> 13)) >> 25
    var2 = (c["P8"] * p) >> 19
    return ((p + var1 + var2) >> 8) + (c["P7"] << 4)   # Pa * 256


def comp_h_int(adc_H, t_fine, c=CAL):
    v = t_fine - 76800
    v = (((((adc_H << 14) - (c["H4"] << 20) - (c["H5"] * v)) + 16384) >> 15) *
         (((((((v * c["H6"]) >> 10) * (((v * c["H3"]) >> 11) + 32768)) >> 10) + 2097152) *
           c["H2"] + 8192) >> 14))
    v = v - (((((v >> 15) * (v >> 15)) >> 7) * c["H1"]) >> 4)
    v = max(0, min(v, 419430400))
    return v >> 12                                   # %RH * 1024


def _bsearch(f, target, lo, hi, increasing=True):
    while lo < hi:
        mid = (lo + hi) // 2
        v = f(mid)
        if (v < target) == increasing:
            lo = mid + 1
        else:
            hi = mid
    return lo


def raw_from_physical(t, p_pa, h, c=CAL):
    """Invert the compensation: T first (t_fine feeds P and H)."""
    adc_T = _bsearch(lambda x: comp_t_float(x, c)[0], t, 0, 0xFFFFF)
    _, t_fine = comp_t_float(adc_T, c)
    adc_P = _bsearch(lambda x: comp_p_float(x, t_fine, c), p_pa, 0, 0xFFFFF, increasing=False)
    adc_H = _bsearch(lambda x: comp_h_float(x, t_fine, c), h, 0, 0xFFFF)
    return adc_T, adc_P, adc_H


@register("bme280")
class Bme280(Device):
    defaults = {"address": 0x76, "temperature": 22.0, "pressure": 1013.25, "humidity": 45.0,
                "noise_t": 0.02, "noise_p": 0.5, "noise_h": 0.05, "scl": 3, "sda": 2}

    settings = (("address", "I2C address [assumption]", [[0x76, "0x76 (SDO to GND)"], [0x77, "0x77 (SDO to VCC)"]]),)

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        self.temperature = float(self.p("temperature"))
        self.pressure = float(self.p("pressure"))      # hPa
        self.humidity = float(self.p("humidity"))
        self.fault_absent = False
        self.drift = False
        self._breath_until = 0.0
        self.cal1, self.cal2 = calib_bytes()
        self.power_on()

    # ------------------------------------------------------------ state
    def power_on(self):
        self.regs = bytearray(256)
        self.regs[0xD0] = 0x60
        self.regs[0x88:0x88 + 26] = self.cal1
        self.regs[0xE1:0xE1 + 7] = self.cal2
        self.regs[0xF7:0xFF] = bytes([0x80, 0, 0, 0x80, 0, 0, 0x80, 0])
        self.ptr = 0
        self.osrs_h_active = 0
        self.meas_end = None          # forced measurement in progress
        self.normal_t0 = None
        self.normal_k = -1
        self.filt = None
        self.nvm_until = time.monotonic() + 0.002

    @property
    def address(self):
        return int(self.p("address"))

    @property
    def i2c_address(self):
        return self.address

    def pins(self):
        return {int(self.p("sda")): "BME280 SDA", int(self.p("scl")): "BME280 SCL"}

    def present(self):
        return not self.fault_absent

    def handle(self, msg):
        self.set(**{k: msg[k] for k in ("temperature", "pressure", "humidity") if k in msg})
        if "absent" in msg:
            self.fault_absent = bool(msg["absent"])
        if "drift" in msg:
            self.drift = bool(msg["drift"])
        if msg.get("breathe"):
            self.breathe()

    def tick(self):
        """Called once a second by the GUI server: slow random walk in drift mode."""
        if self.drift:
            self.set(temperature=self.temperature + random.gauss(0, 0.03),
                     pressure=self.pressure + random.gauss(0, 0.05),
                     humidity=self.humidity + random.gauss(0, 0.1))

    def set(self, temperature=None, pressure=None, humidity=None):
        if temperature is not None:
            self.temperature = max(-40.0, min(85.0, float(temperature)))
        if pressure is not None:
            self.pressure = max(300.0, min(1100.0, float(pressure)))
        if humidity is not None:
            self.humidity = max(0.0, min(100.0, float(humidity)))

    def breathe(self, seconds=4.0):
        self._breath_until = time.monotonic() + seconds

    def physical(self):
        t, p, h = self.temperature, self.pressure, self.humidity
        if time.monotonic() < self._breath_until:
            t, h = t + 3.0, min(100.0, h + 30.0)
        return t, p, h

    # ------------------------------------------------------------ timing
    def _osr(self):
        m = self.regs[0xF4]
        return OSR[m >> 5], OSR[(m >> 2) & 7], OSR[self.osrs_h_active]

    def t_measure(self):
        ot, op, oh = self._osr()
        ms = 1.25 + 2.3 * ot + ((2.3 * op + 0.575) if op else 0) + ((2.3 * oh + 0.575) if oh else 0)
        return ms / 1000.0

    def _advance(self):
        now = time.monotonic()
        mode = self.regs[0xF4] & 3
        if self.meas_end is not None and now >= self.meas_end:
            self.meas_end = None
            self._convert()
            self.regs[0xF4] &= 0xFC          # back to sleep
        if mode == 3 and self.normal_t0 is not None:
            tm = self.t_measure()
            period = tm + T_SB_MS[self.regs[0xF5] >> 5] / 1000.0
            k = math.floor((now - self.normal_t0 - tm) / period)
            if k > self.normal_k:
                for _ in range(min(k - self.normal_k, 16)):
                    self._convert()
                self.normal_k = k

    def _status(self):
        now = time.monotonic()
        measuring = 0
        if self.meas_end is not None:
            measuring = 1
        elif (self.regs[0xF4] & 3) == 3 and self.normal_t0 is not None:
            tm = self.t_measure()
            period = tm + T_SB_MS[self.regs[0xF5] >> 5] / 1000.0
            measuring = 1 if ((now - self.normal_t0) % period) < tm else 0
        return (measuring << 3) | (1 if now < self.nvm_until else 0)

    def _convert(self):
        ot, op, oh = self._osr()
        cfg = self.params
        t, p, h = self.physical()
        t += random.gauss(0, cfg["noise_t"]) / math.sqrt(max(ot, 1))
        p = p * 100.0 + random.gauss(0, cfg["noise_p"]) / math.sqrt(max(op, 1))
        h += random.gauss(0, cfg["noise_h"]) / math.sqrt(max(oh, 1))
        aT, aP, aH = raw_from_physical(t, p, max(0.0, min(100.0, h)))
        coef = FILTER_COEF[(self.regs[0xF5] >> 2) & 7]
        if coef > 1:
            if self.filt is None:
                self.filt = [float(aT), float(aP)]
            else:
                self.filt[0] = (self.filt[0] * (coef - 1) + aT) / coef
                self.filt[1] = (self.filt[1] * (coef - 1) + aP) / coef
            aT, aP = int(self.filt[0]), int(self.filt[1])
            bits_t = bits_p = 20
        else:
            self.filt = None
            bits_t = 15 + (self.regs[0xF4] >> 5) if ot else 0
            bits_p = 15 + ((self.regs[0xF4] >> 2) & 7) if op else 0
        aT = (aT >> (20 - min(bits_t, 20)) << (20 - min(bits_t, 20))) if ot else 0x80000
        aP = (aP >> (20 - min(bits_p, 20)) << (20 - min(bits_p, 20))) if op else 0x80000
        aH = aH if oh else 0x8000
        r = self.regs
        r[0xF7], r[0xF8], r[0xF9] = aP >> 12, (aP >> 4) & 0xFF, (aP & 0xF) << 4
        r[0xFA], r[0xFB], r[0xFC] = aT >> 12, (aT >> 4) & 0xFF, (aT & 0xF) << 4
        r[0xFD], r[0xFE] = aH >> 8, aH & 0xFF

    # ------------------------------------------------------------ bus
    def _write_reg(self, reg, val):
        if reg == 0xE0:
            if val == 0xB6:
                self.power_on()
            return
        if reg == 0xF2:
            self.regs[0xF2] = val & 0x07
        elif reg == 0xF4:
            self.regs[0xF4] = val
            self.osrs_h_active = self.regs[0xF2] & 7    # ctrl_hum latched now
            mode = val & 3
            if mode in (1, 2):
                self.meas_end = time.monotonic() + self.t_measure()
                self.normal_t0 = None
            elif mode == 3:
                self.normal_t0 = time.monotonic()
                self.normal_k = -1
            else:
                self.normal_t0 = None
        elif reg == 0xF5:
            self.regs[0xF5] = val & 0xFD
        self.board.sniff("i2c", f"BME280 W {REGNAMES.get(reg, hex(reg))} <- 0x{val:02x}")

    def i2c_write(self, data):
        self._advance()
        if not data:
            return
        self.ptr = data[0]
        rest = data[1:]
        if not rest:
            self.board.sniff("i2c", f"BME280 W register pointer -> {REGNAMES.get(self.ptr, hex(self.ptr))}")
        # register/value pairs, the first value goes to the addressed register
        if rest:
            self._write_reg(self.ptr, rest[0])
            for i in range(1, len(rest) - 1, 2):
                self._write_reg(rest[i], rest[i + 1])

    def i2c_read(self, n):
        self._advance()
        out = []
        self.regs[0xF3] = self._status()
        for _ in range(n):
            out.append(self.regs[self.ptr])
            self.ptr = (self.ptr + 1) & 0xFF
            if self.ptr == 0xF3:
                self.regs[0xF3] = self._status()
        self.board.sniff("i2c", f"BME280 R {n} byte(s): {bytes(out).hex(' ')}")
        return out

    def snapshot(self):
        return {"temperature": self.temperature, "pressure": self.pressure,
                "humidity": self.humidity, "address": self.address,
                "absent": self.fault_absent, "drift": self.drift,
                "breathing": time.monotonic() < self._breath_until}


REGNAMES = {0xD0: "chip_id", 0xE0: "reset", 0xF2: "ctrl_hum", 0xF3: "status",
            0xF4: "ctrl_meas", 0xF5: "config"}
