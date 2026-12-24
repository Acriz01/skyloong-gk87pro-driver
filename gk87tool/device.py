"""和鍵盤的連線：找裝置、送指令、等回應、寫入整層設定。

運作方式：
  - Session 開一條背景執行緒一直讀鍵盤送來的資料（_read_loop）。
  - request() 送一個封包，然後等第一個位元組相同的回應（一次只處理一個，用 _lock 排隊）。
  - 沒在等回應時收到的資料（例如使用者在鍵盤上按 Fn+6 切層）交給 _unsolicited() 處理，
    再透過 on_event 通知介面更新「鍵盤目前在哪一層」。

鍵盤一台電腦上會出現好幾個 USB 介面（打字用、多媒體鍵、設定用…），
只有「廠商自訂（用途頁 0xFF00）」那個介面能送設定，find_keyboards() 會把它排在最前面。
"""
import queue
import threading
import time

from . import protocol as P
from . import builder
from .hidio import HidError
from .i18n import _t

KEYBOARD_VID = 0x1EA7       # 小呆蟲（SKYLOONG）的 USB 廠商編號
KEYBOARD_PID = 0x0907       # GK87 Pro 鍵盤本體
# 螢幕拔下來單獨接電腦時也是同一個廠商編號，這裡只用來判斷「是不是只接了螢幕」
SCREEN_PIDS = {0x005B: _t('2.0 吋彩屏（320×240）'), 0x005A: _t('1.7 吋彩屏（160×128）')}


class DeviceError(Exception):
    """鍵盤相關的錯誤；訊息會直接顯示給使用者，所以要寫成白話。"""
    pass


class Session(object):
    """一個已開啟的鍵盤設定介面。"""

    def __init__(self, transport, info, log=None, on_event=None):
        self.t = transport
        self.info = info
        self.log = log or (lambda msg: None)
        self.on_event = on_event or (lambda kind, value: None)
        self._q = queue.Queue()
        self._stop = threading.Event()
        self._lock = threading.Lock()      # 一次只送一個指令
        self._state = threading.Lock()     # 保護 _waiting
        self._waiting = False
        self._reader = threading.Thread(target=self._read_loop, name='hid-reader', daemon=True)
        self._reader.start()
        self.probe_info = None
        self.matrix = None
        self.current_mode = None

    # ---------------------------------------------------------------- 底層
    def _read_loop(self):
        """背景執行緒：一直讀。正在等回應時放進佇列，否則當成鍵盤主動送來的資料處理。"""
        while not self._stop.is_set():
            try:
                d = self.t.read(100)
            except Exception as e:  # noqa
                if not self._stop.is_set():
                    self.log(_t('讀取中斷：%s') % e)
                    self.on_event('disconnected', str(e))
                break
            if d:
                d = bytes(d)
                with self._state:
                    waiting = self._waiting
                    if waiting:
                        self._q.put(d)
                if not waiting:
                    # 沒有在等回應時收到的資料（例如使用者按了 Fn+6）直接處理
                    try:
                        self._unsolicited(d)
                    except Exception:  # noqa
                        pass

    def close(self):
        """停止背景讀取並關閉 USB 裝置。重複呼叫沒關係。"""
        self._stop.set()
        if self._reader.is_alive() and threading.current_thread() is not self._reader:
            self._reader.join(0.6)
        try:
            self.t.close()
        except Exception:
            pass

    def _drain(self):
        """把佇列裡剩下的資料清掉（當成主動送來的資料處理），避免下一個 request 收到舊回應。"""
        while True:
            try:
                d = self._q.get_nowait()
            except queue.Empty:
                return
            self._unsolicited(d)

    def _unsolicited(self, d):
        """鍵盤主動送來的資料：切層通知要更新畫面，按鍵回報（0x15、0x18）直接忽略。"""
        if d[0] == P.CMD_CHANGE_MODE:
            self.current_mode = d[1]
            self.log(_t('鍵盤回報：目前在 %s') % P.MODE_NAMES.get(d[1], _t('模式 %d') % d[1]))
            self.on_event('mode', d[1])
        elif d[0] in (P.CMD_KEY_REPORT, 0x18):
            pass
        else:
            self.log(_t('收到未預期的資料：%s') % d[:8].hex(' '))

    def request(self, packet, timeout=5.0):
        """送一個封包並等待鍵盤回應（回應第一個位元組要和指令相同）。"""
        with self._lock:
            with self._state:
                self._waiting = True
            try:
                self._drain()
                self.t.write(packet)
                end = time.time() + timeout
                while True:
                    left = end - time.time()
                    if left <= 0:
                        raise DeviceError(_t('鍵盤沒有回應（%s）') % P.describe(packet))
                    try:
                        d = self._q.get(timeout=min(left, 0.2))
                    except queue.Empty:
                        if not self._reader.is_alive():      # 線被拔掉了，不用等到逾時
                            raise DeviceError(_t('鍵盤連線中斷了（拔線或切到無線？）'))
                        continue
                    if d[0] == packet[0]:
                        if packet[0] == P.CMD_CHANGE_MODE:
                            self.current_mode = d[1]
                        return d
                    self._unsolicited(d)
            finally:
                with self._state:
                    self._waiting = False
                self._drain()

    # ---------------------------------------------------------------- 高階
    def probe(self, timeout=1.0):
        """查韌體編號、版本、序號、型號（都是只讀，不會改鍵盤）。「只讀測試」用的就是這個。"""
        r = self.request(P.q_version(), timeout)
        fwid, fwver = P.parse_version(r)
        did = P.parse_device_id(self.request(P.q_device_id()))
        mid = P.parse_model_id(self.request(P.q_model_id()))
        self.probe_info = {'FWID': fwid, 'FWVersion': fwver, 'DeviceID': did, 'ModelID': mid}
        return self.probe_info

    def read_matrix(self):
        """查按鍵矩陣大小（GK87 Pro 是 16×8），組封包時要用來算每顆鍵的位置。"""
        cols, rows = P.parse_matrix(self.request(P.q_matrix()))
        self.matrix = (cols, rows)
        return self.matrix

    def change_mode(self, mode):
        """讓鍵盤切到某一層。驅動層（線上模式）本程式不支援。"""
        if mode not in (P.MODE_STANDARD, P.MODE_LAYER1, P.MODE_LAYER2, P.MODE_LAYER3):
            raise DeviceError(_t('不支援的層'))
        r = self.request(P.c_change_mode(mode))
        return r[1]

    def write_layer(self, profile, macro_lookup, le_lookup, progress=None, cancel=None):
        """寫入一整層。progress(目前, 總數, 說明)。

        封包怎麼組都在 builder.build_layer_packets()；這裡只負責依序送出、等每一包的回應。
        中途失敗的話，鍵盤上那一層可能只寫了一半，再完整寫一次就好。"""
        cols, rows = self.read_matrix()
        packets = builder.build_layer_packets(profile, cols, rows, macro_lookup, le_lookup)
        total = len(packets)
        for i, pk in enumerate(packets):
            if cancel is not None and cancel.is_set():
                raise DeviceError(_t('已取消（鍵盤上這一層可能只寫了一半，請重新寫入一次）'))
            r = self.request(pk)
            if pk[0] in (P.CMD_KEYS, P.CMD_FN_KEYS, P.CMD_MACRO, P.CMD_LIGHT_KEY, P.CMD_LIGHT_DATA,
                         P.CMD_MODE_LE, P.CMD_CLEAN) and r[1] != 1:
                self.log(_t('注意：鍵盤對「%s」回應 %d（官方驅動也不檢查這個值）') % (P.describe(pk), r[1]))
            if progress:
                progress(i + 1, total, P.describe(pk))
            if pk[0] != P.CMD_CHANGE_MODE:
                time.sleep(0.01)    # 官方每包之間等 10 毫秒
        return total


