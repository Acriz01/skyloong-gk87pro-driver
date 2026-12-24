"""鍵盤通訊封包（照官方 cmd.js 移植）。

每個封包固定 64 位元組：
  [0] 指令  [1] 子指令  [2..5] 參數(32 位元，小端)  [6..7] CRC16  [8..63] 資料
CRC 是把 [6..7] 先填 0，對整個 64 位元組計算後再寫回。

這裡只放官方驅動實際會送出的指令，不放任何刷韌體或未知指令。

鍵盤收到每個封包都會回一個 64 位元組的回應，第一個位元組和送出的指令相同；
回應的 [1] 通常是 1（成功），[8] 以後是查詢結果。

想加新功能時：先確認官方驅動也送同樣的指令，再加進 ALLOWED_COMMANDS。
送錯指令最壞的情況是鍵盤設定亂掉（可以用 Fn+Esc+Q 清除），
但刷韌體類的指令可能讓鍵盤無法使用，所以這類指令一律不放。
"""
import struct

from .crc import crc16
from .i18n import _t

PACKET_SIZE = 64
CHUNK = 56  # 官方每包最多帶 56 位元組資料

# ---- 指令代碼（全部來自官方驅動 cmd.js） ----
CMD_INFO = 0x01          # 查詢資訊：子指令 1=版本 2=序號 8=型號 9=按鍵矩陣
CMD_CHANGE_MODE = 0x0B   # 切換層：1=標準層 2/3/4=板載層1/2/3 5=驅動(線上)層
CMD_PING = 0x0C
CMD_KEY_REPORT = 0x15    # 線上模式按鍵回報（本程式只在需要時關閉它）
CMD_CLEAN = 0x21         # 清除某一層的某類資料
CMD_KEYS = 0x22          # 寫入一般層按鍵
CMD_MODE_LE = 0x24       # 寫入靜態燈色（舊格式，官方新版沒在用）
CMD_MACRO = 0x25         # 寫入巨集
CMD_LIGHT_KEY = 0x26     # 寫入「按鍵觸發燈效」索引表
CMD_LIGHT_DATA = 0x27    # 寫入燈效資料
CMD_FN_KEYS = 0x31       # 寫入 Fn 層按鍵

# CMD_CLEAN 的資料類型
DATA_KEYS = 0x01
DATA_MODE_LE = 0x03
DATA_MACRO = 0x04
DATA_LIGHT_KEY = 0x05
DATA_LIGHT = 0x06
DATA_FN_KEYS = 0x07

# 層代碼
MODE_STANDARD = 1
MODE_LAYER1 = 2
MODE_LAYER2 = 3
MODE_LAYER3 = 4
MODE_ONLINE = 5

MODE_NAMES = {
    MODE_STANDARD: _t('標準層（出廠預設，不能改鍵）'),
    MODE_LAYER1: _t('板載層 1（Win 層，Fn+6）'),
    MODE_LAYER2: _t('板載層 2（Mac 層，Fn+7）'),
    MODE_LAYER3: _t('板載層 3'),
    MODE_ONLINE: _t('驅動層（需要電腦軟體常駐）'),
}

# 安全白名單：build() 只肯組這些指令。官方驅動裡還有刷韌體、改裝置編號等指令，刻意不放。
ALLOWED_COMMANDS = {CMD_INFO, CMD_CHANGE_MODE, CMD_PING, CMD_KEY_REPORT, CMD_CLEAN,
                    CMD_KEYS, CMD_MODE_LE, CMD_MACRO, CMD_LIGHT_KEY, CMD_LIGHT_DATA, CMD_FN_KEYS}


def build(cmd, sub=0, header=0, body=b''):
    """組一個 64 位元組封包，與官方 CMD.toBuffer() 相同。"""
    if cmd not in ALLOWED_COMMANDS:
        raise ValueError(_t('安全限制：不允許送出未知指令 0x%02X') % cmd)
    buf = bytearray(PACKET_SIZE)
    buf[0] = cmd & 0xFF
    buf[1] = sub & 0xFF
    struct.pack_into('<I', buf, 2, header & 0xFFFFFFFF)      # 參數，小端序
    if body:
        body = bytes(body)[:PACKET_SIZE - 8]
        buf[8:8 + len(body)] = body
    # 這時 [6..7] 還是 0，對整包算 CRC 後寫回 [6..7]
    struct.pack_into('<H', buf, 6, crc16(buf))
    return bytes(buf)


def verify_crc(packet):
    """檢查一個封包（例如鍵盤的回應）的 CRC 是否正確。"""
    b = bytearray(packet[:PACKET_SIZE])
    if len(b) < PACKET_SIZE:
        b += bytes(PACKET_SIZE - len(b))
    got = struct.unpack_from('<H', b, 6)[0]
    b[6] = b[7] = 0
    return crc16(b) == got


# ---- 查詢（q_ 開頭：組查詢封包；parse_ 開頭：解讀鍵盤的回應） ----
def q_version():
    return build(CMD_INFO, 1)


