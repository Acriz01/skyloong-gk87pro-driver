"""螢幕（彩屏）通訊與圖片處理的測試：用模擬螢幕，不碰真的硬體。"""
import datetime
import io
import os
import threading
import sys
import unittest

from _paths import HERE, APP, DATA  # noqa: E402  程式資料夾、測試資料的位置（見 _paths.py）

from gk87tool import screen as SC, mock, screenimg as SI  # noqa
from gk87tool.hidio import DeviceInfo  # noqa


def xor(bs):
    x = 0
    for b in bs:
        x ^= b
    return x


class FrameTests(unittest.TestCase):
    def test_known_frames(self):
        # 依官方工具 FUN_00417c60 手算的結果
        self.assertEqual(SC.build_frame(0x1A, b'\x1a').hex(' '), '02 00 02 1a 1a 03 01')
        f = SC.build_frame(0x1E, SC.time_payload(datetime.datetime(2026, 10, 26, 22, 45, 7)))
        self.assertEqual(f.hex(' '), '02 00 07 1e 03 0a 1a 16 2d 07 03 35')
        self.assertEqual(SC.build_frame(0xA0, b'\xfc')[3:5], b'\xa0\xfc')

    def test_checksum_rule(self):
        for cmd in (0x1A, 0x1C, 0x1E, 0xAA, 0xAB, 0xAC, 0xAD):
            f = SC.build_frame(cmd, os.urandom(37))
            self.assertEqual(f[0], 0x02)
            self.assertEqual(f[-2], 0x03)
            self.assertEqual(xor(f[1:-1]), f[-1])
            self.assertEqual((f[1] << 8) | f[2], 38)

    def test_year_encoding(self):
        self.assertEqual(SC.time_payload(datetime.datetime(2023, 1, 1))[0], 0)
        self.assertEqual(SC.time_payload(datetime.datetime(2026, 1, 1))[0], 3)
        self.assertEqual(SC.time_payload(datetime.datetime(2060, 12, 31, 23, 59, 59)), bytes([37, 12, 31, 23, 59, 59]))

    def test_firmware_commands_blocked(self):
        for cmd in (0xF0, 0xF1, 0xF2, 0xF3, 0x00, 0x41, 0x99):
            with self.assertRaises(ValueError):
                SC.build_frame(cmd, b'')

    def test_split_reports(self):
        f = SC.build_frame(0xAB, bytes(250))
        reps = SC.split_reports(f)
        self.assertEqual([len(r) for r in reps], [64] * 4)
        self.assertEqual(b''.join(reps)[:len(f)], f)

    def test_parser(self):
        p = SC.FrameParser()
        a = SC.build_frame(0x1A, b'\x00\x00\x00\x00SCM_V1.8')
        b = SC.build_frame(0xAB, b'\x00\x00')
        stream = b'\x00\x05' + a + b'\x00' * 7 + b
        out = []
        for i in range(0, len(stream), 5):          # 一次只餵幾個位元組
            out += p.feed(stream[i:i + 5])
        self.assertEqual(out, [(0x1A, b'\x00\x00\x00\x00SCM_V1.8'), (0xAB, b'\x00\x00')])
        # 檢查碼不含 03 的寫法（官方工具收資料時用的）也要接受
        body = bytes([0x00, 0x03, 0xAD, 0x00, 0x00])
        alt = b'\x02' + body + b'\x03' + bytes([xor(body)])
        self.assertEqual(p.feed(alt), [(0xAD, b'\x00\x00')])
        bad = bytearray(a)
        bad[-1] ^= 0x55
        self.assertEqual(p.feed(bytes(bad)), [])


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.scr = mock.SimScreen()
        self.be = mock.SimBackend(screen=self.scr)
        self.logs = []
        self.s = SC.open_screen(self.be, self.logs.append)
        self.s.DATA_TIMEOUT = 0.3

    def tearDown(self):
        self.s.close()

    def test_version(self):
        self.assertEqual(self.s.version, 'SCM_V1.8_320x240')
        self.assertEqual(self.s.size, (320, 240))

    def test_time(self):
        now = datetime.datetime(2026, 10, 26, 8, 9, 10)
        self.s.sync_time(False, now=now)
        self.assertFalse(self.scr.hour24)
        self.assertEqual(self.scr.time, (3, 10, 26, 8, 9, 10))
        self.s.sync_time(True, now=now)
        self.assertTrue(self.scr.hour24)
        self.s.sync_time(None, now=now)          # 只對時，不改 12／24
        self.assertTrue(self.scr.hour24)

    def test_upload(self):
        data = os.urandom(10000)
        seen = []
        self.assertTrue(self.s.upload(data, progress=lambda a, b: seen.append((a, b))))
        self.assertEqual(self.scr.files, [data])
        self.assertEqual(seen[-1], (10000, 10000))
        self.assertEqual([a for a, _ in seen], sorted(a for a, _ in seen))
        # 資料指令要 AB、AC 交替
        cmds = [c for c, _ in self.scr.log if c in (0xAB, 0xAC)]
        self.assertEqual(cmds[:4], [0xAB, 0xAC, 0xAB, 0xAC])
        start = [p for c, p in self.scr.log if c == 0xAA][0]
        self.assertEqual(start, bytes([2, 10000 & 0xFF, 10000 >> 8, 0]))
        end = [p for c, p in self.scr.log if c == 0xAD][0]
        self.assertEqual(int.from_bytes(end, 'little'), sum(data))

    def test_upload_retry(self):
        self.scr.drop_next = 2
        data = os.urandom(600)
        self.s.upload(data)
        self.assertEqual(self.scr.files[-1], data)
        self.scr.drop_next = 3
        with self.assertRaises(SC.ScreenError):
            self.s.upload(data)

    def test_limits(self):
        with self.assertRaises(SC.ScreenError):
            self.s.upload(b'')
        with self.assertRaises(SC.ScreenError):
            self.s.upload(bytes(SC.MAX_FILE))

    def test_replace_all(self):
        self.s.upload(b'GIF89a' + os.urandom(300))
        cal = b'\xff\xd8' + os.urandom(500)
        s2 = SC.replace_all(self.s, cal)
        self.assertEqual(self.scr.files, [cal])          # 只剩月曆一張
        self.assertIs(s2, self.s)                        # 沒有重新開機就用原本的連線

    def test_replace_all_screen_reboots(self):
        # 實測：真的螢幕清空後會回應 A0 00 00，接著重新開機（USB 斷線約 1～2 秒）
        self.scr.reboot_on_format = True
        self.s.upload(b'GIF89a' + os.urandom(300))
        cal = b'\xff\xd8' + os.urandom(800)
        s2 = SC.replace_all(self.s, cal)
        self.addCleanup(s2.close)
        self.assertIsNot(s2, self.s)                     # 換成重新連上的連線
        self.assertFalse(self.s.alive)
        self.assertEqual(self.scr.files, [cal])
        self.assertTrue(any('重新開機' in m for m in self.logs))

    def test_replace_all_checks_file_before_clearing(self):
        old = b'GIF89a' + os.urandom(300)
        self.s.upload(old)
        with self.assertRaises(SC.ScreenError):
            SC.replace_all(self.s, bytes(SC.MAX_FILE))
        self.assertEqual(self.scr.files, [old])          # 檔案太大時，舊圖片不能被清掉

    def test_failed_upload_hands_back_new_session(self):
        self.scr.reboot_on_format = True
        self.scr.drop_next = 99
        old = SC.ScreenSession.DATA_TIMEOUT
        SC.ScreenSession.DATA_TIMEOUT = 0.1
        try:
            with self.assertRaises(SC.ScreenError) as c:
                SC.replace_all(self.s, os.urandom(600))
        finally:
            SC.ScreenSession.DATA_TIMEOUT = old
        s2 = c.exception.session
        self.addCleanup(s2.close)
        self.assertTrue(s2.alive)
        self.scr.drop_next = 0
        data = os.urandom(600)
        self.assertIs(SC.upload_one(s2, data), s2)       # 不用重新連線就能再傳
        self.assertEqual(self.scr.files, [data])

    def test_cancel_then_send_again(self):
        ev = threading.Event()
        with self.assertRaises(SC.ScreenCancelled) as c:
            SC.upload_one(self.s, os.urandom(5000), progress=lambda a, b: ev.set(), cancel=ev)
        self.assertEqual(self.scr.files, [])
        self.assertIs(c.exception.session, self.s)
        data = os.urandom(700)
        SC.upload_one(self.s, data)                      # 取消之後可以直接再傳
        self.assertEqual(self.scr.files, [data])

    def test_dead_session_reconnects(self):
        self.scr.reboot_on_format = True
        SC.format_and_reconnect(self.s).close()          # 讓舊連線斷掉
        self.assertFalse(self.s.alive)
        s2 = SC.ensure_alive(self.s)
        self.addCleanup(s2.close)
        self.assertTrue(s2.alive)
        data = os.urandom(400)
        s2.upload(data)
        self.assertEqual(self.scr.files[-1], data)

    def test_display_and_format(self):
        self.assertEqual(self.s.toggle_display(), 1)
        self.assertEqual(self.s.toggle_display(), 0)
        self.s.upload(b'GIF89a' + os.urandom(100))
        self.s.format_all()
        self.assertEqual(self.scr.files, [])
        self.assertEqual(self.scr.formatted, 1)


