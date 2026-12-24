"""按鍵功能目錄：每個功能的代碼、名稱、白話說明。

代碼格式（官方 DriverValue，32 位元）：
  0x02 00 KK MM  一般按鍵：KK = HID 鍵碼，MM = 修飾鍵（1=左Ctrl 2=左Shift 4=左Alt 8=左Win，
                 0x10/0x20/0x40/0x80 = 右邊的 Ctrl/Shift/Alt/Win）。KK=0、MM=0 代表停用
  0x03 00 UUUU   多媒體 / 系統鍵（USB Consumer 代碼）
  0x01 01 00 BB  滑鼠按鍵（BB：1 左鍵 2 右鍵 4 中鍵 8 後退 16 前進）
  0x09 TT 00 VV  背光控制
  0x0A 01 00 01  巨集（實際寫入時第一個位元組換成巨集編號）
  0x0A 07 00 0N  切換到板載層（2=層1 3=層2 4=層3）
  0x0A 0C 00 MM  分離空白鍵：短按空白、長按修飾鍵 MM

想加新的功能到「功能清單」：
  - 新的快捷鍵：加到下面的 SHORTCUTS（用 make_combo 的算法算出數值，例如 Ctrl+C = 0x02000601）
  - 新的多媒體鍵：加到 CONSUMER（代碼查 USB HID Usage Tables 的 Consumer Page）
  標成 False 的是官方清單沒有、但同一類代碼的功能，介面上會寫「實驗」。
"""

from .i18n import _t

MOD_BITS = [
    (0x01, _t('左Ctrl')), (0x02, _t('左Shift')), (0x04, _t('左Alt')), (0x08, _t('左Win')),
    (0x10, _t('右Ctrl')), (0x20, _t('右Shift')), (0x40, _t('右Alt')), (0x80, _t('右Win')),
]
MOD_SHORT = {0x01: 'Ctrl', 0x02: 'Shift', 0x04: 'Alt', 0x08: 'Win', 0x10: _t('右Ctrl'), 0x20: _t('右Shift'),
             0x40: _t('右Alt'), 0x80: _t('右Win')}

DISABLED = 0x02000000      # 一般按鍵、鍵碼 0、沒有修飾鍵 → 按了沒反應
MACRO = 0x0A010001         # 執行巨集（要搭配 Task 欄位指定是哪個巨集）

# HID 鍵碼 → (按鍵上的短名稱, 白話名稱)
HID_KEYS = {}


def _k(code, short, full=None):
    """登記一個 HID 鍵碼。short 顯示在鍵盤圖的按鍵上，full 顯示在說明裡。"""
    HID_KEYS[code] = (short, full or short)


for _i, _c in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZ'):
    _k(0x04 + _i, _c, _t('字母 ') + _c)
for _i, _c in enumerate('1234567890'):
    _k(0x1E + _i, _c, _t('數字 ') + _c)
_k(0x28, 'Enter', _t('Enter（換行／確定）'))
_k(0x29, 'Esc', _t('Esc（取消／跳出）'))
_k(0x2A, 'Backspace', _t('Backspace（往前刪除）'))
_k(0x2B, 'Tab', 'Tab')
_k(0x2C, 'Space', _t('空白鍵'))
_k(0x2D, '-', _t('減號 -'))
_k(0x2E, '=', _t('等號 ='))
_k(0x2F, '[', _t('左中括號 ['))
_k(0x30, ']', _t('右中括號 ]'))
_k(0x31, '\\', _t('反斜線 \\'))
_k(0x32, '#~', _t('歐規 # 鍵'))
_k(0x33, ';', _t('分號 ;'))
_k(0x34, "'", _t("單引號 '"))
_k(0x35, '`', _t('反引號 `（~ 鍵）'))
_k(0x36, ',', _t('逗號 ,'))
_k(0x37, '.', _t('句號 .'))
_k(0x38, '/', _t('斜線 /'))
_k(0x39, 'Caps', _t('Caps Lock（大寫鎖定）'))
for _i in range(12):
    _k(0x3A + _i, 'F%d' % (_i + 1))
