"""In-memory virtual filesystem backed by the live device models."""
import posixpath
import sys

MISSING = object()

MODEL = "Raspberry Pi 4 Model B Rev 1.4"
CPUINFO = """processor\t: 0
BogoMIPS\t: 108.00
Features\t: fp asimd evtstrm crc32 cpuid
CPU implementer\t: 0x41
CPU architecture: 8
CPU variant\t: 0x0
CPU part\t: 0xd08
CPU revision\t: 3

Hardware\t: BCM2835
Revision\t: c03114
Serial\t\t: 10000000a3c4e5f6
Model\t\t: Raspberry Pi 4 Model B Rev 1.4
"""


class Dir:
    def __init__(self, entries):
        self.entries = list(entries)


class File:
    def __init__(self, read=None, write=None):
        self.read = read
        self.write = write


def _static(text):
    return File(read=lambda: text)


class VirtualFS:
    def __init__(self, board):
        self.board = board
        self.host_has_sys = sys.platform.startswith("linux") and posixpath.isdir("/sys/bus")
        self.host_has_proc = sys.platform.startswith("linux")

    # ------------------------------------------------------------ routing
    def is_virtual(self, p):
        if p in ("/sys", "/sys/bus") and not self.host_has_sys:
            return True
        if p == "/proc" and not self.host_has_proc:
            return True
        return (p == "/sys/bus/w1" or p.startswith("/sys/bus/w1/") or p == "/proc/cpuinfo"
                or p == "/proc/device-tree" or p.startswith("/proc/device-tree/")
                or p.startswith("/dev/spidev") or p.startswith("/dev/i2c-"))

    def lookup(self, p):
        """Node for a normalized absolute path, MISSING, or None (not virtual)."""
        if not self.is_virtual(p):
            return None
        b = self.board
        if p == "/sys":
            return Dir(["bus"])
        if p == "/sys/bus":
            return Dir(["w1"])
        if p == "/proc":
            return Dir(["cpuinfo", "device-tree"])
        if p == "/proc/cpuinfo":
            return _static(CPUINFO)
        if p.startswith("/proc/device-tree"):
            rest = p[len("/proc/device-tree"):]
            tree = {"": Dir(["model", "system", "compatible"]),
                    "/model": File(read=lambda: (MODEL + "\x00").encode()),
                    "/compatible": File(read=lambda: b"raspberrypi,4-model-b\x00brcm,bcm2711\x00"),
                    "/system": Dir(["linux,revision"]),
                    "/system/linux,revision": File(read=lambda: bytes.fromhex("00c03114"))}
            return tree.get(rest, MISSING)
        if p.startswith("/dev/spidev"):
            name = p[len("/dev/spidev"):]
            ok = {"0.0": "spi0", "0.1": "spi0", "1.0": "spi1", "1.1": "spi1", "1.2": "spi1"}
            return File(read=lambda: b"") if name in ok and b.interface_enabled(ok[name]) else MISSING
        if p.startswith("/dev/i2c-"):
            return File(read=lambda: b"") if p == "/dev/i2c-1" and b.interface_enabled("i2c") else MISSING
        return self._w1(p)

    def _w1(self, p):
        b = self.board
        if not b.interface_enabled("w1"):
            return MISSING
        w1_pin = int(b.config["interfaces"].get("w1_pin", 4))     # dtoverlay=w1-gpio,gpiopin=N
        sensors = {d.dirname: d for d in b.devices.values()
                   if getattr(d, "w1_family", None) and not d.fault_absent and int(d.p("pin")) == w1_pin}
        slaves = sorted(sensors)
        parts = p.split("/")[3:]          # after /sys/bus
        # parts[0] == 'w1'
        if len(parts) == 1:
            return Dir(["devices", "drivers"])
        if parts[1] == "drivers":
            return Dir(["w1_slave_driver", "w1_master_driver"]) if len(parts) == 2 else MISSING
        if parts[1] != "devices":
            return MISSING
        if len(parts) == 2:
            return Dir(slaves + ["w1_bus_master1"])
        rest = parts[2:]
        if rest[0] == "w1_bus_master1":
            if len(rest) == 1:
                return Dir(slaves + ["w1_master_slaves", "w1_master_slave_count", "w1_master_name",
                                     "therm_bulk_read", "w1_master_search", "w1_master_pullup"])
            if rest[1] in slaves:
                return self._slave(sensors[rest[1]], rest[2:])
            if len(rest) != 2:
                return MISSING
            return {
                "w1_master_slaves": _static("".join(s + "\n" for s in slaves) or "not found.\n"),
                "w1_master_slave_count": _static(f"{len(slaves)}\n"),
                "w1_master_name": _static("w1_bus_master1\n"),
                "w1_master_search": _static("-1\n"),
                "w1_master_pullup": _static("1\n"),
                "therm_bulk_read": File(read=lambda: "0\n",
                                        write=lambda t: [d.convert(block=True) for d in sensors.values()]
                                        if t.strip() == "trigger" else None),
            }.get(rest[1], MISSING)
        if rest[0] in slaves:
            return self._slave(sensors[rest[0]], rest[1:])
        return MISSING

    def _slave(self, ds, rest):
        if not rest:
            return Dir(["w1_slave", "temperature", "resolution", "alarms", "ext_power", "name", "id",
                        "conv_time", "features", "eeprom_cmd"])
        if len(rest) != 1:
            return MISSING

        def set_res(t):
            v = int(t.strip())
            if not 9 <= v <= 12:
                raise OSError(22, "Invalid argument")
            ds.resolution = v

        def set_alarms(t):
            a = [int(x) for x in t.split()]
            ds.tl, ds.th = sorted(a[:2]) if len(a) >= 2 else (ds.tl, ds.th)

        from ..devices.ds18b20 import CONV_MS
        return {
            "w1_slave": File(read=ds.w1_slave, write=ds.write_w1_slave),
            "temperature": File(read=ds.temperature_file),
            "resolution": File(read=lambda: f"{ds.resolution}\n", write=set_res),
            "alarms": File(read=lambda: f"{_s8(ds.tl)} {_s8(ds.th)}\n", write=set_alarms),
            "ext_power": _static("1\n"),
            "name": _static(ds.dirname + "\n"),
            "id": File(read=lambda: ds.rom),
            "conv_time": File(read=lambda: f"{int(CONV_MS[ds.resolution] + 0.5)}\n"),
            "features": _static("0\n"),
            "eeprom_cmd": File(read=lambda: "", write=lambda t: None),
        }.get(rest[0], MISSING)


def _s8(v):
    return v - 256 if v > 127 else v
