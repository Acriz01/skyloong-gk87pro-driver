"""把一層的設定（官方 JSON 格式）轉成要寫進鍵盤的封包序列。

完整移植官方 profile.js 的 writeDeviceConfig / getMacroData / getLightData /
covertLightData / convertMacroData，產生的位元組和官方逐一相同
（tests/ 裡有用官方程式碼產生的標準答案做比對）。

和官方唯一刻意不同的地方：官方遇到資料超出範圍時會直接當掉或默默不寫，
這裡改成事先檢查並用 BuildError 告訴使用者哪裡有問題。

一層設定（profile）是官方的 JSON 格式，重要的欄位：
  ModeIndex   哪一層（protocol.MODE_*）
  KeySet      一般層每顆鍵：{"Index": 位置, "DriverValue": "0x02000601", "Task": {...巨集...}, "KeyLE": {...}}
  FnKeySet    按住 Fn 時每顆鍵，格式同上
  ModeLE      這一層的燈效：{"GUID": 燈效編號, "Params": {...}}；GUID 是空字串時代表自訂固定顏色（LEData）

寫入一層的封包順序（build_layer_packets）：
  清除一般層按鍵 → 寫一般層按鍵表 → 清除 Fn 層 → 寫 Fn 層按鍵表 →（舊式靜態燈色）→
  清除巨集 → 寫巨集 → 清除按鍵燈效索引 → 寫索引 → 清除燈效 → 寫燈效 → 切到這一層

注意：這個檔案的輸出必須和官方逐位元組相同。改完一定要跑 tests/test_golden.py 和
tests/test_fuzz.py；兩個都通過，才代表寫進鍵盤的資料和官方驅動一樣。
很多看起來奇怪的寫法（例如 _js_int、parse_hex 模仿 JavaScript 的怪行為）都是為了跟官方一模一樣，
不要「順手修正」。
"""
import copy
import math
import re
import struct

from . import protocol as P
from .crc import crc16
from .i18n import _t

MACRO_SLOT = 512                            # 每個巨集在鍵盤裡佔 512 位元組
MACRO_MAX_ACTIONS = (MACRO_SLOT - 8) // 4   # 126（含程式自動補的最後一個 5ms 延遲）
LIGHT_LIMIT = 128 * 1024                    # 一層的燈效資料上限
LIGHT_HEADER_AREA = 512                     # 燈效資料開頭 512 位元組是表頭區（每個燈效 16 位元組，最多 32 個）
LE_KEYS = 176                               # 燈效用的按鍵位置數量
MACRO_DRIVER_VALUE = 0x0A010001             # 按鍵功能值是這個時，代表「執行巨集」

# 巨集裡的修飾鍵名稱 → 修飾位元（官方 convertMacroData）
_MACRO_MODS = {
    '"Left Shift"': 0x02, '"Shift"': 0x02, '"Right Shift"': 0x20,
    '"Left Ctrl"': 0x01, '"Ctrl"': 0x01, '"Right Ctrl"': 0x10,
    '"Left Alt"': 0x04, '"Alt"': 0x04, '"Right Alt"': 0x40,
    '"Left Win"': 0x08, '"Win"': 0x08, '"Right Win"': 0x80,
}

