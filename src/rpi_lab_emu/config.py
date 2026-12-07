"""Configuration: defaults, the TOML file and CLI overrides (spec 5.6)."""
import copy
import os
import random
import sys
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib

DEFAULTS = {
    "interfaces": {"i2c": True, "spi0": True, "spi1": True, "w1": True, "w1_pin": 4},
    "gpio": {"floating_model": "random"},          # random | hold_last | low | high
    "bounce": {"enabled": True, "max_extra": 4, "min_ms": 0.2, "max_ms": 3.0},
    "encoder": {"swap_direction": False, "edges_per_detent": 4,
                "detents_per_rev": 20, "edge_interval_ms": 2.0},
    "buzzer": {"active_level": "high", "type": "active", "tone_hz": 2300.0},
    "bme280": {"address": 0x76, "temperature": 22.0, "pressure": 1013.25, "humidity": 45.0,
               "noise_t": 0.02, "noise_p": 0.5, "noise_h": 0.05},
    "ds18b20": {"serial": "", "resolution": 12, "temperature": 21.5, "first_read_85": False},
    "rfid": {"version": 0x92, "wallet_path": "", "allow_two_cards": False},
    "kit": {"disabled": [], "add": []},
    "os": {"profile": "lenient"},
    "gui": {"host": "127.0.0.1", "port": 8765, "allowed_hosts": []},
}

TEMPLATE = """# rpi-lab-emu configuration. Delete this file to restore the defaults.
# Items marked [ASSUMPTION] are not documented for the real kit.

[interfaces]
i2c = true      # dtparam=i2c_arm=on -> /dev/i2c-1
spi0 = true     # dtparam=spi=on -> /dev/spidev0.0, 0.1
spi1 = true     # dtoverlay=spi1-3cs -> /dev/spidev1.0..1.2 (OLED on 1.2)
w1 = true       # dtoverlay=w1-gpio -> /sys/bus/w1/devices
w1_pin = 4      # dtoverlay=w1-gpio,gpiopin=N

[gpio]
floating_model = "random"   # random | hold_last | low | high

[bounce]                    # [ASSUMPTION] contact bounce of buttons and encoder
enabled = true
max_extra = 4
min_ms = 0.2
max_ms = 3.0

[encoder]                   # [ASSUMPTION] direction mapping
swap_direction = false
edges_per_detent = 4        # 4 | 2 | 1
detents_per_rev = 20
edge_interval_ms = 2.0

[buzzer]                    # [ASSUMPTION] polarity and type
active_level = "high"       # high | low
type = "active"             # active | passive
tone_hz = 2300.0

[bme280]
address = 0x76              # [ASSUMPTION] 0x76 | 0x77
temperature = 22.0
pressure = 1013.25
humidity = 45.0
noise_t = 0.02
noise_p = 0.5
noise_h = 0.05

[ds18b20]
serial = "{serial}"   # generated once per installation
resolution = 12
temperature = 21.5
first_read_85 = false

[rfid]
version = 0x92              # [ASSUMPTION] MFRC522 VersionReg: 0x92 (v2.0) | 0x91 (v1.0)
wallet_path = ""            # empty = cards.json next to this file
allow_two_cards = false

# Which Raspberry Pi OS behaviour to reproduce (also: rpi-emu run --os bullseye|bookworm).
#   lenient  - everything the kit can do works; OS differences are reported as notes
#   bullseye - Raspberry Pi OS 11: gpiozero via RPi.GPIO, rpi_ws281x needs sudo, Python 3.9
#   bookworm - Raspberry Pi OS 12: gpiozero via lgpio ("GPIO busy" on SPI CS pins), RPi.GPIO
#              edge detection fails, rpi_ws281x needs sudo, Python 3.11
# Each behaviour can be switched on its own below.
[os]
profile = "lenient"
# rpigpio_edge_detection = false   # RPi.GPIO 0.7.1: "Failed to add edge detection"
# ws281x_requires_root = true      # rpi_ws281x without sudo: "ws2811_init failed with code -5"
# kernel_claims_cs_pins = true     # SPI CS / w1 pins: lgpio / gpiozero "GPIO busy"
# audio_on = true                  # onboard audio shares the PWM used by rpi_ws281x
# gpiozero_factory = "lgpio"       # emulator | rpigpio | lgpio
# root = false                     # running as root (sudo)

# The kit itself: remove devices by name, add new ones (see kit.py for all device specs).
# Any device key can be changed in that device's section, e.g. [red] pin = 22
[kit]
disabled = []               # e.g. ["buzzer", "strip"]
# [[kit.add]]
# kind = "button"
# name = "blue"
# pin = 22
# color = "#3b82f6"
# key = "b"
# gui = { x = 610, y = 498 }

[gui]
host = "127.0.0.1"
port = 8765
# theme and sound are chosen in the page (stored by the browser); OLED PNG scale: [oled] scale
# The GUI only answers pages opened as localhost / 127.0.0.1 (protection against other websites).
# To open it from another computer, set host = "0.0.0.0" and list the names/addresses used:
allowed_hosts = []          # e.g. ["192.168.1.20", "labpc.local"]
"""


