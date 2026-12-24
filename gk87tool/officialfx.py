"""從官方驅動 GK6+ 匯入原廠燈效。

本程式不附原廠燈效。電腦裡有官方驅動的人，可以從自己的那份讀進來，存成「我匯入的燈效」。
兩個來源：
  1. 使用者資料夾 %APPDATA%\\GK6XPlus-CMS\\Account\\0\\LE\\   官方驅動執行時會把燈效複製到這裡
  2. 安裝資料夾   GK6+\\resources\\app.asar                    裡面的 resources/res/data/le/

app.asar 是 Electron 程式的打包檔：開頭是長度和一份 JSON 目錄（每個檔案的位置和大小），後面接著所有檔案的內容。
這裡只讀燈效和燈效清單，不執行、也不修改官方驅動的任何東西。
"""
import json
import os
import struct

from . import cmf
from .i18n import _t, LANG

ASAR_DIR = ('resources', 'res', 'data', 'le')
GK87_CATE = 870          # 官方清單裡的分類：沒有分類＝通用，870＝GK87 系列；其他型號的燈位置對不上

# 官方的燈效名稱是簡體字，繁體介面換成繁體（只列名稱裡用到的字）
_S2T = str.maketrans('红蓝绿渐变谱环风车两极带云飞闪键计杀灯纯换电应头过扩双转马标烁',
                     '紅藍綠漸變譜環風車兩極帶雲飛閃鍵計殺燈純換電應頭過擴雙轉馬標爍')


def appdata_dir():
    return os.path.join(os.environ.get('APPDATA', ''), 'GK6XPlus-CMS', 'Account', '0', 'LE')


def _read_asar(path):
    """回傳 {檔名: 內容}（只有燈效資料夾裡的檔案）。"""
    with open(path, 'rb') as f:
        head = f.read(16)
        if len(head) < 16:
            raise ValueError(_t('這個 app.asar 是空的或不完整。請重新安裝官方驅動後再試'))
        _, size, _, n = struct.unpack('<4I', head)
        if not 0 < n < 64 * 1024 * 1024:
            raise ValueError(_t('這不是官方驅動的 app.asar'))
        try:
            node = json.loads(f.read(n).decode('utf-8'))
            for part in ASAR_DIR:
                node = node['files'][part]
        except (ValueError, KeyError, TypeError):
            raise ValueError(_t('在這個檔案裡找不到原廠燈效'))
        out = {}
        for name, info in node['files'].items():
            if 'offset' in info:
                f.seek(8 + size + int(info['offset']))
                out[name] = f.read(int(info['size']))
        return out


def _read_dir(path):
    out = {}
    for name in os.listdir(path):
        if name.lower().endswith(('.le', '.json')):
            with open(os.path.join(path, name), 'rb') as f:
                out[name] = f.read()
    return out


def read_effects(path):
    """path 可以是 app.asar，或放 .le 檔的資料夾。回傳 (燈效清單, 讀不了的檔名)；其他型號專用的會略過。"""
    files = _read_dir(path) if os.path.isdir(path) else _read_asar(path)
    info = {}
    order = ['lelist.json', 'lelist_zh.json', 'lelist_en.json']      # 後面的名稱優先
    if LANG != 'en':
        order = ['lelist.json', 'lelist_en.json', 'lelist_zh.json']
    for name in order:
        try:
            for x in json.loads(files[name].decode('utf-8-sig')):
                info.setdefault(x['GUID'].upper(), {}).update(x)
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    effects, bad = [], []
    for name in sorted(files):
        if not name.lower().endswith('.le'):
            continue
        guid = name[:-3]
        meta = info.get(guid.upper(), {})
        if meta.get('LeCate') not in (None, '', GK87_CATE, str(GK87_CATE)):
            continue
        try:
            _, body = cmf.decode(files[name])
            le = json.loads(body.decode('utf-8'))
            if not isinstance(le.get('LEConfigs'), list):
                raise ValueError(name)
        except (ValueError, AttributeError, struct.error):
            bad.append(name)
            continue
        le['GUID'] = guid
        name = str(meta.get('Name') or le.get('Name') or guid[:8])
        le['Name'] = name.translate(_S2T) if LANG == 'zh-TW' else name
        effects.append(le)
    return effects, bad
