"""Device models of the peripheral module, built from the kit description (kit.py)."""
from .base import REGISTRY, Device, load_plugins, register  # noqa: F401

# built-in device kinds register themselves on import
from . import bme280, ds18b20, mfrc522, simple, ssd1331, ws2812  # noqa: F401,E402


def build_devices(board):
    from ..kit import kit_specs
    load_plugins()
    board.devices = {}
    for spec in kit_specs(board.config):
        cls = REGISTRY.get(spec["kind"])
        if cls is None:
            raise ValueError(f"unknown device kind {spec['kind']!r} (known: {', '.join(sorted(REGISTRY))})")
        # the device's config section is its live parameter dict (GUI settings change it in place)
        section = board.config.setdefault(spec["name"], {})
        for k, v in {**cls.defaults, **spec}.items():
            section.setdefault(k, v)
        board.devices[spec["name"]] = cls(board, spec["name"], section)