# Behaviour flags of each OS profile; [os] keys in the config override single flags.
#   lenient  - the emulator's permissive default: nothing OS-specific fails; differences that
#              would bite on a real Pi are reported as "portability" notes
#   bullseye - Raspberry Pi OS 11 (Debian 11, kernel 5.10/6.1, Python 3.9, gpiozero via RPi.GPIO)
#   bookworm - Raspberry Pi OS 12 (Debian 12, kernel 6.6+, Python 3.11, gpiozero via lgpio)
PROFILES = {
    "lenient": {"rpigpio_edge_detection": True, "ws281x_requires_root": False,
                "kernel_claims_cs_pins": False, "audio_on": False, "gpiozero_factory": "emulator",
                "root": False, "python": None, "portability_notes": True},
    "bullseye": {"rpigpio_edge_detection": True, "ws281x_requires_root": True,
                 "kernel_claims_cs_pins": True, "audio_on": True, "gpiozero_factory": "rpigpio",
                 "root": False, "python": "3.9", "portability_notes": False},
    "bookworm": {"rpigpio_edge_detection": False, "ws281x_requires_root": True,
                 "kernel_claims_cs_pins": True, "audio_on": True, "gpiozero_factory": "lgpio",
                 "root": False, "python": "3.11", "portability_notes": False},
}
OS_NAMES = {"lenient": "emulator default (lenient)",
            "bullseye": "Raspberry Pi OS 11 Bullseye", "bookworm": "Raspberry Pi OS 12 Bookworm"}


def config_dir():
    env = os.environ.get("RPI_EMU_CONFIG_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "rpi-lab-emu"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "rpi-lab-emu"


def _merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v


def _parse_value(text):
    try:
        return tomllib.loads(f"v = {text}")["v"]
    except Exception:
        return text


class ConfigError(ValueError):
    """A configuration problem, reported without a traceback by the CLI."""


def _serial_from(value, path):
    """DS18B20 serial: 12 hex digits (a '28-' prefix as in sysfs is accepted)."""
    if value in ("", None):
        # derived from the config file's location: stable across runs without writing it back
        import hashlib
        return hashlib.sha1(str(Path(path).resolve()).encode()).hexdigest()[:12]
    s = str(value).strip().lower()
    if isinstance(value, int):
        s = "%012x" % value
    if s.startswith("28-"):
        s = s[3:]
    if s.startswith("0x"):
        s = s[2:]
    if len(s) > 12 or not s or any(c not in "0123456789abcdef" for c in s):
        raise ConfigError(f"ds18b20.serial must be 12 hex digits like \"0123456789ab\" (got {value!r})")
    return s.rjust(12, "0")


def validate(cfg):
    for name, sec in cfg.items():
        if name in DEFAULTS and not isinstance(sec, dict):
            raise ConfigError(f"[{name}] must be a section (table), got {sec!r}")
    osc = cfg.get("os", {})
    if osc.get("profile", "lenient") not in PROFILES:
        raise ConfigError(f"os.profile must be one of {', '.join(PROFILES)} (got {osc.get('profile')!r})")
    if "python" in osc and osc["python"] not in (None, "") and not (
            isinstance(osc["python"], str) and all(p.isdigit() for p in osc["python"].split("."))):
        raise ConfigError(f'os.python must be a string like "3.9" (got {osc["python"]!r}; '
                          f'unquoted 3.10 would mean 3.1)')
    res = cfg.get("ds18b20", {}).get("resolution", 12)
    if res not in (9, 10, 11, 12):
        raise ConfigError(f"ds18b20.resolution must be 9, 10, 11 or 12 (got {res!r})")
    kit = cfg.get("kit", {})
    if isinstance(kit.get("disabled"), str):
        kit["disabled"] = [kit["disabled"]]
    if not isinstance(kit.get("disabled", []), list) or not isinstance(kit.get("add", []), list):
        raise ConfigError("kit.disabled must be a list of device names and kit.add a list of tables")


def load(path=None, overrides=(), create=True):
    cfg = copy.deepcopy(DEFAULTS)
    path = Path(path) if path else config_dir() / "config.toml"
    if not path.exists() and create:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            serial = "%012x" % random.getrandbits(48)
            path.write_text(TEMPLATE.replace("{serial}", serial), encoding="utf-8")
        except OSError:
            pass
    if path.exists():
        try:
            with open(path, "rb") as f:
                _merge(cfg, tomllib.load(f))
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: {e}") from None
    for item in overrides:
        key, eq, value = item.partition("=")
        section, dot, name = key.strip().partition(".")
        if not eq or not dot or not name:
            raise ConfigError(f"--set expects section.key=value (got {item!r})")
        if not isinstance(cfg.setdefault(section, {}), dict):
            raise ConfigError(f"[{section}] must be a section (table)")
        cfg[section][name] = _parse_value(value.strip())
    if "mfrc522" in cfg:               # pre-0.2 name of the [rfid] version key
        cfg["rfid"].update(cfg.pop("mfrc522"))
    validate(cfg)
    cfg["ds18b20"]["serial"] = _serial_from(cfg["ds18b20"].get("serial"), path)
    if not cfg["rfid"]["wallet_path"]:
        cfg["rfid"]["wallet_path"] = str(path.parent / "cards.json")
    cfg["_path"] = str(path)
    return cfg
