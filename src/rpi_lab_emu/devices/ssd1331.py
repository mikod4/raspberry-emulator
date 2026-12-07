"""Solomon SSD1331 (Waveshare 0.95" RGB OLED, 96x64) at command level."""
import threading
import time

import numpy as np

from .base import Device, register

W, H = 96, 64

PARAMS = {0x15: 2, 0x75: 2, 0x81: 1, 0x82: 1, 0x83: 1, 0x87: 1, 0x8A: 1, 0x8B: 1, 0x8C: 1,
          0xA0: 1, 0xA1: 1, 0xA2: 1, 0xA4: 0, 0xA5: 0, 0xA6: 0, 0xA7: 0, 0xA8: 1, 0xAB: 5,
          0xAC: 0, 0xAD: 1, 0xAE: 0, 0xAF: 0, 0xB0: 1, 0xB1: 1, 0xB3: 1, 0xB8: 32, 0xB9: 0,
          0xBB: 1, 0xBC: 1, 0xBE: 1, 0xE3: 0, 0xFD: 1, 0x21: 7, 0x22: 10, 0x23: 6, 0x24: 4,
          0x25: 4, 0x26: 1, 0x27: 5, 0x2E: 0, 0x2F: 0}

NAMES = {0x15: "SET_COLUMN", 0x75: "SET_ROW", 0x81: "CONTRAST_A", 0x82: "CONTRAST_B",
         0x83: "CONTRAST_C", 0x87: "MASTER_CURRENT", 0x8A: "PRECHARGE_A", 0x8B: "PRECHARGE_B",
         0x8C: "PRECHARGE_C", 0xA0: "REMAP", 0xA1: "START_LINE", 0xA2: "OFFSET", 0xA4: "NORMAL",
         0xA5: "ALL_ON", 0xA6: "ALL_OFF", 0xA7: "INVERSE", 0xA8: "MUX_RATIO", 0xAB: "DIM_SETTING",
         0xAC: "DISPLAY_DIM", 0xAD: "MASTER_CFG", 0xAE: "DISPLAY_OFF", 0xAF: "DISPLAY_ON",
         0xB0: "POWER_SAVE", 0xB1: "PHASE", 0xB3: "CLOCK_DIV", 0xB8: "GRAY_TABLE",
         0xB9: "LINEAR_GRAY", 0xBB: "PRECHARGE_LEVEL", 0xBE: "VCOMH", 0xE3: "NOP", 0xFD: "LOCK",
         0x21: "DRAW_LINE", 0x22: "DRAW_RECT", 0x23: "COPY", 0x24: "DIM_WINDOW",
         0x25: "CLEAR_WINDOW", 0x26: "FILL", 0x27: "SCROLL_SETUP", 0x2E: "SCROLL_OFF",
         0x2F: "SCROLL_ON"}

SCROLL_FRAMES = [6, 10, 100, 200]
FRAME_RATE = 95.0


