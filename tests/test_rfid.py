import threading
import time

import pytest

from rpi_lab_emu.devices.cards import crc_a


def test_crc_a_vectors():
    assert crc_a(bytes([0x50, 0x00])) == bytes([0x57, 0xCD])
    assert crc_a(bytes([0x30, 0x00])) == bytes([0x02, 0xA8])
    assert crc_a(bytes([0x93, 0x70, 0x00, 0x00, 0x00, 0x00, 0x00])) == crc_a(bytes([0x93, 0x70] + [0] * 5))


def _reader():
    from mfrc522 import MFRC522
    return MFRC522()


def test_version_and_chip_crc(emu):
    r = _reader()
    assert r.Read_MFRC522(r.VersionReg) == 0x92
    assert r.CalulateCRC([0x50, 0x00]) == [0x57, 0xCD]


@pytest.mark.emu(overrides=["mfrc522.version=0x91"])
def test_version_91(emu):
    assert _reader().Read_MFRC522(0x37) == 0x91


def test_no_card_timeout(emu):
    r = _reader()
    status, _ = r.MFRC522_Request(r.PICC_REQIDL)
    assert status == r.MI_ERR


def test_simple_read_id_and_rw(emu):
    from mfrc522 import SimpleMFRC522
    card = emu.rfid.cards[0]
    emu.rfid.place(card)
    reader = SimpleMFRC522()
    assert reader.read_id() == card.uid_number
    reader.write("Hello from the emulator")
    _, text = reader.read()
    assert text.rstrip() == "Hello from the emulator".ljust(48).rstrip()
    assert bytes(card.memory[8 * 16:8 * 16 + 5]) == b"Hello"


def test_wrong_key_fails(emu):
    card = emu.rfid.cards[1]
    emu.rfid.place(card)
    r = _reader()
    st, _ = r.MFRC522_Request(r.PICC_REQIDL)
    assert st == r.MI_OK
    st, uid = r.MFRC522_Anticoll()
    r.MFRC522_SelectTag(uid)
    assert r.MFRC522_Auth(r.PICC_AUTHENT1A, 11, [1, 2, 3, 4, 5, 6], uid) != r.MI_OK
    assert not r.Read_MFRC522(r.Status2Reg) & 0x08


def test_halt_reqa_wupa(emu):
    emu.rfid.place(0)
    r = _reader()
    assert r.MFRC522_Request(r.PICC_REQIDL)[0] == r.MI_OK
    st, uid = r.MFRC522_Anticoll()
    r.MFRC522_SelectTag(uid)
    buf = [0x50, 0x00] + r.CalulateCRC([0x50, 0x00])
    st, data, bits = r.MFRC522_ToCard(r.PCD_TRANSCEIVE, buf)
    assert data == []                      # HALT: no answer
    assert r.MFRC522_Request(r.PICC_REQIDL)[0] != r.MI_OK
    assert r.MFRC522_Request(r.PICC_REQALL)[0] == r.MI_OK


def test_block0_readonly_and_trailer_keys_hidden(emu):
    card = emu.rfid.cards[0]
    emu.rfid.place(card)
    r = _reader()
    r.MFRC522_Request(r.PICC_REQIDL)
    _, uid = r.MFRC522_Anticoll()
    r.MFRC522_SelectTag(uid)
    assert r.MFRC522_Auth(r.PICC_AUTHENT1A, 3, [0xFF] * 6, uid) == r.MI_OK
    trailer = r.MFRC522_Read(3)
    assert trailer[0:6] == [0] * 6 and trailer[6:9] == [0xFF, 0x07, 0x80]
    before = bytes(card.memory[0:16])
    r.MFRC522_Write(0, [0] * 16)
    assert bytes(card.memory[0:16]) == before


def test_ntag213_read(emu):
    ntag = [c for c in emu.rfid.cards if c.kind == "ntag213"][0]
    emu.rfid.place(ntag)
    r = _reader()
    st, bits = r.MFRC522_Request(r.PICC_REQIDL)
    assert st == r.MI_OK
    # cascade level 1 returns CT 0x88 + 3 UID bytes
    st, cl1 = r.MFRC522_Anticoll()
    assert st == r.MI_OK and cl1[0] == 0x88
    assert r.MFRC522_SelectTag(cl1) == 0x04            # SAK: UID not complete
    st, cl2, _ = r.MFRC522_ToCard(r.PCD_TRANSCEIVE, [0x95, 0x20])
    assert bytes(cl1[1:4] + cl2[0:4]) == ntag.uid
    buf = [0x95, 0x70] + cl2[:5]
    buf += r.CalulateCRC(buf)
    st, sak, bits = r.MFRC522_ToCard(r.PCD_TRANSCEIVE, buf)
    assert sak[0] == 0x00
    page0 = r.MFRC522_Read(0)
    assert bytes(page0[0:3]) == ntag.uid[0:3] and page0[12] == 0xE1


def test_reset_pin_low_no_answer(emu):
    import RPi.GPIO as GPIO
    r = _reader()          # sets BOARD mode, RST = pin 22 = GPIO25
    GPIO.output(22, 0)
    assert r.Read_MFRC522(r.VersionReg) == 0x00
    GPIO.output(22, 1)
    assert r.Read_MFRC522(r.VersionReg) == 0x92


def test_simple_mfrc522_conflicts_with_bcm_mode(emu):
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    from mfrc522 import SimpleMFRC522
    SimpleMFRC522()          # adopts BCM, uses GPIO15 for RST - module pull-up keeps the chip running
    with pytest.raises(ValueError, match="^A different mode has already been set!$"):
        GPIO.setmode(GPIO.BOARD)


def test_pi_rc522(emu):
    from pirc522 import RFID
    card = emu.rfid.cards[0]
    emu.rfid.place(card)
    rdr = RFID(pin_irq=None)
    err, tag_type = rdr.request()
    assert not err
    err, uid = rdr.anticoll()
    assert not err and bytes(uid[:4]) == card.uid
    assert not rdr.select_tag(uid)
    assert not rdr.card_auth(rdr.auth_a, 10, [0xFF] * 6, uid)
    assert not rdr.write(10, list(range(16)))
    err, data = rdr.read(10)
    assert not err and data == list(range(16))
    rdr.stop_crypto()


def test_persistence(emu, tmp_path):
    from rpi_lab_emu.devices.cards import Wallet
    card = emu.rfid.cards[0]
    card.memory[16] = 0x42
    card.on_change()
    w2 = Wallet(emu.rfid.device.wallet.path)
    assert w2.get(card.id).memory[16] == 0x42
    w2.get(card.id).factory_reset()
    assert w2.get(card.id).memory[16] == 0


@pytest.mark.emu(overrides=["rfid.allow_two_cards=true"])
def test_two_cards_collide(emu):
    emu.rfid.place(0)
    emu.rfid.place(1)
    r = _reader()
    assert r.MFRC522_Request(r.PICC_REQIDL)[0] == r.MI_OK      # identical ATQA
    st, uid = r.MFRC522_Anticoll()
    assert st == r.MI_ERR
    assert r.Read_MFRC522(r.ErrorReg) & 0x08
