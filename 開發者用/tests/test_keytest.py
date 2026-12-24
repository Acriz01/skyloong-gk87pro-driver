"""鍵盤測試核心（gk87tool/keytest.py）的測試：用官方預設的設定，模擬按鍵事件。"""
import unittest

from _paths import HERE, APP, DATA  # noqa: E402  程式資料夾、測試資料的位置（見 _paths.py）

from gk87tool import keytest as KT, models, protocol as P, store as S, winkeys  # noqa: E402

MODEL = models.get_model(656802027)
A, B, C_, MINUS = 0x41, 0x42, 0x43, 0xBD
LCTRL = 0xA2
VOL_DOWN, F11 = 0xAE, 0x7A


def layer_values(mode):
    p = MODEL.default_profile(mode)
    vals = {k.logic: S.get_value(p, k.logic) for k in MODEL.keys}
    fvals = {k.logic: S.get_value(p, k.logic, True) for k in MODEL.keys}
    return vals, fvals


def tester(mode=P.MODE_LAYER1, knobs=('Scroll Lock', 'Pause'), screen=True, threshold=50):
    vals, fvals = layer_values(mode) if mode != P.MODE_STANDARD else (None, None)
    items = KT.build_items(MODEL, vals, fvals, knobs=set(knobs) if knobs is not None else None, screen=screen,
                           plain=models.plain_key_values())
    return KT.KeyTester(items, threshold_ms=threshold, clock=lambda: 0.0)


def item(t, label):
    return next(it for it in t.items if it.label == label)


class KeyTesterTests(unittest.TestCase):
    def test_basic_press(self):
        t = tester()
        ev = t.feed(A, True, 1000)
        self.assertEqual([it.label for it in ev['items']], ['A 鍵'])
        self.assertEqual([it.label for it in t.held_items()], ['A 鍵'])
        t.feed(A, False, 1080)
        self.assertEqual(t.held_items(), [])
        self.assertEqual(item(t, 'A 鍵').count, 1)
        self.assertIn(item(t, 'A 鍵'), [it for it in t.items if it.tested])

    def test_auto_repeat_is_not_chatter(self):
        t = tester()
        t.feed(A, True, 0)
        for i in range(1, 20):                       # Windows 長按：一直送「按下」
            self.assertEqual(t.feed(A, True, i * 33)['kind'], 'repeat')
        t.feed(A, False, 700)
        self.assertEqual((item(t, 'A 鍵').count, item(t, 'A 鍵').chatter), (1, 0))
        # 另一種系統的長按：放開和按下的時間完全相同
        t.feed(B, True, 1000)
        t.feed(B, False, 1500)
        self.assertEqual(t.feed(B, True, 1500)['kind'], 'repeat')
        self.assertEqual(item(t, 'B 鍵').chatter, 0)

    def test_windows_same_tick_is_chatter(self):
        # Windows 的時間約 16 毫秒跳一格：很快的連擊，放開和再按下的時間可能一樣，不能當成長按略過
        t = tester()
        t.repeat_sends_up = False
        t.feed(A, True, 1000)
        t.feed(A, False, 1016)
        self.assertTrue(t.feed(A, True, 1016)['chatter'])

    def test_switch_away_while_holding(self):
        t = tester()
        t.feed(A, True, 0)
        self.assertTrue(t.release_all())             # 按著 A 切到別的視窗，「放開」收不到
        self.assertEqual(t.held_items(), [])
        self.assertEqual(t.feed(A, True, 5000)['kind'], 'down')
        self.assertEqual(item(t, 'A 鍵').count, 2)

    def test_chatter(self):
        t = tester(threshold=50)
        t.feed(A, True, 0)
        t.feed(A, False, 6)
        ev = t.feed(A, True, 20)                     # 20 毫秒又按下：疑似連擊
        self.assertTrue(ev['chatter'])
        self.assertEqual(ev['interval'], 20)
        t.feed(A, False, 60)
        ev = t.feed(A, True, 300)
        self.assertFalse(ev['chatter'])
        it = item(t, 'A 鍵')
        self.assertEqual((it.count, it.chatter, it.min_interval), (3, 1, 20))
        self.assertEqual(list(it.intervals), [20, 280])
        self.assertEqual(t.chatter_items(), [it])

    def test_media_key_shared_by_key_and_knob(self):
        # Win 層：F11 位置（沒裝旋鈕）和 Pause 旋鈕左轉都送「音量減小」
        t = tester()
        ev = t.feed(VOL_DOWN, True, 0)
        labels = sorted(it.label for it in ev['items'])
        self.assertEqual(labels, ['F11 鍵', 'Pause 旋鈕左轉'])
        self.assertTrue(all(it.shared for it in ev['items']))

    def test_fn_layer(self):
        # Win 層的 F11 位置送音量；按住 Fn 時才送 F11 → 可以順便證明 Fn 是好的
        t = tester()
        ev = t.feed(F11, True, 0)
        self.assertTrue(ev['via_fn'])
        self.assertEqual([it.label for it in ev['items']], ['F11 鍵'])
        self.assertEqual(item(t, 'F11 鍵').fn_count, 1)
        self.assertTrue(item(t, 'Fn 鍵').tested)

    def test_combo_from_knob_does_not_count_ctrl(self):
        # Esc 位置裝旋鈕時，左轉送 Ctrl+-：Ctrl 和 - 幾乎同時出現
        t = tester(knobs=('Escape',))
        t.feed(LCTRL, True, 1000)
        ev = t.feed(MINUS, True, 1001)
        self.assertEqual([it.label for it in ev['items']], ['Esc 旋鈕左轉'])
        t.feed(MINUS, False, 1010)
        ev = t.feed(LCTRL, False, 1011)
        self.assertTrue(ev['combo'])
        self.assertEqual(item(t, '左 Ctrl').count, 0)
        # 單獨按 - 鍵
        ev = t.feed(MINUS, True, 2000)
        self.assertEqual([it.label for it in ev['items']], ['- 鍵'])

    def test_physical_ctrl_c(self):
        t = tester()
        t.feed(LCTRL, True, 0)
        ev = t.feed(C_, True, 300)                   # 使用者自己按著 Ctrl 再按 C
        self.assertEqual([it.label for it in ev['items']], ['C 鍵'])
        t.feed(C_, False, 350)
        t.feed(LCTRL, False, 400)
        self.assertEqual(item(t, '左 Ctrl').count, 1)

    def test_rollover_and_apm(self):
        t = tester()
        for vk in (A, B, C_):
            t.feed(vk, True, 10)
        self.assertEqual(t.max_held, 3)
        self.assertEqual(len(t.held_items()), 3)
        self.assertEqual(t.apm(), 3)
        for vk in (A, B, C_):
            t.feed(vk, False, 20)
        self.assertEqual(t.held_items(), [])

    def test_untestable_and_unknown(self):
        t = tester()
        bad = [it.label for it in t.untestable()]
        self.assertIn('ScrLk 旋鈕左轉', bad)          # 背光控制：電腦收不到
        self.assertNotIn('Fn 鍵', bad)
        ev = t.feed(0x7C, True, 0)                   # F13：這一層沒有任何鍵會送
        self.assertEqual(ev['items'], [])
        self.assertEqual(dict(t.unknown), {KT.vk_name(0x7C): 1})
        self.assertEqual(t.feed(A, True, 5, injected=True)['kind'], 'ignored')
        self.assertEqual(item(t, 'A 鍵').count, 0)

    def test_screen_and_knob_hardware(self):
        with_screen = {it.label for it in tester(screen=True).items}
        without = {it.label for it in tester(screen=False).items}
        self.assertNotIn('Insert', ' '.join(with_screen))
        self.assertTrue(len(without) > len(with_screen))
        all_knobs = tester(knobs=None)
        self.assertEqual(len([it for it in all_knobs.items if it.role in ('left', 'right', 'press')]), 18)

    def test_standard_layer_uses_plain_keys(self):
        t = tester(mode=P.MODE_STANDARD, knobs=())
        ev = t.feed(F11, True, 0)
        self.assertEqual([it.label for it in ev['items']], ['F11 鍵'])
        self.assertFalse(ev['via_fn'])

    def test_reset(self):
        t = tester()
        t.feed(A, True, 0)
        t.feed(A, False, 10)
        t.reset()
        self.assertEqual(item(t, 'A 鍵').count, 0)
        self.assertEqual((t.max_held, t.total_presses), (0, 0))