@register("ssd1331")
class Ssd1331(Device):
    """SSD1331 on SPI (4-wire): D/C and RES are plain GPIO outputs."""
    defaults = {"spi_bus": 1, "cs": 16, "dc": 7, "rst": 24, "scale": 4}

    def __init__(self, board, name, params):
        super().__init__(board, name, params)
        self.lock = threading.RLock()
        # Power-up RAM content is undefined (noise); the display stays off until 0xAF.
        rng = np.random.default_rng()
        self.ram = rng.integers(0, 64, size=(H, W, 3), dtype=np.uint8)   # 6-bit C(R), B(G), A(B)
        self.version = 0
        self.claim_pull_up(self.rst)                    # [ASSUMPTION] RES pulled up on the module
        board.add_listener(self.rst, self._on_res)
        self.power_on()

    @property
    def rst(self):
        return int(self.p("rst"))

    @property
    def dc(self):
        return int(self.p("dc"))

    @property
    def spi(self):
        return (int(self.p("spi_bus")), int(self.p("cs")))

    def pins(self):
        bus, cs = self.spi
        out = {cs: "OLED CS", self.dc: "OLED D/C", self.rst: "OLED RES"}
        if bus == 1:
            out.update({20: "OLED DIN", 21: "OLED CLK"})
        else:
            out.update({10: "OLED DIN", 11: "OLED CLK"})
        return out

    def power_on(self):
        with self.lock:
            self.reset_registers()
            self._in_reset = self.board.read(self.rst) == 0

    def reset_registers(self):
        self.col_start, self.col_end, self.row_start, self.row_end = 0, W - 1, 0, H - 1
        self.col, self.row = 0, 0
        self.remap = 0x40
        self.start_line = 0
        self.offset = 0
        self.mode = 0xA4
        self.mux = 63
        self.contrast = [0x80, 0x80, 0x80]     # A, B, C
        self.master_current = 0x0F
        self.display_on = False
        self.dim = False
        self.fill = False
        self.reverse_copy = False
        self.locked = False
        self.scroll = None                      # (h, start_row, rows, v, frames)
        self.scroll_t0 = None
        self.other = {}
        self._cmd = None
        self._params = []
        self._partial = []
        self.version += 1

    def _on_res(self, n, level, ts):
        with self.lock:
            if level == 0:
                self._in_reset = True
                self.reset_registers()
            else:
                self._in_reset = False

    # ------------------------------------------------------------ bus
    def spi_transfer(self, data):
        if self._in_reset or self.board.read(self.rst) == 0:
            self.board.warn(f"{self.name}-res", f"{self.title}: SPI data while RES (GPIO{self.rst}) is LOW - the "
                            f"controller is held in reset and ignores it (pulse RES low, then HIGH, before init)")
            return bytes(len(data))
        dc = self.board.read(self.dc)
        with self.lock:
            if dc:
                self._data(data)
            else:
                for b in data:
                    self._command_byte(b)
            self.version += 1
        return bytes(len(data))

    def _command_byte(self, b):
        self._partial = []
        if self._cmd is None:
            if self.locked and b != 0xFD:
                return
            if b not in PARAMS:
                self.board.log(f"SSD1331: unknown command 0x{b:02x} ignored", "debug")
                return
            self._cmd, self._params = b, []
        else:
            self._params.append(b)
        if len(self._params) >= PARAMS[self._cmd]:
            cmd, p = self._cmd, self._params
            self._cmd, self._params = None, []
            if self.board.sniffer:
                self.board.sniff("spi1", f"SSD1331 {NAMES.get(cmd, hex(cmd))} {bytes(p).hex(' ')}")
            self._execute(cmd, p)

    def _execute(self, c, p):
        if c == 0xFD:
            if p[0] == 0x16:
                self.locked = True
            elif p[0] == 0x12:
                self.locked = False
        elif c == 0x15:
            self.col_start, self.col_end = min(p[0], 95), min(p[1], 95)
            self.col = self.col_start
        elif c == 0x75:
            self.row_start, self.row_end = min(p[0], 63), min(p[1], 63)
            self.row = self.row_start
        elif c in (0x81, 0x82, 0x83):
            self.contrast[c - 0x81] = p[0]
        elif c == 0x87:
            self.master_current = p[0] & 0x0F
        elif c == 0xA0:
            self.remap = p[0]
        elif c == 0xA1:
            self.start_line = p[0] & 0x3F
        elif c == 0xA2:
            self.offset = p[0] & 0x3F
        elif c in (0xA4, 0xA5, 0xA6, 0xA7):
            self.mode = c
        elif c == 0xA8:
            self.mux = max(15, min(63, p[0] & 0x3F))
        elif c == 0xAE:
            self.display_on = False
        elif c == 0xAF:
            self.display_on, self.dim = True, False
        elif c == 0xAC:
            self.display_on, self.dim = True, True
        elif c == 0x26:
            self.fill = bool(p[0] & 0x01)
            self.reverse_copy = bool(p[0] & 0x10)
        elif c == 0x21:
            self._line(p[0], p[1], p[2], p[3], (p[4] & 0x3F, p[5] & 0x3F, p[6] & 0x3F))
        elif c == 0x22:
            self._rect(p[0:4], (p[4] & 0x3F, p[5] & 0x3F, p[6] & 0x3F), (p[7] & 0x3F, p[8] & 0x3F, p[9] & 0x3F))
        elif c == 0x23:
            self._copy(*p)
        elif c == 0x24:
            c1, r1, c2, r2 = self._win(p)
            self.ram[r1:r2 + 1, c1:c2 + 1] //= 4
        elif c == 0x25:
            c1, r1, c2, r2 = self._win(p)
            self.ram[r1:r2 + 1, c1:c2 + 1] = 0
        elif c == 0x27:
            self.scroll = (p[0] % W, p[1] % H, p[2], p[3] % H, SCROLL_FRAMES[p[4] & 3])
        elif c == 0x2F:
            if self.scroll:
                self.scroll_t0 = time.monotonic()
        elif c == 0x2E:
            self.scroll_t0 = None
        else:
            self.other[c] = list(p)

    @staticmethod
    def _win(p):
        c1, r1, c2, r2 = (min(p[0], 95), min(p[1], 63), min(p[2], 95), min(p[3], 63))
        return min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2)

    def _line(self, c1, r1, c2, r2, color):
        rgb = np.array(color, dtype=np.uint8)
        dc, dr = abs(c2 - c1), -abs(r2 - r1)
        sc, sr = (1 if c1 < c2 else -1), (1 if r1 < r2 else -1)
        err = dc + dr
        while True:
            if 0 <= c1 < W and 0 <= r1 < H:
                self.ram[r1, c1] = rgb
            if c1 == c2 and r1 == r2:
                break
            e2 = 2 * err
            if e2 >= dr:
                err += dr
                c1 += sc
            if e2 <= dc:
                err += dc
                r1 += sr

    def _rect(self, p, outline, fillc):
        c1, r1, c2, r2 = self._win(p)
        if self.fill:
            self.ram[r1:r2 + 1, c1:c2 + 1] = fillc
        o = np.array(outline, dtype=np.uint8)
        self.ram[r1, c1:c2 + 1] = o
        self.ram[r2, c1:c2 + 1] = o
        self.ram[r1:r2 + 1, c1] = o
        self.ram[r1:r2 + 1, c2] = o

    def _copy(self, c1, r1, c2, r2, c3, r3):
        c1, r1, c2, r2 = self._win((c1, r1, c2, r2))
        block = self.ram[r1:r2 + 1, c1:c2 + 1].copy()
        if self.reverse_copy:
            block = 63 - block
        h = min(block.shape[0], H - r3)
        w = min(block.shape[1], W - c3)
        if h > 0 and w > 0:
            self.ram[r3:r3 + h, c3:c3 + w] = block[:h, :w]

    def _data(self, data):
        if self.locked:                     # 0xFD 0x16: commands and memory access are ignored
            self._partial = []
            return
        depth = (self.remap >> 6) & 3
        bpp = 1 if depth == 0 else 3 if depth == 2 else 2
        buf = self._partial + list(data)
        n = len(buf) - len(buf) % bpp
        swap = bool(self.remap & 0x04)
        vertical = bool(self.remap & 0x01)
        ram = self.ram
        for i in range(0, n, bpp):
            if bpp == 2:
                v = (buf[i] << 8) | buf[i + 1]
                f1, f2, f3 = v >> 11, (v >> 5) & 0x3F, v & 0x1F
                f1, f3 = (f1 << 1) | (f1 >> 4), (f3 << 1) | (f3 >> 4)
            elif bpp == 1:
                v = buf[i]
                f1, f2, f3 = (v >> 5) * 9, ((v >> 2) & 7) * 9, (v & 3) * 21
            else:
                f1, f2, f3 = buf[i] & 0x3F, buf[i + 1] & 0x3F, buf[i + 2] & 0x3F
            if swap:
                f1, f3 = f3, f1
            ram[self.row, self.col, 0] = f1
            ram[self.row, self.col, 1] = f2
            ram[self.row, self.col, 2] = f3
            self._advance(vertical)
        self._partial = buf[n:]

    def _advance(self, vertical):
        if vertical:
            self.row += 1
            if self.row > self.row_end:
                self.row = self.row_start
                self.col += 1
                if self.col > self.col_end:
                    self.col = self.col_start
        else:
            self.col += 1
            if self.col > self.col_end:
                self.col = self.col_start
                self.row += 1
                if self.row > self.row_end:
                    self.row = self.row_start

    # ------------------------------------------------------------ output
    def _panel_rows(self):
        """For each physical panel row y: the RAM row shown there (or -1 = dark)."""
        r = self.remap
        out = np.full(H, -1, dtype=np.int32)
        for d in range(self.mux + 1):            # display line d is driven on COM 'com'
            com = (d + self.offset) % H
            if not (r & 0x10):                    # COM scan direction (panel wired for 0x72 = upright)
                com = H - 1 - com
            if not (r & 0x20):                    # no odd/even split: lines interleave on this panel
                com = (com * 2) % H + (com * 2) // H
            if r & 0x08:                          # COM left/right swap
                com ^= 1
            out[com] = (d + self.start_line) % H
        return out

    def framebuffer(self):
        """What the panel shows as a (64, 96, 3) uint8 RGB array (contrast not applied)."""
        with self.lock:
            if not self.display_on:
                return np.zeros((H, W, 3), dtype=np.uint8)
            if self.mode == 0xA5:
                return np.full((H, W, 3), 255, dtype=np.uint8)
            if self.mode == 0xA6:
                return np.zeros((H, W, 3), dtype=np.uint8)
            ram = self.ram
            if self.scroll_t0 is not None and self.scroll:
                h, srow, rows, v, frames = self.scroll
                steps = int((time.monotonic() - self.scroll_t0) * FRAME_RATE / frames)
                ram = ram.copy()
                if h:
                    sl = slice(srow, min(H, srow + rows))
                    ram[sl] = np.roll(ram[sl], (h * steps) % W, axis=1)
                if v:
                    ram = np.roll(ram, -(v * steps) % H, axis=0)
            rows = self._panel_rows()
            img = np.zeros((H, W, 3), dtype=np.uint8)
            valid = rows >= 0
            img[valid] = ram[rows[valid]]
            if not (self.remap & 0x02):           # column remap: panel wired for SEG95 at the left
                img = img[:, ::-1]
            if self.mode == 0xA7:
                img = 63 - img
            return (img.astype(np.uint16) * 255 // 63).astype(np.uint8)

    def brightness(self):
        """Per-channel (R, G, B) scale from contrast C/B/A and master current."""
        m = (self.master_current + 1) / 16.0       # 0x0F = full current
        a, b, c = self.contrast
        k = 0.5 if self.dim else 1.0
        # current (light output) is proportional; the screen shows it with a perceptual 1/2.2 gamma
        g = lambda x: x ** (1 / 2.2)
        return (g(c / 255.0 * m * k), g(b / 255.0 * m * k), g(a / 255.0 * m * k))

    def rendered(self):
        fb = self.framebuffer().astype(np.float32)
        fb *= np.array(self.brightness(), dtype=np.float32)
        return fb.clip(0, 255).astype(np.uint8)

    def save_png(self, path, scale=4):
        from PIL import Image
        Image.fromarray(self.rendered()).resize((W * scale, H * scale), Image.NEAREST).save(path)

    # -- GUI hooks
    @property
    def frame_version(self):
        # a scrolling display changes without new data
        return (self.version, int(time.monotonic() * 60)) if self.scroll_t0 is not None else self.version

    def frame_bytes(self):
        return self.rendered().tobytes()

    def png(self, scale=None):
        import io
        from PIL import Image
        try:
            scale = int(scale or self.p("scale"))
        except (TypeError, ValueError):
            scale = 4
        scale = max(1, min(16, scale))
        buf = io.BytesIO()
        Image.fromarray(self.rendered()).resize((W * scale, H * scale), Image.NEAREST).save(buf, "PNG")
        return buf.getvalue()

    def snapshot(self):
        badges = ["OLED held in reset (RES low)"] if self._in_reset else []
        return {"on": self.display_on, "version": self.version, "reset": self._in_reset,
                "locked": self.locked, "scrolling": self.scroll_t0 is not None, "badges": badges}
