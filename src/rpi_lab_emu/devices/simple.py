"""Push buttons, rotary encoder, LED module and buzzer."""
import random
import time

from .base import Device, register


def bounce_times(cfg):
    """Times (s) of the extra transitions after a contact change (even count)."""
    b = cfg["bounce"]
    if not b.get("enabled"):
        return []
    k = random.choice([n for n in range(0, int(b["max_extra"]) + 1) if n % 2 == 0])
    if not k:
        return []
    span = random.uniform(b["min_ms"], b["max_ms"]) / 1000.0
    return sorted(random.uniform(0, span) for _ in range(k))


@register("button")
class Button(Device):
    """Momentary NO push button: the contact pulls its GPIO to GND through 2.2 kOhm."""
    defaults = {"pin": None, "color": "#9ca3af", "key": None}

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        self.pressed = False
        self._gen = 0                       # bounce events of an older press/release are dropped

    @property
    def pin(self):
        return int(self.p("pin"))

    def pins(self):
        return {self.pin: f"{self.title or self.name} (to GND)"}

    def power_on(self):
        self.pressed = False

    def _set(self, closed):
        b = self.board
        self.pressed = closed
        self._gen += 1
        gen = self._gen
        b.set_contact(self.pin, self.name, closed)
        state = closed
        for t in bounce_times(b.config):
            state = not state
            b.scheduler.after(t, self._bounce, gen, state)

    def _bounce(self, gen, state):
        if gen == self._gen:                # a newer press/release wins over old bounce
            self.board.set_contact(self.pin, self.name, state)

    def press(self):
        if not self.pressed:
            self._set(True)

    def release(self):
        if self.pressed:
            self._set(False)

    def click(self, duration=0.1):
        self.press()
        time.sleep(duration)
        self.release()

    def handle(self, msg):
        a = msg.get("action")
        if a == "press":
            self.press()
        elif a == "release":
            self.release()
        else:
            super().handle(msg)

    def snapshot(self):
        return {"pressed": self.pressed}


# contact states (A closed, B closed) in the order that gpiozero counts as +1
GRAY_CW = [(0, 0), (1, 0), (1, 1), (0, 1)]


@register("encoder")
class Encoder(Device):
    """EC11-style quadrature encoder: contacts A and B close to the common pin C (GND)."""
    defaults = {"a": 17, "b": 27, "swap_direction": False, "edges_per_detent": 4,
                "detents_per_rev": 20, "edge_interval_ms": 2.0}
    settings = (("swap_direction", "Swap direction [assumption]", "bool"),
                ("edges_per_detent", "Edges per detent", [4, 2, 1]),
                ("detents_per_rev", "Detents per revolution", "int", 1, 100))

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        self.power_on()

    def pins(self):
        return {int(self.p("a")): "ENCODER Left (A)", int(self.p("b")): "ENCODER Right (B)"}

    def power_on(self):
        self.phase = 0
        self.detents = 0
        self.angle = 0.0
        self._next_t = 0.0

    def _apply(self, a, b):
        self.board.set_contact(int(self.p("a")), self.name, a)
        self.board.set_contact(int(self.p("b")), self.name, b)
        self.board.wait_events_idle(0.1)

    def rotate(self, detents, interval_ms=None, wait=False):
        """Turn by +N (clockwise) or -N detents. Edges are scheduled in real time."""
        epd = int(self.p("edges_per_detent"))
        direction = 1 if detents > 0 else -1
        if self.p("swap_direction"):
            direction = -direction
        interval = (interval_ms if interval_ms is not None else self.p("edge_interval_ms")) / 1000.0
        sched = self.board.scheduler
        t = max(time.monotonic() + 0.001, self._next_t)
        steps = abs(int(detents)) * (4 if epd == 4 else 2 if epd == 2 else 1)
        phase = self.phase
        for _ in range(steps):
            prev = GRAY_CW[phase]
            phase = (phase + direction) % 4
            new = GRAY_CW[phase]
            sched.at(t, self._apply, *new)
            changed = 0 if prev[0] != new[0] else 1
            # bounce of the contact that just changed, kept well inside the interval
            bt = [x for x in bounce_times(self.board.config) if x < interval * 0.4]
            state = new
            for x in bt:
                state = list(state)
                state[changed] ^= 1
                state = tuple(state)
                sched.at(t + x, self._apply, *state)
            if bt and state != new:
                sched.at(t + interval * 0.45, self._apply, *new)
            t += interval
        self.phase = phase
        self._next_t = t
        self.detents += int(detents)
        self.angle = (self.angle + 360.0 / self.p("detents_per_rev") * int(detents)) % 360
        if wait:
            while time.monotonic() < t + 0.005:
                time.sleep(0.001)

    def handle(self, msg):
        if msg.get("action") == "rotate":
            n = max(-100, min(100, int(msg["detents"])))
            interval = msg.get("interval_ms")
            if interval is not None:
                interval = max(0.5, min(20.0, float(interval)))
            self.rotate(n, interval_ms=interval)
        else:
            super().handle(msg)

    def api(self, emulator):
        return _EncoderApi(self)

    def snapshot(self):
        return {"detents": self.detents, "angle": self.angle,
                "detents_per_rev": self.p("detents_per_rev")}