# 官方 keymap.js 的 KeyName → HID 鍵碼（巨集用）
MACRO_KEY_CODES = {
    '"Backspace"': 0x2A, '"Tab"': 0x2B, '"Enter"': 0x28, '"Ctrl"': 0xE0, '"Shift"': 0xE1, '"Alt"': 0xE2,
    '"Pause"': 0x48, '"Caps Lock"': 0x39, '"Esc"': 0x29, '"Space"': 0x2C, '"Page Up"': 0x4B,
    '"Page Down"': 0x4E, '"End"': 0x4D, '"Home"': 0x4A, '"Left"': 0x50, '"Up"': 0x52, '"Right"': 0x4F,
    '"Down"': 0x51, '"Print Screen"': 0x46, '"Insert"': 0x49, '"Delete"': 0x4C,
    '"0"': 0x27, '"1"': 0x1E, '"2"': 0x1F, '"3"': 0x20, '"4"': 0x21, '"5"': 0x22, '"6"': 0x23,
    '"7"': 0x24, '"8"': 0x25, '"9"': 0x26,
    '"Left Win"': 0xE3, '"Right Win"': 0xE7,
    '"Num 0"': 0x62, '"Num 1"': 0x59, '"Num 2"': 0x5A, '"Num 3"': 0x5B, '"Num 4"': 0x5C, '"Num 5"': 0x5D,
    '"Num 6"': 0x5E, '"Num 7"': 0x5F, '"Num 8"': 0x60, '"Num 9"': 0x61, '"Num *"': 0x55, '"Num +"': 0x57,
    '"Num -"': 0x56, '"Num ."': 0x63, '"Num /"': 0x54,
    '"F1"': 0x3A, '"F2"': 0x3B, '"F3"': 0x3C, '"F4"': 0x3D, '"F5"': 0x3E, '"F6"': 0x3F, '"F7"': 0x40,
    '"F8"': 0x41, '"F9"': 0x42, '"F10"': 0x43, '"F11"': 0x44, '"F12"': 0x45,
    '"Num Lock"': 0x53, '"Scroll Lock"': 0x47, '"Right Shift"': 0xE5, '"Right Ctrl"': 0xE4, '"Menu"': 0x65,
    '";"': 0x33, '"="': 0x2E, '","': 0x36, '"-"': 0x2D, '"."': 0x37, '"/"': 0x38, '"`"': 0x35,
    '"["': 0x2F, '"\\"': 0x31, '"]"': 0x30, '"\'"': 0x34,
}
for _i, _ch in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZ'):
    MACRO_KEY_CODES['"%s"' % _ch] = 0x04 + _i


class BuildError(Exception):
    """設定有問題、不能寫入（例如巨集太長、找不到燈效檔）。訊息會直接顯示給使用者。"""
    pass


def parse_hex(v):
    """模仿 JS 的 parseInt(v, 16)。無法解析時回傳 None（JS 的 NaN）。"""
    if v is None:
        return None
    if isinstance(v, int):
        return v
    s = str(v).strip()
    neg = False
    if s.startswith('-'):
        neg, s = True, s[1:]
    if s[:2].lower() == '0x':
        s = s[2:]
    digits = ''
    for ch in s:
        if ch in '0123456789abcdefABCDEF':
            digits += ch
        else:
            break
    if not digits:
        return None
    n = int(digits, 16)
    return -n if neg else n


def _int32_bytes(v):
    """JS 的 (v >> k) & 0xFF 對 NaN 會得到 0。"""
    if v is None:
        return [0, 0, 0, 0]
    v &= 0xFFFFFFFF
    return [(v >> 0) & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF]


def _js_int(v, default=None):
    """模仿 JS 的 parseInt(v, 10) / v*1：取開頭的整數部分，失敗回傳 default。"""
    if v is None or isinstance(v, bool):
        return default
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        if v != v or v in (float('inf'), float('-inf')):
            return default
        return int(v)
    m = re.match(r'\s*([+-]?\d+)', str(v))
    return int(m.group(1)) if m else default


def _js_number(v):
    """模仿 JS 的 v*1（Number(v)）。NaN 回傳 None。"""
    if v is None:
        return 0
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (v != v or v in (float('inf'), float('-inf'))):
            return None
        return v
    s = str(v).strip()
    if s == '':
        return 0
    try:
        if s[:2].lower() == '0x':
            return int(s[2:], 16)
        f = float(s)
        return int(f) if f.is_integer() else f
    except ValueError:
        return None


