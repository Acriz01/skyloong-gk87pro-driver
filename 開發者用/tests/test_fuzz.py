"""大量隨機設定：本程式 vs 官方程式碼，逐位元組比對。

testdata/fuzz 有 258 組隨機產生的設定（包含官方驅動的 183 個燈效、各種巨集），
每組都附上官方驅動程式碼算出的標準答案（*.packets.json）。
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

UD = os.path.join(DATA, 'ud_fuzz', 'Account', '0')
FZ = os.path.join(DATA, 'fuzz')


def macro_lookup(guid):
    p = os.path.join(UD, 'Macro', guid + '.cms')
    return M.parse_cms_text(cmf.read_text(p))['tasks'] if os.path.exists(p) else None


_le_cache = {}


def le_lookup(guid):
    if guid not in _le_cache:
        p = os.path.join(UD, 'LE', guid + '.le')
        _le_cache[guid] = json.loads(cmf.read_text(p)) if os.path.exists(p) else None
    return _le_cache[guid]


def main():
    names = sorted(f[:-5] for f in os.listdir(FZ) if f.endswith('.json') and not f.endswith('.packets.json'))
    passed = failed = errored = 0
    for name in names:
        case = _load_json(os.path.join(FZ, name + '.json'))
        gold = _load_json(os.path.join(FZ, name + '.packets.json'))
        try:
            mine = [protocol.q_matrix()] + builder.build_layer_packets(case['profile'], 16, 8, macro_lookup, le_lookup)
        except builder.BuildError as e:
            errored += 1
            print('BUILD-ERROR %s: %s（官方會送出 %d 包）' % (name, e, len(gold)))
            continue
        mh = [p.hex() for p in mine]
        if mh == gold:
            passed += 1
        else:
            failed += 1
            for i, (a, b) in enumerate(zip(gold, mh)):
                if a != b:
                    print('FAIL %s 第 %d 包\n  官方 %s\n  本程 %s' % (name, i, a, b))
                    break
            else:
                print('FAIL %s 封包數不同：官方 %d / 本程式 %d' % (name, len(gold), len(mh)))
    print('通過 %d，不同 %d，事先擋下 %d（共 %d 組）' % (passed, failed, errored, len(names)))
    return failed == 0


if __name__ == '__main__':
    if not HAVE_DATA:
        print('沒有 testdata（含原廠檔案，不隨程式提供），略過')
        sys.exit(SKIPPED)
    sys.exit(0 if main() else 1)
