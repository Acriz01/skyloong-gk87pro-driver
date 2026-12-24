"""巨集：資料格式、官方 .cms 檔讀寫、錄製時的按鍵對照。

巨集動作沿用官方格式（taskName, taskValue）：
  ("KeyDown", '"A"')  ("KeyUp", '"A"')  ("Delay", "30")
  ("LeftDown", "")  ("LeftUp", "")  ("RightDown", "")  ("RightUp", "")
按鍵名稱要帶雙引號（官方就是這樣存的），可以用的名稱見 builder.MACRO_KEY_CODES。

巨集存在「使用者資料／巨集／<GUID>.json」（store.py 負責），寫進鍵盤時由 builder.macro_to_frame 轉成鍵盤格式。
"""
import uuid

from .builder import MACRO_KEY_CODES, MACRO_MAX_ACTIONS
from .i18n import _t

STOP_TIMES = 1      # 執行指定次數後停止
STOP_RELEASE = 2    # 放開巨集鍵就停止
STOP_PRESS = 3      # 再按一次巨集鍵才停止

STOP_MODE_TEXT = {
    STOP_TIMES: _t('按一下執行指定次數'),
    STOP_RELEASE: _t('按住時重複，放開就停'),
    STOP_PRESS: _t('按一下開始重複，再按一下停止'),
}

# 巨集可以用的按鍵名稱（顯示用名稱, 官方內部名稱）
MODIFIER_NAMES = ['"Left Ctrl"', '"Left Shift"', '"Left Alt"', '"Left Win"',
                  '"Right Ctrl"', '"Right Shift"', '"Right Alt"', '"Right Win"']

DISPLAY = {
    '"Left Ctrl"': _t('左 Ctrl'), '"Left Shift"': _t('左 Shift'), '"Left Alt"': _t('左 Alt'), '"Left Win"': _t('左 Win'),
    '"Right Ctrl"': _t('右 Ctrl'), '"Right Shift"': _t('右 Shift'), '"Right Alt"': _t('右 Alt'), '"Right Win"': _t('右 Win'),
    '"Ctrl"': 'Ctrl', '"Shift"': 'Shift', '"Alt"': 'Alt', '"Win"': 'Win',
    '"Esc"': 'Esc', '"Enter"': 'Enter', '"Space"': _t('空白鍵'), '"Backspace"': 'Backspace', '"Tab"': 'Tab',
    '"Caps Lock"': 'Caps Lock', '"Page Up"': 'Page Up', '"Page Down"': 'Page Down', '"Home"': 'Home',
    '"End"': 'End', '"Insert"': 'Insert', '"Delete"': 'Delete', '"Left"': '←', '"Right"': '→',
    '"Up"': '↑', '"Down"': '↓', '"Print Screen"': 'Print Screen', '"Pause"': 'Pause',
    '"Scroll Lock"': 'Scroll Lock', '"Num Lock"': 'Num Lock', '"Menu"': _t('選單鍵'),
}


def key_display(value):
    """官方按鍵名稱 → 顯示給使用者看的名稱，例如 '"Left Ctrl"' → '左 Ctrl'。"""
    if value in DISPLAY:
        return DISPLAY[value]
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    return value


def all_macro_keys():
    """編輯器下拉選單用：所有可用按鍵（官方名稱）。"""
    keys = list(MODIFIER_NAMES)
    for k in MACRO_KEY_CODES:
        if k in ('"Ctrl"', '"Shift"', '"Alt"', '"Left Win"', '"Right Win"', '"Right Shift"', '"Right Ctrl"'):
            continue
        keys.append(k)
    return keys


def new_macro(name=_t('新巨集')):
    """新的空白巨集。GUID 是巨集的身分證，按鍵設定靠它找到巨集。"""
    return {'GUID': str(uuid.uuid4()).upper(), 'Name': name, 'Tasks': []}