class HookDecideTests(unittest.TestCase):
    """攔下按鍵的規則（KeyHook.decide）；勾子本身只能在 Windows 上跑。"""

    def setUp(self):
        self.h = winkeys.KeyHook(None, None, block=True)

    def test_normal_press_blocked(self):
        self.assertTrue(self.h.decide(A, True, False))
        self.assertTrue(self.h.decide(A, True, False))       # 長按重複
        self.assertTrue(self.h.decide(A, False, False))

    def test_key_already_down_elsewhere(self):
        # 在別的視窗按住 Alt 再切進來：重複可以攔，放開一定要還給 Windows
        self.assertTrue(self.h.decide(0xA4, True, True))
        self.assertFalse(self.h.decide(0xA4, False, True))

    def test_block_option_changed_while_holding(self):
        self.h.block = False
        self.assertFalse(self.h.decide(A, True, False))
        self.h.block = True
        self.assertFalse(self.h.decide(A, False, True))
        self.assertTrue(self.h.decide(B, True, False))
        self.h.block = False
        self.assertTrue(self.h.decide(B, False, False))


class TkFallbackTests(unittest.TestCase):
    def test_keysym_to_vk(self):
        class E(object):
            def __init__(self, ks, kc=0):
                self.keysym, self.keycode = ks, kc
        cases = {'a': 0x41, 'Z': 0x5A, '7': 0x37, 'exclam': 0x31, 'Shift_R': 0xA1, 'Control_L': 0xA2,
                 'F11': 0x7A, 'Prior': 0x21, 'space': 0x20, 'Win_L': 0x5B, 'App': 0x5D, 'Print': 0x2C}
        for ks, vk in cases.items():
            self.assertEqual(winkeys.tk_event_to_vk(E(ks)), vk, ks)

    def test_hook_refuses_outside_windows(self):
        import sys
        if sys.platform == 'win32':
            self.skipTest('Windows 上會真的裝勾子，這個測試只在其他系統跑')
        with self.assertRaises(OSError):
            winkeys.KeyHook(None, lambda *a: None).start()


if __name__ == '__main__':
    unittest.main(verbosity=2)
