"""模擬鍵盤與模擬螢幕：沒有接硬體時可以先熟悉介面，也拿來做自動測試。

它們會照官方協定回應，並把寫進來的資料存起來（不會碰到真的硬體）。

用法：
  - 介面上的「模擬鍵盤」「模擬螢幕（測試用）」按鈕
  - 「模擬模式啟動（不用接鍵盤）.bat」
  - tests/ 裡的自動測試
SimBackend 提供和 hidio 後端一樣的 list_devices()／open()，所以其他程式不用知道自己連的是模擬的。
改了通訊相關的程式，如果真的硬體有新發現的行為（例如螢幕清空後會重新開機），也記得在這裡模擬出來。
"""
import queue
import struct
import threading

from . import protocol as P
from .hidio import DeviceInfo, HidError
from .i18n import _t

# 模擬鍵盤回報的韌體編號、型號、版本（v1.5）
SIM_FWID = 0x90222510
SIM_MODEL = 656802035
SIM_VERSION = 0x0105


class SimKeyboard(object):
    """模擬鍵盤：handle() 收一個 64 位元組封包，回傳鍵盤的回應（或 None＝不回應）。
    寫進來的資料存在 layers[(層, 指令)]，測試可以檢查內容對不對。"""

    def __init__(self, cols=16, rows=8, model=SIM_MODEL, fwid=SIM_FWID):
        self.cols, self.rows = cols, rows
        self.model, self.fwid = model, fwid
        self.mode = P.MODE_STANDARD
        self.layers = {}          # (mode, cmd) -> bytearray
        self.cleaned = []
        self.log = []
        self.fail_after = None    # 測試用：送到第 N 包就不回應
        self.count = 0

    def handle(self, pkt):
        self.count += 1
        self.log.append(bytes(pkt))
        if not P.verify_crc(pkt):
            return None
        if self.fail_after is not None and self.count > self.fail_after:
            return None
        cmd, sub = pkt[0], pkt[1]
        r = bytearray(64)
        r[0] = cmd
        r[1] = 1
        if cmd == P.CMD_INFO:
            if sub == 1:
                struct.pack_into('<I', r, 8, self.fwid)
                struct.pack_into('<H', r, 12, SIM_VERSION)
            elif sub == 2:
                r[8:14] = bytes([0x12, 0x34, 0x56, 0x78, 0x9A, 0x01])
            elif sub == 8:
                struct.pack_into('<I', r, 8, self.model)
            elif sub == 9:
                r[8], r[9] = self.cols, self.rows
        elif cmd == P.CMD_CHANGE_MODE:
            self.mode = sub
            r[1] = sub
        elif cmd == P.CMD_CLEAN:
            dt = struct.unpack_from('<I', pkt, 2)[0]
            self.cleaned.append((sub, dt))
            for key in list(self.layers):
                if key[0] == sub and {P.DATA_KEYS: P.CMD_KEYS, P.DATA_FN_KEYS: P.CMD_FN_KEYS, P.DATA_MACRO: P.CMD_MACRO,
                                      P.DATA_LIGHT_KEY: P.CMD_LIGHT_KEY, P.DATA_LIGHT: P.CMD_LIGHT_DATA,
                                      P.DATA_MODE_LE: P.CMD_MODE_LE}.get(dt) == key[1]:
                    del self.layers[key]
        elif cmd in (P.CMD_KEYS, P.CMD_FN_KEYS, P.CMD_MACRO, P.CMD_LIGHT_KEY, P.CMD_LIGHT_DATA, P.CMD_MODE_LE):
            hdr = struct.unpack_from('<I', pkt, 2)[0]
            if cmd == P.CMD_LIGHT_DATA:
                addr, n = hdr & 0xFFFFFF, hdr >> 24
            else:
                addr, n = hdr & 0xFFFF, hdr >> 16
            buf = self.layers.setdefault((sub, cmd), bytearray())
            if len(buf) < addr + n:
                buf += b'\xff' * (addr + n - len(buf))
            buf[addr:addr + n] = pkt[8:8 + n]
        return bytes(r)


class SimTransport(object):
    """模擬鍵盤的 USB 連線（介面和 hidio 的 Transport 相同）。"""

    def __init__(self, kb):
        self.kb = kb
        self.q = queue.Queue()
        self.closed = False

    def write(self, data64):
        if self.closed:
            raise HidError(_t('裝置已關閉'))
        r = self.kb.handle(bytes(data64))
        if r is not None:
            self.q.put(r)

    def push(self, report):
        """模擬鍵盤主動送資料（例如使用者按了 Fn+6）。"""
        self.q.put(bytes(report))

    def read(self, timeout_ms):
        try:
            return self.q.get(timeout=timeout_ms / 1000.0)
        except queue.Empty:
            return None

    def close(self):
        self.closed = True


