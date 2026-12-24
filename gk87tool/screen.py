"""螢幕模組（彩屏）的 USB 通訊。

螢幕是一個獨立的 USB 裝置（VID 1EA7，PID 005B＝2.0 吋 320×240、005A＝1.7 吋 160×128），
要從鍵盤上拔下來、用它附的線接電腦才找得到。通訊格式照官方「SKYLOONG_320x240」工具拆解：

  封包： 02  長度高位  長度低位  指令  資料…  03  檢查碼
         長度 = 資料長度 + 1（含指令），檢查碼 = 長度高位 ^ 長度低位 ^ 指令 ^ 資料… ^ 03
  傳送時切成 64 位元組一份（最前面加 USB 報告編號 0，共 65 位元組），不足補 0。

本程式只會送官方工具也會送的這幾種指令：
  0x1A 查版本        0x1C 切換畫面（圖片／時鐘）   0x1E 12／24 小時制、對時
  0xA0 清空所有圖片  0xAA～0xAD 傳一個圖檔
官方工具裡「升級螢幕韌體」用的 0xF0～0xF3 一律不送（送錯可能讓螢幕無法開機）。

實機上確認過的行為（從使用者的執行記錄）：
  - 查版本回應的資料從第 4 個位元組開始是文字，例如 "SCM_V1.8_320x240"
  - 傳圖：開始(0xAA) → 每 250 位元組一包，0xAB／0xAC 交替 → 結束(0xAD，附總和) ，各步都有回應
  - 清空(0xA0)：先回應 A0 00 00，接著螢幕重新開機、USB 斷線一兩秒再出現，
    所以清空之後一定要重新連線（format_and_reconnect 已經處理）
  - 每傳一個檔就是多加一張，圖片畫面會輪流播放所有圖片

連線物件 ScreenSession 和鍵盤的 device.Session 是同樣的寫法：背景執行緒一直讀、request() 送出並等回應。
"""
import datetime
import queue
import threading
import time

from .hidio import HidError
from .i18n import _t

SCREEN_VID = 0x1EA7
SCREENS = {
    0x005B: {'name': _t('2.0 吋彩屏'), 'size': (320, 240)},
    0x005A: {'name': _t('1.7 吋彩屏'), 'size': (160, 128)},
}

# 指令代碼（全部來自官方螢幕工具）
CMD_VERSION = 0x1A
CMD_DISPLAY = 0x1C
CMD_TIME = 0x1E
CMD_FORMAT = 0xA0
CMD_UPLOAD_START = 0xAA
CMD_UPLOAD_DATA_A = 0xAB
CMD_UPLOAD_DATA_B = 0xAC
CMD_UPLOAD_END = 0xAD
# 安全白名單：build_frame() 只肯組這些指令
ALLOWED = {CMD_VERSION, CMD_DISPLAY, CMD_TIME, CMD_FORMAT, CMD_UPLOAD_START, CMD_UPLOAD_DATA_A,
           CMD_UPLOAD_DATA_B, CMD_UPLOAD_END}
FORBIDDEN_TEXT = _t('這個指令屬於升級螢幕韌體或不明用途，本程式不會送出')

TIME_12H = 0xC0             # 0x1E 指令只帶 1 個位元組時是設定 12／24 小時制
TIME_24H = 0xFF
FORMAT_MAGIC = 0xFC         # 清空指令固定帶這個值
UPLOAD_KIND = 0x02          # 官方工具固定送 2
CHUNK = 250                 # 官方每包最多 250 位元組
MAX_FILE = 0xE00000         # 官方上限：小於 14,680,064 位元組
REPORT = 64


class ScreenError(Exception):
    """螢幕相關的錯誤；訊息會直接顯示給使用者。"""
    pass


class ScreenCancelled(ScreenError):
    """使用者按了「取消傳送」（不是真的出錯）。"""
    pass


