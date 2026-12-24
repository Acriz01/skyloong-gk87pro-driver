"""鍵盤型號資料：按鍵位置、旋鈕位置、各層的預設功能。

每個型號一個檔案 resources/devices/<型號編號>.json：
  keys     每顆鍵一行：[名稱, 寫入時的位置編號, 燈的位置編號, 畫面 x, y, 寬, 高]
  layers   板載層 1～3 的預設功能；keys＝一般、fn＝按住 Fn 時，格式是 {位置編號: 功能數值}
位置編號和預設功能數值是鍵盤韌體與官方驅動使用的數值，要相容就必須一樣；畫面座標是照標準 87 鍵尺寸算的。
鍵盤連上時會回報型號編號（protocol.parse_model_id），程式用它找到對應的檔案。

同一個旋鈕位置在 keys 裡有 4 格：'Escape'（裝一般按鍵時）、'Escape Mute'（按下）、
'Escape -'（左轉）、'Escape +'（右轉）。Model 會把它們合併成一個 Knob。
"""
import copy
import json
import os

from . import protocol as P
from .i18n import _t

# resources 資料夾（在 gk87tool 的上一層）
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'resources')

# GK87 Pro 系列（官方驅動裡登記為「GK87 RGB」，FWID 0x9022251x / 0x8022251x）
# 要支援別的小呆蟲鍵盤：準備該型號的 resources/devices/<型號編號>.json，再加到這裡（沒有測試過，請自行小心）
SUPPORTED = {
    656802035: _t('GK87 Pro（韌體編號 0x90222510）'),
    656802036: _t('GK87 Pro（韌體編號 0x90222511）'),
    656802027: _t('GK87 Pro（韌體編號 0x80222510）'),
}
FWIDS = {656802035: 0x90222510, 656802036: 0x90222511, 656802027: 0x80222510}

# 各層的預設燈效（resources/effects.json 裡的名稱）；標準層是 Fn+- 循環切換的 5 個
DEFAULT_EFFECTS = {P.MODE_LAYER1: '彩虹波浪', P.MODE_LAYER2: '彩虹斜紋', P.MODE_LAYER3: '彩虹瀑布'}
DEFAULT_STANDARD_EFFECTS = ['彩虹波浪', '彩虹斜紋', '彩虹同步變色', '呼吸 藍色', '固定 白色']

_EFFECTS = None


def builtin_effects():
    """內建燈效（由 開發者用/tools/make_effects.py 產生），第一次用到時才讀檔。"""
    global _EFFECTS
    if _EFFECTS is None:
        with open(os.path.join(DATA_DIR, 'effects.json'), encoding='utf-8') as f:
            _EFFECTS = json.load(f)
    return _EFFECTS


def _effect_ref(name):
    e = next(x for x in builtin_effects() if x['Name'] == name)
    return {'GUID': e['GUID'], 'Name': e['Name']}

# 鍵盤圖上顯示的短名稱（按鍵名稱 → 畫面文字），沒列的直接顯示名稱
KEY_LABELS = {
    'Escape': 'Esc', 'Left Shift': 'Shift', 'Right Shift': 'Shift ', 'Left Control': 'Ctrl', 'Right Control': 'Ctrl ',
    'Left GUI': 'Win', 'Left Alt': 'Alt', 'Right Alt': 'Alt ', 'App': _t('選單'), 'Fn': 'Fn', 'Return': 'Enter',
    'Backspace': 'Backspace', 'Caps Lock': 'Caps', 'Tab': 'Tab', 'Space': 'Space', 'Left Space': _t('空白L'), 'Right Space': _t('空白R'),
    'Print Screen': 'PrtSc', 'Scroll Lock': 'ScrLk', 'Pause': 'Pause', 'Insert': 'Ins', 'Home': 'Home',
    'Page Up': 'PgUp', 'Delete': 'Del', 'End': 'End', 'Page Down': 'PgDn', 'Up Arrow': '↑', 'Down Arrow': '↓',
    'Left Arrow': '←', 'Right Arrow': '→', '|': '\\',
}