# ------------------------------------------------------------------ 巨集
def macro_to_frame(index, stop_mode, repeats, task_list):
    """把巨集動作清單轉成 512 位元組的鍵盤格式（官方 convertMacroData）。

    task_list: [(taskName, taskValue), ...]，與官方 .cms 檔的 [Script] 區段相同。

    512 位元組的內容：
      [0..1] 0x55AA 標記  [2..3] 動作區的 CRC  [4] 動作數  [5] 巨集編號
      [6] 停止方式  [7] 重複次數  [8..] 每個動作 4 位元組：資料0、資料1、狀態、類型
      類型 1＝按鍵（資料0＝鍵碼，修飾鍵放資料1）、2＝滑鼠（資料0：1 左鍵 2 右鍵）、3＝延遲（毫秒，低位在資料0）
      狀態 1＝按下、2＝放開
    """
    tasks = list(task_list) + [('Delay', '5')]      # 官方固定在最後補一個 5 毫秒延遲
    if len(tasks) > MACRO_MAX_ACTIONS:
        raise BuildError(_t('巨集動作太多（%d 個），鍵盤每個巨集最多 %d 個動作') % (len(tasks) - 1, MACRO_MAX_ACTIONS - 1))
    items = []
    for name, value in tasks:
        it = {}
        if value == '':
            it['byType'] = 0x02
            if 'Down' in name:
                it['byStatus'] = 0x01
            elif 'Up' in name:
                it['byStatus'] = 0x02
            if 'Left' in name:
                it['byData0'] = 0x01
            elif 'Right' in name:
                it['byData0'] = 0x02
        elif name == 'Delay':
            it['byType'] = 0x03
            d = _js_int(value, 0)
            if d < 0 or d > 65535:
                raise BuildError(_t('巨集延遲 %s 毫秒超出範圍（0～65535）') % value)
            it['byData1'] = d // 256
            it['byData0'] = d % 256
        else:
            it['byType'] = 0x01
            if name == 'KeyDown':
                it['byStatus'] = 0x01
            elif name == 'KeyUp':
                it['byStatus'] = 0x02
            if value in _MACRO_MODS:
                it['byData1'] = _MACRO_MODS[value]
            else:
                code = MACRO_KEY_CODES.get(value)
                if code is not None:
                    it['byData0'] = code
        items.append(it)
    frame = bytearray(MACRO_SLOT)
    for idx, it in enumerate(items):
        for i, field in enumerate(('byData0', 'byData1', 'byStatus', 'byType')):
            v = it.get(field)
            if v:
                frame[8 + 4 * idx + i] = v & 0xFF
    struct.pack_into('<H', frame, 0, 0x55AA)
    struct.pack_into('<H', frame, 2, crc16(frame[8:8 + len(items) * 4]))
    frame[4] = len(items) & 0xFF
    frame[5] = index & 0xFF
    frame[6] = (_js_int(stop_mode, 0) or 0) & 0xFF
    frame[7] = (_js_int(repeats, 0) or 0) & 0xFF
    return bytes(frame)


def build_macros(profile, macro_lookup):
    """回傳 (巨集資料, 巨集數量, 一般層索引表 256 位元組)。

    同一個巨集放在好幾顆鍵上時只存一份；索引表記錄「第幾顆鍵用第幾個巨集」（0xFF＝沒有）。
    索引表前 128 格是一般層，後 128 格（offset 256 那段）給 Fn 層用。
    macro_lookup(GUID) 要回傳該巨集的動作清單，找不到時回傳 None。"""
    guids = []
    frames = []
    index = bytearray(b'\xff' * 256)
    for listname in ('KeySet', 'FnKeySet'):
        for ks in (profile.get(listname) or []):
            task = ks.get('Task')
            if not task or task.get('Type') != 'Macro':
                continue
            data = task.get('Data') or {}
            guid = data.get('GUID')
            kidx = int(ks['Index'])
            if guid in guids:
                index[kidx] = guids.index(guid)
                continue
            guids.append(guid)
            index[kidx] = len(guids) - 1
            tl = macro_lookup(guid)
            if tl is None:
                raise BuildError(_t('找不到按鍵指定的巨集（%s），請重新指定或刪除') % guid)
            frames.append(macro_to_frame(len(guids) - 1, data.get('StopMode'), data.get('Repeats'), tl))
    if len(guids) > 255:
        raise BuildError(_t('巨集數量太多'))
    return b''.join(frames), len(frames), bytes(index)


# ------------------------------------------------------------------ 燈效
class _Entry(object):
    """模仿官方用 lodash isEqual 比對的 {GUID, LEConfigs} 物件。"""

    def __init__(self, guid, le_configs=None, has_configs_key=True):
        self.guid = guid
        self.le_configs = le_configs
        self.has_key = has_configs_key

    def key(self):
        if not self.has_key:
            return (self.guid,)
        return (self.guid, _freeze(self.le_configs))


def _freeze(o):
    """把 dict／list 轉成可以比較的 tuple（用來判斷兩個燈效設定是否完全相同）。"""
    if isinstance(o, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in o.items()))
    if isinstance(o, list):
        return tuple(_freeze(v) for v in o)
    return o


