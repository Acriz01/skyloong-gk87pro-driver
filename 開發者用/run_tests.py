"""一次跑完所有測試，最後列出結果。

用法（在命令列）：python 開發者用/run_tests.py
或直接雙擊「開發者用」資料夾裡的「執行全部測試.bat」。

每個測試都不會碰到真的鍵盤或螢幕（用模擬的），可以放心執行。
test_screen.py 的圖片測試需要 Pillow；沒裝的話那幾項會略過。
test_golden.py、test_fuzz.py 要有 testdata（含原廠檔案，不隨程式提供）才能跑，沒有時會略過。
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKIPPED = 77        # 測試程式用這個結束代碼表示「略過」（見 tests/_paths.py）
TESTS = [
    ('test_packets.py', '寫進鍵盤的資料和確認過的版本相同（按鍵、巨集、燈效都有）'),
    ('test_golden.py', '寫進鍵盤的資料和官方驅動逐位元組相同（5 組代表性設定）'),
    ('test_fuzz.py', '寫進鍵盤的資料和官方驅動逐位元組相同（258 組隨機設定）'),
    ('test_device.py', '連線、寫入、切層、逾時、匯入匯出（模擬鍵盤）'),
    ('test_screen.py', '螢幕通訊、傳圖、清空後重新連線、圖片轉換、月曆（模擬螢幕）'),
    ('test_lunar.py', '農曆換算'),
    ('test_keytest.py', '鍵盤測試：按鍵對應、連擊、長按、組合鍵、Fn 層'),
]


def main():
    results = []
    for name, what in TESTS:
        print('=' * 70)
        print('執行 %s：%s' % (name, what))
        t0 = time.time()
        r = subprocess.run([sys.executable, os.path.join(HERE, 'tests', name)], cwd=os.path.join(HERE, 'tests'))
        results.append((name, what, r.returncode, time.time() - t0))
    print('=' * 70)
    print('結果：')
    for name, what, code, sec in results:
        print('  %s  %-16s %5.1f 秒  %s' % ({0: '通過', SKIPPED: '略過'}.get(code, '失敗'), name, sec, what))
    bad = [r for r in results if r[2] not in (0, SKIPPED)]
    print('全部通過' if not bad else '有 %d 項失敗，請往上看錯誤訊息' % len(bad))
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