_k(0x46, 'PrtSc', _t('Print Screen（截圖）'))
_k(0x47, 'ScrLk', 'Scroll Lock')
_k(0x48, 'Pause', 'Pause / Break')
_k(0x49, 'Ins', _t('Insert（插入／覆寫切換）'))
_k(0x4A, 'Home', _t('Home（行首）'))
_k(0x4B, 'PgUp', _t('Page Up（上一頁）'))
_k(0x4C, 'Del', _t('Delete（往後刪除）'))
_k(0x4D, 'End', _t('End（行尾）'))
_k(0x4E, 'PgDn', _t('Page Down（下一頁）'))
_k(0x4F, '→', _t('方向鍵 →'))
_k(0x50, '←', _t('方向鍵 ←'))
_k(0x51, '↓', _t('方向鍵 ↓'))
_k(0x52, '↑', _t('方向鍵 ↑'))
_k(0x53, 'NumLk', _t('Num Lock（數字鍵盤鎖定）'))
_k(0x54, 'Num/', _t('數字鍵盤 /'))
_k(0x55, 'Num*', _t('數字鍵盤 *'))
_k(0x56, 'Num-', _t('數字鍵盤 -'))
_k(0x57, 'Num+', _t('數字鍵盤 +'))
_k(0x58, 'NumEnt', _t('數字鍵盤 Enter'))
for _i in range(9):
    _k(0x59 + _i, 'Num%d' % (_i + 1), _t('數字鍵盤 %d') % (_i + 1))
_k(0x62, 'Num0', _t('數字鍵盤 0'))
_k(0x63, 'Num.', _t('數字鍵盤 .'))
_k(0x64, '\\|', _t('歐規 \\| 鍵（ISO 第 102 鍵）'))
_k(0x65, _t('選單'), _t('選單鍵（等於滑鼠右鍵選單）'))
_k(0x67, 'Num=', _t('數字鍵盤 =（Mac）'))
for _i in range(12):
    _k(0x68 + _i, 'F%d' % (_i + 13), _t('F%d（很少軟體用，適合當自訂快捷鍵）') % (_i + 13))
_k(0x85, 'Num,', _t('數字鍵盤逗號（巴西鍵盤的 .）'))
_k(0x87, 'Ro', _t('日文 ろ 鍵'))
_k(0x88, 'かな', _t('日文 片假名／平假名切換'))
_k(0x89, '¥', _t('日文 ¥ 鍵'))
_k(0x8A, _t('変換'), _t('日文 変換'))
_k(0x8B, _t('無変換'), _t('日文 無変換'))
_k(0x90, '한/영', _t('韓文 韓／英切換'))
_k(0x91, _t('漢字'), _t('韓文 漢字鍵'))
_k(0x9C, 'Clear', _t('Clear 鍵'))

# 只有修飾鍵、沒有一般鍵的組合（例如把某顆鍵改成 Ctrl）
MODIFIER_ONLY = {0x01: ('Ctrl', _t('左 Ctrl')), 0x02: ('Shift', _t('左 Shift')), 0x04: ('Alt', _t('左 Alt')),
                 0x08: ('Win', _t('左 Win（Mac 的 Command）')), 0x10: ('R-Ctrl', _t('右 Ctrl')),
                 0x20: ('R-Shift', _t('右 Shift')), 0x40: ('R-Alt', _t('右 Alt')), 0x80: ('R-Win', _t('右 Win'))}

