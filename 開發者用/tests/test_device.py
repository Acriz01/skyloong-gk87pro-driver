"""用模擬鍵盤測試連線流程、寫入、主動回報、逾時、匯入匯出（不需要真的鍵盤）。"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from _paths import HERE, APP, DATA  # noqa: E402  程式資料夾、測試資料的位置（見 _paths.py）

from gk87tool import builder, device as D, mock, models, protocol as P, store as S, lighting as L, cmf  # noqa
from gk87tool import macros as M  # noqa
from gk87tool import catalog as C  # noqa
from gk87tool import officialfx as OFX  # noqa


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.be = mock.SimBackend()
        self.events = []
        self.s = D.open_keyboard(self.be, on_event=lambda k, v: self.events.append((k, v)))

    def tearDown(self):
        self.s.close()

    def test_probe(self):
        info = self.s.probe_info
        self.assertEqual(info['ModelID'], 656802035)
        self.assertEqual(info['FWID'], 0x90222510)
        self.assertEqual(self.s.read_matrix(), (16, 8))

    def test_write_layer_matches_builder(self):
        model = models.get_model(656802035)
        lib = L.Library()
        prof = model.default_profile(P.MODE_LAYER2)
        S.set_value(prof, 26, 0x02000601)                  # Q = Ctrl+C
        S.set_value(prof, 14, 0x0A010001, macro={'GUID': 'M1', 'Repeats': 3, 'StopMode': 1})
        tasks = {'M1': [('KeyDown', '"A"'), ('Delay', '10'), ('KeyUp', '"A"')]}
        n = self.s.write_layer(prof, tasks.get, lib.get)
        expect = builder.build_layer_packets(prof, 16, 8, tasks.get, lib.get)
        self.assertEqual(n, len(expect))
        sent = [p for p in self.be.kb.log if not (p[0] == P.CMD_INFO)]
        self.assertEqual(sent, expect)
        self.assertEqual(self.be.kb.mode, P.MODE_LAYER2)
        keys = self.be.kb.layers[(P.MODE_LAYER2, P.CMD_KEYS)]
        self.assertEqual(bytes(keys[26 * 4:26 * 4 + 4]), bytes([0x01, 0x06, 0x00, 0x02]))
        self.assertEqual(bytes(keys[14 * 4:14 * 4 + 4]), bytes([0x00, 0x00, 0x01, 0x0A]))
        macro = self.be.kb.layers[(P.MODE_LAYER2, P.CMD_MACRO)]
        self.assertEqual(macro[0:2], b'\xaa\x55')
        self.assertEqual(macro[4], 4)        # 3 個動作＋自動補的延遲
        self.assertEqual(macro[7], 3)        # 重複 3 次

    def test_unsolicited_mode_change(self):
        self.be.transport.push(bytes([0x0B, 0x03]) + bytes(62))
        time.sleep(0.4)
        self.assertIn(('mode', 3), self.events)

    def test_unsolicited_during_request(self):
        # 回應前先插一個鍵盤主動送的資料
        orig = self.be.kb.handle

        def handle(pkt):
            self.be.transport.push(bytes([0x0B, 0x04]) + bytes(62))
            return orig(pkt)
        self.be.kb.handle = handle
        self.assertEqual(self.s.read_matrix(), (16, 8))
        time.sleep(0.2)
        self.assertIn(('mode', 4), self.events)

    def test_unplug_during_request_fails_fast(self):
        self.be.kb.fail_after = 0

        def broken(ms):
            raise OSError('read error')
        self.s.t.read = broken
        t0 = time.time()
        with self.assertRaises(D.DeviceError):
            self.s.request(P.q_matrix(), timeout=5.0)
        self.assertLess(time.time() - t0, 2.0)

    def test_timeout(self):
        self.be.kb.fail_after = 0
        with self.assertRaises(D.DeviceError):
            self.s.request(P.q_matrix(), timeout=0.5)

    def test_cancel(self):
        model = models.get_model(656802035)
        lib = L.Library()
        prof = model.default_profile(P.MODE_LAYER1)
        ev = threading.Event()
        ev.set()
        with self.assertRaises(D.DeviceError):
            self.s.write_layer(prof, lambda g: None, lib.get, cancel=ev)

    def test_refuses_unknown_command(self):
        with self.assertRaises(ValueError):
            P.build(0xF0, 0)    # 螢幕刷韌體用的指令代碼，鍵盤這邊一律拒絕
        with self.assertRaises(ValueError):
            P.build(0x41, 1)    # 官方的「改 VID/PID」也不允許


class NoDeviceTests(unittest.TestCase):
    def test_no_devices(self):
        class Empty(object):
            name = 'empty'

            def list_devices(self, vid=0, pid=0):
                return []
        with self.assertRaises(D.DeviceError) as cm:
            D.open_keyboard(Empty())
        self.assertIn('有線', str(cm.exception))

    def test_screen_only(self):
        from gk87tool.hidio import DeviceInfo

        class ScreenOnly(object):
            name = 'scr'

            def list_devices(self, vid=0, pid=0):
                return [DeviceInfo('x', 0x1EA7, 0x005B, 0xFF00, 1)]
        with self.assertRaises(D.DeviceError) as cm:
            D.open_keyboard(ScreenOnly())
        self.assertIn('螢幕', str(cm.exception))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.st = S.Store(self.dir)
        self.model = models.get_model(656802035)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_profile_roundtrip_and_written_state(self):
        p = self.st.profile(self.model, P.MODE_LAYER1)
        self.assertEqual(self.st.written_state(self.model, P.MODE_LAYER1, p)[0], 'never')
        self.st.mark_written(self.model, P.MODE_LAYER1, p)
        self.assertEqual(self.st.written_state(self.model, P.MODE_LAYER1, p)[0], 'same')
        S.set_value(p, 10, 0x02000500)
        self.st.save_profile(self.model, P.MODE_LAYER1, p)
        p2 = self.st.profile(self.model, P.MODE_LAYER1)
        self.assertEqual(S.get_value(p2, 10), 0x02000500)
        self.assertEqual(self.st.written_state(self.model, P.MODE_LAYER1, p2)[0], 'changed')

    def test_macro_change_marks_dirty(self):
        m = M.new_macro('x')
        m['Tasks'] = [('KeyDown', '"A"'), ('KeyUp', '"A"')]
        self.st.save_macro(m)
        p = self.st.profile(self.model, P.MODE_LAYER1)
        S.set_value(p, 26, C.MACRO, macro={'GUID': m['GUID'], 'Repeats': 1, 'StopMode': 1})
        self.st.save_profile(self.model, P.MODE_LAYER1, p)
        self.st.mark_written(self.model, P.MODE_LAYER1, p)
        m['Tasks'].append(('Delay', '5'))
        self.st.save_macro(m)
        self.assertEqual(self.st.written_state(self.model, P.MODE_LAYER1, p)[0], 'changed')

    def test_bundle_roundtrip(self):
        m = M.new_macro('m')
        m['Tasks'] = [('KeyDown', '"B"'), ('KeyUp', '"B"')]
        self.st.save_macro(m)
        p = self.st.profile(self.model, P.MODE_LAYER3)
        S.set_value(p, 26, C.MACRO, macro={'GUID': m['GUID'], 'Repeats': 1, 'StopMode': 1})
        self.st.save_profile(self.model, P.MODE_LAYER3, p)
        path = os.path.join(self.dir, 'b.json')
        self.st.export_bundle(path, self.model)
        other = S.Store(tempfile.mkdtemp())
        n, nm = other.import_bundle(path, self.model)
        self.assertEqual((n, nm), (4, 1))
        self.assertEqual(other.macro_tasks(m['GUID']), [('KeyDown', '"B"'), ('KeyUp', '"B"')])

    def test_import_official(self):
        # 自己做一份和官方格式相同的資料夾
        base = os.path.join(self.dir, 'official')
        dev = os.path.join(base, 'Devices', str(self.model.id))
        for d in (dev, os.path.join(base, 'Macro'), os.path.join(base, 'LE')):
            os.makedirs(d)
        mac = {'GUID': 'M-1', 'Name': 'm', 'Tasks': [('KeyDown', '"A"'), ('KeyUp', '"A"')]}
        cmf.write_text(os.path.join(base, 'Macro', 'M-1.cms'), cmf.TYPE_MACRO, 'MACRO', M.to_cms_text(mac))
        eff = dict(models.builtin_effects()[0], GUID='AAAA-1', Name='匯入的燈效')
        cmf.write_text(os.path.join(base, 'LE', 'AAAA-1.le'), cmf.TYPE_LIGHT, 'LE', json.dumps(eff))
        modes = (P.MODE_LAYER1, P.MODE_LAYER2, P.MODE_LAYER3, P.MODE_STANDARD)
        for mode in modes:
            p = self.model.default_profile(mode)
            if mode == P.MODE_LAYER1:
                S.set_value(p, 26, C.MACRO, macro={'GUID': 'M-1'})
                p['ModeLE']['GUID'] = 'AAAA-1'
            if mode == P.MODE_LAYER2:
                p['ModeLE']['GUID'] = 'NOT-HERE'           # 這台電腦沒有的燈效
                p['KeySet'][0]['KeyLE'] = {'GUID': 'NOT-HERE', 'Name': ''}
            if mode == P.MODE_STANDARD:
                p['DriverLE'][1]['GUID'] = 'NOT-HERE'
            cmf.write_text(os.path.join(dev, '%d.cmf' % mode), cmf.TYPE_PROFILE, 'P', json.dumps(p))
        rep = self.st.import_official(self.model, base)
        self.assertEqual((len(rep['layers']), rep['macros'], rep['effects'], rep['problems']), (4, 1, 1, []))
        lib = L.Library(self.st.effects_dir)
        lib.load_user_effects()
        fixed = []
        for mode in modes:
            p = self.st.profile(self.model, mode)
            fixed.append(lib.repair(p, self.model.default_profile(mode)))
            builder.build_layer_packets(p, 16, 8, self.st.macro_tasks, lib.get)      # 可以直接產生封包
        self.assertEqual(fixed, [0, 2, 0, 1])


class CatalogTests(unittest.TestCase):
    def test_every_default_value_has_description(self):
        for mid in models.SUPPORTED:
            m = models.get_model(mid)
            for mode in (P.MODE_LAYER1, P.MODE_LAYER2, P.MODE_LAYER3):
                p = m.default_profile(mode)
                for ks in p['KeySet'] + p.get('FnKeySet', []):
                    v = builder.parse_hex(ks['DriverValue'])
                    f = C.describe(v)
                    self.assertNotEqual(f.category, 'other', '%s %s' % (mid, ks['DriverValue']))

    def test_cms_roundtrip(self):
        m = {'GUID': 'G', 'Name': 'n', 'Tasks': [('KeyDown', '"Left Shift"'), ('Delay', '30'), ('LeftDown', '')]}
        t = M.to_cms_text(m)
        back = M.parse_cms_text(t)
        self.assertEqual(back['tasks'], m['Tasks'])
        raw = cmf.encode(cmf.TYPE_MACRO, 'MACRO', t)
        self.assertEqual(cmf.decode(raw)[1].decode('utf-8'), t)

    def test_macro_limits(self):
        with self.assertRaises(builder.BuildError):
            builder.macro_to_frame(0, 1, 1, [('Delay', '1')] * 126)
        builder.macro_to_frame(0, 1, 1, [('Delay', '1')] * 125)
        self.assertTrue(M.validate([('KeyDown', '"A"')]))     # 沒放開會提醒
        self.assertEqual(M.validate([('KeyDown', '"A"'), ('KeyUp', '"A"')]), [])


class StoreSafetyTests(unittest.TestCase):
    """使用者資料不能弄丟、寫入狀態不能騙人。"""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.st = S.Store(self.root)
        self.m = models.get_model(656802027)
        self.mode = P.MODE_LAYER1

    def test_broken_profile_is_kept(self):
        self.st.profile(self.m, self.mode)
        path = self.st._profile_path(self.m.id, self.mode)
        with open(path, 'w') as f:
            f.write('{"KeySet": [')
        self.st.profile(self.m, self.mode)
        kept = [n for n in os.listdir(os.path.dirname(path)) if '壞掉' in n]
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(self.st.problems), 1)

    def test_locked_profile_is_not_replaced(self):
        prof = self.st.profile(self.m, self.mode)
        S.set_value(prof, 26, 0x02000601)
        self.st.save_profile(self.m, self.mode, prof)
        real = open

        def locked(p, *a, **k):
            if str(p).endswith('layer1.json'):
                raise PermissionError('locked')
            return real(p, *a, **k)
        S.open = locked
        try:
            with self.assertRaises(OSError):
                self.st.profile(self.m, self.mode)
        finally:
            del S.open
        self.assertEqual(S.get_value(self.st.profile(self.m, self.mode), 26), 0x02000601)

    def test_written_states(self):
        prof = self.st.profile(self.m, self.mode)
        state = lambda: self.st.written_state(self.m, self.mode, prof)[0]
        self.assertEqual(state(), 'never')
        self.st.sim = True
        self.st.mark_written(self.m, self.mode, prof)
        self.assertEqual(state(), 'same')
        self.st.sim = False
        self.assertEqual(state(), 'never')               # 寫進模擬鍵盤，不算寫進真的鍵盤
        self.st.mark_written(self.m, self.mode, prof)
        self.assertEqual(state(), 'same')
        self.st.mark_writing(self.m, self.mode)
        self.assertEqual(state(), 'incomplete')
        self.assertEqual(S.Store(self.root).written_state(self.m, self.mode, prof)[0], 'incomplete')

    def test_view_follows_changes(self):
        self.st.view(self.m, self.mode)
        prof = self.st.profile(self.m, self.mode)
        S.set_value(prof, 26, 0x02000601)
        self.st.save_profile(self.m, self.mode, prof)
        self.assertEqual(S.get_value(self.st.view(self.m, self.mode), 26), 0x02000601)

    def test_bad_guid_rejected(self):
        for g in ('../../evil', '..\\evil', 'C:evil', ''):
            with self.assertRaises(ValueError):
                self.st.save_macro({'GUID': g, 'Name': 'x', 'Tasks': []})
        self.st.save_macro(M.new_macro('ok'))

    def test_macro_users_includes_fn(self):
        prof = self.st.profile(self.m, self.mode)
        S.set_value(prof, 26, C.MACRO, True, {'GUID': 'M1'})
        self.st.save_profile(self.m, self.mode, prof)
        self.assertEqual(self.st.macro_users(self.m, 'M1'), [(self.mode, 26)])


class LibraryTests(unittest.TestCase):
    """內建燈效：都能寫入、都能預覽、只用到真的有燈的位置。"""

    def test_missing_effects_replaced(self):
        """舊版設定指定了這台電腦沒有的原廠燈效：換成內建燈效後可以寫入。"""
        m, lib, gone = models.get_model(656802027), L.Library(), '11111111-2222-3333-4444-555555555555'
        for mode in (1, 2):
            prof = m.default_profile(mode)
            if mode == 1:
                prof['DriverLE'][0] = {'GUID': gone, 'Name': '原廠'}
            else:
                prof['ModeLE'] = {'GUID': gone, 'Name': '原廠'}
            with self.assertRaises(builder.BuildError):
                builder.build_layer_packets(prof, 6, 22, lambda g: None, lib.get)
            self.assertEqual(lib.repair(prof, m.default_profile(mode)), 1)
            builder.build_layer_packets(prof, 6, 22, lambda g: None, lib.get)

    def test_builtin_effects(self):
        lib = L.Library()
        locs = {k.loc for k in models.get_model(656802027).keys}
        self.assertGreaterEqual(len(lib.items), 20)
        for it in lib.items:
            le = lib.get(it['GUID'])
            builder._compile_le(le, 512)
            pl = L.Player(le)
            seen = set()
            for _ in range(120):
                seen |= set(pl.next_frame())
            self.assertTrue(seen and seen <= locs, it['Name'])

    def test_defaults_can_be_written(self):
        lib = L.Library()
        for mid in models.SUPPORTED:
            m = models.get_model(mid)
            for mode in (P.MODE_STANDARD, P.MODE_LAYER1, P.MODE_LAYER2, P.MODE_LAYER3):
                self.assertTrue(builder.build_layer_packets(m.default_profile(mode), 16, 8, lambda g: None, lib.get))


class OfficialEffectsTests(unittest.TestCase):
    """從官方驅動匯入原廠燈效（用自己做的假檔案測試，不需要官方驅動）。"""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        le = dict(models.builtin_effects()[0], Name='x')
        blob = cmf.encode(cmf.TYPE_LIGHT, 'light', json.dumps(le))
        lst = [{'GUID': 'AA-1', 'Name': '红光'}, {'GUID': 'AA-2', 'Name': 'B', 'LeCate': 870},
               {'GUID': 'AA-3', 'Name': 'C', 'LeCate': 80}]
        self.files = {'AA-1.le': blob, 'AA-2.le': blob, 'AA-3.le': blob, 'BAD.le': b'xx',
                      'lelist_zh.json': json.dumps(lst).encode('utf-8')}

    def check(self, path):
        eff, bad = OFX.read_effects(path)
        self.assertEqual([(e['GUID'], e['Name']) for e in eff], [('AA-1', '紅光'), ('AA-2', 'B')])   # 別的型號的略過
        self.assertEqual(bad, ['BAD.le'])

    def test_folder(self):
        for n, b in self.files.items():
            with open(os.path.join(self.dir, n), 'wb') as f:
                f.write(b)
        self.check(self.dir)

    def test_asar(self):
        node, body = {}, b''
        for n, b in self.files.items():
            node[n] = {'size': len(b), 'offset': str(len(body))}
            body += b
        head = {'files': node}
        for part in reversed(OFX.ASAR_DIR):
            head = {'files': {part: head}}
        js = json.dumps(head).encode('utf-8')
        pad = -len(js) % 4
        path = os.path.join(self.dir, 'app.asar')
        with open(path, 'wb') as f:
            f.write(struct.pack('<4I', 4, len(js) + pad + 8, len(js) + pad + 4, len(js)) + js + bytes(pad) + body)
        self.check(path)

    def test_wrong_files(self):
        path = os.path.join(self.dir, 'app.asar')
        for data in (b'', b'hello world, this is not an asar file', struct.pack('<4I', 4, 10, 6, 2) + b'{}'):
            with open(path, 'wb') as f:
                f.write(data)
            with self.assertRaises(ValueError):
                OFX.read_effects(path)


class LanguageTests(unittest.TestCase):
    def test_translations_complete(self):
        tools = os.path.join(HERE, '..', 'tools', 'check_lang.py')
        r = subprocess.run([sys.executable, tools], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(r.returncode, 0, r.stdout.decode('utf-8', 'replace'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
