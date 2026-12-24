"""GK87 Pro 非官方驅動的啟動檔。雙擊「啟動 GK87Pro 驅動.bat」即可。

.pyw 副檔名代表用 pythonw 執行（不會跳出黑色的命令視窗）。
想看完整錯誤訊息時，用「除錯模式啟動（看得到錯誤訊息）.bat」。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)          # 讓 import gk87tool 找得到旁邊的資料夾


def _fatal(msg):
    """顯示錯誤視窗（沒有視窗可用時改印在命令列）。"""
    try:
        import tkinter
        from tkinter import messagebox
        r = tkinter.Tk()
        r.withdraw()
        messagebox.showerror('GK87 Pro driver', msg)
    except Exception:
        print(msg)


if sys.version_info < (3, 7):
    _fatal('需要 Python 3.7 以上版本 / Python 3.7 or newer is required.\n(%d.%d)' % sys.version_info[:2])
    sys.exit(1)


def _unload():
    """換語言後把程式重新載入一次：清掉已經載入的模組。"""
    for name in [m for m in sys.modules if m == 'gk87tool' or m.startswith('gk87tool.')]:
        del sys.modules[name]


if __name__ == '__main__':
    try:
        while True:
            from gk87tool.ui.app import main
            if not main():
                break
            _unload()
    except Exception as e:  # noqa
        import traceback
        text = traceback.format_exc()
        try:
            with open(os.path.join(HERE, '錯誤記錄.txt'), 'w', encoding='utf-8') as f:
                f.write(text)
        except OSError:
            pass
        _fatal('程式發生錯誤 / Something went wrong: %s\n\n%s' % (e, text[-1500:]))
