"""Net resolver for one GPIO line (spec section 3).

Drivers, strongest first: SoC output, closed external contact to GND (2.2 k),
internal pull (~50 k), nothing (floating).
"""
import random
import time


# Function names reported by the "SoC" (used by RPi.GPIO.gpio_function etc.)
INPUT, OUTPUT, ALT = "in", "out", "alt"


class Line:
    def __init__(self, board, num):
        self.board = board
        self.num = num
        self.listeners = []
        self.ext_pull = None         # external pull-up resistor on the kit (e.g. 4.7k on 1-Wire)
        self.power_on()

    # -- power-on defaults: input, GPIO0-8 pull-up, GPIO9-27 pull-down
    def power_on(self):
        self.direction = INPUT
        self.alt = None              # name of an alt function (I2C, SPI, ...) while claimed
        self.out_value = 0
        self.pull = "up" if self.num <= 8 else "down"
        self.contacts = {}
        self.pwm = None              # (freq_hz, duty 0..1) software/hardware PWM
        self.owner = None
        self._float_val = random.getrandbits(1)
        self.level = self._resolve()[0]
        self.floating = False
        self.last_change = time.monotonic()

    def _resolve(self):
        """Return (level, floating)."""
        if self.direction == OUTPUT:
            if self.out_value and any(self.contacts.values()):
                self.board.warn(f"short{self.num}",
                                f"GPIO{self.num} drives HIGH while an external contact pulls it to GND "
                                f"through 2.2 kOhm (~1.5 mA, harmless) - did you mean IN?")
            return self.out_value, False
        if any(self.contacts.values()):
            return 0, False
        if self.ext_pull == "up":
            return 1, False
        if self.ext_pull == "down":         # e.g. an LED + resistor to GND on the pin
            return 0, False
        if self.pull == "up":
            return 1, False
        if self.pull == "down":
            return 0, False
        model = self.board.config["gpio"]["floating_model"]
        if model == "low":
            return 0, True
        if model == "high":
            return 1, True
        return self._float_val if model == "random" else self.level, True

    # -- called with board.lock held; returns notification or None
    def _update(self):
        lvl, fl = self._resolve()
        if fl and not self.floating and self.owner is not None:   # only pins a program uses
            # libraries often claim a pin without a pull and set it a moment later: warn only
            # if the input is still floating after 50 ms
            where = self.board.user_location()
            self.board.scheduler.after(0.05, self._float_check, where)
        self.floating = fl
        if (self.direction == INPUT and self.pull == "down" and self.owner is not None
                and self.num in self.board.contact_pins()):
            self.board.warn(f"pulldown{self.num}",
                            f"GPIO{self.num} ({self.board.pin_label(self.num)}) has a pull-DOWN, but its contact "
                            f"also pulls to GND: it reads 0 whether pressed or not - use the pull-up",
                            level="warning")
        if lvl != self.level:
            self.level = lvl
            self.last_change = time.monotonic()
            return (self.num, lvl, self.last_change)
        return None

    def _float_check(self, where):
        if self.floating and self.owner is not None and self.direction == INPUT:
            self.board.warn(f"float{self.num}",
                            f"GPIO{self.num} ({self.board.pin_label(self.num)}) floating - enable the pull-up",
                            level="warning", where=where)

    def read(self):
        if self.pwm and self.direction == OUTPUT:
            f, d = self.pwm
            if d <= 0:
                return 0
            if d >= 1:
                return 1
            return 1 if (time.monotonic() * f) % 1.0 < d else 0
        return self.level

    def float_tick(self):
        """Random walk of a floating input (model 'random')."""
        if self.floating and self.board.config["gpio"]["floating_model"] == "random":
            if random.random() < 0.15:
                self._float_val ^= 1
                return self._update()
        return None

    def duty(self):
        """Effective duty cycle 0..1 seen by a load on this line."""
        if self.direction == OUTPUT and self.pwm:
            return max(0.0, min(1.0, self.pwm[1]))
        return float(self.level)

    def mode_name(self):
        if self.alt:
            return "ALT"
        if self.direction == OUTPUT:
            return "PWM" if self.pwm else "OUT"
        return "IN"

    def snapshot(self):
        return {
            "n": self.num, "mode": self.mode_name(), "level": self.read(),
            "floating": self.floating, "pull": self.pull if self.direction == INPUT else "-",
            "pwm": list(self.pwm) if self.pwm else None, "owner": self.owner,
            "label": self.board.pin_label(self.num),
        }
