"""燈效庫與預覽。

燈效結構（和官方 .le 檔解開後的 JSON 相同，所以能匯入官方燈效檔）：
  Frames:    每一格畫面亮哪些燈（Data 的鍵是燈的位置編號 LocationCode）
  LEConfigs: 每組燈的顏色與變化方式
             Type 0 = 固定顏色
             Type 1 = 彩虹變色（Count 越小變得越快）
             Type 2 = 呼吸（Count 控制快慢，StayCount 控制亮著／暗著停多久）
預覽照官方 cmleplayer.js 的規則模擬（每 50 毫秒一格），實際鍵盤效果以鍵盤為準。

燈效從哪裡來（Library.get 的尋找順序）：
  1. 使用者資料／自訂燈效／<GUID>.json   使用者匯入的官方 .le 檔
  2. resources/effects.json              內建燈效，為這個程式另外做的（開發者用/tools/make_effects.py 產生）
"""
import colorsys
import copy
import json
import os

from .models import builtin_effects
from .builder import parse_hex
from .i18n import _t



class Library(object):
    """燈效庫：列出可用燈效、依 GUID 取出燈效內容。"""

    def __init__(self, user_dir=None):
        self._builtin = {e['GUID'].upper(): e for e in builtin_effects()}
        self.items = [{'GUID': e['GUID'], 'Name': _t(e['Name'])} for e in builtin_effects()]
        self.by_guid = {x['GUID'].upper(): x for x in self.items}
        self.user_dir = user_dir
        self._cache = {}

    def recommended(self):
        """清單上所有的燈效：我匯入的＋內建的。"""
        return list(self.items)

    def name(self, guid):
        """燈效的顯示名稱；找不到時回傳一段說明文字。"""
        if not guid:
            return ''
        x = self.by_guid.get(guid.upper())
        if x:
            return x['Name']
        le = self.get(guid)
        return le.get('Name', guid) if le else _t('（找不到的燈效 %s）') % guid[:8]

    def get(self, guid):
        """依 GUID 取出燈效 JSON（dict），找不到回傳 None。尋找順序見檔案開頭。"""
        if not guid:
            return None
        g = guid.upper()
        if g in self._cache:
            return self._cache[g]
        if self.user_dir:
            p = os.path.join(self.user_dir, g + '.json')
            if os.path.exists(p):
                with open(p, encoding='utf-8') as f:
                    self._cache[g] = json.load(f)
                return self._cache[g]
        le = self._builtin.get(g)
        self._cache[g] = copy.deepcopy(le) if le is not None else None
        return self._cache[g]

    def repair(self, profile, default):
        """設定裡指定的燈效如果這台電腦沒有（例如匯入官方設定，但沒有原廠燈效檔），換成 default 這一層的預設燈效，
        否則整層都不能寫入。直接修改 profile，回傳換掉幾個。"""
        def missing(d):
            return isinstance(d, dict) and d.get('GUID') and self.get(d['GUID']) is None
        n = 0
        if missing(profile.get('ModeLE')) and default.get('ModeLE'):
            profile['ModeLE'] = copy.deepcopy(default['ModeLE'])
            n += 1
        lst = profile.get('DriverLE')
        for i, d in enumerate(lst if isinstance(lst, list) else []):
            if missing(d):
                new = (default.get('DriverLE') or [])[i:i + 1]
                lst[i] = copy.deepcopy(new[0]) if new else {'GUID': '', 'Name': ''}
                n += 1
        for ks in profile.get('KeySet') or []:
            if missing(ks.get('KeyLE')):
                ks['KeyLE'] = {'GUID': '', 'Name': ''}
                n += 1
        return n

    def add_user_effect(self, le_json):
        """匯入官方 .le 檔後存到使用者燈效資料夾。"""
        if not self.user_dir:
            raise IOError(_t('沒有使用者燈效資料夾'))
        from .store import safe_guid
        os.makedirs(self.user_dir, exist_ok=True)
        g = safe_guid(le_json['GUID']).upper()
        with open(os.path.join(self.user_dir, g + '.json'), 'w', encoding='utf-8') as f:
            json.dump(le_json, f, ensure_ascii=False)
        self._cache.pop(g, None)
        if g not in self.by_guid:
            item = {'GUID': g, 'Name': le_json.get('Name', g), 'user': True}
            self.items.insert(0, item)
            self.by_guid[g] = item
        return g

    def load_user_effects(self):
        """程式啟動時把使用者匯入過的燈效加回清單。"""
        if not self.user_dir or not os.path.isdir(self.user_dir):
            return
        for fn in os.listdir(self.user_dir):
            if fn.lower().endswith('.json'):
                try:
                    with open(os.path.join(self.user_dir, fn), encoding='utf-8') as f:
                        j = json.load(f)
                    g = (j.get('GUID') or fn[:-5]).upper()
                    if g not in self.by_guid:
                        item = {'GUID': g, 'Name': j.get('Name', g), 'user': True}
                        self.items.insert(0, item)
                        self.by_guid[g] = item
                except (ValueError, OSError, KeyError):
                    continue


