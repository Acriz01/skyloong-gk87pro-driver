"""使用者資料：各層設定、巨集、自訂燈效、備份。

資料預設放在程式資料夾裡的「使用者資料」，方便整個資料夾一起備份。
設定檔沿用官方的 JSON 格式（KeySet / FnKeySet / ModeLE ...），所以可以和官方驅動互相轉換。

「使用者資料」裡有什麼：
  settings.json        介面設定（旋鈕裝在哪、螢幕亮度、哪一層寫入過…）
  設定檔/<型號>/        每一層一個 JSON（layer1、layer2、layer3、standard）
  巨集/<GUID>.json      每個巨集一個檔
  自訂燈效/<GUID>.json  使用者匯入的燈效
  備份/                 每次寫入前自動存一份，保留最近 60 份
  執行記錄.txt          操作過程記錄（ui/app.py 寫的），出問題時看這個
把整個程式資料夾給別人時，記得先刪掉「使用者資料」，裡面是你自己的設定。

鍵盤沒辦法把設定讀回電腦，所以這裡存的是「電腦這邊認為鍵盤裡應該是什麼」；
written_state() 用指紋判斷畫面上的設定和上次寫進鍵盤的是不是一樣。
"""
import copy
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import threading
import time

from . import cmf
from . import macros as M
from . import protocol as P
from .builder import parse_hex, MACRO_DRIVER_VALUE
from .i18n import _t

# 層代碼 → 檔名、顯示名稱
LAYER_FILES = {P.MODE_LAYER1: 'layer1', P.MODE_LAYER2: 'layer2', P.MODE_LAYER3: 'layer3',
               P.MODE_STANDARD: 'standard'}
LAYER_TITLES = {P.MODE_LAYER1: _t('板載層 1（Win）'), P.MODE_LAYER2: _t('板載層 2（Mac）'), P.MODE_LAYER3: _t('板載層 3'),
                P.MODE_STANDARD: _t('標準層')}


