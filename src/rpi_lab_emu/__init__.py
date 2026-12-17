"""Emulator of the Raspberry Pi 4B IoT laboratory kit (PWr, Podstawy Internetu Rzeczy)."""
__version__ = "1.0.0"


def __getattr__(name):
    if name == "emulator":
        from .control import emulator
        return emulator
    raise AttributeError(name)
