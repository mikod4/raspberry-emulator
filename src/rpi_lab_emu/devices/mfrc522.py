"""NXP MFRC522 (RFID-RC522 module) at register and command level, plus the RF field."""
import random
import threading
import time

from .base import Device, register
from .cards import Wallet, describe_access

REG_NAMES = {0x01: "CommandReg", 0x02: "ComIEnReg", 0x03: "DivIEnReg", 0x04: "ComIrqReg",
             0x05: "DivIrqReg", 0x06: "ErrorReg", 0x07: "Status1Reg", 0x08: "Status2Reg",
             0x09: "FIFODataReg", 0x0A: "FIFOLevelReg", 0x0B: "WaterLevelReg", 0x0C: "ControlReg",
             0x0D: "BitFramingReg", 0x0E: "CollReg", 0x11: "ModeReg", 0x12: "TxModeReg",
             0x13: "RxModeReg", 0x14: "TxControlReg", 0x15: "TxASKReg", 0x16: "TxSelReg",
             0x17: "RxSelReg", 0x18: "RxThresholdReg", 0x19: "DemodReg", 0x1C: "MfTxReg",
             0x1D: "MfRxReg", 0x1F: "SerialSpeedReg", 0x21: "CRCResultRegH", 0x22: "CRCResultRegL",
             0x24: "ModWidthReg", 0x26: "RFCfgReg", 0x27: "GsNReg", 0x28: "CWGsPReg",
             0x29: "ModGsPReg", 0x2A: "TModeReg", 0x2B: "TPrescalerReg", 0x2C: "TReloadRegH",
             0x2D: "TReloadRegL", 0x2E: "TCounterValRegH", 0x2F: "TCounterValRegL",
             0x36: "AutoTestReg", 0x37: "VersionReg"}

RESET = {0x01: 0x20, 0x02: 0x80, 0x04: 0x14, 0x07: 0x21, 0x0B: 0x08, 0x0C: 0x10, 0x0E: 0xA0,
         0x11: 0x3F, 0x14: 0x80, 0x16: 0x10, 0x17: 0x84, 0x18: 0x84, 0x19: 0x4D, 0x1C: 0x62,
         0x1F: 0xEB, 0x21: 0xFF, 0x22: 0xFF, 0x24: 0x26, 0x26: 0x48, 0x27: 0x88, 0x28: 0x20,
         0x29: 0x20, 0x36: 0x00}

CMD_NAMES = {0x00: "Idle", 0x01: "Mem", 0x02: "GenerateRandomID", 0x03: "CalcCRC", 0x04: "Transmit",
             0x07: "NoCmdChange", 0x08: "Receive", 0x0C: "Transceive", 0x0E: "MFAuthent",
             0x0F: "SoftReset"}
CRC_PRESETS = [0x0000, 0x6363, 0xA671, 0xFFFF]


def crc16(data, preset):
    crc = preset
    for b in data:
        b ^= crc & 0xFF
        b ^= (b << 4) & 0xFF
        crc = ((crc >> 8) ^ (b << 8) ^ (b << 3) ^ (b >> 4)) & 0xFFFF
    return crc


class CardField:
    """The RF field in front of the antenna: which cards are held there."""

    def __init__(self, board, wallet, params):
        self.board, self.wallet, self.params = board, wallet, params
        self.cards = []
        self._tap_timer = None
        self.lock = threading.Lock()

    def place(self, card_id, tap=False):
        card = self.wallet.get(card_id)
        with self.lock:
            if card in self.cards:
                pass
            elif len(self.cards) >= (2 if self.params.get("allow_two_cards") else 1):
                self.cards = [card]
            else:
                self.cards.append(card)
            card.reset_state()              # power-up in the field
        self.board.log(f"RFID: {card.name} ({card.uid.hex(':').upper()}) placed on the reader")
        if tap:
            self.board.scheduler.after(0.5, self.remove, card.id)
        return card

    def remove(self, card_id=None):
        with self.lock:
            if card_id is None:
                self.cards = []
            else:
                self.cards = [c for c in self.cards if c.id != card_id]

    def transceive(self, frame, tx_last_bits):
        """Returns (data, rx_last_bits, collision_bit or None) or None."""
        with self.lock:
            answers = [r for r in (c.receive(frame, tx_last_bits) for c in self.cards) if r is not None]
        if not answers:
            return None
        if len(answers) == 1 or all(a == answers[0] for a in answers):
            return answers[0][0], answers[0][1], None
        a, b = answers[0][0], answers[1][0]
        coll = None
        merged = bytearray(a)
        for i in range(min(len(a), len(b))):
            x = a[i] ^ b[i]
            if x:
                bit = (x & -x).bit_length()
                coll = i * 8 + bit
                break
        return bytes(merged), answers[0][1], coll

    def authenticate(self, key_type, block, key, uid4):
        with self.lock:
            return any(c.authenticate(key_type, block, key, uid4) for c in self.cards)