# 多媒體／系統鍵（0x0300xxxx）：(短名, 名稱, 說明, 是否官方清單)
CONSUMER = {
    0x00CD: ('▶‖', _t('播放／暫停'), _t('控制正在播放的音樂或影片'), True),
    0x00B7: ('■', _t('停止播放'), _t('停止音樂或影片'), True),
    0x00B6: ('⏮', _t('上一首'), _t('跳到上一首／上一段'), True),
    0x00B5: ('⏭', _t('下一首'), _t('跳到下一首／下一段'), True),
    0x00E9: (_t('音量+'), _t('音量加大'), _t('調高電腦音量'), True),
    0x00EA: (_t('音量-'), _t('音量減小'), _t('調低電腦音量'), True),
    0x00E2: (_t('靜音'), _t('靜音'), _t('切換電腦靜音'), True),
    0x0183: (_t('播放器'), _t('開啟媒體播放器'), _t('打開系統預設的媒體播放器'), True),
    0x00CC: (_t('退出'), _t('退出光碟'), _t('Mac 的退出鍵'), True),
    0x0224: (_t('←網頁'), _t('瀏覽器上一頁'), _t('和瀏覽器的「上一頁」按鈕一樣'), True),
    0x0225: (_t('網頁→'), _t('瀏覽器下一頁'), _t('和瀏覽器的「下一頁」按鈕一樣'), True),
    0x0227: (_t('重新整理'), _t('瀏覽器重新整理'), _t('重新載入目前網頁'), True),
    0x022A: (_t('我的最愛'), _t('瀏覽器我的最愛'), _t('開啟書籤／我的最愛'), True),
    0x0223: (_t('首頁'), _t('瀏覽器首頁'), _t('開啟瀏覽器首頁'), True),
    0x018A: (_t('郵件'), _t('開啟郵件程式'), _t('打開系統預設的電子郵件程式'), True),
    0x0194: (_t('電腦'), _t('開啟「本機」'), _t('打開檔案總管的「本機」'), True),
    0x0192: (_t('計算機'), _t('開啟計算機'), _t('打開小算盤／計算機'), True),
    0x006F: (_t('亮度+'), _t('螢幕亮度加（實驗）'), _t('筆電或支援的螢幕會調亮。官方清單沒有，但屬於同一類代碼，多數情況可用'), False),
    0x0070: (_t('亮度-'), _t('螢幕亮度減（實驗）'), _t('筆電或支援的螢幕會調暗。官方清單沒有，多數情況可用'), False),
    0x0221: (_t('搜尋'), _t('系統搜尋（實驗）'), _t('開啟系統搜尋。官方清單沒有，多數情況可用'), False),
    0x00B3: (_t('快轉'), _t('快轉（實驗）'), _t('部分播放器支援。官方清單沒有'), False),
    0x00B4: (_t('倒轉'), _t('倒轉（實驗）'), _t('部分播放器支援。官方清單沒有'), False),
}

# 滑鼠按鍵（0x0101 00 BB），(短名, 名稱, 說明)
MOUSE = {
    0x01: (_t('左鍵'), _t('滑鼠左鍵'), _t('和按滑鼠左鍵一樣')),
    0x02: (_t('右鍵'), _t('滑鼠右鍵'), _t('和按滑鼠右鍵一樣')),
    0x04: (_t('中鍵'), _t('滑鼠中鍵（滾輪按下）'), _t('和按下滑鼠滾輪一樣，瀏覽器裡可用來開新分頁')),
    0x08: (_t('滑鼠後退'), _t('滑鼠側鍵：後退'), _t('和滑鼠側邊的「上一頁」鍵一樣')),
    0x10: (_t('滑鼠前進'), _t('滑鼠側鍵：前進'), _t('和滑鼠側邊的「下一頁」鍵一樣')),
}

# 背光控制（0x09…），和鍵盤內建的 Fn 組合鍵效果相同
LIGHT = {
    0x09030001: (_t('燈速+'), _t('燈效加快'), _t('讓目前燈效播放得更快（同 Fn+→）')),
    0x09030002: (_t('燈速-'), _t('燈效變慢'), _t('讓目前燈效播放得更慢（同 Fn+←）')),
    0x09060002: (_t('背光開關'), _t('背光開／關'), _t('打開或關閉鍵盤背光（同 Fn+9）')),
    0x09060001: (_t('燈暫停'), _t('燈效暫停／繼續'), _t('讓動態燈效停在目前畫面，再按一次繼續（同 Fn+0）')),
    0x09020001: (_t('亮度+'), _t('背光變亮'), _t('調高鍵盤背光亮度（同 Fn+↑）')),
    0x09020002: (_t('亮度-'), _t('背光變暗'), _t('調低鍵盤背光亮度（同 Fn+↓）')),
    0x09010010: (_t('切換燈效'), _t('切換自訂燈效'), _t('在驅動寫入的自訂燈效之間切換')),
    0x09010011: (_t('互動燈'), _t('開關按鍵觸發燈效'), _t('開關「按下按鍵時亮起的燈效」')),
}