def build_frame(cmd, payload=b''):
    """組一個螢幕封包（格式見檔案開頭）。不在白名單裡的指令會丟 ValueError。"""
    cmd &= 0xFF
    if cmd not in ALLOWED:
        raise ValueError(_t('%s（0x%02X）') % (FORBIDDEN_TEXT, cmd))
    payload = bytes(payload)
    if len(payload) > 0xFFF:
        raise ValueError(_t('資料太長'))
    n = len(payload) + 1
    head = bytes([(n >> 8) & 0xFF, n & 0xFF, cmd]) + payload
    x = 0
    for b in head:
        x ^= b
    return bytes([0x02]) + head + bytes([0x03, x ^ 0x03])


def split_reports(frame):
    """把一個封包切成 64 位元組一份（最後一份補 0）。"""
    out = []
    for i in range(0, len(frame), REPORT):
        part = frame[i:i + REPORT]
        out.append(part + bytes(REPORT - len(part)))
    return out


def time_payload(now=None):
    """對時資料：年（2023 年為 0）、月、日、時、分、秒。官方工具就是這樣算的。"""
    now = now or datetime.datetime.now()
    return bytes([(now.year - 2023) & 0xFF, now.month, now.day, now.hour, now.minute, now.second])


def sum32(data):
    """傳檔結束時要附的檢查值：所有位元組加起來（取 32 位元）。"""
    return sum(data) & 0xFFFFFFFF


def check_file(data):
    """傳之前先檢查檔案（空的、太大）。清空螢幕之前也要先檢查，免得舊圖刪了、新圖卻傳不進去。"""
    if not data:
        raise ScreenError(_t('檔案是空的'))
    if len(data) >= MAX_FILE:
        raise ScreenError(_t('檔案太大（%.1f MB），螢幕上限約 14 MB') % (len(data) / 1048576.0))


class FrameParser(object):
    """把收到的位元組串拆回一個個封包。回傳 [(指令, 資料)]。"""

    def __init__(self):
        self.reset()

    def reset(self):
        self.state = 0
        self.buf = bytearray()
        self.need = 0

    def feed(self, data):
        """餵進收到的位元組（可以是任意長度、可以把一個封包切成好幾次餵），回傳拼好的完整封包。
        狀態：0 找開頭 02 → 1、2 讀長度 → 3 讀內容 → 4 等結尾 03 → 5 讀檢查碼並驗證"""
        out = []
        for b in bytes(data):
            st = self.state
            if st == 0:
                if b == 0x02:
                    self.buf = bytearray()
                    self.state = 1
            elif st == 1:
                self.buf.append(b)
                self.state = 2
            elif st == 2:
                self.buf.append(b)
                self.need = (self.buf[0] << 8) | self.buf[1]
                self.state = 3 if 0 < self.need <= 0x1000 else 0
            elif st == 3:
                self.buf.append(b)
                if len(self.buf) - 2 >= self.need:
                    self.state = 4
            elif st == 4:
                self.state = 5 if b == 0x03 else 0
            elif st == 5:
                self.state = 0
                x = 0
                for v in self.buf:
                    x ^= v
                # 官方工具收資料時不把 03 算進檢查碼、送資料時有算；兩種都接受
                if b == x or b == (x ^ 0x03):
                    body = bytes(self.buf[2:])
                    out.append((body[0], body[1:]))
        return out


