"""Virtual ISO/IEC 14443-A cards: MIFARE Classic 1K and NTAG213."""
import json
import os
import random
import threading
import uuid as uuid_mod

IDLE, READY, ACTIVE, AUTH, HALT = "IDLE", "READY", "ACTIVE", "AUTH", "HALT"
ACK = (bytes([0x0A]), 4)
NAK_ACCESS = (bytes([0x04]), 4)       # invalid operation / access denied
NAK_CRC = (bytes([0x01]), 4)
TRANSPORT_TRAILER = bytes([0xFF] * 6 + [0xFF, 0x07, 0x80, 0x69] + [0xFF] * 6)


def crc_a(data):
    crc = 0x6363
    for b in data:
        b ^= crc & 0xFF
        b ^= (b << 4) & 0xFF
        crc = ((crc >> 8) ^ (b << 8) ^ (b << 3) ^ (b >> 4)) & 0xFFFF
    return bytes([crc & 0xFF, crc >> 8])


def bcc(bs):
    x = 0
    for b in bs:
        x ^= b
    return x


def with_crc(data):
    return bytes(data) + crc_a(data)


def check_crc(frame):
    return len(frame) >= 3 and crc_a(frame[:-2]) == bytes(frame[-2:])


# ---------------------------------------------------------------- access conditions
def access_bits(trailer, block_in_sector):
    b7, b8 = trailer[7], trailer[8]
    c1 = (b7 >> (4 + block_in_sector)) & 1
    c2 = (b8 >> block_in_sector) & 1
    c3 = (b8 >> (4 + block_in_sector)) & 1
    return (c1 << 2) | (c2 << 1) | c3


def access_bits_valid(trailer):
    b6, b7, b8 = trailer[6], trailer[7], trailer[8]
    return ((~b6) & 0x0F) == (b7 >> 4) and ((~b6 >> 4) & 0x0F) == (b8 & 0x0F) and \
        ((~b7) & 0x0F) == (b8 >> 4)


# data block: cond -> (read keys, write keys)
DATA_ACCESS = {0b000: ("AB", "AB"), 0b010: ("AB", ""), 0b100: ("AB", "B"), 0b110: ("AB", "B"),
               0b001: ("AB", ""), 0b011: ("B", "B"), 0b101: ("B", ""), 0b111: ("", "")}
# trailer: cond -> (keyA write, access read, access write, keyB read, keyB write)
TRAILER_ACCESS = {0b000: ("A", "A", "", "A", "A"), 0b010: ("", "A", "", "A", ""),
                  0b100: ("B", "AB", "", "", "B"), 0b110: ("", "AB", "", "", ""),
                  0b001: ("A", "A", "A", "A", "A"), 0b011: ("B", "AB", "B", "", "B"),
                  0b101: ("", "AB", "B", "", ""), 0b111: ("", "AB", "", "", "")}


def describe_access(trailer):
    """Human-readable decoding for the GUI."""
    out = []
    for blk in range(3):
        r, w = DATA_ACCESS[access_bits(trailer, blk)]
        out.append(f"block {blk}: read {r or 'never'}, write {w or 'never'}")
    t = TRAILER_ACCESS[access_bits(trailer, 3)]
    out.append(f"trailer: keyA write {t[0] or 'never'}, access bits read {t[1] or 'never'} "
               f"write {t[2] or 'never'}, keyB read {t[3] or 'never'} write {t[4] or 'never'}")
    if not access_bits_valid(trailer):
        out.append("WARNING: access bits are inconsistent - the sector would be blocked")
    return out


