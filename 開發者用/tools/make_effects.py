"""產生內建燈效 resources/effects.json。

這些燈效都是為這個程式另外做的，沒有使用原廠的燈效。想改顏色、速度，或加新的燈效，改這裡再執行一次：
  python 開發者用/tools/make_effects.py

燈的位置編號每一排差 22：編號 // 22 是第幾排，編號 % 22 是第幾欄。
顏色規則（LEConfigs）的 Type：0 固定色、1 彩虹（每格轉 360／Count 度）、2 呼吸（Count 控制快慢，StayCount 停留）。
畫面（Frames）的 Data 是哪些燈亮著，Count 是停留幾格；鍵盤大約每 50 毫秒走一格。
"""
import colorsys
import json
import os
import uuid

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
OUT = os.path.join(ROOT, 'resources', 'effects.json')
SPACE = uuid.UUID('8f0d5c1e-6a57-4c1b-9a53-87a0c1f0e870')      # 固定不變，編號才不會每次不同
KNOB_LOC = 129                                                 # 129 以上是旋鈕的格子，沒有燈


def load_keys():
    with open(os.path.join(ROOT, 'resources', 'devices', '656802027.json'), encoding='utf-8') as f:
        return {k[0]: k[2] for k in json.load(f)['keys'] if k[2] < KNOB_LOC}


KEYS = load_keys()
LOCS = sorted(set(KEYS.values()))


def row(loc):
    return loc // 22


def col(loc):
    return loc % 22


def hue(deg, val=1.0):
    r, g, b = colorsys.hsv_to_rgb((deg % 360) / 360.0, 1.0, val)
    return '0x%02x%02x%02x' % (round(r * 255), round(g * 255), round(b * 255))


def frame(locs, count=1):
    return {'Count': count, 'Data': {str(x): '0xffffff' for x in sorted(locs)}}


def config(locs, color, type_=0, count=0, stay=0):
    return {'Keys': sorted(locs), 'Color': color, 'Type': type_, 'Count': count, 'StayCount': stay}


def effect(name, frames, configs):
    return {'GUID': str(uuid.uuid5(SPACE, name)).upper(), 'Name': name, 'Frames': frames, 'LEConfigs': configs}


def groups(fn):
    """依 fn(位置) 的結果把所有的燈分組。"""
    out = {}
    for x in LOCS:
        out.setdefault(fn(x), []).append(x)
    return sorted(out.items())


def rainbow(name, fn, step, count):
    """每一組從不同的顏色開始一起轉，看起來就像彩虹在移動。"""
    return effect(name, [frame(LOCS)], [config(ls, hue(g * step), 1, count) for g, ls in groups(fn)])


def sweep(name, fn, color, width, count=1):
    """一條亮帶掃過整把鍵盤。"""
    vals = sorted({fn(x) for x in LOCS})
    frames = [frame([x for x in LOCS if 0 <= p - fn(x) < width], count)
              for p in range(vals[0], vals[-1] + width)]
    return effect(name, frames, [config(LOCS, color)])


def build():
    out = [
        rainbow('彩虹波浪', col, 18, 72),
        rainbow('彩虹斜紋', lambda x: col(x) + 2 * row(x), 12, 72),
        rainbow('彩虹瀑布', row, 45, 90),
        rainbow('彩虹同步變色', lambda x: 0, 0, 180),
        effect('彩虹直條（不動）', [frame(LOCS)], [config(ls, hue(g * 18)) for g, ls in groups(col)]),
    ]
    for n, c in (('白色', '0xffffff'), ('紅色', '0xff0000'), ('橘色', '0xff6000'), ('金色', '0xffb000'),
                 ('綠色', '0x00ff30'), ('青色', '0x00d0ff'), ('藍色', '0x0040ff'), ('紫色', '0x9000ff')):
        out.append(effect('固定 ' + n, [frame(LOCS)], [config(LOCS, c)]))
    for n, c in (('白色', '0xffffff'), ('紅色', '0xff0000'), ('金色', '0xffb000'), ('藍色', '0x0040ff'),
                 ('紫色', '0x9000ff')):
        out.append(effect('呼吸 ' + n, [frame(LOCS)], [config(LOCS, c, 2, 25, 8)]))
    out += [
        sweep('藍色掃描（左到右）', col, '0x0060ff', 5, 2),
        sweep('紅色掃描（左到右）', col, '0xff1000', 5, 2),
        sweep('綠色掃描（上到下）', row, '0x00ff40', 2, 4),
        sweep('金色斜掃', lambda x: col(x) + 2 * row(x), '0xffa000', 6, 1),
    ]
    game = [KEYS[k] for k in ('W', 'A', 'S', 'D', 'Up Arrow', 'Left Arrow', 'Down Arrow', 'Right Arrow')]
    rest = [x for x in LOCS if x not in game]
    out.append(effect('遊戲鍵突顯（WASD、方向鍵）', [frame(LOCS)], [config(game, '0xff2000'), config(rest, '0x101840')]))
    odd = [x for x in LOCS if (row(x) + col(x)) % 2]
    even = [x for x in LOCS if x not in odd]
    out.append(effect('棋盤交替', [frame(odd, 12), frame(even, 12)],
                      [config(odd, '0x00c0ff'), config(even, '0xff00a0')]))
    rows = [[x for x in LOCS if row(x) == r] for r in range(6)]
    out.append(effect('觸發：由下往上亮起', [frame(sum(rows[5 - i:], []), 2) for i in range(6)],
                      [config(LOCS, '0xffb000')]))
    out.append(effect('觸發：閃兩下', [frame(LOCS, 3), frame([], 3), frame(LOCS, 3), frame([], 3)],
                      [config(LOCS, '0xffffff')]))
    return out


def main():
    data = build()
    assert len({e['GUID'] for e in data}) == len(data)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write('[\n' + ',\n'.join(json.dumps(e, ensure_ascii=False, separators=(',', ':')) for e in data) + '\n]\n')
    print('%d 個燈效，%d 位元組' % (len(data), os.path.getsize(OUT)))


if __name__ == '__main__':
    main()
