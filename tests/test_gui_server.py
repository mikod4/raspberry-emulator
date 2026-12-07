"""GUI server input handling (what the browser sends)."""
import pytest

from rpi_lab_emu.server.app import GuiServer
from tests.conftest import make_board


@pytest.fixture
def srv(tmp_path):
    return GuiServer(make_board(tmp_path))


def test_settings_are_validated(srv):
    b = srv.board
    err = srv.handle({"type": "config", "key": "encoder.detents_per_rev", "value": 0})
    assert err["type"] == "error" and "between 1 and 100" in err["msg"]
    assert b.config["encoder"]["detents_per_rev"] == 20
    assert srv.handle({"type": "config", "key": "encoder.detents_per_rev", "value": "24"}) is None
    assert b.config["encoder"]["detents_per_rev"] == 24
    assert "one of" in srv.handle({"type": "config", "key": "buzzer.type", "value": "loud"})["msg"]
    assert srv.handle({"type": "config", "key": "encoder.edges_per_detent", "value": "2"}) is None
    assert b.config["encoder"]["edges_per_detent"] == 2                 # stored as a number
    assert "true or false" in srv.handle({"type": "config", "key": "bounce.enabled", "value": "yes"})["msg"]
    assert "not a setting" in srv.handle({"type": "config", "key": "interfaces.i2c", "value": False})["msg"]
    assert b.config["interfaces"]["i2c"] is True
    b.devices["encoder"].rotate(1)                                     # no ZeroDivisionError


def test_card_actions(srv):
    rfid = srv.board.devices["rfid"]
    cid = rfid.wallet.cards[0].id
    with pytest.raises(ValueError, match="cannot be empty"):
        srv.handle({"type": "device", "device": "rfid", "action": "card_rename", "card": cid, "name": "  "})
    r = srv.handle({"type": "device", "device": "rfid", "action": "card_rename", "card": cid, "name": "Mine"})
    assert r["card"]["name"] == "Mine"
    with pytest.raises(ValueError, match="16 bytes"):
        srv.handle({"type": "device", "device": "rfid", "action": "card_write_block", "card": cid, "block": 4,
                    "hex": "12 34"})


def test_unknown_messages(srv):
    with pytest.raises(KeyError):
        srv.handle({"type": "device", "device": "nope", "action": "x"})
    with pytest.raises(ValueError):
        srv.handle({"type": "bogus"})
