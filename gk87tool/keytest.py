"""鍵盤測試的核心：把電腦收到的按鍵事件，對應回 GK87 Pro 上的實體鍵，並統計測試結果。

這個檔案不碰畫面、也不碰 USB，可以單獨測試（開發者用/tests/test_keytest.py）。
畫面在 ui/keytest_page.py；Windows 上接收按鍵的方式在 winkeys.py。

為什麼要「對應回實體鍵」：電腦收到的是鍵盤「送出的功能」，不是哪一顆實體鍵。
例如 GK87 Pro 的 Win 層，F11 位置預設送出「音量減小」，旋鈕轉動也是送音量鍵。
所以要照這一層的設定（store 裡存的 KeySet／FnKeySet）反查：收到「音量減小」→ 是哪幾顆鍵會送這個。

判斷規則：
  - 長按時作業系統會自動重複送「按下」，這種不算新的按鍵（不算連擊）。
  - 鍵盤送組合鍵（例如旋鈕設成 Ctrl+=）時，修飾鍵和主鍵幾乎同時出現；
    修飾鍵在主鍵前 COMBO_MS 毫秒內才按下的，當成組合鍵帶出來的，不算按了實體的 Ctrl。
  - 一般層找不到、但 Fn 層找得到 → 代表是按住 Fn 時按的，同時也證明 Fn 鍵是好的。
  - 同一顆鍵兩次「按下」的間隔小於門檻（預設 50 毫秒）→ 標成「疑似連擊」（軸體或接觸不良的常見症狀）。
  - 電腦收不到的功能（背光、切換層、Fn 本身…）列為「不能在這裡測」。
"""
import collections
import time

from . import catalog as C
from . import models
from .i18n import _t

COMBO_MS = 25                # 修飾鍵在主鍵前這麼多毫秒內按下，視為組合鍵的一部分
DEFAULT_THRESHOLD = 50       # 疑似連擊的預設門檻（毫秒），和 zFrontier 的線上測試相同
THRESHOLD_RANGE = (10, 100)
APM_WINDOW = 60.0            # 每分鐘按鍵數：算最近 60 秒

# ------------------------------------------------------------------ 鍵碼對照
# HID 鍵碼（鍵盤送出的）→ Windows 虛擬鍵碼（作業系統給程式的）
HID_TO_VK = {}
for _i in range(26):
    HID_TO_VK[0x04 + _i] = 0x41 + _i            # A～Z
for _i in range(9):
    HID_TO_VK[0x1E + _i] = 0x31 + _i            # 1～9
HID_TO_VK.update({
    0x27: 0x30, 0x28: 0x0D, 0x29: 0x1B, 0x2A: 0x08, 0x2B: 0x09, 0x2C: 0x20, 0x2D: 0xBD, 0x2E: 0xBB,
    0x2F: 0xDB, 0x30: 0xDD, 0x31: 0xDC, 0x32: 0xDC, 0x33: 0xBA, 0x34: 0xDE, 0x35: 0xC0, 0x36: 0xBC,
    0x37: 0xBE, 0x38: 0xBF, 0x39: 0x14, 0x46: 0x2C, 0x47: 0x91, 0x48: 0x13, 0x49: 0x2D, 0x4A: 0x24,
    0x4B: 0x21, 0x4C: 0x2E, 0x4D: 0x23, 0x4E: 0x22, 0x4F: 0x27, 0x50: 0x25, 0x51: 0x28, 0x52: 0x26,
    0x53: 0x90, 0x54: 0x6F, 0x55: 0x6A, 0x56: 0x6D, 0x57: 0x6B, 0x58: 0x0D, 0x62: 0x60, 0x63: 0x6E,
    0x64: 0xE2, 0x65: 0x5D,
})
for _i in range(12):
    HID_TO_VK[0x3A + _i] = 0x70 + _i            # F1～F12
    HID_TO_VK[0x68 + _i] = 0x7C + _i            # F13～F24
for _i in range(9):
    HID_TO_VK[0x59 + _i] = 0x61 + _i            # 數字鍵盤 1～9

# 多媒體代碼（USB Consumer）→ Windows 虛擬鍵碼。沒列的（例如螢幕亮度）電腦收不到按鍵事件
CONSUMER_TO_VK = {
    0x00E9: 0xAF, 0x00EA: 0xAE, 0x00E2: 0xAD, 0x00CD: 0xB3, 0x00B7: 0xB2, 0x00B6: 0xB1, 0x00B5: 0xB0,
    0x0183: 0xB5, 0x018A: 0xB4, 0x0192: 0xB7, 0x0194: 0xB6, 0x0221: 0xAA, 0x0223: 0xAC, 0x0224: 0xA6,
    0x0225: 0xA7, 0x0227: 0xA8, 0x022A: 0xAB,
}

