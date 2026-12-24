"""多國語言：繁體中文（原文）、簡體中文、英文。

程式碼裡的文字一律寫繁體中文，外面包 _t()：
    ttk.Button(h, text=_t('連線'))
    _t('已連線：%s') % name          先翻譯、再代入內容
_t() 到 gk87tool/lang/<語言>.json 查翻譯，查不到就顯示原文，所以少翻一句不會出錯。

語言在程式啟動時決定一次（很多文字在載入時就建立好了），換語言要重新載入（ui/app.py 的 set_language）。
順序：環境變數 GK87_LANG → settings.json 的 language → Windows 顯示語言。

檔案名稱、資料夾名稱、存進設定檔的識別文字不要包 _t()，否則換語言後會找不到原本的檔案。
改了文字之後，用 開發者用/tools/check_lang.py 檢查有沒有漏翻。
"""
import json
import locale
import os
import sys

LANGS = [('zh-TW', '繁體中文'), ('zh-CN', '简体中文'), ('en', 'English')]
_HERE = os.path.dirname(os.path.abspath(__file__))


def _from_settings():
    roots = [os.path.join(os.path.dirname(_HERE), '使用者資料')]
    if os.environ.get('APPDATA'):
        roots.append(os.path.join(os.environ['APPDATA'], 'GK87Pro驅動'))
    for r in roots:
        try:
            with open(os.path.join(r, 'settings.json'), encoding='utf-8-sig') as f:
                return json.load(f).get('language')
        except (OSError, ValueError, AttributeError):
            continue
    return None


def _from_system():
    name = ''
    if sys.platform == 'win32':
        try:
            import ctypes
            name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), '')
        except Exception:  # noqa
            pass
    name = (name or os.environ.get('LC_ALL') or os.environ.get('LANG') or '').replace('-', '_')
    if name.startswith('zh'):
        return 'zh-CN' if name.startswith(('zh_CN', 'zh_SG', 'zh_Hans')) else 'zh-TW'
    return 'en'


def _pick():
    ok = [k for k, _ in LANGS]
    for v in (os.environ.get('GK87_LANG'), _from_settings()):
        if v in ok:
            return v
    return _from_system()


def _load(lang):
    if lang == 'zh-TW':
        return {}
    try:
        with open(os.path.join(_HERE, 'lang', lang + '.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


LANG = _pick()
TABLE = _load(LANG)


def _t(s):
    """翻譯一句話；沒有翻譯時回傳原文。"""
    return TABLE.get(s, s)
