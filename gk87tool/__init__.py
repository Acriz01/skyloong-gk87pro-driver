"""GK87 Pro 鍵盤驅動（非官方）。

通訊格式照官方 GK6+ 8.0.3 驅動改寫成 Python，
寫入鍵盤的每一個位元組都和官方驅動比對過，完全相同。

整個程式分成三層，改的時候先找對層：

  1. 鍵盤通訊（不碰畫面）
       crc.py       檢查碼
       protocol.py  64 位元組封包的格式、指令代碼
       hidio.py     怎麼打開 USB 裝置、送收封包（hidapi 套件或 Windows 內建）
       device.py    「連線、查版本、寫入一層」這類完整動作
       builder.py   把一層設定（按鍵、巨集、燈效）轉成要送出的封包清單
  2. 資料
       models.py    鍵盤型號、按鍵位置、旋鈕位置（讀 resources/devices/）
       catalog.py   按鍵功能清單（每個功能對應的 32 位元數值）
       macros.py    巨集的格式與轉換
       lighting.py  燈效檔的解讀與預覽
       store.py     存在電腦裡的設定、備份、匯入匯出
       cmf.py       官方檔案格式（.cmf／.le／.cms）的讀寫
  3. 螢幕模組（和鍵盤是兩個不同的 USB 裝置）
       screen.py    螢幕的通訊格式、對時、傳圖
       screenimg.py 圖片裁切、調暗、月曆卡片
       lunar.py     農曆換算（月曆用）
  4. 鍵盤測試（不和鍵盤通訊，只看電腦收到的按鍵）
       keytest.py   收到的按鍵 → 對應回實體鍵、連擊判斷、統計
       winkeys.py   Windows 的系統層級按鍵接收（測得到 Win、多媒體鍵）
  其他：
       manual.py    「功能說明」頁的全部文字（要改說明就改這裡）
       mock.py      模擬鍵盤和模擬螢幕（沒有硬體也能測試）
       ui/          視窗介面（tkinter）

最重要的規則：只送官方驅動或官方螢幕工具也會送的指令。
刷韌體這類危險指令在 protocol.py 和 screen.py 裡用白名單擋掉，請不要拿掉。
"""

from .i18n import _t

APP_NAME = _t("小呆蟲 GK87 Pro 專用驅動（非官方）")   # 視窗標題
APP_VERSION = "1.4.0"                              # 顯示在左下角；改了程式可以自己加版本號