# 說明文字裡用的中文名稱
KEY_NAMES_ZH = {
    'Escape': _t('Esc 鍵'), 'Left Shift': _t('左 Shift'), 'Right Shift': _t('右 Shift'), 'Left Control': _t('左 Ctrl'),
    'Right Control': _t('右 Ctrl'), 'Left GUI': _t('左 Win'), 'Left Alt': _t('左 Alt'), 'Right Alt': _t('右 Alt'), 'App': _t('選單鍵'),
    'Fn': _t('Fn 鍵'), 'Return': _t('Enter 鍵'), 'Backspace': _t('Backspace 鍵'), 'Caps Lock': 'Caps Lock', 'Space': _t('空白鍵（中）'),
    'Left Space': _t('空白鍵（左段）'), 'Right Space': _t('空白鍵（右段）'), 'Print Screen': _t('PrtSc 位置'),
    'Scroll Lock': _t('ScrLk 位置'), 'Pause': _t('Pause 位置'), 'Up Arrow': _t('方向鍵 ↑'), 'Down Arrow': _t('方向鍵 ↓'),
    'Left Arrow': _t('方向鍵 ←'), 'Right Arrow': _t('方向鍵 →'), '|': _t('\\ 鍵'),
}

# Fn 層裡由韌體固定、不能改的按鍵（從官方預設設定推出，並對照說明書）
FN_RESERVED = {
    '`': _t('螢幕：短按切換「全螢幕圖片／狀態畫面」，長按開關螢幕'),
    '6': _t('長按 3 秒切到 Win 層（板載層 1）／標準層'),
    '7': _t('長按 3 秒切到 Mac 層（板載層 2）／標準層'),
    '9': _t('背光開／關'),
    '0': _t('燈效暫停／繼續'),
    '-': _t('切換燈效模式 1～5（這 5 個可以在「燈光 → 標準層」換成燈效庫裡的效果）'),
    '=': _t('切換燈效模式 6～8（內建的，不能改）'),
    'Up Arrow': _t('背光變亮'),
    'Down Arrow': _t('背光變暗'),
    'Left Arrow': _t('燈效變慢'),
    'Right Arrow': _t('燈效變快'),
    'Left Control': _t('設定休眠時間（按完後 F1～F10 會閃，代表 5～45 分鐘／不休眠）'),
    'Left GUI': _t('鎖定／解鎖 Win 鍵（玩遊戲時避免誤按）'),
    'App': _t('長按 3 秒進入／離開螢幕選單（選單裡可以調背光亮度、日期時間、主題）'),
    'Fn': _t('Fn 本身'),
}
# 雖然 Fn 層可以改，但韌體可能優先處理的按鍵（說明書的無線控制）
FN_FIRMWARE_FIRST = {
    '1': _t('藍牙裝置 1（長按配對、短按切換）'),
    '2': _t('藍牙裝置 2（長按配對、短按切換）'),
    '3': _t('2.4G 無線（長按配對、短按切換）'),
    '4': _t('電量顯示（短按看電量、長按開關電量燈）'),
    'Space': _t('無線模式下插著線時，快速切換有線／無線'),
}


class Key(object):
    """型號檔 keys 裡的一格。logic＝寫入按鍵表時的位置；loc＝燈效用的燈位置；x/y/w/h＝畫面座標。"""

    def __init__(self, raw):
        self.name, self.logic, self.loc, x, y, w, h = raw
        self.x, self.y, self.w, self.h = float(x), float(y), float(w), float(h)
        self.knob_of = None   # 屬於哪一個旋鈕位置
        self.knob_role = None  # 'key' 'press' 'left' 'right'

    @property
    def label(self):
        n = self.name
        for suffix in (' Mute', ' -', ' +'):
            if n.endswith(suffix):        # 旋鈕的按下／轉動：顯示所在位置的名稱
                n = n[:-len(suffix)]
                break
        return KEY_LABELS.get(n, n)

    @property
    def zh(self):
        return KEY_NAMES_ZH.get(self.name, self.name + _t(' 鍵') if len(self.name) <= 2 else self.name)