# 切換到板載層（0x0A07 00 0N）
LAYER = {
    0x0A070002: (_t('→層1'), _t('切換到板載層 1（Win 層）'), _t('按下後鍵盤改用板載層 1 的設定')),
    0x0A070003: (_t('→層2'), _t('切換到板載層 2（Mac 層）'), _t('按下後鍵盤改用板載層 2 的設定')),
    0x0A070004: (_t('→層3'), _t('切換到板載層 3'), _t('板載層 3 沒有預設的 Fn 快捷鍵，要靠這個功能或本程式切換')),
}

# 常用快捷鍵（全部是「修飾鍵 + 一般鍵」組合，寫入格式和組合鍵相同）
SHORTCUTS = [
    (_t('Windows 常用'), [
        (0x02000601, _t('複製'), 'Ctrl+C'), (0x02001901, _t('貼上'), 'Ctrl+V'), (0x02001B01, _t('剪下'), 'Ctrl+X'),
        (0x02001D01, _t('復原'), 'Ctrl+Z'), (0x02001C01, _t('重做'), 'Ctrl+Y'), (0x02000401, _t('全選'), 'Ctrl+A'),
        (0x02001601, _t('存檔'), 'Ctrl+S'), (0x02000901, _t('尋找'), 'Ctrl+F'), (0x02001301, _t('列印'), 'Ctrl+P'),
        (0x02002B04, _t('切換視窗'), 'Alt+Tab'), (0x02003D04, _t('關閉視窗'), 'Alt+F4'),
        (0x02000708, _t('顯示桌面'), 'Win+D'), (0x02000808, _t('檔案總管'), 'Win+E'), (0x02000F08, _t('鎖定電腦'), 'Win+L'),
        (0x02002B08, _t('工作檢視'), 'Win+Tab'), (0x0200160A, _t('螢幕截圖（選取範圍）'), 'Win+Shift+S'),
        (0x02001908, _t('剪貼簿紀錄'), 'Win+V'), (0x02003708, _t('表情符號面板'), 'Win+.'), (0x02000C08, _t('設定'), 'Win+I'),
        (0x02001508, _t('執行'), 'Win+R'), (0x02002903, _t('工作管理員'), 'Ctrl+Shift+Esc'),
        (0x02002C08, _t('切換輸入法'), 'Win+Space'), (0x02000A08, _t('遊戲列（錄影、效能）'), 'Win+G'),
        (0x02001308, _t('投影／多螢幕'), 'Win+P'), (0x02001108, _t('通知中心'), 'Win+N'),
        (0x02005009, _t('左邊的虛擬桌面'), 'Ctrl+Win+←'), (0x02004F09, _t('右邊的虛擬桌面'), 'Ctrl+Win+→'),
        (0x02000709, _t('新增虛擬桌面'), 'Ctrl+Win+D'), (0x02002E08, _t('放大鏡放大'), 'Win+='),
        (0x02002D08, _t('放大鏡縮小'), 'Win+-'), (0x02000405, _t('QQ／微信截圖'), 'Ctrl+Alt+A'),
    ]),
    (_t('瀏覽器／文件'), [
        (0x02002E01, _t('放大畫面'), 'Ctrl+='), (0x02002D01, _t('縮小畫面'), 'Ctrl+-'), (0x02002701, _t('恢復原始大小'), 'Ctrl+0'),
        (0x02001701, _t('開新分頁'), 'Ctrl+T'), (0x02001A01, _t('關閉分頁'), 'Ctrl+W'), (0x02001703, _t('重新開啟關閉的分頁'), 'Ctrl+Shift+T'),
        (0x02002B01, _t('下一個分頁'), 'Ctrl+Tab'), (0x02002B03, _t('上一個分頁'), 'Ctrl+Shift+Tab'),
        (0x02004B01, _t('上一個分頁（另一種）'), 'Ctrl+PgUp'), (0x02004E01, _t('下一個分頁（另一種）'), 'Ctrl+PgDn'),
        (0x02000F01, _t('跳到網址列'), 'Ctrl+L'), (0x02000B01, _t('瀏覽紀錄'), 'Ctrl+H'),
        (0x02004A01, _t('到文件最前面'), 'Ctrl+Home'), (0x02004D01, _t('到文件最後面'), 'Ctrl+End'),
    ]),
    (_t('Mac 常用'), [
        (0x02000608, _t('複製'), 'Cmd+C'), (0x02001908, _t('貼上'), 'Cmd+V'), (0x02001D08, _t('復原'), 'Cmd+Z'),
        (0x02002C08, _t('Spotlight 搜尋'), 'Cmd+Space'), (0x02002B08, _t('切換 App'), 'Cmd+Tab'),
        (0x02005201, 'Mission Control', 'Ctrl+↑'), (0x0200200A, _t('全螢幕截圖'), 'Cmd+Shift+3'),
        (0x0200210A, _t('選取範圍截圖'), 'Cmd+Shift+4'), (0x0200210B, _t('截圖到剪貼簿'), 'Ctrl+Shift+Cmd+4'),
        (0x0200290C, _t('強制結束 App'), 'Cmd+Option+Esc'), (0x02001409, _t('鎖定螢幕'), 'Ctrl+Cmd+Q'),
    ]),
]

