"""測試共用的路徑設定。

APP  ＝程式資料夾，會加進 sys.path，測試才 import 得到 gk87tool
DATA ＝和官方驅動比對用的標準答案（開發者用\\testdata）。裡面有原廠的燈效檔，所以不隨程式提供；
       沒有這個資料夾時，test_golden 和 test_fuzz 會略過，其他測試照常執行。
"""
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, '..', '..'))
DATA = os.path.normpath(os.path.join(HERE, '..', 'testdata'))
SKIPPED = 77                    # 測試程式用這個結束代碼表示「略過」（run_tests.py 會認得）

_ZIP = DATA + '.zip'
if not os.path.isdir(DATA) and os.path.exists(_ZIP):
    with zipfile.ZipFile(_ZIP) as _z:
        _z.extractall(os.path.dirname(DATA))
HAVE_DATA = os.path.isdir(DATA)

sys.path.insert(0, APP)
os.environ['GK87_LANG'] = 'zh-TW'          # 測試比對的是原文