class Knob(object):
    """一個旋鈕位置的四格設定。沒有對應格子的角色是 None（例如有的韌體沒有「裝一般按鍵時」那一格）。"""

    def __init__(self, base):
        self.base = base           # 旋鈕位置的名稱，例如 'Escape'
        self.key = None            # 裝一般按鍵時
        self.press = None          # 旋鈕按下
        self.left = None           # 左轉
        self.right = None          # 右轉

    @property
    def label(self):
        return KEY_LABELS.get(self.base, self.base)

    def parts(self):
        """[(角色, Key)]，只列出存在的格子。"""
        return [(r, k) for r, k in (('key', self.key), ('press', self.press), ('left', self.left),
                                    ('right', self.right)) if k is not None]


KNOB_ROLE_TEXT = {'key': _t('裝一般按鍵時'), 'press': _t('旋鈕按下'), 'left': _t('旋鈕往左轉'), 'right': _t('旋鈕往右轉')}

# GK87 Pro 的硬體：6 個可裝旋鈕的位置（官方驅動資料裡每個位置有 4 格設定），螢幕模組裝在 Ins／Home／PgUp／Del／End／PgDn 那一塊
KNOB_BASES = ['Escape', 'F11', 'F12', 'Print Screen', 'Scroll Lock', 'Pause']
SCREEN_KEYS = ['Insert', 'Home', 'Page Up', 'Delete', 'End', 'Page Down']



def plain_key_values():
    """每顆實體鍵「本來的功能」：按鍵名稱 → 功能數值（例如 'F7' → F7 的一般按鍵）。
    「恢復成原本的鍵」和鍵盤測試（標準層）用。旋鈕的轉動沒有「本來的按鍵」，所以不在表裡。"""
    m = {'Escape': 0x29, 'F1': 0x3A, 'F2': 0x3B, 'F3': 0x3C, 'F4': 0x3D, 'F5': 0x3E, 'F6': 0x3F, 'F7': 0x40,
         'F8': 0x41, 'F9': 0x42, 'F10': 0x43, 'F11': 0x44, 'F12': 0x45, 'Print Screen': 0x46, 'Scroll Lock': 0x47,
         'Pause': 0x48, '`': 0x35, '1': 0x1E, '2': 0x1F, '3': 0x20, '4': 0x21, '5': 0x22, '6': 0x23, '7': 0x24,
         '8': 0x25, '9': 0x26, '0': 0x27, '-': 0x2D, '=': 0x2E, 'Backspace': 0x2A, 'Insert': 0x49, 'Home': 0x4A,
         'Page Up': 0x4B, 'Tab': 0x2B, '[': 0x2F, ']': 0x30, '|': 0x31, 'Delete': 0x4C, 'End': 0x4D,
         'Page Down': 0x4E, 'Caps Lock': 0x39, ';': 0x33, "'": 0x34, 'Return': 0x28, ',': 0x36, '.': 0x37,
         '/': 0x38, 'Up Arrow': 0x52, 'Left Arrow': 0x50, 'Down Arrow': 0x51, 'Right Arrow': 0x4F,
         'Space': 0x2C, 'Left Space': 0x2C, 'Right Space': 0x2C, 'App': 0x65}
    for i, ch in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZ'):
        m[ch] = 0x04 + i
    out = {k: 0x02000000 | (v << 8) for k, v in m.items()}
    for k, bit in (('Left Control', 0x01), ('Left Shift', 0x02), ('Left Alt', 0x04), ('Left GUI', 0x08),
                   ('Right Control', 0x10), ('Right Shift', 0x20), ('Right Alt', 0x40)):
        out[k] = 0x02000000 | bit
    return out

def hardware_text(knobs, screen):
    """首頁、旋鈕頁用：把「旋鈕裝在哪、螢幕有沒有裝」寫成一句話。"""
    if knobs is None:
        k = _t('旋鈕位置還沒設定（到「旋鈕」頁勾選）')
    elif not knobs:
        k = _t('沒有裝旋鈕')
    else:
        k = _t('旋鈕 %d 個：%s') % (len(knobs), _t('、').join(KEY_LABELS.get(b, b) for b in KNOB_BASES if b in knobs))
    return _t('%s；螢幕：%s') % (k, _t('有裝（在 Ins～PgDn 那一塊）') if screen else _t('沒裝（那一塊是 6 顆一般按鍵）'))


