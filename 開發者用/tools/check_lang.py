"""檢查翻譯有沒有漏掉或寫錯。改了程式裡的文字之後執行：
  python 開發者用/tools/check_lang.py

程式碼裡每一個 _t('…') 都應該在 gk87tool/lang/en.json 和 zh-CN.json 裡有對應的翻譯，
而且 %s、%d 這類代入符號的種類和順序要一樣。農曆用字在英文版維持中文，所以不檢查。
"""
import ast
import glob
import json
import os
import re
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
MARK = re.compile(r'%(?:%|0?\d*\.?\d*[a-zA-Z])')
KEEP_ZH = ('%s年 %s%s', '%s年（%s）')


def strings():
    out = {}
    for path in glob.glob(os.path.join(ROOT, 'gk87tool', '**', '*.py'), recursive=True):
        with open(path, encoding='utf-8') as f:
            tree = ast.parse(f.read())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == '_t':
                try:
                    out.setdefault(ast.literal_eval(n.args[0]), os.path.basename(path))
                except ValueError:          # _t(變數)：不是固定文字
                    pass
    with open(os.path.join(ROOT, 'resources', 'effects.json'), encoding='utf-8') as f:
        for e in json.load(f):
            out.setdefault(e['Name'], 'effects.json')
    return out


def check(lang):
    with open(os.path.join(ROOT, 'gk87tool', 'lang', lang + '.json'), encoding='utf-8') as f:
        table = json.load(f)
    bad = []
    for s, where in strings().items():
        if lang == 'en' and (where == 'lunar.py' or s in KEEP_ZH):
            continue
        t = table.get(s)
        if t is None:
            bad.append('%s 沒有翻譯（%s）：%s' % (lang, where, s[:60]))
        elif MARK.findall(s) != MARK.findall(t):
            bad.append('%s 代入符號不同（%s）：%s' % (lang, where, s[:60]))
    return bad


if __name__ == '__main__':
    problems = check('en') + check('zh-CN')
    print('\n'.join(problems) or '翻譯都齊全')
    sys.exit(1 if problems else 0)
