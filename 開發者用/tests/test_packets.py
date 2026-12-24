"""寫進鍵盤的封包有沒有被改壞。

下面的指紋是用「已經和官方驅動逐位元組比對過」的 builder.py 算出來的。
改了 builder.py、protocol.py、crc.py 之後指紋不同，代表寫進鍵盤的資料變了，請先弄清楚原因。
如果是故意改預設值或內建燈效，執行「python test_packets.py --print」取得新的指紋。
"""
import hashlib
import sys
import unittest

from _paths import HERE, APP, DATA  # noqa: E402  程式資料夾的位置（見 _paths.py）

from gk87tool import builder, lighting as L, models, protocol as P, store as S  # noqa: E402

TASKS = [('KeyDown', '"Left Ctrl"'), ('KeyDown', '"C"'), ('Delay', '300'), ('KeyUp', '"C"'),
         ('KeyUp', '"Left Ctrl"'), ('LeftDown', ''), ('LeftUp', '')]


def cases():
    lib = L.Library()
    guid = {x['Name']: x['GUID'] for x in lib.items}
    for mid in sorted(models.SUPPORTED):
        m = models.get_model(mid)
        for mode in (P.MODE_STANDARD, P.MODE_LAYER1, P.MODE_LAYER2, P.MODE_LAYER3):
            yield '%d-%d' % (mid, mode), m.default_profile(mode), lib
    m = models.get_model(656802027)
    p = m.default_profile(P.MODE_LAYER3)
    S.set_value(p, 26, 0x0A010001, macro={'GUID': 'M', 'Repeats': 3, 'StopMode': 2})
    S.set_value(p, 32, 0x02000601)
    S.set_value(p, 32, 0x030000E9, fn=True)
    S.set_key_le(p, 10, guid['觸發：閃兩下'])
    S.set_key_le(p, 13, guid['觸發：由下往上亮起'])
    p['ModeLE'] = {'GUID': guid['呼吸 藍色'], 'Params': {'LEConfigs': [{'Color': '0x123456'}]}}
    yield 'custom', p, lib
    p = m.default_profile(P.MODE_LAYER1)
    p['ModeLE'] = {'GUID': '', 'LEData': {'24': '0xff0000', '46': '0x00ff00', '68': '0x0000ff'}}
    yield 'static', p, lib


def digest(p, lib):
    pk = builder.build_layer_packets(p, 16, 8, {'M': TASKS}.get, lib.get)
    return hashlib.sha256(b''.join(pk)).hexdigest()[:20]


EXPECT = {
    '656802027-1': '27a39bfb86c13f876a82',
    '656802027-2': '06d6a8a42be2237cc411',
    '656802027-3': 'af34a3db0f8d98fb12e0',
    '656802027-4': 'e29e208144295881c42b',
    '656802035-1': '27a39bfb86c13f876a82',
    '656802035-2': '5c5980f88bb1280e735b',
    '656802035-3': '470f4719cac79bb0e1e2',
    '656802035-4': 'b59a1df3b3c34f1bc4ed',
    '656802036-1': '27a39bfb86c13f876a82',
    '656802036-2': '8d99b0bf98e4ff8e6f62',
    '656802036-3': 'f2891551c1630f3a82a9',
    '656802036-4': 'a5b3b385772673318d90',
    'custom': '68423e145ebb35765dd1',
    'static': '2f0ecf35c122d7e66119',
}


class PacketTests(unittest.TestCase):
    def test_fingerprints(self):
        for name, p, lib in cases():
            with self.subTest(name):
                self.assertEqual(digest(p, lib), EXPECT[name])


if __name__ == '__main__':
    if '--print' in sys.argv:
        for _n, _p, _l in cases():
            print("    '%s': '%s'," % (_n, digest(_p, _l)))
    else:
        unittest.main(verbosity=2)