class _EncoderApi:
    def __init__(self, dev):
        self.device = dev

    def rotate(self, detents, interval_ms=None, wait=True):
        self.device.rotate(detents, interval_ms=interval_ms, wait=wait)

    @property
    def detents(self):
        return self.device.detents


@register("led_module")
class LedModule(Device):
    """Common-cathode LED module. Each channel is a BCM GPIO (active-HIGH) or a supply rail."""
    defaults = {"channels": []}

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        for ch in self.p("channels"):
            if isinstance(ch, int):
                # LED + series resistor to GND: a released (input) pin is pulled low and the LED is dark
                board.lines[ch].ext_pull = "down"
                board.lines[ch]._update()

    def pins(self):
        return {ch: f"LED {i + 1}" for i, ch in enumerate(self.p("channels")) if isinstance(ch, int)}

    def __getitem__(self, i):
        """1-based, as on the PCB."""
        ch = self.p("channels")
        if not 1 <= i <= len(ch):
            raise IndexError(f"LED {i}: the module has {len(ch)} LEDs")
        return _Led(self.board, ch[i - 1])

    def __len__(self):
        return len(self.p("channels"))

    def snapshot(self):
        out = []
        for i, ch in enumerate(self.p("channels")):
            if isinstance(ch, int):
                ln = self.board.lines[ch]
                out.append({"i": i + 1, "duty": ln.duty(), "level": ln.read(), "source": f"GPIO{ch}",
                            "freq": ln.pwm[0] if (ln.pwm and ln.direction == "out") else None})
            else:
                on = 1.0 if self.board.powered else 0.0
                out.append({"i": i + 1, "duty": on, "level": int(on), "source": ch, "freq": None})
        return {"leds": out}


class _Led:
    def __init__(self, board, channel):
        self.board, self.channel = board, channel

    @property
    def brightness(self):
        if not isinstance(self.channel, int):
            return 1.0 if self.board.powered else 0.0
        return self.board.lines[self.channel].duty()

    @property
    def is_lit(self):
        return self.brightness > 0


@register("buzzer")
class Buzzer(Device):
    """3-pin buzzer module behind the non-inverting level shifter."""
    defaults = {"pin": 23, "active_level": "high", "type": "active", "tone_hz": 2300.0}
    settings = (("active_level", "Active level [assumption]", ["high", "low"]),
                ("type", "Type", ["active", "passive"]),
                ("tone_hz", "Tone Hz (active buzzer)", "float", 20, 20000))

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        self.muted = False
        self._edges = []
        self._apply_idle_pull()
        board.add_listener(self.pin, self._on_edge)

    def _apply_idle_pull(self):
        """[ASSUMPTION] the module's input resistor holds it at its inactive level (pull-down for an
        active-HIGH NPN driver, pull-up for an active-LOW PNP driver): silent while no program drives it."""
        ln = self.board.lines[self.pin]
        ln.ext_pull = "down" if self.p("active_level") == "high" else "up"
        ln._update()

    @property
    def pin(self):
        return int(self.p("pin"))

    def pins(self):
        return {self.pin: "Buzzer"}

    def power_on(self):
        self._edges = []
        self._apply_idle_pull()

    def _on_edge(self, n, level, ts):
        self._edges.append(ts)
        if len(self._edges) > 400:
            del self._edges[:200]

    def _active(self, level):
        return level == (1 if self.p("active_level") == "high" else 0)

    def _pwm(self):
        ln = self.board.lines[self.pin]
        return ln.pwm if ln.direction == "out" else None

    @property
    def toggle_frequency(self):
        now = time.monotonic()
        recent = [t for t in self._edges if now - t < 0.2]
        return len(recent) / 2 / 0.2 if len(recent) >= 4 else 0.0

    @property
    def is_sounding(self):
        pwm = self._pwm()
        if pwm and 0 < pwm[1] < 1:
            return True  # gated / passive tone
        if self.p("type") == "passive":
            return self.toggle_frequency > 0
        return self._active(self.board.read(self.pin))

    @property
    def frequency(self):
        """Audible frequency in Hz (0 = silent)."""
        pwm = self._pwm()
        if self.p("type") == "passive":
            if pwm and 0 < pwm[1] < 1:
                return pwm[0]
            return self.toggle_frequency
        return self.p("tone_hz") if self.is_sounding else 0.0

    def settings_changed(self, key):
        if key == "active_level":
            self._apply_idle_pull()

    def handle(self, msg):
        if msg.get("action") == "mute":
            self.muted = bool(msg["on"])
        else:
            super().handle(msg)

    def snapshot(self):
        pwm = self._pwm()
        return {"sounding": self.is_sounding, "freq": self.frequency, "type": self.p("type"),
                "tone": self.p("tone_hz"), "muted": self.muted, "pwm": list(pwm) if pwm else None}