def rgb_of(v):
    """'0xFF8800' 或 'FF8800' → (255, 136, 0)。"""
    n = parse_hex(v)
    if n is None:
        return (0, 0, 0)
    return ((n >> 16) & 0xFF, (n >> 8) & 0xFF, n & 0xFF)


def hex_rgb(rgb):
    """(255, 136, 0) → '#ff8800'（tkinter 用的顏色格式）。"""
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(round(c)))) for c in rgb)


class Player(object):
    """燈效預覽：next_frame() 回傳 {燈位置: (r,g,b)}。"""

    def __init__(self, le_json, color_override=None):
        le = copy.deepcopy(le_json or {})
        frames = []
        for fr in le.get('Frames') or []:
            cnt = fr.get('Count', 1)
            n = int(cnt) if isinstance(cnt, (int, float)) and not isinstance(cnt, bool) else 1
            frames.extend([fr] * max(n, 0))
        self.frames = frames or [{'Data': {}}]
        self.configs = []
        for i, c in enumerate(le.get('LEConfigs') or []):
            c = dict(c)
            if color_override and i < len(color_override) and color_override[i].get('Color'):
                c['Color'] = color_override[i]['Color']
            r, g, b = rgb_of(c.get('Color'))
            keys = set()
            for k in c.get('Keys') or []:
                try:
                    keys.add(int(k) if k is not None else 0)
                except (TypeError, ValueError):
                    pass
            st = {'keys': keys, 'type': int(c.get('Type') or 0), 'rgb': (r, g, b)}
            cnt = c.get('Count') or 1
            try:
                cnt = float(cnt)
            except (TypeError, ValueError):
                cnt = 1.0
            if st['type'] == 2:
                h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
                st.update(h=h, s=s, lmax=l, l=0.0, step=(l / cnt if cnt else l), phase=0,
                          stay=int(c.get('StayCount') or 0), stay_left=int(c.get('StayCount') or 0))
                st['rgb'] = (0, 0, 0)   # 呼吸從暗開始（官方 InitSimpleLE 也是）
            elif st['type'] == 1:
                st['hue_step'] = 360.0 / cnt if cnt else 0
            self.configs.append(st)
        self.index = 0

    def _color_for(self, key, base):
        """這個燈屬於哪條顏色規則就用那條的顏色，都不屬於時用畫面裡寫的顏色。"""
        for st in self.configs:
            if key in st['keys']:
                return st['rgb']
        return base

    def next_frame(self):
        fr = self.frames[self.index % len(self.frames)]
        self.index += 1
        out = {}
        for k, v in (fr.get('Data') or {}).items():
            try:
                key = int(k)
            except ValueError:
                continue
            out[key] = self._color_for(key, rgb_of(v))
        # 更新下一格的顏色（照官方 getLEframe 的順序：先套色，再變化）
        for st in self.configs:
            if st['type'] == 1:
                r, g, b = st['rgb']
                h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                h = ((round(h * 360 + 0.5) + st['hue_step']) % 360) / 360.0
                r2, g2, b2 = colorsys.hsv_to_rgb(h, s, v)
                st['rgb'] = (r2 * 255, g2 * 255, b2 * 255)
            elif st['type'] == 2:
                # 呼吸分四段：0 變亮 → 1 亮著停留 → 2 變暗 → 3 暗著停留 → 回到 0
                ph = st['phase']
                if ph == 0:
                    st['l'] += st['step']
                    if st['l'] >= st['lmax']:
                        st['l'] = st['lmax']
                        st['phase'] = 1
                elif ph == 1:
                    st['l'] = st['lmax']
                    st['stay_left'] -= 1
                    if st['stay_left'] <= 0:
                        st['phase'] = 2
                        st['stay_left'] = st['stay']
                elif ph == 2:
                    st['l'] -= st['step']
                    if st['l'] <= 0:
                        st['l'] = 0
                        st['phase'] = 3
                else:
                    st['l'] = 0
                    st['stay_left'] -= 1
                    if st['stay_left'] <= 0:
                        st['phase'] = 0
                        st['stay_left'] = st['stay']
                r2, g2, b2 = colorsys.hls_to_rgb(st['h'], st['l'], st['s'])
                st['rgb'] = (r2 * 255, g2 * 255, b2 * 255)
        return out


def static_frame(led_data):
    """自訂固定顏色 {位置: '0xRRGGBB'} → 預覽用的 {位置: (r, g, b)}。"""
    return {int(k): rgb_of(v) for k, v in (led_data or {}).items() if str(k).lstrip('-').isdigit()}