def q_device_id():
    return build(CMD_INFO, 2)


def q_model_id():
    return build(CMD_INFO, 8)


def q_matrix():
    return build(CMD_INFO, 9)


def parse_version(resp):
    """回應 [8..11] 是韌體編號（例如 0x80222510），[12..13] 是版本（0x0105 = v1.5）。"""
    fwid, = struct.unpack_from('<I', resp, 8)
    fwver, = struct.unpack_from('<H', resp, 12)
    return fwid, fwver


def parse_device_id(resp):
    """回應 [8..13] 是 6 位元組的裝置序號（小端序）。"""
    v = 0
    for i in range(6):
        v |= resp[8 + i] << (8 * i)
    return v


def parse_model_id(resp):
    """回應 [8..11] 是型號編號，對應 resources/devices/ 底下的檔名（例如 656802027）。"""
    return struct.unpack_from('<I', resp, 8)[0]


def parse_matrix(resp):
    return resp[8], resp[9]   # (列數 col, 行數 row)


def version_text(fwver):
    """0x0105 → 'v1.5'"""
    return 'v%d.%d' % ((fwver >> 8) & 0xFF, fwver & 0xFF)


# ---- 控制（c_ 開頭：組控制或寫入封包） ----
def c_change_mode(mode):
    """讓鍵盤切到某一層（MODE_*）。寫入一層之前要先切過去。"""
    return build(CMD_CHANGE_MODE, mode)


def c_ping():
    return build(CMD_PING)


def c_key_report(enabled):
    """開關「線上模式的按鍵回報」（官方驅動層才用得到）。"""
    return build(CMD_KEY_REPORT, 0x03, 0, bytes([1 if enabled else 0]))


def c_clean(mode, data_type):
    """清掉某一層的某類資料（DATA_*），寫入新資料前官方都會先清。"""
    return build(CMD_CLEAN, mode, data_type)


def c_chunk(cmd, mode, addr, data, wide=False):
    """寫入資料塊。wide=True 時位址佔 24 位元、長度放最高位元組（燈效資料用）。"""
    n = len(data)
    if n > CHUNK:
        raise ValueError(_t('資料塊超過 56 位元組'))
    if wide:
        header = ((n << 24) & 0xFF000000) + addr
    else:
        header = (n << 16) + addr
    return build(cmd, mode, header, data)


def chunks(cmd, mode, blob, wide=False, limit=None):
    """把一段資料切成官方的 56 位元組小包。"""
    end = len(blob) if limit is None else min(limit, len(blob))
    out = []
    for i in range(0, end, CHUNK):
        out.append(c_chunk(cmd, mode, i, blob[i:min(i + CHUNK, end)], wide))
    return out


def describe(packet):
    """把封包翻成一行白話文字，給診斷記錄用。"""
    cmd, sub = packet[0], packet[1]
    names = {
        CMD_INFO: {1: _t('查詢韌體版本'), 2: _t('查詢裝置序號'), 8: _t('查詢型號'), 9: _t('查詢按鍵矩陣')},
    }
    if cmd in names:
        return names[cmd].get(sub, _t('查詢資訊 %d') % sub)
    if cmd == CMD_CHANGE_MODE:
        return _t('切換到 ') + MODE_NAMES.get(sub, _t('模式 %d') % sub)
    if cmd == CMD_PING:
        return _t('心跳')
    if cmd == CMD_CLEAN:
        dt = struct.unpack_from('<I', packet, 2)[0]
        what = {DATA_KEYS: _t('一般層按鍵'), DATA_FN_KEYS: _t('Fn 層按鍵'), DATA_MACRO: _t('巨集'), DATA_LIGHT_KEY: _t('按鍵燈效索引'),
                DATA_LIGHT: _t('燈效資料'), DATA_MODE_LE: _t('靜態燈色')}.get(dt, str(dt))
        return _t('清除層 %d 的%s') % (sub, what)
    labels = {CMD_KEYS: _t('寫入一般層按鍵'), CMD_FN_KEYS: _t('寫入 Fn 層按鍵'), CMD_MACRO: _t('寫入巨集'),
              CMD_LIGHT_KEY: _t('寫入按鍵燈效索引'), CMD_LIGHT_DATA: _t('寫入燈效資料'), CMD_MODE_LE: _t('寫入靜態燈色')}
    if cmd in labels:
        hdr = struct.unpack_from('<I', packet, 2)[0]
        if cmd == CMD_LIGHT_DATA:
            addr, n = hdr & 0xFFFFFF, hdr >> 24
        else:
            addr, n = hdr & 0xFFFF, hdr >> 16
        return _t('%s（層 %d，位址 %d，%d 位元組）') % (labels[cmd], sub, addr, n)
    if cmd == CMD_KEY_REPORT:
        return _t('按鍵回報設定')
    return _t('指令 0x%02X') % cmd