class SimScreen(object):
    """模擬螢幕：照官方螢幕工具的格式回應，收到的圖檔存在 files 裡。"""

    VERSION = b'SCM_V1.8_320x240'

    def __init__(self):
        from .screen import FrameParser
        self.parser = FrameParser()
        self.log = []            # 收到的 (指令, 資料)
        self.files = []          # 傳完的圖檔
        self.time = None
        self.hour24 = None
        self.display = None
        self.formatted = 0
        self.drop_next = 0       # 測試用：讓接下來 N 包資料不回應（模擬掉包）
        self.reboot_on_format = False   # 測試用：像真的螢幕一樣，清空後會重新開機（USB 斷線再出現）
        self.boot_id = 0
        self.offline_until = 0.0
        self._buf = None
        self._expect = 0

    def handle(self, report):
        """收一個 64 位元組的報告，回傳要送回電腦的回應（可能有好幾個）。"""
        out = []
        for cmd, payload in self.parser.feed(report):
            self.log.append((cmd, bytes(payload)))
            r = self._handle(cmd, bytes(payload))
            if r is not None:
                out.append(r)
        return out

    def _frame(self, cmd, payload):
        """組一個螢幕格式的回應。"""
        from .screen import build_frame
        return build_frame(cmd, payload)

    def _handle(self, cmd, p):
        if cmd == 0x1A:
            return self._frame(0x1A, b'\x00\x00\x00\x00' + self.VERSION)
        if cmd == 0x1E:
            if len(p) == 1:
                self.hour24 = (p[0] == 0xFF)
            elif len(p) == 6:
                self.time = tuple(p)
            return None
        if cmd == 0x1C:
            self.display = p[0] if p else None
            return None
        if cmd == 0xA0:
            if p[:1] == b'\xfc':
                self.files = []
                self.formatted += 1
                if self.reboot_on_format:
                    import time as _t
                    self.boot_id += 1
                    self.offline_until = _t.time() + 1.5
                return self._frame(0xA0, b'\x00\x00')
            return None
        if cmd == 0xAA:
            self._expect = p[1] | (p[2] << 8) | (p[3] << 16)
            self._buf = bytearray()
            self._last = None
            return self._frame(0xAA, b'\x00\x00')
        if cmd in (0xAB, 0xAC):
            if self.drop_next > 0:
                self.drop_next -= 1
                return None
            if self._buf is not None and cmd != self._last:   # 重送的同一包不要重複收
                self._buf += p
                self._last = cmd
            return self._frame(cmd, b'\x00\x00')
        if cmd == 0xAD:
            ok = self._buf is not None and len(self._buf) == self._expect and \
                (sum(self._buf) & 0xFFFFFFFF) == struct.unpack('<I', p[:4])[0]
            if ok:
                self.files.append(bytes(self._buf))
            self._buf = None
            return self._frame(0xAD, b'\x00' + (b'\x00' if ok else b'\x01'))
        return None


class SimScreenTransport(object):
    """模擬螢幕的 USB 連線。螢幕「重新開機」後（boot_id 變了），舊的連線就不能再用，和真的一樣。"""

    def __init__(self, scr):
        self.scr = scr
        self.q = queue.Queue()
        self.closed = False
        self.boot_id = scr.boot_id

    def write(self, data64):
        if self.closed:
            raise HidError(_t('裝置已關閉'))
        if self.boot_id != self.scr.boot_id:
            raise HidError(_t('寫入失敗'))
        for frame in self.scr.handle(bytes(data64)):
            for i in range(0, len(frame), 64):
                part = frame[i:i + 64]
                self.q.put(part + bytes(64 - len(part)))

    def read(self, timeout_ms):
        try:
            return self.q.get(timeout=timeout_ms / 1000.0)
        except queue.Empty:
            if self.boot_id != self.scr.boot_id:
                raise HidError('read error')
            return None

    def close(self):
        self.closed = True


class SimBackend(object):
    """模擬的 USB 後端：裡面有一把模擬鍵盤，screen 給了 SimScreen 時也有一個模擬螢幕。"""
    name = '模擬鍵盤（沒有真的連線）'

    def __init__(self, kb=None, screen=None):
        self.kb = kb or SimKeyboard()
        self.screen = screen        # SimScreen：模擬「螢幕拔下來接到電腦」
        self.transport = None
        self.screen_transport = None

    def list_devices(self, vid=0, pid=0):
        out = [
            DeviceInfo('sim://keyboard-kbd', 0x1EA7, 0x0907, 0x01, 0x06, 0, 'SIM GK87 Pro', 'SIM', '', 9, 0, self.name),
            DeviceInfo('sim://keyboard-cfg', 0x1EA7, 0x0907, 0xFF00, 0x01, 1, 'SIM GK87 Pro', 'SIM', '', 65, 65,
                       self.name),
        ]
        import time as _t
        if self.screen is not None and _t.time() >= self.screen.offline_until:
            out.append(DeviceInfo('sim://screen', 0x1EA7, 0x005B, 0xFF00, 0x01, 0, 'SIM 彩屏', 'SIM', '', 65, 65,
                                  self.name))
        return [d for d in out if (not vid or d.vid == vid) and (not pid or d.pid == pid)]

    def open(self, info):
        if info.path == 'sim://screen' and self.screen is not None:
            self.screen_transport = SimScreenTransport(self.screen)
            return self.screen_transport
        if info.path != 'sim://keyboard-cfg':
            raise HidError(_t('模擬：這個介面打不開'))
        self.transport = SimTransport(self.kb)
        return self.transport