def describe_task(task):
    """一個動作 → 白話說明（巨集編輯器的清單用）。"""
    name, value = task
    if name == 'Delay':
        return _t('等待 %s 毫秒') % value
    if name == 'KeyDown':
        return _t('按下 %s') % key_display(value)
    if name == 'KeyUp':
        return _t('放開 %s') % key_display(value)
    return {'LeftDown': _t('滑鼠左鍵按下'), 'LeftUp': _t('滑鼠左鍵放開'),
            'RightDown': _t('滑鼠右鍵按下'), 'RightUp': _t('滑鼠右鍵放開')}.get(name, name + ' ' + value)


def validate(tasks):
    """回傳問題清單（空清單代表沒問題）。儲存巨集前會先檢查，避免寫進鍵盤才出錯。"""
    problems = []
    if len(tasks) + 1 > MACRO_MAX_ACTIONS:
        problems.append(_t('動作太多：最多 %d 個（目前 %d 個）') % (MACRO_MAX_ACTIONS - 1, len(tasks)))
    down = {}
    for i, (n, v) in enumerate(tasks):
        if n == 'Delay':
            try:
                d = int(v)
                if d < 0 or d > 65535:
                    problems.append(_t('第 %d 步：延遲要在 0～65535 毫秒之間') % (i + 1))
            except ValueError:
                problems.append(_t('第 %d 步：延遲不是數字') % (i + 1))
        elif n in ('KeyDown', 'KeyUp'):
            if v not in MACRO_KEY_CODES and v not in ('"Left Shift"', '"Right Shift"', '"Left Ctrl"', '"Right Ctrl"',
                                                       '"Left Alt"', '"Right Alt"', '"Left Win"', '"Right Win"',
                                                       '"Shift"', '"Ctrl"', '"Alt"', '"Win"'):
                problems.append(_t('第 %d 步：鍵盤不認得「%s」這個按鍵') % (i + 1, key_display(v)))
            if n == 'KeyDown':
                down[v] = down.get(v, 0) + 1
            else:
                down[v] = down.get(v, 0) - 1
    stuck = [key_display(k) for k, c in down.items() if c > 0]
    if stuck:
        problems.append(_t('有按鍵按下後沒有放開：%s（鍵盤可能會一直按著）') % _t('、').join(stuck))
    return problems


# ------------------------------------------------------------- 官方 .cms 格式
def parse_cms_text(text):
    """照官方 macro.js 的 stringToJson 解析。

    .cms 檔（解密後）長這樣：
      [General]
      Name=巨集名稱
      ScriptID=GUID
      [Script]
      KeyDown "A"
      Delay 30
      KeyUp "A"
    """
    result = {'Name': '', 'GUID': '', 'Repeats': 1, 'StopMode': 1, 'tasks': []}
    state = ''
    import re
    for line in re.split(r'[\r\n]+', text):
        if not line:
            continue
        m = re.match(r'\s*\[(.+)\]\s*', line)
        if m:
            state = m.group(1)
            continue
        if state == 'General':
            kv = line.split('=')
            if kv[0] == 'Name':
                result['Name'] = kv[1] if len(kv) > 1 else ''
            elif kv[0] == 'ScriptID':
                result['GUID'] = kv[1] if len(kv) > 1 else ''
        elif state == 'Script':
            parts = line.split(' ')
            if len(parts) == 1:
                result['tasks'].append((line, ''))
            else:
                result['tasks'].append((parts[0], ' '.join(parts[1:])))
    return result


def to_cms_text(macro):
    """照官方 jsonToString 輸出（官方匯入時能直接讀）。"""
    lines = ['[General]', 'Name=%s' % macro['Name'], 'ScriptID=%s' % macro['GUID'],
             'Repeats=1', 'StopMode=1', '', '[Script]']
    for n, v in macro['Tasks']:
        lines.append('%s %s' % (n, v) if v else n)
    return '\n'.join(lines)