@register("mfrc522")
class Mfrc522(Device):
    defaults = {"spi_bus": 0, "cs": 8, "rst": 25, "version": 0x92, "wallet_path": "",
                "allow_two_cards": False, "fault": "none"}
    settings = (("allow_two_cards", "Allow 2 cards in the field (collision testing)", "bool"),
                ("version", "VersionReg [assumption]", [[0x92, "0x92 (MFRC522 v2.0)"], [0x91, "0x91 (v1.0)"]]),
                ("fault", "Fault injection on card answers", ["none", "collision", "parity", "crc"]))

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        self.wallet = Wallet(self.p("wallet_path") or None)
        self.field = CardField(board, self.wallet, self.params)
        self.lock = threading.RLock()
        self.claim_pull_up(self.rst)                     # module pull-up on NRSTPD [ASSUMPTION]
        board.add_listener(self.rst, self._on_rst)
        self.power_on()

    @property
    def version(self):
        return int(self.p("version"))

    @property
    def rst(self):
        return int(self.p("rst"))

    @property
    def spi(self):
        return (int(self.p("spi_bus")), int(self.p("cs")))

    def pins(self):
        bus, cs = self.spi
        data = {0: (9, 10, 11), 1: (19, 20, 21)}[bus]
        return {cs: "RFID SDA (CS)", data[0]: "RFID MISO", data[1]: "RFID MOSI", data[2]: "RFID SCK",
                self.rst: "RFID RST"}

    def power_on(self):
        self.soft_reset()
        self._in_reset = self.board.read(self.rst) == 0

    def _field_off(self):
        """No RF field: the cards in front of the antenna lose power and start again from IDLE."""
        with self.field.lock:
            for c in self.field.cards:
                c.reset_state()

    def soft_reset(self):
        if hasattr(self, "field"):
            self._field_off()
        with self.lock:
            self.regs = bytearray(64)
            for k, v in RESET.items():
                self.regs[k] = v
            self.regs[0x37] = self.version
            self.fifo = bytearray()
            self.mem = bytearray(25)
            self.timer_deadline = None
            self.command = 0

    def _on_rst(self, n, level, ts):
        if level == 0:
            self._field_off()
            self._in_reset = True
        elif self._in_reset:
            self._in_reset = False
            self.soft_reset()

    # ------------------------------------------------------------ SPI
    def spi_transfer(self, data):
        if self._in_reset or self.board.read(self.rst) == 0:
            self.board.warn(f"{self.name}-rst", f"{self.title}: SPI transfer while RST (GPIO{self.rst}) is LOW - "
                            f"the chip is held in reset and does not answer (reads 0x00)")
            return bytes(len(data))
        with self.lock:
            out = bytearray(len(data))
            addr = data[0]
            if addr & 0x80:
                prev = (addr >> 1) & 0x3F
                for i in range(1, len(data)):
                    out[i] = self.read_reg(prev)
                    prev = (data[i] >> 1) & 0x3F
            else:
                reg = (addr >> 1) & 0x3F
                for b in data[1:]:
                    self.write_reg(reg, b)
            return bytes(out)

    def read_reg(self, reg):
        self._poll_timer()
        if reg == 0x09:
            v = self.fifo.pop(0) if self.fifo else 0
        elif reg == 0x0A:
            v = min(len(self.fifo), 64)
        elif reg == 0x08:
            v = self.regs[0x08]
        elif reg == 0x37:
            v = self.version
        else:
            v = self.regs[reg]
        if self.board.sniffer:
            self.board.sniff("spi0", f"MFRC522 R {REG_NAMES.get(reg, hex(reg))} -> 0x{v:02x}")
        return v

    def write_reg(self, reg, val):
        if self.board.sniffer:
            extra = f" ({CMD_NAMES.get(val & 0x0F, '?')})" if reg == 0x01 else ""
            self.board.sniff("spi0", f"MFRC522 W {REG_NAMES.get(reg, hex(reg))} <- 0x{val:02x}{extra}")
        r = self.regs
        if reg == 0x01:
            r[0x01] = (r[0x01] & 0x0F) | (val & 0x30)
            cmd = val & 0x0F
            if cmd != 0x07:
                self._command(cmd)
        elif reg in (0x04, 0x05):
            mask = val & 0x7F
            if val & 0x80:
                r[reg] |= mask
            else:
                r[reg] &= ~mask & 0xFF
        elif reg == 0x09:
            if len(self.fifo) < 64:
                self.fifo.append(val)
            else:
                r[0x06] |= 0x10      # BufferOvfl
        elif reg == 0x0A:
            if val & 0x80:
                self.fifo.clear()
                r[0x06] &= ~0x10 & 0xFF
        elif reg == 0x08:
            r[0x08] = (r[0x08] & 0x08 & val) | (val & 0xF0) | (r[0x08] & 0x07)
        elif reg == 0x0D:
            r[0x0D] = val
            if val & 0x80 and self.command == 0x0C:
                self._transceive()
        elif reg in (0x06, 0x07, 0x0A, 0x21, 0x22, 0x2E, 0x2F, 0x37):
            pass                     # read-only
        elif reg == 0x14:
            if (r[0x14] & 0x03) and not (val & 0x03):
                self._field_off()
            r[reg] = val
        else:
            r[reg] = val

    # ------------------------------------------------------------ commands
    def _timeout_s(self):
        r = self.regs
        presc = ((r[0x2A] & 0x0F) << 8) | r[0x2B]
        reload = (r[0x2C] << 8) | r[0x2D]
        div = 2 * presc + 2 if (r[0x2A] & 0x0F) == 0 and r[0x2B] == 0 else 2 * presc + 1
        return div * (reload + 1) / 13.56e6

    def _start_timer(self):
        if self.regs[0x2A] & 0x80:                 # TAuto
            self.timer_deadline = time.monotonic() + self._timeout_s()

    def _poll_timer(self):
        if self.timer_deadline is not None and time.monotonic() >= self.timer_deadline:
            self.timer_deadline = None
            self.regs[0x04] |= 0x01                # TimerIRq

    def _command(self, cmd):
        r = self.regs
        self.command = cmd
        r[0x01] = (r[0x01] & 0xF0) | cmd
        if cmd == 0x0F:
            self.soft_reset()
            return
        if cmd == 0x00:
            self.timer_deadline = None
            return
        if cmd == 0x01:
            if len(self.fifo) >= 25:
                self.mem = bytearray(self.fifo[:25])
                del self.fifo[:25]
            else:
                self.fifo.extend(self.mem)
            self._idle()
        elif cmd == 0x02:
            self.mem[:10] = bytes(random.getrandbits(8) for _ in range(10))
            self._idle()
        elif cmd == 0x03:
            crc = crc16(bytes(self.fifo), CRC_PRESETS[r[0x11] & 0x03])
            self.fifo.clear()
            r[0x21], r[0x22] = crc >> 8, crc & 0xFF
            r[0x05] |= 0x04                        # CRCIRq
        elif cmd == 0x04:
            self._transmit_only()
        elif cmd == 0x0C:
            if r[0x0D] & 0x80:
                self._transceive()
        elif cmd == 0x0E:
            self._authenticate()
        elif cmd == 0x08:
            self._start_timer()                    # Receive: cards only answer, so nothing arrives

    def _idle(self):
        self.command = 0
        self.regs[0x01] &= 0xF0
        self.regs[0x04] |= 0x10                    # IdleIRq

    def _antenna_on(self):
        return (self.regs[0x14] & 0x03) != 0

    def _tx_frame(self):
        frame = bytes(self.fifo)
        self.fifo.clear()
        if self.regs[0x12] & 0x80 and frame:      # TxCRCEn
            c = crc16(frame, CRC_PRESETS[self.regs[0x11] & 0x03])
            frame += bytes([c & 0xFF, c >> 8])
        return frame

    def _transmit_only(self):
        frame = self._tx_frame()
        if self._antenna_on():
            self.field.transceive(frame, self.regs[0x0D] & 0x07)
        self.regs[0x04] |= 0x40                    # TxIRq
        self._idle()

    def _transceive(self):
        r = self.regs
        frame = self._tx_frame()
        r[0x06] = 0
        r[0x04] |= 0x40                            # TxIRq
        resp = self.field.transceive(frame, r[0x0D] & 0x07) if self._antenna_on() else None
        if resp is None:
            self._start_timer()
            return
        data, last_bits, coll = resp
        if r[0x13] & 0x80 and last_bits == 0:     # RxCRCEn
            if len(data) >= 3 and crc16(data[:-2], CRC_PRESETS[r[0x11] & 0x03]) == \
                    (data[-2] | (data[-1] << 8)):
                data = data[:-2]
            else:
                r[0x06] |= 0x04                    # CRCErr
        self.fifo.extend(data)
        r[0x0C] = (r[0x0C] & 0xF8) | (last_bits & 0x07)
        if coll is not None:
            r[0x06] |= 0x08                        # CollErr
            r[0x0E] = (r[0x0E] & 0x80) | (coll & 0x1F if coll <= 32 else 0) | (0x20 if coll > 32 else 0)
            r[0x04] |= 0x02                        # ErrIRq
        fault = self.p("fault", "none")
        if fault in ("collision", "parity", "crc"):
            # fault injection: the answer arrives damaged
            r[0x06] |= {"collision": 0x08, "parity": 0x02, "crc": 0x04}[fault]
            if fault == "collision":
                r[0x0E] = (r[0x0E] & 0x80) | 0x01
            r[0x04] |= 0x02                        # ErrIRq
        r[0x04] |= 0x20 | 0x10                     # RxIRq | IdleIRq
        self.timer_deadline = None

    def _authenticate(self):
        f = bytes(self.fifo)
        self.fifo.clear()
        if len(f) >= 12 and self._antenna_on() and self.field.authenticate(f[0], f[1], f[2:8], f[8:12]):
            self.regs[0x08] |= 0x08                # MFCrypto1On
            self._idle()
        else:
            self._start_timer()                    # card never answers -> timeout

    # ------------------------------------------------------------ GUI / API
    @staticmethod
    def card_json(c):
        d = {"id": c.id, "name": c.name, "kind": c.kind, "uid": c.uid.hex(), "memory": c.memory.hex()}
        if c.kind == "classic1k":
            d["access"] = [describe_access(c.trailer(s)) for s in range(16)]
        return d

    def handle(self, msg):
        a, w = msg.get("action"), self.wallet
        if a == "place":
            self.field.place(msg["card"], tap=bool(msg.get("tap")))
        elif a == "remove":
            self.field.remove(msg.get("card"))
        elif a == "card_get":
            return {"card": self.card_json(w.get(msg["card"]))}
        elif a == "card_write_block":
            c = w.get(msg["card"])
            data = bytes.fromhex(msg["hex"].replace(" ", ""))
            size = 16 if c.kind == "classic1k" else 4
            if len(data) != size:
                raise ValueError(f"block must be {size} bytes")
            blk = int(msg["block"])
            if not 0 <= blk < len(c.memory) // size:
                raise ValueError(f"block must be 0..{len(c.memory) // size - 1}")
            c.memory[blk * size:(blk + 1) * size] = data
            w.save()
            return {"card": self.card_json(c)}
        elif a == "card_add":
            uid = bytes.fromhex(msg["uid"]) if msg.get("uid") else None
            return {"card": self.card_json(w.add(msg.get("kind", "classic1k"), uid, msg.get("name")))}
        elif a == "card_remove":
            self.field.remove(msg["card"])
            w.remove(msg["card"])
        elif a == "card_rename":
            name = str(msg["name"]).strip()
            if not name:
                raise ValueError("the card name cannot be empty")
            w.get(msg["card"]).name = name
            w.save()
            return {"card": self.card_json(w.get(msg["card"]))}
        elif a == "card_reset":
            w.get(msg["card"]).factory_reset()
            w.save()
            return {"card": self.card_json(w.get(msg["card"]))}
        else:
            super().handle(msg)

    def api(self, emulator):
        return _RfidApi(self)

    def snapshot(self):
        return {"in_field": [c.id for c in self.field.cards],
                "badges": ["RFID held in reset (RST low)"] if self._in_reset else [],
                "antenna": self._antenna_on(), "reset": self._in_reset,
                "cards": [{"id": c.id, "name": c.name, "kind": c.kind,
                           "uid": c.uid.hex(":").upper(), "number": c.uid_number}
                          for c in self.wallet.cards]}


class _RfidApi:
    """emulator.rfid: place / tap / remove cards by index, id, name or Card object."""

    def __init__(self, dev):
        self.device = dev

    @property
    def cards(self):
        return self.device.wallet.cards

    def _card_id(self, card):
        if isinstance(card, int):
            return self.cards[card].id
        return getattr(card, "id", card)

    def place(self, card=0):
        return self.device.field.place(self._card_id(card))

    def tap(self, card=0):
        return self.device.field.place(self._card_id(card), tap=True)

    def remove(self, card=None):
        self.device.field.remove(None if card is None else self._card_id(card))