class FindTests(unittest.TestCase):
    def test_no_screen(self):
        be = mock.SimBackend()
        with self.assertRaises(SC.ScreenError) as cm:
            SC.open_screen(be)
        self.assertIn('拔下來', str(cm.exception))

    def test_keyboard_ignores_screen(self):
        from gk87tool import device as D
        be = mock.SimBackend(screen=mock.SimScreen())
        s = D.open_keyboard(be)
        self.assertEqual(s.info.pid, 0x0907)
        s.close()


@unittest.skipUnless(SI.available(), '沒有 Pillow')
class ImageTests(unittest.TestCase):
    def _png(self, w, h, color=(200, 100, 50)):
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGB', (w, h), color).save(buf, 'PNG')
        p = os.path.join(HERE, '_tmp_%dx%d.png' % (w, h))
        with open(p, 'wb') as f:
            f.write(buf.getvalue())
        self.addCleanup(os.remove, p)
        return p

    def _gif(self, w, h, n=5):
        from PIL import Image
        frames = [Image.new('RGB', (w, h), (i * 40, 255 - i * 40, 128)) for i in range(n)]
        p = os.path.join(HERE, '_tmp_anim.gif')
        frames[0].save(p, 'GIF', save_all=True, append_images=frames[1:], duration=80, loop=0)
        self.addCleanup(os.remove, p)
        return p

    def test_static_to_baseline_jpg(self):
        from PIL import Image
        data, info = SI.convert(self._png(1000, 300), size=(320, 240))
        im = Image.open(io.BytesIO(data))
        self.assertEqual((im.format, im.size), ('JPEG', (320, 240)))
        self.assertNotIn(b'\xff\xc2', data[:2000])        # 不是漸進式
        self.assertEqual(SI.check_raw(data), [])

    def test_brightness(self):
        from PIL import Image, ImageStat
        p = self._png(320, 240, (240, 240, 240))
        hi = Image.open(io.BytesIO(SI.convert(p, brightness=1.0)[0])).convert('L')
        lo = Image.open(io.BytesIO(SI.convert(p, brightness=0.4)[0])).convert('L')
        self.assertLess(ImageStat.Stat(lo).mean[0], ImageStat.Stat(hi).mean[0] * 0.6)

    def test_gif(self):
        from PIL import Image
        data, info = SI.convert(self._gif(400, 200), size=(320, 240), speed=2.0)
        im = Image.open(io.BytesIO(data))
        self.assertEqual((im.format, im.size, im.n_frames), ('GIF', (320, 240), 5))
        self.assertEqual(im.info.get('loop'), 0)
        self.assertEqual(info['kind'], 'gif')

    def test_small_screen(self):
        from PIL import Image
        data, info = SI.convert(self._png(640, 480), size=(160, 128))
        self.assertEqual(Image.open(io.BytesIO(data)).size, (160, 128))

    def test_calendar(self):
        from PIL import Image
        for size in ((320, 240), (160, 128)):
            data, info = SI.calendar_bytes(2026, 2, size=size, today=datetime.date(2026, 2, 17), monday_first=True)
            im = Image.open(io.BytesIO(data))
            self.assertEqual((im.format, im.size), ('JPEG', size))
        self.assertEqual(SI.month_shift(2026, 12, 1), (2027, 1))
        self.assertEqual(SI.month_shift(2026, 1, -1), (2025, 12))

    def test_calendar_lunar(self):
        from PIL import ImageChops
        t = datetime.date(2026, 2, 17)
        a = SI.render_calendar(2026, 2, (320, 240), today=t, lunar=False)
        b = SI.render_calendar(2026, 2, (320, 240), today=t, lunar=True)
        self.assertIsNotNone(ImageChops.difference(a, b).getbbox())       # 有畫農曆
        # 六排的月份（2026 年 8 月，週一開始）也要畫得下
        SI.render_calendar(2026, 8, (320, 240), today=datetime.date(2026, 8, 31), monday_first=True, lunar=True)
        # 小螢幕、超出農曆範圍：和不勾一樣
        for y, m, size in ((2026, 2, (160, 128)), (2060, 5, (320, 240))):
            a = SI.render_calendar(y, m, size, lunar=False)
            b = SI.render_calendar(y, m, size, lunar=True)
            self.assertIsNone(ImageChops.difference(a, b).getbbox(), (y, m, size))

    def test_progressive_warning(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGB', (64, 64), (1, 2, 3)).save(buf, 'JPEG', progressive=True)
        self.assertTrue(SI.check_raw(buf.getvalue()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