class ScreenSession(object):
    """一個已開啟的螢幕連線。"""

    # 等回應的時間（秒），和官方工具一樣
    VERSION_TIMEOUT = 1.0
    START_TIMEOUT = 4.0
    DATA_TIMEOUT = 2.0
    END_TIMEOUT = 4.0
    RETRIES = 3

    def __init__(self, transport, info, log=None):
        self.t = transport
        self.info = info
        self.log = log or (lambda m: None)
        self.size = SCREENS.get(info.pid, {}).get('size', (320, 240))
        self.name = SCREENS.get(info.pid, {}).get('name', _t('彩屏'))
        self._q = queue.Queue()
        self._parser = FrameParser()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._reader = threading.Thread(target=self._read_loop, name='screen-reader', daemon=True)
        self._reader.start()
        self.version = None
        self.display_state = 0
        self.backend = None

    # ---------------------------------------------------------------- 底層
    def _read_loop(self):
        """背景執行緒：一直讀，拼成封包後放進佇列。讀取出錯（螢幕斷線）就結束，alive 會變成 False。"""
        while not self._stop.is_set():
            try:
                d = self.t.read(100)
            except Exception as e:  # noqa
                if not self._stop.is_set():
                    self.log(_t('螢幕讀取中斷：%s') % e)
                break
            if d:
                for fr in self._parser.feed(d):
                    self._q.put(fr)

    @property
    def alive(self):
        """連線還活著嗎？（螢幕重新開機、線被拔掉時，讀取會中斷）"""
        return self._reader.is_alive() and not self._stop.is_set()

    def wait_frame(self, cmds, timeout):
        """不送東西，只等螢幕送來指定的回應。"""
        end = time.time() + timeout
        while time.time() < end:
            try:
                c, p = self._q.get(timeout=0.2)
            except queue.Empty:
                if not self.alive:
                    return None
                continue
            if c in cmds:
                return c, p
            self.log(_t('螢幕送來（略過）：指令 0x%02X %s') % (c, p[:16].hex(' ')))
        return None

    def close(self):
        self._stop.set()
        if self._reader.is_alive() and threading.current_thread() is not self._reader:
            self._reader.join(0.6)
        try:
            self.t.close()
        except Exception:  # noqa
            pass

    def _drain(self):
        got = []
        while True:
            try:
                got.append(self._q.get_nowait())
            except queue.Empty:
                return got

    def send(self, cmd, payload=b''):
        """只送出、不等回應（對時、切換畫面這類螢幕不回應的指令）。"""
        frame = build_frame(cmd, payload)
        for rep in split_reports(frame):
            self.t.write(rep)

    def request(self, cmd, payload=b'', timeout=1.0, expect=None):
        """送出並等回應；expect = 可接受的回應指令（預設和送出的一樣）。逾時回傳 None。"""
        expect = expect or (cmd,)
        with self._lock:
            for c, p in self._drain():
                self.log(_t('螢幕送來：指令 0x%02X %s') % (c, p[:16].hex(' ')))
            self.send(cmd, payload)
            end = time.time() + timeout
            while True:
                left = end - time.time()
                if left <= 0:
                    return None
                try:
                    c, p = self._q.get(timeout=min(left, 0.2))
                except queue.Empty:
                    continue
                if c in expect:
                    return c, p
                self.log(_t('螢幕送來（略過）：指令 0x%02X %s') % (c, p[:16].hex(' ')))

    # ---------------------------------------------------------------- 功能
    def read_version(self):
        """查版本（只讀的安全指令），連線時用來確認這個介面真的是螢幕。"""
        r = self.request(CMD_VERSION, bytes([CMD_VERSION]), timeout=self.VERSION_TIMEOUT)
        if r is None:
            raise ScreenError(_t('螢幕沒有回應查版本'))
        p = r[1]
        text = bytes(p[4:]).split(b'\x00')[0].decode('ascii', 'replace').strip()
        self.version = text or p.hex(' ')
        self.log(_t('螢幕版本：%s（原始資料 %s）') % (self.version, p.hex(' ')))
        return self.version

    def sync_time(self, hour24=None, now=None):
        """對時。hour24=True/False 會先設定 24／12 小時制（和官方按鈕一樣），None 則只對時。"""
        with self._lock:
            if hour24 is not None:
                self.send(CMD_TIME, bytes([TIME_24H if hour24 else TIME_12H]))
                time.sleep(0.05)
            self.send(CMD_TIME, time_payload(now))
        time.sleep(0.1)
        for c, p in self._drain():
            self.log(_t('螢幕送來：指令 0x%02X %s') % (c, p[:16].hex(' ')))

    def toggle_display(self):
        """和官方「顯示切換」按鈕一樣：輪流送 1、0。"""
        self.display_state = 0 if self.display_state else 1
        with self._lock:
            self.send(CMD_DISPLAY, bytes([self.display_state]))
        return self.display_state

    def format_all(self):
        """清空螢幕裡的圖片（官方「格式化」）。"""
        with self._lock:
            self.send(CMD_FORMAT, bytes([FORMAT_MAGIC]))
        self.display_state = 0
        time.sleep(0.2)

    def upload(self, data, progress=None, cancel=None):
        """傳一個圖檔（JPG 或 GIF）。progress(已傳, 總數)。成功回傳 True，失敗丟 ScreenError。"""
        data = bytes(data)
        check_file(data)
        n = len(data)
        # 1. 開始：類型 2、檔案大小（3 個位元組，小端序）
        r = self.request(CMD_UPLOAD_START, bytes([UPLOAD_KIND, n & 0xFF, (n >> 8) & 0xFF, (n >> 16) & 0xFF]),
                         timeout=self.START_TIMEOUT)
        if r is None:
            raise ScreenError(_t('螢幕沒有回應「開始傳檔」'))
        self.log(_t('螢幕回應開始傳檔：%s') % r[1].hex(' '))
        if len(r[1]) > 1 and r[1][1] != 0:
            raise ScreenError(_t('螢幕拒絕接收（代碼 %d），可能是空間不夠，試試先清空圖片') % r[1][1])
        # 2. 資料：每包 250 位元組；螢幕回應哪個指令，下一包就換另一個（0xAB、0xAC 交替），
        #    沒回應就用同一個指令重送同一包（螢幕靠指令有沒有換來分辨是不是重送）
        pos = 0
        toggle = 0
        fails = 0
        while pos < n:
            if cancel is not None and cancel.is_set():
                raise ScreenCancelled(_t('已取消（螢幕裡這張圖可能不完整，重傳一次或清空即可）'))
            chunk = data[pos:pos + CHUNK]
            cmd = CMD_UPLOAD_DATA_B if toggle else CMD_UPLOAD_DATA_A
            r = self.request(cmd, chunk, timeout=self.DATA_TIMEOUT, expect=(CMD_UPLOAD_DATA_A, CMD_UPLOAD_DATA_B))
            if r is None:
                fails += 1
                self.log(_t('螢幕沒有回應第 %d 位元組的資料，重送（第 %d 次）') % (pos, fails))
                if fails >= self.RETRIES:
                    raise ScreenError(_t('傳到一半螢幕沒有回應（已重試 %d 次）') % self.RETRIES)
                continue
            fails = 0
            pos += len(chunk)
            toggle = 1 if r[0] == CMD_UPLOAD_DATA_A else 0
            if progress:
                progress(pos, n)
        # 3. 結束：附上總和，螢幕回應 0 代表檔案完整
        s = sum32(data)
        r = self.request(CMD_UPLOAD_END, bytes([s & 0xFF, (s >> 8) & 0xFF, (s >> 16) & 0xFF, (s >> 24) & 0xFF]),
                         timeout=self.END_TIMEOUT)
        if r is None:
            raise ScreenError(_t('螢幕沒有回應「傳檔結束」'))
        self.log(_t('螢幕回應傳檔結束：%s') % r[1].hex(' '))
        code = r[1][1] if len(r[1]) > 1 else 0
        if code != 0:
            raise ScreenError(_t('螢幕回報檔案檢查失敗（代碼 %d），請重傳') % code)
        return True


def find_screens(backend):
    """回傳可以開啟的螢幕介面清單。"""
    try:
        devs = backend.list_devices(SCREEN_VID, 0)
    except Exception as e:  # noqa
        raise ScreenError(_t('列出 USB 裝置失敗：%s') % e)
    out = [d for d in devs if d.pid in SCREENS and not d.is_protected()]
    # 官方工具只用「輸入、輸出報告都是 65 位元組」的介面；知道長度時優先用它
    out.sort(key=lambda d: (0 if (d.in_len, d.out_len) == (65, 65) else 1, 0 if d.is_vendor() else 1))
    return out


def reopen_screen(backend, log=None, timeout=60.0, first_wait=2.0, cancel=None):
    """螢幕重新開機後，等它重新出現在 USB 上再連線。"""
    log = log or (lambda m: None)
    time.sleep(first_wait)
    end = time.time() + timeout
    last = None
    while time.time() < end:
        if cancel is not None and cancel.is_set():
            break
        try:
            return open_screen(backend, log)
        except ScreenError as e:
            last = e
        time.sleep(1.0)
    raise ScreenError(_t('螢幕重新開機後 %d 秒內沒有重新連上。請把螢幕的線拔掉再插回去，'
                      '按「尋找並連線螢幕」，再按「加進輪播」傳一次（舊圖片已經清掉了）。%s')
                      % (timeout, _t('\n（最後的錯誤：%s）') % last if last else ''))