# 修飾鍵位元 → 左右分開的虛擬鍵碼
MOD_BIT_TO_VK = {0x01: 0xA2, 0x02: 0xA0, 0x04: 0xA4, 0x08: 0x5B, 0x10: 0xA3, 0x20: 0xA1, 0x40: 0xA5, 0x80: 0x5C}
MODIFIER_VKS = frozenset(MOD_BIT_TO_VK.values())

# 記錄裡顯示的名稱
VK_NAMES = {}
for _hid, _vk in HID_TO_VK.items():
    if _hid in C.HID_KEYS and _vk not in VK_NAMES:
        VK_NAMES[_vk] = C.HID_KEYS[_hid][1]
for _u, _vk in CONSUMER_TO_VK.items():
    VK_NAMES[_vk] = C.CONSUMER[_u][1]
VK_NAMES.update({0xA2: _t('左 Ctrl'), 0xA0: _t('左 Shift'), 0xA4: _t('左 Alt'), 0x5B: _t('左 Win'), 0xA3: _t('右 Ctrl'),
                 0xA1: _t('右 Shift'), 0xA5: _t('右 Alt'), 0x5C: _t('右 Win'), 0x5D: _t('選單鍵'), 0x0D: 'Enter'})


def vk_name(vk):
    return VK_NAMES.get(vk, _t('虛擬鍵碼 0x%02X') % vk)


def _bits(mods):
    return [b for b in (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80) if mods & b]


def signature(value):
    """按鍵功能數值 → (電腦會收到的虛擬鍵碼, 需要同時出現的修飾鍵)；電腦收不到的功能回傳 None。"""
    if value is None:
        return None
    v = value & 0xFFFFFFFF
    top = v >> 24
    if top == 0x02:
        key, mods = (v >> 8) & 0xFF, v & 0xFF
        if key == 0 and mods == 0:
            return None                                   # 停用
        vks = [MOD_BIT_TO_VK[b] for b in _bits(mods)]
        if key == 0:                                      # 只有修飾鍵（例如這顆鍵就是 Shift）
            return vks[-1], frozenset(vks[:-1])
        vk = HID_TO_VK.get(key)
        return (vk, frozenset(vks)) if vk is not None else None
    if top == 0x03:
        vk = CONSUMER_TO_VK.get(v & 0xFFFF)
        return (vk, frozenset()) if vk is not None else None
    if (v >> 16) == 0x0A0C:                               # 分離空白鍵「短按空白、長按修飾鍵」：輕按送空白
        return 0x20, frozenset()
    return None


def untestable_reason(value):
    """電腦收不到的功能，說明為什麼。"""
    if value is None:
        return _t('這一層沒有這顆鍵的設定')
    cat = C.describe(value).category
    return {
        'light': _t('背光／燈效控制是鍵盤自己處理的，電腦收不到；按了看背光有沒有變化'),
        'layer': _t('切換層是鍵盤自己處理的，電腦收不到；按了看鍵盤有沒有換層'),
        'macro': _t('巨集會送出一整串按鍵，這裡不判斷'),
        'mouse': _t('這顆鍵設成滑鼠按鍵，這一頁只收鍵盤的按鍵'),
        'disable': _t('這顆鍵設成「停用」，按了本來就沒反應'),
    }.get(cat, _t('這個功能（%s）電腦收不到對應的按鍵') % C.describe(value).name)


# ------------------------------------------------------------------ 測試項目
class Item(object):
    """一個要測的項目：一顆鍵，或旋鈕的「左轉／右轉／按下」其中之一。

    key    畫在鍵盤圖上的那一格（旋鈕的三個項目共用同一格）
    role   None＝一般鍵；'press'／'left'／'right'＝旋鈕；'fn'＝Fn 鍵
    sig    一般層會送出的 (虛擬鍵碼, 修飾鍵)；None＝電腦收不到
    fn_sig 按住 Fn 時會送出的
    """

    def __init__(self, key, role, label, value, fn_value):
        self.key = key
        self.role = role
        self.label = label
        self.value = value
        self.sig = signature(value)
        self.fn_sig = signature(fn_value)
        self.reason = '' if (self.sig or role == 'fn') else untestable_reason(value)
        self.count = 0              # 按了幾次
        self.fn_count = 0           # 其中幾次是按住 Fn 時
        self.last_t = None          # 上次按下的時間（毫秒）
        self.intervals = collections.deque(maxlen=12)
        self.min_interval = None
        self.chatter = 0            # 疑似連擊次數
        self.shared = False         # 和別的鍵送出一樣的東西（分不出是哪一顆）

    @property
    def testable(self):
        return self.role == 'fn' or self.sig is not None

    @property
    def tested(self):
        return self.count > 0