# 從數值反查快捷鍵名稱（describe() 用）。同一個數值在 Win 和 Mac 意思不同（例如 0x02000608 是 Ctrl+C 或 Cmd+C），所以分兩張表
SHORTCUT_WIN = {}
SHORTCUT_MAC = {}
for _grp, _items in SHORTCUTS:
    for _v, _n, _k2 in _items:
        if _grp.startswith('Mac'):
            SHORTCUT_MAC.setdefault(_v, (_n, _k2))
        else:
            SHORTCUT_WIN.setdefault(_v, (_n, _k2))


def mods_text(mods, mac=False):
    """修飾鍵位元 → 'Ctrl+Shift' 這樣的文字；mac=True 時 Win 寫成 Cmd、Alt 寫成 Opt。"""
    names = []
    for bit, nm in MOD_BITS:
        if mods & bit:
            n = MOD_SHORT[bit]
            if mac:
                n = n.replace('Win', 'Cmd').replace('Alt', 'Opt')
            names.append(n)
    return '+'.join(names)


class Func(object):
    """一個按鍵功能的白話描述。
    value＝數值  short＝鍵盤圖上的短名  name＝完整名稱  desc＝說明  category＝分類（CATEGORIES 的代碼，決定顏色）"""

    def __init__(self, value, short, name, desc, category):
        self.value = value
        self.short = short
        self.name = name
        self.desc = desc
        self.category = category