class Card:
    def __init__(self, kind, uid, name, memory=None, card_id=None):
        self.kind = kind
        self.uid = bytes(uid)
        self.name = name
        self.id = card_id or uuid_mod.uuid4().hex[:8]
        self.memory = bytearray(memory) if memory is not None else self.factory_memory()
        self.reset_state()

    # ------------------------------------------------------------ memory
    def factory_memory(self):
        if self.kind == "classic1k":
            mem = bytearray(1024)
            u = self.uid
            mem[0:16] = u + bytes([bcc(u), 0x08, 0x04, 0x00]) + bytes.fromhex("6263646566676869")
            for s in range(16):
                mem[(s * 4 + 3) * 16:(s * 4 + 4) * 16] = TRANSPORT_TRAILER
            return mem
        u = self.uid
        mem = bytearray(45 * 4)
        mem[0:4] = bytes([u[0], u[1], u[2], 0x88 ^ u[0] ^ u[1] ^ u[2]])
        mem[4:8] = u[3:7]
        mem[8:12] = bytes([bcc(u[3:7]), 0x48, 0x00, 0x00])
        mem[12:16] = bytes([0xE1, 0x10, 0x12, 0x00])
        mem[16:20] = bytes([0x03, 0x00, 0xFE, 0x00])
        mem[0x28 * 4:0x29 * 4] = bytes([0x00, 0x00, 0x00, 0xBD])
        mem[0x29 * 4:0x2A * 4] = bytes([0x04, 0x00, 0x00, 0xFF])
        mem[0x2A * 4:0x2B * 4] = bytes([0x00, 0x05, 0x00, 0x00])
        mem[0x2B * 4:0x2C * 4] = bytes([0xFF] * 4)
        return mem

    def factory_reset(self):
        self.memory = self.factory_memory()

    @property
    def atqa(self):
        return bytes([0x04, 0x00]) if len(self.uid) == 4 else bytes([0x44, 0x00])

    def cascade(self, level):
        u = self.uid
        if len(u) == 4:
            part = u
        elif level == 1:
            part = bytes([0x88]) + u[:3]
        else:
            part = u[3:7]
        return part + bytes([bcc(part)])

    def reset_state(self):
        self.state = IDLE
        self.level = 1
        self.auth_sector = None
        self.auth_key = None
        self.pending_write = None

    def to_json(self):
        return {"id": self.id, "name": self.name, "kind": self.kind, "uid": self.uid.hex(),
                "memory": self.memory.hex()}

    @classmethod
    def from_json(cls, d):
        return cls(d["kind"], bytes.fromhex(d["uid"]), d["name"], bytes.fromhex(d["memory"]), d["id"])

    @property
    def uid_number(self):
        """The number SimpleMFRC522.read_id() prints (UID bytes + BCC, 4-byte UIDs)."""
        n = 0
        for b in self.cascade(1):
            n = n * 256 + b
        return n

    # ------------------------------------------------------------ Classic helpers
    def trailer(self, sector):
        o = (sector * 4 + 3) * 16
        return self.memory[o:o + 16]

    def authenticate(self, key_type, block, key, uid4):
        if self.kind != "classic1k" or self.state not in (ACTIVE, AUTH) or block > 63:
            return False
        if bytes(uid4) != self.cascade(1)[:4] and bytes(uid4) != self.uid[-4:]:
            return False
        sector = block // 4
        tr = self.trailer(sector)
        if key_type == 0x60:
            ok = bytes(key) == bytes(tr[0:6])
            which = "A"
        else:
            # MF1S50 8.7.2: if key B is readable it cannot serve for authentication: the card
            # still authenticates, but then refuses every memory access with that key
            ok = bytes(key) == bytes(tr[10:16])
            which = "B"
        if ok:
            self.state = AUTH
            self.auth_sector, self.auth_key = sector, which
        else:
            self.state = IDLE
            self.auth_sector = None
        return ok

    def _key_b_blocked(self, sector):
        return self.auth_key == "B" and TRAILER_ACCESS[access_bits(self.trailer(sector), 3)][3] != ""

    def _classic_read(self, blk):
        if self.state != AUTH or blk // 4 != self.auth_sector or self._key_b_blocked(blk // 4):
            return None
        tr = self.trailer(blk // 4)
        bis = blk % 4
        data = bytearray(self.memory[blk * 16:(blk + 1) * 16])
        if bis == 3:
            t = TRAILER_ACCESS[access_bits(tr, 3)]
            data[0:6] = bytes(6)
            if self.auth_key not in t[1]:
                data[6:10] = bytes(4)
            if self.auth_key not in t[3]:
                data[10:16] = bytes(6)
            return bytes(data)
        if self.auth_key not in DATA_ACCESS[access_bits(tr, bis)][0]:
            return None
        return bytes(data)

    def _classic_write_allowed(self, blk):
        if self.state != AUTH or blk // 4 != self.auth_sector or blk == 0 or self._key_b_blocked(blk // 4):
            return False
        tr = self.trailer(blk // 4)
        if blk % 4 == 3:
            return True    # checked per part on write
        return self.auth_key in DATA_ACCESS[access_bits(tr, blk % 4)][1]

    def _classic_write(self, blk, data):
        o = blk * 16
        if blk % 4 == 3:
            t = TRAILER_ACCESS[access_bits(self.trailer(blk // 4), 3)]
            if self.auth_key in t[0]:
                self.memory[o:o + 6] = data[0:6]
            if self.auth_key in t[2]:
                self.memory[o + 6:o + 10] = data[6:10]
            if self.auth_key in t[4]:
                self.memory[o + 10:o + 16] = data[10:16]
        else:
            self.memory[o:o + 16] = data

    # ------------------------------------------------------------ frames
    def receive(self, frame, tx_last_bits):
        """Process a frame from the PCD. Returns (bytes, rx_last_bits) or None (no answer)."""
        f = bytes(frame)
        if not f:
            return None
        short = tx_last_bits == 7 and len(f) == 1
        if short and f[0] in (0x26, 0x52):
            if f[0] == 0x26 and self.state != IDLE:
                if self.state != HALT:      # unexpected command: back to IDLE, no answer
                    self.reset_state()
                return None
            if f[0] == 0x52 and self.state not in (IDLE, HALT):
                self.reset_state()
                return None
            self.reset_state()
            self.state = READY
            return self.atqa, 0
        if self.state in (IDLE, HALT):
            return None
        if self.pending_write is not None:
            blk = self.pending_write
            self.pending_write = None
            if len(f) != 18 or not check_crc(f):
                self.state = IDLE
                return NAK_CRC
            if self.kind == "classic1k":
                self._classic_write(blk, f[:16])
            else:
                self.memory[blk * 4:blk * 4 + 4] = f[:4]
            self.on_change()
            return ACK
        cmd = f[0]
        if self.state == READY and cmd in (0x93, 0x95, 0x97):
            level = {0x93: 1, 0x95: 2, 0x97: 3}[cmd]
            if level > (1 if len(self.uid) == 4 else 2):
                self.state = IDLE
                return None
            if len(f) >= 2 and f[1] == 0x20:
                return self.cascade(level), 0
            if len(f) == 9 and f[1] == 0x70:
                if not check_crc(f) or f[2:7] != self.cascade(level):
                    return None
                last = level == (1 if len(self.uid) == 4 else 2)
                if not last:
                    return with_crc(bytes([0x04])), 0
                self.state = ACTIVE
                sak = 0x08 if self.kind == "classic1k" else 0x00
                return with_crc(bytes([sak])), 0
            return None
        if self.state not in (ACTIVE, AUTH):
            self.state = IDLE
            return None
        if cmd == 0x50 and len(f) == 4 and f[1] == 0x00:
            self.state = HALT
            self.auth_sector = None
            return None
        if not check_crc(f):
            self.state = IDLE
            return None
        body = f[:-2]
        if self.kind == "classic1k":
            if cmd == 0x30 and len(body) == 2:
                data = self._classic_read(body[1])
                if data is None:
                    self.state = IDLE
                    return NAK_ACCESS
                return with_crc(data), 0
            if cmd == 0xA0 and len(body) == 2:
                if not self._classic_write_allowed(body[1]):
                    self.state = IDLE
                    return NAK_ACCESS
                self.pending_write = body[1]
                return ACK
            self.state = IDLE
            return NAK_ACCESS
        # NTAG213
        pages = len(self.memory) // 4
        if cmd == 0x30 and len(body) == 2:
            p = body[1]
            if p >= pages:
                self.state = IDLE
                return NAK_ACCESS
            out = bytearray()
            for i in range(4):
                pg = (p + i) % pages
                chunk = self.memory[pg * 4:pg * 4 + 4]
                if pg in (0x2B, 0x2C):
                    chunk = bytes(4)
                out += chunk
            return with_crc(bytes(out)), 0
        if cmd == 0x60 and len(body) == 1:
            return with_crc(bytes([0x00, 0x04, 0x04, 0x02, 0x01, 0x00, 0x0F, 0x03])), 0
        if cmd == 0xA2 and len(body) == 6:
            p = body[1]
            if p < 3 or p >= pages:
                return NAK_ACCESS
            self.memory[p * 4:p * 4 + 4] = body[2:6]
            self.on_change()
            return ACK
        if cmd == 0xA0 and len(body) == 2:
            p = body[1]
            if p < 3 or p >= pages:
                return NAK_ACCESS
            self.pending_write = p
            return ACK
        self.state = IDLE
        return NAK_ACCESS

    def on_change(self):
        pass


class Wallet:
    """The card collection, persisted as JSON."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.cards = []
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    self.cards = [Card.from_json(d) for d in json.load(f)]
            except (OSError, ValueError, KeyError):
                self.cards = []
        if not self.cards:
            self.cards = self.default_cards()
            self.save()
        for c in self.cards:
            c.on_change = self.save

    @staticmethod
    def default_cards():
        rnd = random.Random()
        def uid4():
            while True:
                u = bytes(rnd.getrandbits(8) for _ in range(4))
                if u[0] != 0x88:
                    return u
        return [Card("classic1k", uid4(), "Blue key fob (Classic 1K)"),
                Card("classic1k", uid4(), "White card (Classic 1K)"),
                Card("ntag213", bytes([0x04]) + bytes(rnd.getrandbits(8) for _ in range(6)),
                     "NFC sticker (NTAG213)")]

    def get(self, card_id):
        for c in self.cards:
            if c.id == card_id or c.name == card_id:
                return c
        raise KeyError(card_id)

    def add(self, kind="classic1k", uid=None, name=None):
        if kind not in ("classic1k", "ntag213"):
            raise ValueError("kind must be classic1k or ntag213")
        if uid is not None:
            need = 4 if kind == "classic1k" else 7
            if len(uid) != need:
                raise ValueError(f"a {kind} card has a {need}-byte UID (got {len(uid)} bytes)")
            if kind == "classic1k" and uid[0] == 0x88:
                raise ValueError("a 4-byte UID cannot start with 0x88 (cascade tag)")
        if uid is None:
            n = 4 if kind == "classic1k" else 7
            uid = bytes([0x04] if n == 7 else []) + bytes(random.getrandbits(8) for _ in range(n - (n == 7)))
        c = Card(kind, uid, name or f"Card {len(self.cards) + 1}")
        c.on_change = self.save
        self.cards.append(c)
        self.save()
        return c

    def remove(self, card_id):
        self.cards = [c for c in self.cards if c.id != card_id]
        self.save()

    def save(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = f"{self.path}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump([c.to_json() for c in self.cards], f, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass
