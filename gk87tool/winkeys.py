"""鍵盤測試用的按鍵接收。

兩種方式：
  1. Windows 的「低階鍵盤勾子」（WH_KEYBOARD_LL，KeyHook）：
     可以收到瀏覽器版測試收不到的鍵：Win、選單鍵、Print Screen、音量／播放這類多媒體鍵（旋鈕轉動就是送這些），
     還可以選擇「攔下」按鍵：測試時按 Win 不會跳出開始功能表、轉旋鈕不會真的改音量、Alt+F4 不會關掉視窗。
  2. 視窗自己的按鍵事件（tk_event_to_vk）：其他系統，或勾子裝不起來時用。收不到多媒體鍵。

安全與隱私：
  - 勾子只在「鍵盤測試」頁顯示時才裝，離開那一頁或關閉程式就拆掉。
  - 只處理「本程式的視窗在最前面」時的按鍵；切到別的視窗，按鍵完全不經過本程式的處理、也不會被攔下。
  - 收到的按鍵只用來更新測試畫面，不會存檔、不會寫進執行記錄。
  - 只攔「放開」有對應「攔下的按下」的鍵：在別的視窗就按住的鍵（例如用 Alt+Tab 切進來），放開一定會交還給 Windows，
    否則 Windows 會以為 Alt 一直按著。
  - Ctrl+Alt+Del 永遠攔不住（Windows 的設計），萬一有問題一定能跳出。
  - 本程式卡住時，Windows 會在逾時後自動略過這個勾子，不會讓整台電腦的鍵盤失靈。
"""
import atexit
import sys
from .i18n import _t

WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
LLKHF_EXTENDED, LLKHF_INJECTED = 0x01, 0x10
WH_KEYBOARD_LL = 13
GA_ROOT = 2

_ACTIVE = []          # 目前裝著的勾子（程式結束時保證拆掉）


def _cleanup():
    for h in list(_ACTIVE):
        try:
            h.stop()
        except Exception:  # noqa
            pass


atexit.register(_cleanup)


class KeyHook(object):
    """Windows 低階鍵盤勾子。

    on_event(vk, down, t, scan, injected)  每個按鍵事件呼叫一次。是在勾子裡直接呼叫的，一定要很快
                                         （只把事件放進佇列，畫面更新另外做）。
    block                                True 時，本程式在最前面的期間把按鍵攔下（不傳給 Windows 和其他程式）。
    """

    def __init__(self, root, on_event, block=True):
        self.root = root
        self.on_event = on_event
        self.block = block
        self._hook = None
        self._proc = None       # 一定要留著 callback 的參考，否則被回收後 Windows 呼叫它會讓程式當掉
        self._top = None
        self._blocked = set()   # 「按下」被攔下來的鍵，它的「放開」也要攔

    def decide(self, vk, down, sys_down):
        """這個事件要不要攔下。sys_down＝Windows 目前認為這顆鍵是按著的（攔下的按鍵不會改變這個狀態）。"""
        if down:
            if not self.block:
                return False
            if not sys_down:                # 全新的一次按下；sys_down 代表是「先前已經交給 Windows」的鍵在自動重複
                self._blocked.add(vk)
            return True
        if vk in self._blocked:
            self._blocked.discard(vk)
            return True
        return False                        # Windows 看過它的按下，就一定要讓它看到放開

    @staticmethod
    def available():
        return sys.platform == 'win32'

    def start(self):
        """裝上勾子。失敗時丟 OSError（呼叫的人改用視窗按鍵事件）。必須在主執行緒（tkinter 的執行緒）呼叫。"""
        if self._hook:
            return
        if not self.available():
            raise OSError(_t('只有 Windows 能用系統層級的按鍵接收'))
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        u32 = ctypes.WinDLL('user32', use_last_error=True)
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [('vkCode', wintypes.DWORD), ('scanCode', wintypes.DWORD), ('flags', wintypes.DWORD),
                        ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]

        u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        u32.SetWindowsHookExW.restype = wintypes.HHOOK
        u32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        u32.CallNextHookEx.restype = LRESULT
        u32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        u32.UnhookWindowsHookEx.restype = wintypes.BOOL
        u32.GetForegroundWindow.argtypes = []
        u32.GetForegroundWindow.restype = wintypes.HWND
        u32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u32.GetAncestor.restype = wintypes.HWND
        u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u32.GetAsyncKeyState.restype = ctypes.c_short
        k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k32.GetModuleHandleW.restype = wintypes.HMODULE
        self.u32 = u32
        self._P = ctypes.POINTER(KBDLLHOOKSTRUCT)
        # tkinter 的 winfo_id 是內層視窗，GetAncestor 取得真正的頂層視窗，用來判斷「本程式在最前面」
        self._top = u32.GetAncestor(wintypes.HWND(self.root.winfo_id()), GA_ROOT)
        if not self._top:
            raise OSError(_t('找不到本程式的視窗代碼'))

        def proc(code, wparam, lparam):
            try:
                if code == 0:
                    kb = self.ct.cast(lparam, self._P).contents
                    vk, scan, flags = kb.vkCode, kb.scanCode, kb.flags
                    if not self.is_front():
                        if wparam in (WM_KEYUP, WM_SYSKEYUP):
                            self._blocked.discard(vk)      # 只清掉自己的記號，不處理別的視窗的按鍵
                        return self.u32.CallNextHookEx(self._hook, code, wparam, lparam)
                    injected = bool(flags & LLKHF_INJECTED)
                    # 右 Alt 在某些輸入法會多送一個假的左 Ctrl（掃描碼 0x21D），略過
                    if not (vk == 0xA2 and scan == 0x21D):
                        down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                        self.on_event(vk, down, int(kb.time), scan, injected)
                        if not injected and self.decide(vk, down, bool(self.u32.GetAsyncKeyState(vk) & 0x8000)):
                            return 1              # 攔下：不傳給 Windows 和其他程式
            except Exception:  # noqa  勾子裡絕對不能讓錯誤跑出去
                pass
            return self.u32.CallNextHookEx(self._hook, code, wparam, lparam)

        self._proc = HOOKPROC(proc)
        h = u32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, k32.GetModuleHandleW(None), 0)
        if not h:
            err = ctypes.get_last_error()
            self._proc = None
            raise OSError(_t('裝不上系統層級的按鍵接收（錯誤碼 %d）') % err)
        self._hook = h
        _ACTIVE.append(self)

    def is_front(self):
        """本程式的視窗是不是在最前面。"""
        try:
            return self._top is not None and self.u32.GetForegroundWindow() == self._top
        except Exception:  # noqa
            return False

    def stop(self):
        """拆掉勾子（重複呼叫沒關係）。"""
        if self._hook:
            try:
                self.u32.UnhookWindowsHookEx(self._hook)
            finally:
                self._hook = None
        if self in _ACTIVE:
            _ACTIVE.remove(self)

    @property
    def running(self):
        return bool(self._hook)


