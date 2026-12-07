"""Activates the emulator for the current process (shims, VFS, gpiozero factory)."""
import os
import sys
from pathlib import Path

SHIMS_DIR = str(Path(__file__).resolve().parent / "shims")
_active = False


def activate(board=None, position=0):
    """Make unmodified Raspberry Pi code in this process talk to the emulated kit."""
    global _active
    from . import board as board_mod
    from .vfs import patcher
    if board is None:
        board = board_mod.get_board()
    else:
        board_mod.set_board(board)
    if SHIMS_DIR in sys.path:
        sys.path.remove(SHIMS_DIR)
    sys.path.insert(position, SHIMS_DIR)
    patcher.install(board)
    import signal
    if not hasattr(signal, "pause"):          # Windows hosts: gpiozero examples use signal.pause()
        import time

        def pause():
            while True:
                time.sleep(3600)
        signal.pause = pause
    # gpiozero picks its pin factory lazily, on the first device, exactly like on the Pi:
    #   emulator -> the emulator's own factory; rpigpio -> gpiozero's RPiGPIOFactory on the
    #   RPi.GPIO shim (Bullseye: it calls GPIO.setmode(GPIO.BCM)); lgpio -> gpiozero's
    #   LGPIOFactory on the lgpio shim (Bookworm)
    factory = board.os_flag("gpiozero_factory")
    os.environ["GPIOZERO_PIN_FACTORY"] = factory
    try:
        from gpiozero.devices import Device
        if Device.pin_factory is not None:
            Device.pin_factory.close()
        Device.pin_factory = None
        if factory == "emulator":
            from .gpiozero_factory import EmulatorFactory
            Device.pin_factory = EmulatorFactory()   # no side effects, works without entry points
    except ImportError:
        pass
    _active = True
    return board