def _vlog(by_type, bitmap, color, data0, data1):
    """一條燈效「顏色規則」：32 位元組。
    [0] 類型（0 固定色、1 變色、2 呼吸）[1] 長度 32 [2..23] 套用到哪些鍵（位元圖）
    [24..27] 顏色（藍、綠、紅、0）[28..29] 速度參數 [30..31] 停留參數"""
    b = bytearray(32)
    b[0] = (by_type or 0) & 0xFF
    b[1] = 32
    b[2:24] = bitmap[:22]
    b[24:28] = bytes(color)
    if data0 is not None and not (0 <= data0 <= 0xFFFF):
        raise BuildError(_t('燈效參數超出範圍'))
    if data1 is not None and not (0 <= data1 <= 0xFFFF):
        raise BuildError(_t('燈效參數超出範圍'))
    struct.pack_into('<H', b, 28, data0 or 0)
    struct.pack_into('<H', b, 30, data1 or 0)
    return bytes(b)


def _compile_le(le_json, frame_address):
    """把一個燈效檔轉成鍵盤格式，回傳 (表頭, 資料)。

    燈效檔由「畫面」（Frames：每一格哪些鍵亮）和「顏色規則」（LEConfigs）組成。
    資料 = 每個畫面 26 位元組（22 位元組的按鍵位元圖）＋ 每條顏色規則 32 位元組。
    表頭 = (畫面資料位址, 畫面數, 顏色規則位址, 規則數)。"""
    frames = []
    for fr in le_json.get('Frames') or []:
        cnt = fr.get('Count', 1)
        if isinstance(cnt, float) and cnt.is_integer():
            cnt = int(cnt)
        n = cnt if isinstance(cnt, int) and not isinstance(cnt, bool) else 1
        frames.extend([fr] * max(n, 0))
    configs = le_json.get('LEConfigs')
    if not isinstance(configs, list):
        raise BuildError(_t('燈效「%s」缺少顏色設定，無法寫入') % le_json.get('Name', ''))
    fdata = bytearray(len(frames) * 26)
    for i, fr in enumerate(frames):
        fdata[i * 26 + 0] = 3
        fdata[i * 26 + 2] = 22
        for k in (fr.get('Data') or {}):
            nk = _js_int(k)
            if nk is None or nk >= LE_KEYS:
                continue
            fdata[i * 26 + 4 + nk // 8] |= (1 << (nk % 8))
    logic_address = frame_address + 26 * len(frames)
    logic = []
    for cfg in configs:
        bitmap = bytearray(22)
        for key in cfg.get('Keys') or []:
            idx = _js_number(key)          # 官方用 Keys[j]*1：null 會變成 0
            if idx is None:
                continue
            pos = int(math.floor(idx / 8.0))
            if 0 <= pos < 22:
                bitmap[pos] |= (1 << (int(idx % 8) & 31))
        cv = parse_hex(cfg.get('Color'))
        cb = _int32_bytes(cv)
        color = [cb[2], cb[1], cb[0], 0]
        t = _js_int(cfg.get('Type'))
        by_type = data0 = data1 = None
        if t == 0:
            by_type = 0
        elif t == 1:
            by_type = 1
            cnt = _js_int(cfg.get('Count'))
            if not cnt:
                raise BuildError(_t('燈效「%s」的變色速度設定錯誤') % le_json.get('Name', ''))
            data0 = int(math.floor(360.0 / cnt))
        elif t == 2:
            by_type = 2
            data1 = _js_int(cfg.get('StayCount'), 0)
            cnt = _js_int(cfg.get('Count'))
            if not cnt:
                raise BuildError(_t('燈效「%s」的呼吸速度設定錯誤') % le_json.get('Name', ''))
            data0 = int(math.floor(100.0 / cnt))
        logic.append(_vlog(by_type, bitmap, color, data0, data1))
    header = (frame_address, len(frames), logic_address, len(configs))
    return header, bytes(fdata) + b''.join(logic)


def _compile_static(led_data, slot_index, frame_address):
    """「自訂固定顏色」（每顆鍵一個顏色）轉成鍵盤格式。led_data = {按鍵位置: "0xRRGGBB"}。"""
    data = bytearray(LE_KEYS * 4 + 4)
    struct.pack_into('<H', data, slot_index * 26 + 0, 0)
    n = LE_KEYS * 4
    data[slot_index * 26 + 2] = n & 0xFF
    data[slot_index * 26 + 3] = (n >> 8) & 0xFF
    for k, v in (led_data or {}).items():
        nk = _js_int(k)
        if nk is None or nk >= LE_KEYS or nk < 0:
            continue
        cb = _int32_bytes(parse_hex(v))
        data[4 + nk * 4] = cb[2]
        data[4 + nk * 4 + 1] = cb[1]
        data[4 + nk * 4 + 2] = cb[0]
        data[4 + nk * 4 + 3] = 100
    return (frame_address, 1, 0, 0), bytes(data)


def build_lights(profile, le_lookup):
    """回傳 (燈效資料或 None, 按鍵燈效索引表 128 位元組)。

    第 0 個燈效永遠是「這一層的燈效」（ModeLE），之後依序是各顆鍵的「按鍵觸發燈效」（KeyLE）；
    設定完全相同的只存一份。索引表記錄每顆鍵用第幾個燈效（0xFF＝沒有）。
    標準層的燈效清單放在 DriverLE（Fn+- 循環切換的那 5 個）。
    le_lookup(GUID) 要回傳燈效檔的 JSON（dict），找不到時回傳 None。"""
    entries = []
    static_data = None
    index = bytearray(b'\xff' * 128)
    mode_le = profile.get('ModeLE')
    keyset = profile.get('KeySet')
    if isinstance(mode_le, dict) and isinstance(mode_le.get('GUID'), str) and isinstance(keyset, list):
        if mode_le.get('GUID'):
            params = mode_le.get('Params') if isinstance(mode_le.get('Params'), dict) else {}
            entries.append(_Entry(mode_le['GUID'], params.get('LEConfigs')))
        else:
            entries.append(_Entry('invailed', None, has_configs_key=False))
            static_data = mode_le.get('LEData')
        for ks in keyset:
            kle = ks.get('KeyLE')
            if isinstance(kle, dict) and kle.get('GUID'):
                params = kle.get('Params') if isinstance(kle.get('Params'), dict) else {}
                e = _Entry(kle['GUID'], params.get('LEConfig'))   # 官方這裡就是寫成單數 LEConfig
                found = [i for i, x in enumerate(entries) if x.key() == e.key()]
                kidx = int(ks['Index'])
                if found:
                    index[kidx] = found[0]
                    continue
                entries.append(e)
                index[kidx] = len(entries) - 1
    elif isinstance(profile.get('DriverLE'), list):
        for d in profile['DriverLE']:
            if isinstance(d, dict) and d.get('GUID'):
                e = _Entry(d['GUID'], d.get('LEConfigs'))
                if any(x.key() == e.key() for x in entries):
                    continue
                entries.append(e)

    headers = []
    datas = []
    addr = LIGHT_HEADER_AREA
    for slot, e in enumerate(entries):
        if e.guid == 'invailed':
            hdr, data = _compile_static(static_data, slot, addr)
        else:
            le = le_lookup(e.guid)
            if le is None:
                # 官方找不到檔案時會直接跳過（之後的索引會錯位），這裡直接提醒
                raise BuildError(_t('找不到燈效檔（%s），請重新選擇燈效') % e.guid)
            le = copy.deepcopy(le)
            if e.le_configs and isinstance(le.get('LEConfigs'), list) and len(le['LEConfigs']) == len(e.le_configs):
                for j in range(len(le['LEConfigs'])):
                    le['LEConfigs'][j]['Color'] = e.le_configs[j].get('Color')
            hdr, data = _compile_le(le, addr)
        headers.append(hdr)
        datas.append(data)
        addr += len(data)
    if not headers:
        return None, bytes(index)
    total = sum(len(d) for d in datas)
    if total > LIGHT_LIMIT - LIGHT_HEADER_AREA:
        raise BuildError(_t('燈效資料太大（%d 位元組，上限 %d），請減少按鍵觸發燈效或換簡單一點的燈效')
                         % (total, LIGHT_LIMIT - LIGHT_HEADER_AREA))
    if len(headers) * 16 > LIGHT_HEADER_AREA:
        raise BuildError(_t('燈效數量太多（最多 32 個）'))
    # 組成最後的資料：前 512 位元組放表頭（每個燈效 4 個 32 位元數字），後面接各燈效資料，空白處填 0xFF
    blob = bytearray(b'\xff' * (LIGHT_HEADER_AREA + total))
    pos = LIGHT_HEADER_AREA
    for d in datas:
        blob[pos:pos + len(d)] = d
        pos += len(d)
    for i, h in enumerate(headers):
        struct.pack_into('<IIII', blob, i * 16, *h)
    return bytes(blob), bytes(index)


# ------------------------------------------------------------------ 按鍵表
def build_key_table(entries, cols, rows, macro_index=None, offset=0):
    """按鍵表：每個矩陣位置 4 位元組（功能值，小端序），沒設定的位置填 0xFF。
    功能是巨集時，第一個位元組改成巨集編號。offset=256 代表這是 Fn 層（巨集索引表的後半段）。"""
    table = bytearray(b'\xff' * (cols * rows * 4))
    for ks in (entries or [])[:128]:
        idx = int(ks['Index'])
        if idx < 0 or idx * 4 >= len(table):
            continue   # 官方遇到超出矩陣的按鍵會直接忽略
        v = parse_hex(ks.get('DriverValue'))
        b = _int32_bytes(v)
        if v == MACRO_DRIVER_VALUE:
            mi = None
            if macro_index is not None:
                j = offset + idx
                mi = macro_index[j] if j < len(macro_index) else None
            b[0] = 0 if mi is None else mi   # 官方 Fn 層讀到範圍外的值（undefined）時會寫 0
        table[idx * 4:idx * 4 + 4] = bytes(b)
    return bytes(table)


def build_layer_packets(profile, cols, rows, macro_lookup, le_lookup):
    """產生寫入一層設定的完整封包序列（不含最前面的「查詢矩陣」）。"""
    mode = _js_int(profile.get('ModeIndex'))
    if mode not in (P.MODE_STANDARD, P.MODE_LAYER1, P.MODE_LAYER2, P.MODE_LAYER3):
        raise BuildError(_t('只能寫入標準層或板載層 1～3'))
    if not cols or not rows:
        raise BuildError(_t('鍵盤沒有回報按鍵矩陣大小'))
    macro_blob, macro_count, macro_index = build_macros(profile, macro_lookup)
    light_blob, light_index = build_lights(profile, le_lookup)
    pk = []
    if isinstance(profile.get('KeySet'), list):
        table = build_key_table(profile['KeySet'], cols, rows, macro_index)
        pk.append(P.c_clean(mode, P.DATA_KEYS))
        pk += P.chunks(P.CMD_KEYS, mode, table)
    if isinstance(profile.get('FnKeySet'), list):
        table = build_key_table(profile['FnKeySet'], cols, rows, macro_index, offset=256)
        pk.append(P.c_clean(mode, P.DATA_FN_KEYS))
        pk += P.chunks(P.CMD_FN_KEYS, mode, table)
    if 'LEData' in profile and (isinstance(profile['LEData'], dict) or profile['LEData'] is None):
        led = bytearray(LE_KEYS * 4)
        for k, v in (profile['LEData'] or {}).items():
            nk = _js_int(k)
            if nk is None or nk >= LE_KEYS or nk < 0:
                continue
            cb = _int32_bytes(parse_hex(v))
            led[nk * 4 + 2] = cb[0]
            led[nk * 4 + 1] = cb[1]
            led[nk * 4] = cb[2]
            led[nk * 4 + 3] = 100
        pk.append(P.c_clean(mode, P.DATA_MODE_LE))
        pk += P.chunks(P.CMD_MODE_LE, mode, bytes(led))
    pk.append(P.c_clean(mode, P.DATA_MACRO))
    if macro_count:
        pk += P.chunks(P.CMD_MACRO, mode, macro_blob, limit=macro_count * MACRO_SLOT)
    pk.append(P.c_clean(mode, P.DATA_LIGHT_KEY))
    # 按鍵燈效索引只寫 cols*rows 個位元組（不是整個 128），和官方一樣
    n = cols * rows
    for i in range(0, n, P.CHUNK):
        part = light_index[i:i + P.CHUNK] if i + P.CHUNK <= n else light_index[i:]
        pk.append(P.c_chunk(P.CMD_LIGHT_KEY, mode, i, part))
    pk.append(P.c_clean(mode, P.DATA_LIGHT))
    if light_blob:
        pk += P.chunks(P.CMD_LIGHT_DATA, mode, light_blob, wide=True)
    if mode != P.MODE_STANDARD:
        pk.append(P.c_change_mode(mode))     # 寫完讓鍵盤切到這一層，改的東西立刻生效
    return pk


def summarize(profile, macro_lookup, le_lookup, cols=16, rows=8):
    """給介面顯示「這次會寫入什麼」。"""
    macro_blob, macro_count, _ = build_macros(profile, macro_lookup)
    light_blob, light_index = build_lights(profile, le_lookup)
    return {
        'macros': macro_count,
        'light_bytes': len(light_blob) if light_blob else 0,
        'key_light_slots': len(set(b for b in light_index if b != 0xFF)),
        'packets': len(build_layer_packets(profile, cols, rows, macro_lookup, le_lookup)),
    }