# ------------------------------------------------------------------ 視窗按鍵事件（備用）
_KEYSYM_VK = {
    'Return': 0x0D, 'KP_Enter': 0x0D, 'Escape': 0x1B, 'BackSpace': 0x08, 'Tab': 0x09, 'ISO_Left_Tab': 0x09,
    'space': 0x20, 'minus': 0xBD, 'underscore': 0xBD, 'equal': 0xBB, 'plus': 0xBB, 'bracketleft': 0xDB,
    'braceleft': 0xDB, 'bracketright': 0xDD, 'braceright': 0xDD, 'backslash': 0xDC, 'bar': 0xDC,
    'semicolon': 0xBA, 'colon': 0xBA, 'apostrophe': 0xDE, 'quotedbl': 0xDE, 'quoteright': 0xDE,
    'grave': 0xC0, 'asciitilde': 0xC0, 'quoteleft': 0xC0, 'comma': 0xBC, 'less': 0xBC, 'period': 0xBE,
    'greater': 0xBE, 'slash': 0xBF, 'question': 0xBF, 'Caps_Lock': 0x14, 'Print': 0x2C, 'Scroll_Lock': 0x91,
    'Pause': 0x13, 'Insert': 0x2D, 'Home': 0x24, 'Prior': 0x21, 'Delete': 0x2E, 'End': 0x23, 'Next': 0x22,
    'Right': 0x27, 'Left': 0x25, 'Down': 0x28, 'Up': 0x26, 'Num_Lock': 0x90,
    'Shift_L': 0xA0, 'Shift_R': 0xA1, 'Control_L': 0xA2, 'Control_R': 0xA3, 'Alt_L': 0xA4, 'Alt_R': 0xA5,
    'Meta_L': 0xA4, 'Meta_R': 0xA5, 'ISO_Level3_Shift': 0xA5, 'Win_L': 0x5B, 'Win_R': 0x5C,
    'Super_L': 0x5B, 'Super_R': 0x5C, 'App': 0x5D, 'Menu': 0x5D,
    'exclam': 0x31, 'at': 0x32, 'numbersign': 0x33, 'dollar': 0x34, 'percent': 0x35, 'asciicircum': 0x36,
    'ampersand': 0x37, 'asterisk': 0x38, 'parenleft': 0x39, 'parenright': 0x30,
    'XF86AudioRaiseVolume': 0xAF, 'XF86AudioLowerVolume': 0xAE, 'XF86AudioMute': 0xAD,
    'XF86AudioPlay': 0xB3, 'XF86AudioStop': 0xB2, 'XF86AudioPrev': 0xB1, 'XF86AudioNext': 0xB0,
}
for _i in range(1, 25):
    _KEYSYM_VK['F%d' % _i] = 0x6F + _i


def tk_event_to_vk(event):
    """tkinter 的按鍵事件 → Windows 虛擬鍵碼（左右修飾鍵分開）。認不得回傳 None。"""
    ks = getattr(event, 'keysym', '') or ''
    if ks in _KEYSYM_VK:
        return _KEYSYM_VK[ks]
    if len(ks) == 1 and ks.isalnum() and ks.isascii():
        return ord(ks.upper())
    if sys.platform == 'win32':
        kc = getattr(event, 'keycode', 0) or 0
        if 0 < kc < 0x100 and kc not in (0x10, 0x11, 0x12):     # Windows 上 keycode 就是虛擬鍵碼
            return kc
    return None