def describe(value, mac=False):
    """把 DriverValue（整數）翻成白話。認不得的也會給一個安全的描述。"""
    if value is None:
        return Func(None, '?', _t('未知'), _t('這個按鍵的設定無法辨識'), 'other')
    v = value & 0xFFFFFFFF
    top = v >> 24                   # 最高的位元組決定是哪一類功能
    if top == 0x02:                 # 一般按鍵／組合鍵
        key = (v >> 8) & 0xFF
        mods = v & 0xFF
        if key == 0 and mods == 0:
            return Func(v, _t('停用'), _t('停用（按了沒反應）'), _t('這個鍵不會送出任何東西'), 'disable')
        if key == 0:
            short, full = MODIFIER_ONLY.get(mods, (mods_text(mods, mac), mods_text(mods, mac)))
            if mods not in MODIFIER_ONLY:
                full = _t('同時按住 ') + mods_text(mods, mac)
            return Func(v, short, full, _t('修飾鍵，通常和其他鍵一起按'), 'basic')
        ks, kf = HID_KEYS.get(key, ('0x%02X' % key, _t('鍵碼 0x%02X') % key))
        if mods == 0:
            return Func(v, ks, kf, _t('送出「%s」') % kf, 'basic')
        table = SHORTCUT_MAC if mac else SHORTCUT_WIN
        if v in table:
            n, combo = table[v]
            return Func(v, n, _t('%s（%s）') % (n, combo), _t('一次送出組合鍵 %s') % combo, 'combo')
        combo = mods_text(mods, mac) + '+' + ks
        return Func(v, combo, _t('組合鍵 ') + combo, _t('按一下就等於同時按 %s') % combo, 'combo')
    if top == 0x03:                 # 多媒體、系統鍵
        u = v & 0xFFFF
        if u in CONSUMER:
            s, n, d, _ = CONSUMER[u]
            return Func(v, s, n, d, 'media')
        return Func(v, _t('多媒體'), _t('多媒體代碼 0x%04X') % u, _t('USB 多媒體／系統控制代碼'), 'media')
    if (v >> 16) == 0x0101:         # 滑鼠按鍵
        b = v & 0xFF
        if b in MOUSE:
            s, n, d = MOUSE[b]
            return Func(v, s, n, d, 'mouse')
        return Func(v, _t('滑鼠'), _t('滑鼠按鍵 0x%02X') % b, _t('滑鼠按鍵組合'), 'mouse')
    if v in LIGHT:
        s, n, d = LIGHT[v]
        return Func(v, s, n, d, 'light')
    if v == MACRO:
        return Func(v, _t('巨集'), _t('巨集'), _t('執行指定的巨集'), 'macro')
    if v in LAYER:
        s, n, d = LAYER[v]
        return Func(v, s, n, d, 'layer')
    if (v >> 16) == 0x0A0C:         # 分離空白鍵：短按空白、長按修飾鍵
        mods = v & 0xFF
        t = mods_text(mods, mac) or '?'
        return Func(v, _t('空白/') + t, _t('短按空白、長按 ') + t,
                    _t('分離空白鍵專用：輕點是空白鍵，按住就變成 %s（可以拿來和別的鍵組合）') % t, 'space')
    return Func(v, '0x%08X' % v, _t('其他功能（代碼 0x%08X）') % v, _t('這是官方設定裡的特殊代碼，本程式會原樣保留'), 'other')


# 功能分類：(代碼, 顯示名稱)。代碼對應 ui/theme.py 的 CATEGORY_COLORS（鍵盤圖上的顏色）
CATEGORIES = [
    ('basic', _t('一般按鍵')),
    ('combo', _t('組合鍵／常用快捷鍵')),
    ('media', _t('多媒體與系統')),
    ('mouse', _t('滑鼠')),
    ('light', _t('背光控制')),
    ('layer', _t('切換層')),
    ('space', _t('空白鍵長按')),
    ('macro', _t('巨集')),
    ('disable', _t('停用')),
]


def basic_key_list():
    """給選單用：所有一般按鍵（不含組合）。"""
    order = []
    for code in sorted(HID_KEYS):
        order.append(0x02000000 | (code << 8))
    for m in (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80):
        order.append(0x02000000 | m)
    return order


def make_combo(mods, key_value):
    """修飾鍵 + 一般鍵 → DriverValue。"""
    key = (key_value >> 8) & 0xFF
    base_mods = key_value & 0xFF
    return 0x02000000 | (key << 8) | ((mods | base_mods) & 0xFF)


def make_space_hold(mods):
    """分離空白鍵「短按空白、長按修飾鍵」的數值。"""
    return 0x0A0C0000 | (mods & 0xFF)


def hex_value(v):
    """整數 → 官方 JSON 用的 '0x02000601' 字串格式。"""
    return '0x%08X' % (v & 0xFFFFFFFF)
