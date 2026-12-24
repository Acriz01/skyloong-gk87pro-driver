"""比對：本程式產生的封包 == 官方 GK6+ 8.0.3 程式碼產生的封包（逐位元組）。

testdata/testcases 是 5 組手工挑選的設定（預設層、巨集、固定顏色、標準層、自訂顏色），
testdata/golden 是把同樣的設定丟給官方驅動自己的程式碼算出來的標準答案。
改了 builder.py、protocol.py、crc.py 之後一定要跑：全部 PASS 才代表寫進鍵盤的資料和官方一樣。
"""
import json
import os
import sys


def _load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


from _paths import HERE, APP, DATA, HAVE_DATA, SKIPPED  # noqa: E402  程式資料夾、測試資料的位置（見 _paths.py）

from gk87tool import builder, protocol, cmf  # noqa: E402
from gk87tool import macros as M  # noqa: E402

UD = os.path.join(DATA, 'ud', 'Account', '0')
CASES = os.path.join(DATA, 'testcases')
GOLD = os.path.join(DATA, 'golden')


def macro_lookup(guid):
    p = os.path.join(UD, 'Macro', guid + '.cms')
    if not os.path.exists(p):
        return None
    return M.parse_cms_text(cmf.read_text(p))['tasks']


def le_lookup(guid):
    p = os.path.join(UD, 'LE', guid + '.le')
    if not os.path.exists(p):
        return None
    return json.loads(cmf.read_text(p))


def run():
    names = sorted(f[:-5] for f in os.listdir(CASES) if f.endswith('.json'))
    ok = True
    for name in names:
        prof = _load_json(os.path.join(CASES, name + '.json'))
        gold = _load_json(os.path.join(GOLD, name + '.packets.json'))
        mine = [protocol.q_matrix()] + builder.build_layer_packets(prof, 16, 8, macro_lookup, le_lookup)
        mine_hex = [p.hex() for p in mine]
        if mine_hex == gold:
            print('PASS %-18s %3d 個封包完全相同' % (name, len(gold)))
        else:
            ok = False
            print('FAIL %-18s 官方 %d 包 / 本程式 %d 包' % (name, len(gold), len(mine_hex)))
            for i, (a, b) in enumerate(zip(gold, mine_hex)):
                if a != b:
                    print('   第 %d 包不同\n   官方 %s\n   本程 %s' % (i, a, b))
                    break
    return ok


if __name__ == '__main__':
    if not HAVE_DATA:
        print('沒有 testdata（含原廠檔案，不隨程式提供），略過')
        sys.exit(SKIPPED)
    sys.exit(0 if run() else 1)
