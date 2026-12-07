"""Plug-in interface for peripheral devices.

A device is one class, registered under a *kind* with ``@register("kind")``,
plus (optionally) a GUI widget ``widgets/<kind>.js`` next to the module or in
``server/static/widgets``. The kit is a list of device specs (see ``kit.py``);
each spec names the kind, an instance name, its wiring and parameters. The
board never refers to a concrete device: it only uses the hooks below.

Hooks a device may implement (all optional):

=====================  ===========================================================
``pins()``             ``{bcm: label}`` of the GPIO lines it is wired to (header view)
``spi``                ``(bus, cs_gpio)`` -> SPI transfers on that chip select reach
                       ``spi_transfer(data) -> bytes``
``i2c_address``        I2C bus 1 address -> ``present()``, ``i2c_write(data)``,
                       ``i2c_read(n)``
``w1_family``          1-Wire family code -> sysfs files (see ``vfs/sysfs.py``):
                       ``dirname``, ``w1_slave()``, ``temperature_file()``, ...
``power_on()``         reset to the power-on state (board power cycle)
``snapshot()``         JSON state for the GUI; may contain ``"badges": [...]``
``handle(msg)``        GUI input addressed to this device (``msg["action"]``)
``frame_version`` +    binary frames for the GUI (e.g. a display), sent when the
``frame_bytes()``      version changes
``settings``           list of ``(key, label, choices|type)`` editable in the GUI
``api(emulator)``      object returned by ``emulator.<name>`` (default: the device)
=====================  ===========================================================
"""

REGISTRY = {}


def register(kind):
    """Class decorator: make a device class available to kit specs as ``kind``."""
    def deco(cls):
        cls.kind = kind
        REGISTRY[kind] = cls
        return cls
    return deco


def load_plugins():
    """Device kinds from other packages (entry point group ``rpi_lab_emu.devices``)."""
    try:
        from importlib.metadata import entry_points
        try:
            eps = entry_points(group="rpi_lab_emu.devices")
        except TypeError:      # Python < 3.10 API
            eps = entry_points().get("rpi_lab_emu.devices", [])
        for ep in eps:
            ep.load()
    except Exception as e:   # a broken plug-in must not stop the emulator
        import sys
        print(f"[rpi-emu] device plug-in failed to load: {e}", file=sys.stderr)


class Device:
    kind = "device"
    title = ""
    spi = None
    i2c_address = None
    w1_family = None
    settings = ()
    #: defaults for the spec / config section of this device
    defaults = {}

    def __init__(self, board, name, params):
        self.board = board
        self.name = name
        self.params = params            # live dict: board.config[name]
        self.title = params.get("title") or self.title or name

    # -- helpers
    def p(self, key, default=None):
        return self.params.get(key, default)

    def claim_pull_up(self, pin):
        """An external pull-up resistor on the module (stronger than the SoC pulls)."""
        if pin is not None:
            self.board.lines[pin].ext_pull = "up"
            self.board.lines[pin]._update()

    # -- hooks
    def pins(self):
        return {}

    def power_on(self):
        pass

    def snapshot(self):
        return {}

    def handle(self, msg):
        raise ValueError(f"{self.name}: unknown action {msg.get('action')!r}")

    def api(self, emulator):
        return self

    def describe(self):
        return {"name": self.name, "kind": self.kind, "title": self.title,
                "gui": self.params.get("gui", {}),
                "pins": {str(k): v for k, v in self.pins().items()},
                "params": {k: v for k, v in self.params.items() if k != "gui" and _jsonable(v)},
                "settings": [list(s) for s in self.settings]}


def _jsonable(v):
    return isinstance(v, (int, float, str, bool, type(None), list, dict))
