import os
import sys
import tempfile

import pytest

os.environ["RPI_EMU_CONFIG_DIR"] = tempfile.mkdtemp(prefix="rpi-emu-test-")
os.environ.setdefault("GPIOZERO_PIN_FACTORY", "emulator")

from rpi_lab_emu import config, runtime  # noqa: E402
from rpi_lab_emu.board import Board  # noqa: E402

runtime.activate(Board(config.load()))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def make_board(tmp_path, overrides=(), bounce=True):
    cfg = config.load(path=tmp_path / "config.toml", overrides=list(overrides))
    cfg["bounce"]["enabled"] = bounce
    return Board(cfg)


@pytest.fixture
def emu(tmp_path, request):
    marker = request.node.get_closest_marker("emu")
    kwargs = marker.kwargs if marker else {}
    b = make_board(tmp_path, kwargs.get("overrides", ()), kwargs.get("bounce", True))
    runtime.activate(b)
    import RPi.GPIO as GPIO
    GPIO._emu_reset()
    from gpiozero.devices import Device
    if hasattr(Device.pin_factory, "reset"):
        Device.pin_factory.reset()
    from rpi_lab_emu import emulator
    yield emulator
    if hasattr(Device.pin_factory, "reset"):
        Device.pin_factory.reset()
    elif Device.pin_factory is not None:   # gpiozero's real RPiGPIO / LGPIO factories (OS profiles)
        Device.pin_factory.close()
        Device.pin_factory = None
    GPIO._emu_reset()
    b.close()


def pytest_configure(config):
    config.addinivalue_line("markers", "emu(overrides=(), bounce=True): emulator configuration")
    config.addinivalue_line("markers", "realtime: needs millisecond thread timing; skipped on shared CI runners")


def pytest_collection_modifyitems(config, items):
    # GitHub's shared runners cannot guarantee millisecond thread scheduling (contact bounce,
    # encoder edges): those tests run locally (RPI_EMU_REALTIME_TESTS=1 forces them on CI too)
    if os.environ.get("CI") and not os.environ.get("RPI_EMU_REALTIME_TESTS"):
        skip = pytest.mark.skip(reason="real-time timing test: skipped on CI runners")
        for item in items:
            if "realtime" in item.keywords:
                item.add_marker(skip)