class Model(object):
    """一個鍵盤型號：讀 resources/devices/<model_id>.json。找不到檔案時丟 KeyError。"""

    def __init__(self, model_id):
        self.id = int(model_id)
        path = os.path.join(DATA_DIR, 'devices', '%d.json' % self.id)
        if not os.path.isfile(path):
            raise KeyError(model_id)
        with open(path, encoding='utf-8') as f:
            raw = json.load(f)
        self.layers = raw['layers']
        self.keys = [Key(r) for r in raw['keys']]
        self.by_logic = {}
        for k in self.keys:
            self.by_logic.setdefault(k.logic, k)
        self.knobs = []
        names = {k.name: k for k in self.keys}
        for k in self.keys:
            for suffix, role in ((' Mute', 'press'), (' -', 'left'), (' +', 'right')):
                if k.name.endswith(suffix):
                    base = k.name[:-len(suffix)]
                    kn = next((x for x in self.knobs if x.base == base), None)
                    if kn is None:
                        kn = Knob(base)
                        self.knobs.append(kn)
                        if base in names:
                            kn.key = names[base]
                            names[base].knob_of = kn
                            names[base].knob_role = 'key'
                    setattr(kn, role, k)
                    k.knob_of = kn
                    k.knob_role = role
        order = ['Escape', 'F11', 'F12', 'Print Screen', 'Scroll Lock', 'Pause']
        self.knobs.sort(key=lambda kn: order.index(kn.base) if kn.base in order else 99)
        xs = [k.x for k in self.keys] + [k.x + k.w for k in self.keys]
        ys = [k.y for k in self.keys] + [k.y + k.h for k in self.keys]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))
        self.name = SUPPORTED.get(self.id, _t('型號 %d') % self.id)

    def key_name(self, logic):
        """LogicCode → 中文按鍵名稱。"""
        k = self.by_logic.get(logic)
        return k.zh if k else _t('按鍵 #%d') % logic

    def default_profile(self, mode):
        """某一層的預設設定（每次都重新產生，回傳的 dict 可以放心修改）。按鍵功能和官方驅動的預設相同，燈效用內建的。"""
        p = {'GUID': '', 'Name': '', 'ModeIndex': mode, 'ModelID': self.id}
        if mode == P.MODE_STANDARD:
            p['DriverLE'] = [_effect_ref(n) for n in DEFAULT_STANDARD_EFFECTS]
            return p
        layer = self.layers[str(mode - P.MODE_LAYER1 + 1)]
        p['ModeLE'] = _effect_ref(DEFAULT_EFFECTS[mode])
        p['KeySet'] = [{'Index': int(i), 'DriverValue': v, 'KeyLE': {'GUID': '', 'Name': ''}}
                       for i, v in layer['keys'].items()]
        p['FnKeySet'] = [{'Index': int(i), 'DriverValue': v} for i, v in layer['fn'].items()]
        return p

    def light_rows(self):
        """每一排有燈的鍵：[(名稱, [燈的位置編號])]，塗固定顏色時「快速選擇」用。燈的編號每一排差 22。"""
        out = []
        for r, title in enumerate((_t('第一排'), _t('第二排'), _t('第三排'), _t('第四排'), _t('第五排'), _t('第六排'))):
            out.append((title, sorted({k.loc for k in self.keys if k.loc < 129 and k.loc // 22 == r})))
        return out

    def visible_keys(self):
        """畫鍵盤用：旋鈕的四個小格合併成一顆。"""
        out = []
        for k in self.keys:
            if k.knob_of is not None and k.knob_role != 'key':
                continue
            out.append(k)
        # 沒有一般按鍵條目的旋鈕位置（例如 656802036）也要畫出來
        for kn in self.knobs:
            if kn.key is None and kn.press is not None:
                out.append(kn.press)
        return out

    def fn_reserved(self, key):
        """這顆鍵在 Fn 層是不是韌體固定的功能；是的話回傳說明文字。"""
        return FN_RESERVED.get(key.name)

    def fn_firmware_first(self, key):
        return FN_FIRMWARE_FIRST.get(key.name)


def get_model(model_id):
    """取得型號資料；本程式沒有這個型號的資料時回傳 None。"""
    try:
        return Model(model_id)
    except KeyError:
        return None