ROLE_TEXT = {'press': _t('按下'), 'left': _t('左轉'), 'right': _t('右轉')}


def build_items(model, values, fn_values, knobs=None, screen=True, plain=None):
    """依型號、這一層的設定、硬體設定，列出所有要測的項目。

    values／fn_values  {LogicCode: 功能數值}；標準層沒有設定時傳 None，改用 plain（每顆鍵本來的功能）
    knobs              裝了旋鈕的位置集合（None＝還沒設定，6 個都當作旋鈕）
    screen             螢幕有沒有裝（有裝時 Ins～PgDn 那 6 顆鍵不存在）
    """
    plain = plain or {}
    items = []

    def val(k):
        if values is None:
            return plain.get(k.name)
        v = values.get(k.logic)
        return v if v is not None else plain.get(k.name)

    def fval(k):
        return (fn_values or {}).get(k.logic)

    for k in model.visible_keys():
        if screen and k.name in models.SCREEN_KEYS:
            continue
        kn = k.knob_of
        if kn is not None:
            if knobs is None or kn.base in knobs:
                for role in ('left', 'right', 'press'):
                    part = getattr(kn, role)
                    if part is not None:
                        v = None if values is None else (values or {}).get(part.logic)
                        it = Item(k, role, _t('%s 旋鈕%s') % (kn.label, ROLE_TEXT[role]), v, fval(part))
                        if values is None:
                            it.reason = _t('標準層的旋鈕功能不明，轉轉看，下面的記錄會列出收到什麼')
                        items.append(it)
            else:
                cell = kn.key or kn.press
                items.append(Item(k, None, _t('%s 鍵') % kn.label, val(cell), fval(cell)))
            continue
        if k.name == 'Fn':
            items.append(Item(k, 'fn', _t('Fn 鍵'), None, None))
            continue
        items.append(Item(k, None, k.zh, val(k), fval(k)))
    return items