def ensure_alive(session, log=None):
    """連線斷了（例如螢幕剛重新開機）就自動重新連線，回傳可以用的連線。"""
    if session.alive:
        return session
    log = log or session.log
    log(_t('螢幕連線中斷了，自動重新連線'))
    session.close()
    return reopen_screen(session.backend, log, timeout=15.0, first_wait=0.5)


def format_and_reconnect(session, cancel=None):
    """清空所有圖片。實測：真的螢幕收到「清空」後會回應，接著重新開機（USB 斷線再出現），
    所以要等它重新出現再連線。回傳可以繼續用的連線（可能是新的）。"""
    s = ensure_alive(session)
    log = s.log
    with s._lock:
        s.send(CMD_FORMAT, bytes([FORMAT_MAGIC]))
    s.display_state = 0
    ack = s.wait_frame((CMD_FORMAT,), 20.0)
    log(_t('螢幕回應清空：%s') % (ack[1].hex(' ') if ack else _t('（沒有回應）')))
    t0 = time.time()
    while time.time() - t0 < 6.0 and s.alive:      # 看它會不會重新開機
        time.sleep(0.2)
    if s.alive and s.request(CMD_VERSION, bytes([CMD_VERSION]), timeout=1.0) is not None:
        log(_t('螢幕清空後沒有重新開機，直接傳'))
    else:
        log(_t('螢幕清空後重新開機了，等它重新連上'))
        s.close()
        s = reopen_screen(s.backend, log, cancel=cancel)
    return s


def replace_all(session, data, progress=None, cancel=None):
    """先清空所有圖片，再只傳這一個檔案（圖片畫面就會一直顯示它，不會輪播）。回傳最後使用的連線。"""
    check_file(data)                     # 檔案有問題就先停，不要動到螢幕裡的舊圖片
    s = format_and_reconnect(session, cancel=cancel)
    return _upload_on(s, data, progress, cancel)


def upload_one(session, data, progress=None, cancel=None):
    """多加一張圖（連線斷了會先自動重連）。回傳最後使用的連線。"""
    check_file(data)
    return _upload_on(ensure_alive(session), data, progress, cancel)


def _upload_on(s, data, progress, cancel):
    """傳檔；失敗時把目前的連線掛在例外的 .session 上，介面才能接手繼續用（不用重新連線就能再傳一次）。"""
    try:
        s.upload(data, progress=progress, cancel=cancel)
    except Exception as e:
        e.session = s
        raise
    return s


def open_screen(backend, log=None):
    """找到並連上螢幕（找不到或沒回應時丟 ScreenError，訊息會說明要怎麼做）。"""
    log = log or (lambda m: None)
    cands = find_screens(backend)
    if not cands:
        raise ScreenError(_t('找不到螢幕。螢幕要從鍵盤上拔下來，用它附的線單獨接到電腦（裝在鍵盤上時電腦看不到它）。'))
    errors = []
    for d in cands:
        try:
            t = backend.open(d)
        except HidError as e:
            errors.append(_t('%s：%s') % (d.describe(), e))
            continue
        s = ScreenSession(t, d, log)
        s.backend = backend
        try:
            s.read_version()
            log(_t('螢幕連線成功：%s') % d.describe())
            return s
        except ScreenError as e:
            errors.append(_t('%s：%s') % (d.describe(), e))
            s.close()
    raise ScreenError(_t('找到螢幕，但沒有回應：\n') + '\n'.join(errors) +
                      _t('\n\n常見原因：官方螢幕工具還開著（請先關掉），或線沒插好。'))