def app_dir():
    """程式資料夾（run_gk87pro.pyw 所在的地方）。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _writable(d):
    """這個資料夾能不能寫入（例如放在唯讀的隨身碟或 Program Files 時不行）。"""
    try:
        os.makedirs(d, exist_ok=True)
        test = os.path.join(d, '.write_test')
        with open(test, 'w') as f:
            f.write('1')
        os.remove(test)
        return True
    except OSError:
        return False


def default_root():
    """使用者資料的位置：優先放在程式資料夾裡，不能寫入時改放 %APPDATA%\\GK87Pro驅動。"""
    d = os.path.join(app_dir(), '使用者資料')
    if _writable(d):
        return d
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    d = os.path.join(base, 'GK87Pro驅動')
    os.makedirs(d, exist_ok=True)
    return d


def _dump(obj, path):
    """先寫到暫存檔再換名字，寫到一半當機也不會把舊檔弄壞。
    暫存檔名含程式編號，同時開兩個本程式也不會互相搶同一個暫存檔。"""
    tmp = '%s.%d-%d.tmp' % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        for i in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:      # Windows 的防毒或索引程式偶爾會短暫鎖住檔案，等一下再試
                if i == 4:
                    raise
                time.sleep(0.1 * (i + 1))
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _load(path, default=None):
    """讀 JSON，檔案不存在或壞掉時回傳 default（utf-8-sig：容許記事本存檔時加的 BOM）。"""
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _load_own(path, on_problem=None):
    """讀本程式自己的設定檔。不存在時回傳 None。
    只是暫時讀不到（被防毒鎖住）就重試，還是不行就丟 OSError；內容壞掉則改名保留、回報，再回傳 None。
    絕對不能「讀不到就當成沒有」，否則會被預設值蓋掉，使用者的設定就不見了。"""
    for i in range(5):
        try:
            with open(path, encoding='utf-8-sig') as f:
                obj = json.load(f)
            if isinstance(obj, dict):
                return obj
            break
        except FileNotFoundError:
            return None
        except ValueError:
            break
        except OSError:
            if i == 4:
                raise
            time.sleep(0.1 * (i + 1))
    keep = '%s.壞掉-%s' % (path, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
    os.replace(path, keep)
    if on_problem:
        on_problem(_t('設定檔「%s」內容壞掉，已改名保留成「%s」，先用預設值。可以到「備份與匯入」還原。')
                   % (os.path.basename(path), os.path.basename(keep)))
    return None


def safe_guid(guid):
    """巨集、燈效的編號會拿來當檔名；別人給的檔案可能亂寫（例如 ..\\..\\某檔案），只收正常的編號。"""
    g = str(guid or '')
    if not re.match(r'^[0-9A-Za-z_{}\-]{1,64}$', g):
        raise ValueError(_t('檔案裡的編號不正常：%s') % g[:40])
    return g


def fingerprint(profile, macro_tasks_fn=None):
    """設定內容的指紋（判斷鍵盤裡的設定是不是最新的）。"""
    data = {'p': profile}
    if macro_tasks_fn:
        g = sorted({(ks.get('Task') or {}).get('Data', {}).get('GUID', '') for ks in
                    (profile.get('KeySet') or []) + (profile.get('FnKeySet') or [])
                    if (ks.get('Task') or {}).get('Type') == 'Macro'})
        data['m'] = [(x, macro_tasks_fn(x)) for x in g]
    return hashlib.sha1(json.dumps(data, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


# --------------------------------------------------------------- 設定檔操作
# 這些函式直接修改 profile（官方 JSON 格式的一層設定），改完要呼叫 Store.save_profile 才會存檔。
# logic＝按鍵的 LogicCode（見 models.Key）；fn=True 代表「按住 Fn 時」那一份。
def _entries(profile, fn):
    """一般層或 Fn 層的按鍵清單（沒有時建立空清單）。"""
    name = 'FnKeySet' if fn else 'KeySet'
    if not isinstance(profile.get(name), list):
        profile[name] = []
    return profile[name]


def find_entry(profile, logic, fn=False):
    """找某顆鍵的設定。官方檔案偶爾有重複的條目，以最後一個為準（和官方寫入時的結果相同）。"""
    for ks in reversed(_entries(profile, fn)):
        try:
            if int(ks.get('Index')) == logic:
                return ks
        except (TypeError, ValueError):
            continue
    return None


def get_value(profile, logic, fn=False):
    """某顆鍵的功能數值（整數），沒設定時回傳 None。"""
    e = find_entry(profile, logic, fn)
    if e is None:
        return None
    return parse_hex(e.get('DriverValue'))


def set_value(profile, logic, value, fn=False, macro=None):
    """設定一個按鍵。macro = {'GUID','Repeats','StopMode'} 只在 value 是巨集時使用。"""
    e = find_entry(profile, logic, fn)
    if e is None:
        e = {'Index': logic, 'MenuPID': '', 'MenuID': '', 'MenuName': '', 'DriverValue': '0x02000000'}
        _entries(profile, fn).append(e)
    e['DriverValue'] = '0x%08X' % (value & 0xFFFFFFFF)
    if value == MACRO_DRIVER_VALUE and macro:
        e['Task'] = {'Type': 'Macro', 'Data': {'Type': 'Macro', 'GUID': macro['GUID'],
                                               'Repeats': int(macro.get('Repeats', 1)),
                                               'StopMode': int(macro.get('StopMode', 1))}}
    elif isinstance(e.get('Task'), dict) and e['Task'].get('Type') == 'Macro':
        e['Task'] = {'Type': '', 'Data': {'Type': 'Macro', 'GUID': '', 'Repeats': 1, 'StopMode': 1}}
    return e


def get_macro(profile, logic, fn=False):
    """某顆鍵指定的巨集 {'GUID','Repeats','StopMode'}，不是巨集時回傳 None。"""
    e = find_entry(profile, logic, fn)
    if e and isinstance(e.get('Task'), dict) and e['Task'].get('Type') == 'Macro':
        return e['Task'].get('Data') or {}
    return None


def get_key_le(profile, logic):
    """某顆鍵的「按鍵觸發燈效」GUID（沒有時是空字串）。"""
    e = find_entry(profile, logic, False)
    if e and isinstance(e.get('KeyLE'), dict):
        return e['KeyLE'].get('GUID') or ''
    return ''


def set_key_le(profile, logic, guid, name=''):
    """設定或取消（guid 給空字串）某顆鍵的按鍵觸發燈效。"""
    e = find_entry(profile, logic, False)
    if e is None:
        return
    e['KeyLE'] = {'GUID': guid or '', 'Name': name or ''}


def mode_le(profile):
    """這一層的燈效設定（沒有時建立空的）。GUID 空字串＝自訂固定顏色（LESet／LEData）。"""
    if not isinstance(profile.get('ModeLE'), dict):
        profile['ModeLE'] = {'GUID': '', 'Name': '', 'LESet': {}}
    return profile['ModeLE']


# --------------------------------------------------------------- Store
class Store(object):
    """使用者資料的總管。介面上的 app.store 就是它。"""

    def __init__(self, root=None):
        self.root = root or default_root()
        for sub in ('設定檔', '巨集', '自訂燈效', '備份'):
            os.makedirs(os.path.join(self.root, sub), exist_ok=True)
        self.problems = []              # 開啟時發現的問題（介面會顯示）
        self.on_problem = self.problems.append
        self.sim = False                # 連著模擬鍵盤時是 True：寫入狀態另外記，不混進真的鍵盤
        self._sim_written = {}
        self._views = {}
        self.settings_path = os.path.join(self.root, 'settings.json')
        self.settings = _load_own(self.settings_path, self.on_problem) or {}
        self._macros = None

    @property
    def effects_dir(self):
        return os.path.join(self.root, '自訂燈效')

    def save_settings(self):
        _dump(self.settings, self.settings_path)

    # ---------------- 層設定
    def _profile_path(self, model_id, mode):
        d = os.path.join(self.root, '設定檔', str(model_id))
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, LAYER_FILES[mode] + '.json')

    def profile(self, model, mode):
        """讀某一層的設定；第一次使用時用官方預設建立。"""
        p = _load_own(self._profile_path(model.id, mode), lambda m: self.on_problem(m))
        if p is None:
            p = model.default_profile(mode)
            self.save_profile(model, mode, p)
        p['ModeIndex'] = mode
        return p

    def view(self, model, mode):
        """和 profile() 一樣，但只給「看」用、不可以修改：檔案沒變就用記憶體裡的，畫鍵盤圖時不用每顆鍵都讀一次檔。"""
        path = self._profile_path(model.id, mode)
        try:
            st = os.stat(path)
            sig = (st.st_mtime_ns, st.st_size)
        except OSError:
            sig = None
        c = self._views.get(path)
        if c is None or sig is None or c[0] != sig:
            c = self._views[path] = (sig, self.profile(model, mode))
        return c[1]

    def save_profile(self, model, mode, profile):
        self._views.clear()
        profile['ModeIndex'] = mode
        _dump(profile, self._profile_path(model.id, mode))

    def reset_profile(self, model, mode):
        """把某一層恢復成官方預設（只改電腦裡的，要寫入鍵盤才會生效）。"""
        p = model.default_profile(mode)
        self.save_profile(model, mode, p)
        return p

    def backup(self, model, mode, profile, reason='寫入前'):
        """存一份備份（連同用到的巨集），檔名含時間、型號、層、原因。"""
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        path = os.path.join(self.root, '備份', '%s_%s_%s_%s.json' % (stamp, model.id, LAYER_FILES[mode], reason))
        _dump({'model': model.id, 'mode': mode, 'profile': profile,
               'macros': {g: self.macros().get(g) for g in self.used_macros(profile)}}, path)
        # 只留最近 60 份
        files = sorted(glob.glob(os.path.join(self.root, '備份', '*.json')))
        for old in files[:-60]:
            try:
                os.remove(old)
            except OSError:
                pass
        return path

    def list_backups(self, model):
        files = sorted(glob.glob(os.path.join(self.root, '備份', '*_%s_*.json' % model.id)), reverse=True)
        return files

    def written_key(self, model, mode):
        return '%s:%s' % (model.id, mode)

    def _written(self):
        return self._sim_written if self.sim else self.settings.setdefault('written', {})

    def mark_writing(self, model, mode):
        """開始寫入前先記「還沒寫完」：中途失敗、拔線、關掉程式時，首頁才不會還顯示「鍵盤裡是最新的」。"""
        w = self._written()
        old = w.get(self.written_key(model, mode)) or {}
        w[self.written_key(model, mode)] = {'fp': '', 'time': old.get('time', ''), 'incomplete': True}
        self.save_settings()

    def mark_written(self, model, mode, profile, fp=None):
        """寫入成功後記下指紋和時間，首頁用它顯示「鍵盤裡是最新的」。fp＝開始寫入時算好的指紋。"""
        self._written()[self.written_key(model, mode)] = {
            'fp': fp or fingerprint(profile, self.macro_tasks),
            'time': datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}
        self.save_settings()

    def written_state(self, model, mode, profile):
        """回傳 ('same'|'changed'|'never'|'incomplete', 上次寫入時間)。"""
        w = self._written().get(self.written_key(model, mode))
        if not w:
            return 'never', ''
        if w.get('incomplete'):
            return 'incomplete', w.get('time', '')
        same = w.get('fp') == fingerprint(profile, self.macro_tasks)
        return ('same' if same else 'changed'), w.get('time', '')

    # ---------------- 巨集
    def macros(self):
        """所有巨集 {GUID: 巨集}；第一次呼叫時從資料夾讀進來，之後用記憶體裡的。"""
        if self._macros is None:
            self._macros = {}
            for fn in glob.glob(os.path.join(self.root, '巨集', '*.json')):
                m = _load(fn)
                if isinstance(m, dict) and m.get('GUID'):
                    m['Tasks'] = [tuple(t) for t in m.get('Tasks', [])]
                    self._macros[m['GUID']] = m
        return self._macros

    def save_macro(self, m):
        safe_guid(m['GUID'])
        self.macros()[m['GUID']] = m
        _dump({'GUID': m['GUID'], 'Name': m['Name'], 'Tasks': [list(t) for t in m['Tasks']]},
              os.path.join(self.root, '巨集', m['GUID'] + '.json'))

    def delete_macro(self, guid):
        self.macros().pop(guid, None)
        try:
            os.remove(os.path.join(self.root, '巨集', guid + '.json'))
        except OSError:
            pass

    def macro_tasks(self, guid):
        """某個巨集的動作清單（給 builder 用的 macro_lookup），找不到回傳 None。"""
        m = self.macros().get(guid)
        return list(m['Tasks']) if m else None

    def used_macros(self, profile):
        """這一層用到的巨集 GUID 清單。"""
        out = []
        for ks in (profile.get('KeySet') or []) + (profile.get('FnKeySet') or []):
            t = ks.get('Task') or {}
            if t.get('Type') == 'Macro':
                g = (t.get('Data') or {}).get('GUID')
                if g and g not in out:
                    out.append(g)
        return out

    def macro_users(self, model, guid):
        """哪些層、哪些鍵用了這個巨集。"""
        res = []
        for mode in (P.MODE_LAYER1, P.MODE_LAYER2, P.MODE_LAYER3):
            p = self.profile(model, mode)
            for ks in (p.get('KeySet') or []) + (p.get('FnKeySet') or []):
                t = ks.get('Task') or {}
                if t.get('Type') == 'Macro' and (t.get('Data') or {}).get('GUID') == guid:
                    res.append((mode, int(ks['Index'])))
        return res

    # ---------------- 匯出／匯入
    def export_bundle(self, path, model):
        """把所有層和用到的巨集存成一個檔（本程式自己的格式），換電腦時用 import_bundle 讀回來。"""
        layers = {}
        used = []
        for mode in (P.MODE_LAYER1, P.MODE_LAYER2, P.MODE_LAYER3, P.MODE_STANDARD):
            p = self.profile(model, mode)
            layers[LAYER_FILES[mode]] = p
            used += [g for g in self.used_macros(p) if g not in used]
        bundle = {'format': 'GK87Pro驅動設定', 'version': 1, 'model': model.id,
                  'time': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                  'layers': layers,
                  'macros': [dict(self.macros()[g], Tasks=[list(t) for t in self.macros()[g]['Tasks']])
                             for g in used if g in self.macros()]}
        _dump(bundle, path)

    @staticmethod
    def bundle_model(path):
        """匯出檔是哪個型號的（不是本程式的匯出檔時回傳 None）。"""
        b = _load(path)
        return b.get('model') if isinstance(b, dict) else None

    def import_bundle(self, path, model):
        """讀回 export_bundle 存的檔。回傳 (匯入幾層, 幾個巨集)。"""
        b = _load(path)
        if not isinstance(b, dict) or b.get('format') != 'GK87Pro驅動設定':
            raise ValueError(_t('這不是本程式匯出的設定檔'))
        # 全部檢查過才開始存，不要匯入到一半才發現檔案有問題
        layers = b.get('layers') or {}
        if not isinstance(layers, dict) or not all(isinstance(v, dict) for v in layers.values()):
            raise ValueError(_t('設定檔內容不完整'))
        for m in b.get('macros') or []:
            if not isinstance(m, dict) or 'Name' not in m:
                raise ValueError(_t('設定檔裡的巨集不完整'))
            safe_guid(m.get('GUID'))
        for m in b.get('macros') or []:
            m['Tasks'] = [tuple(t) for t in m.get('Tasks', [])]
            self.save_macro(m)
        n = 0
        for mode, name in LAYER_FILES.items():
            if name in (b.get('layers') or {}):
                self.save_profile(model, mode, b['layers'][name])
                n += 1
        return n, len(b.get('macros') or [])

    def import_official(self, model, base=None):
        """匯入官方驅動（GK6+）存在電腦裡的設定與巨集。

        官方資料夾結構（%APPDATA%\\GK6XPlus-CMS\\Account\\0）：
          Macro\\*.cms                巨集
          LE\\*.le                    使用者的燈效
          Devices\\<型號>\\*.cmf        各層設定（裡面的 ModeIndex 說明是哪一層）
        全部都是 cmf.py 那種加密格式。匯入前會先備份本程式原本的設定。"""
        base = base or os.path.join(os.environ.get('APPDATA', ''), 'GK6XPlus-CMS', 'Account', '0')
        report = {'layers': [], 'macros': 0, 'effects': 0, 'problems': []}
        if not os.path.isdir(base):
            raise IOError(_t('找不到官方驅動的資料夾：%s') % base)
        for fn in glob.glob(os.path.join(base, 'Macro', '*.cms')):
            try:
                info = M.parse_cms_text(cmf.read_text(fn))
                guid = info['GUID'] or os.path.splitext(os.path.basename(fn))[0]
                self.save_macro({'GUID': guid, 'Name': info['Name'] or guid[:8], 'Tasks': info['tasks']})
                report['macros'] += 1
            except Exception as e:  # noqa
                report['problems'].append(_t('%s：%s') % (os.path.basename(fn), e))
        for fn in glob.glob(os.path.join(base, 'LE', '*.le')):
            try:
                j = json.loads(cmf.read_text(fn))
                j.setdefault('GUID', os.path.splitext(os.path.basename(fn))[0])
                os.makedirs(self.effects_dir, exist_ok=True)
                _dump(j, os.path.join(self.effects_dir, safe_guid(j['GUID']).upper() + '.json'))
                report['effects'] += 1
            except Exception as e:  # noqa
                report['problems'].append(_t('%s：%s') % (os.path.basename(fn), e))
        ddir = os.path.join(base, 'Devices', str(model.id))
        for fn in glob.glob(os.path.join(ddir, '*.cmf')):
            try:
                p = json.loads(cmf.read_text(fn))
                mode = int(p.get('ModeIndex', -1))
                if mode in LAYER_FILES:
                    self.backup(model, mode, self.profile(model, mode), '匯入前')
                    self.save_profile(model, mode, p)
                    report['layers'].append(LAYER_TITLES[mode])
            except Exception as e:  # noqa
                report['problems'].append(_t('%s：%s') % (os.path.basename(fn), e))
        self._macros = None
        return report