# ------------------------------------------------------------- 錄製
# Windows 虛擬鍵碼 → 官方巨集按鍵名稱
VK_TO_NAME = {
    0x08: '"Backspace"', 0x09: '"Tab"', 0x0D: '"Enter"', 0x13: '"Pause"', 0x14: '"Caps Lock"',
    0x1B: '"Esc"', 0x20: '"Space"', 0x21: '"Page Up"', 0x22: '"Page Down"', 0x23: '"End"', 0x24: '"Home"',
    0x25: '"Left"', 0x26: '"Up"', 0x27: '"Right"', 0x28: '"Down"', 0x2C: '"Print Screen"', 0x2D: '"Insert"',
    0x2E: '"Delete"', 0x5B: '"Left Win"', 0x5C: '"Right Win"', 0x5D: '"Menu"',
    0x60: '"Num 0"', 0x61: '"Num 1"', 0x62: '"Num 2"', 0x63: '"Num 3"', 0x64: '"Num 4"', 0x65: '"Num 5"',
    0x66: '"Num 6"', 0x67: '"Num 7"', 0x68: '"Num 8"', 0x69: '"Num 9"', 0x6A: '"Num *"', 0x6B: '"Num +"',
    0x6D: '"Num -"', 0x6E: '"Num ."', 0x6F: '"Num /"', 0x90: '"Num Lock"', 0x91: '"Scroll Lock"',
    0xA0: '"Left Shift"', 0xA1: '"Right Shift"', 0xA2: '"Left Ctrl"', 0xA3: '"Right Ctrl"',
    0xA4: '"Left Alt"', 0xA5: '"Right Alt"',
    0xBA: '";"', 0xBB: '"="', 0xBC: '","', 0xBD: '"-"', 0xBE: '"."', 0xBF: '"/"', 0xC0: '"`"',
    0xDB: '"["', 0xDC: '"\\"', 0xDD: '"]"', 0xDE: '"\'"',
}
for _i in range(26):
    VK_TO_NAME[0x41 + _i] = '"%s"' % chr(0x41 + _i)
for _i in range(10):
    VK_TO_NAME[0x30 + _i] = '"%d"' % _i
for _i in range(12):
    VK_TO_NAME[0x70 + _i] = '"F%d"' % (_i + 1)

KEYSYM_TO_NAME = {
    'Shift_L': '"Left Shift"', 'Shift_R': '"Right Shift"', 'Control_L': '"Left Ctrl"', 'Control_R': '"Right Ctrl"',
    'Alt_L': '"Left Alt"', 'Alt_R': '"Right Alt"', 'Win_L': '"Left Win"', 'Win_R': '"Right Win"',
    'Super_L': '"Left Win"', 'Super_R': '"Right Win"', 'App': '"Menu"', 'Menu': '"Menu"',
    'Return': '"Enter"', 'KP_Enter': '"Enter"', 'BackSpace': '"Backspace"', 'Tab': '"Tab"', 'Escape': '"Esc"',
    'space': '"Space"', 'Caps_Lock': '"Caps Lock"', 'Prior': '"Page Up"', 'Next': '"Page Down"',
    'End': '"End"', 'Home': '"Home"', 'Left': '"Left"', 'Up': '"Up"', 'Right': '"Right"', 'Down': '"Down"',
    'Print': '"Print Screen"', 'Insert': '"Insert"', 'Delete': '"Delete"', 'Pause': '"Pause"',
    'Scroll_Lock': '"Scroll Lock"', 'Num_Lock': '"Num Lock"',
    'minus': '"-"', 'equal': '"="', 'bracketleft': '"["', 'bracketright': '"]"', 'backslash': '"\\"',
    'semicolon': '";"', 'apostrophe': '"\'"', 'quoteright': '"\'"', 'grave': '"`"', 'quoteleft': '"`"',
    'comma': '","', 'period': '"."', 'slash': '"/"',
}


def name_from_tk_event(keysym, keycode):
    """把 tkinter 的按鍵事件轉成巨集按鍵名稱，認不得就回傳 None。"""
    if keysym in KEYSYM_TO_NAME:
        # 左右修飾鍵要用 keysym 分辨（Windows 的 keycode 兩邊一樣）
        return KEYSYM_TO_NAME[keysym]
    if keycode in VK_TO_NAME:
        return VK_TO_NAME[keycode]
    if len(keysym) == 1 and keysym.isalnum():
        return '"%s"' % keysym.upper()
    if keysym.startswith('F') and keysym[1:].isdigit() and 1 <= int(keysym[1:]) <= 12:
        return '"%s"' % keysym
    if keysym.startswith('KP_') and keysym[3:].isdigit():
        return '"Num %s"' % keysym[3:]
    return None