# ------------------------------------------------------------------ 測試器
class KeyTester(object):
    """餵按鍵事件進來（feed），它會記錄每個項目的測試結果。"""

    def __init__(self, items, threshold_ms=DEFAULT_THRESHOLD, clock=time.monotonic, repeat_sends_up=True):
        """repeat_sends_up：長按時系統會不會送「放開＋按下（時間相同）」。Linux 會；Windows 不會，要設 False：
        Windows 的事件時間大約 16 毫秒才跳一格，真的連擊也可能放開和按下時間相同，不能當成長按略過。"""
        self.repeat_sends_up = repeat_sends_up
        self.items = items
        self.threshold = threshold_ms
        self.clock = clock
        self._normal = collections.defaultdict(list)     # 虛擬鍵碼 → [項目]
        self._fn = collections.defaultdict(list)
        for it in items:
            if it.sig:
                self._normal[it.sig[0]].append(it)
            if it.fn_sig:
                self._fn[it.fn_sig[0]].append(it)
        self.fn_item = next((it for it in items if it.role == 'fn'), None)
        self.reset()

    def reset(self):
        """清空所有測試結果（「清空」按鈕）。"""
        for it in self.items:
            it.count = it.fn_count = it.chatter = 0
            it.last_t = it.min_interval = None
            it.intervals.clear()
            it.shared = False
        self.held = {}              # 按住中的虛擬鍵碼 → 按下時間
        self.lit = {}               # 虛擬鍵碼 → 它點亮的項目（放開時熄滅）
        self.pending_mod = {}       # 還沒確定是不是實體按下的修飾鍵：虛擬鍵碼 → (項目, 時間)
        self.synthetic = set()      # 確定是組合鍵帶出來的修飾鍵
        self.last_up = {}
        self.presses = collections.deque()
        self.max_held = 0
        self.total_presses = 0
        self.unknown = collections.OrderedDict()       # 對應不到任何鍵的按鍵：名稱 → 次數
        self.last_item = None

    # ---------------------------------------------------------- 事件
    def feed(self, vk, down, t, scan=0, injected=False):
        """收到一個按鍵事件。vk＝虛擬鍵碼（左右修飾鍵要分開），t＝事件時間（毫秒）。
        回傳一個 dict 說明這個事件（給畫面寫記錄用）。"""
        ev = {'vk': vk, 'name': vk_name(vk), 'down': down, 't': t, 'scan': scan, 'injected': injected,
              'kind': 'down' if down else 'up', 'items': [], 'via_fn': False, 'interval': None,
              'chatter': False, 'combo': False}
        if injected:
            ev['kind'] = 'ignored'          # 其他軟體送出的按鍵（不是鍵盤）
            return ev
        if down:
            if vk in self.held or (self.repeat_sends_up and self.last_up.get(vk) == t):
                # 長按的自動重複（Windows 會連續送「按下」；有的系統會送「放開＋按下」且時間相同）
                self.held.setdefault(vk, t)
                ev['kind'] = 'repeat'
                return ev
            self.held[vk] = t
            self.max_held = max(self.max_held, len(self.held))
            items, via_fn = self._match(vk, t)
            ev['items'], ev['via_fn'] = items, via_fn
            self.lit[vk] = items
            if not items:
                if vk not in MODIFIER_VKS:
                    n = ev['name']
                    self.unknown[n] = self.unknown.get(n, 0) + 1
                    self.total_presses += 1
                    self.presses.append(self.clock())
                return ev
            if vk in MODIFIER_VKS and not via_fn:
                # 修飾鍵先記著，放開時才確定是不是組合鍵帶出來的
                self.pending_mod[vk] = (items, t)
                return ev
            self._commit(items, t, via_fn, ev)
            return ev
        # 放開
        self.held.pop(vk, None)
        self.last_up[vk] = t
        ev['items'] = self.lit.pop(vk, [])
        pm = self.pending_mod.pop(vk, None)
        if vk in self.synthetic:
            self.synthetic.discard(vk)
            ev['combo'] = True
        elif pm is not None:
            self._commit(pm[0], pm[1], False, ev)
        return ev

    def release_all(self):
        """切到別的視窗時呼叫：之後的「放開」收不到了，先當作全部放開，否則那顆鍵下次按會被當成長按。"""
        had = bool(self.held)
        self.held.clear()
        self.lit.clear()
        self.pending_mod.clear()
        self.synthetic.clear()
        return had

    def _match(self, vk, t):
        """找出這個按鍵是哪幾個項目送的。回傳 ([項目], 是否按住 Fn)。"""
        others = {m: tt for m, tt in self.held.items() if m in MODIFIER_VKS and m != vk}
        recent = {m for m, tt in others.items() if 0 <= t - tt <= COMBO_MS}
        for table, via_fn in ((self._normal, False), (self._fn, True)):
            cands = table.get(vk) or []
            if not cands:
                continue
            sig = (lambda it: it.fn_sig) if via_fn else (lambda it: it.sig)
            # 先找「需要的修飾鍵都剛好一起按下」的（鍵盤送出的組合鍵），越具體越優先
            fit = [it for it in cands if sig(it)[1] and sig(it)[1] <= recent]
            if fit:
                best = max(len(sig(it)[1]) for it in fit)
                chosen = [it for it in fit if len(sig(it)[1]) == best]
                for m in sig(chosen[0])[1]:          # 這些修飾鍵是組合鍵帶出來的，不算按了實體鍵
                    self.synthetic.add(m)
                    self.pending_mod.pop(m, None)
                    self.lit[m] = []
            else:
                chosen = [it for it in cands if not sig(it)[1]]
                if not chosen:
                    chosen = [it for it in cands if sig(it)[1] <= set(others)]
            if chosen:
                if len(chosen) > 1:
                    for it in chosen:
                        it.shared = True
                return chosen, via_fn
        return [], False

    def _commit(self, items, t, via_fn, ev):
        """確定是一次實體按鍵：更新次數、間隔、連擊判斷。"""
        self.total_presses += 1
        self.presses.append(self.clock())
        for it in items:
            if it.last_t is not None:
                dt = t - it.last_t
                if dt >= 0:
                    it.intervals.append(dt)
                    it.min_interval = dt if it.min_interval is None else min(it.min_interval, dt)
                    if ev['interval'] is None:
                        ev['interval'] = dt
                    if dt < self.threshold:
                        it.chatter += 1
                        ev['chatter'] = True
            it.last_t = t
            it.count += 1
            if via_fn:
                it.fn_count += 1
        if via_fn and self.fn_item is not None:
            self.fn_item.count += 1
        self.last_item = items[0]

    # ---------------------------------------------------------- 統計
    def apm(self):
        """最近 60 秒按了幾下。"""
        now = self.clock()
        while self.presses and now - self.presses[0] > APM_WINDOW:
            self.presses.popleft()
        return len(self.presses)

    def testable_items(self):
        return [it for it in self.items if it.testable]

    def untested(self):
        return [it for it in self.items if it.testable and not it.tested]

    def untestable(self):
        return [it for it in self.items if not it.testable]

    def chatter_items(self):
        return [it for it in self.items if it.chatter]

    def held_items(self):
        out = []
        for items in self.lit.values():
            for it in items:
                if it not in out:
                    out.append(it)
        return out

    def held_names(self):
        return [vk_name(vk) for vk in self.held]