def find_keyboards(backend, log=None):
    """回傳 (可用的設定介面清單, 所有相關 HID 裝置清單)。"""
    log = log or (lambda m: None)
    try:
        allv = backend.list_devices(KEYBOARD_VID, 0)      # 0 = 這個廠商的所有產品
    except Exception as e:
        raise DeviceError(_t('列出 USB 裝置失敗：%s') % e)
    kb = [d for d in allv if d.pid == KEYBOARD_PID]
    kb.sort(key=lambda d: (0 if d.is_vendor() else 1, d.interface))   # 設定用的介面優先
    # is_protected()：Windows 不讓一般程式開啟的介面（鍵盤打字、滑鼠），試了也沒用
    return [d for d in kb if not d.is_protected()], allv


def open_keyboard(backend, log=None, on_event=None):
    """找到並開啟鍵盤的設定介面，回傳 Session。"""
    log = log or (lambda m: None)
    candidates, allv = find_keyboards(backend, log)
    for d in allv:
        log(_t('找到：') + d.describe())
    if not allv:
        raise DeviceError(_t('找不到小呆蟲的 USB 裝置。請確認：\n'
                          '1. 鍵盤用 USB 線直接接電腦（無線、藍牙模式不能設定）\n'
                          '2. 側邊撥動開關撥到有線（USB）位置'))
    if not candidates:
        scr = [d for d in allv if d.pid in SCREEN_PIDS]
        if scr and len(scr) == len(allv):
            raise DeviceError(_t('只找到螢幕模組，沒有找到鍵盤本體。請把鍵盤用 USB 線接上並切到有線模式。'))
        raise DeviceError(_t('找到鍵盤，但沒有可用的設定介面。請確認鍵盤在有線模式，必要時重新插拔 USB 線。'))
    errors = []
    # 一個一個試：打得開、而且查版本有回應的，才是真正的設定介面
    for d in candidates:
        try:
            t = backend.open(d)
        except HidError as e:
            errors.append(_t('%s：%s') % (d.describe(), e))
            continue
        s = Session(t, d, log, on_event)
        try:
            info = s.probe(timeout=1.0)
            log(_t('連線成功：%s') % d.describe())
            return s
        except (DeviceError, HidError) as e:
            errors.append(_t('%s：%s') % (d.describe(), e))
            s.close()
    raise DeviceError(_t('鍵盤的介面都沒有回應：\n') + '\n'.join(errors) +
                      _t('\n\n常見原因：官方驅動 GK6+ 還在背景執行（請在右下角系統匣按右鍵→退出），'
                      '或鍵盤不在有線模式。'))
