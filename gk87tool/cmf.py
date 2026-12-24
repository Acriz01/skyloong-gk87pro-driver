"""官方驅動的檔案格式（.cmf 設定檔、.le 燈效、.cms 巨集）讀寫。

官方把 JSON/文字內容用一個以 CRC 當金鑰的 XOR 方式包起來，
這裡照 cmfcodec.js 實作，讓本程式可以匯入、匯出官方檔案。
"""
import struct
import time

from .crc import crc16
from .i18n import _t

# 檔案格式（全部是小端序）：
#   位置 0～3    MAGIC（ASCII 的 "1FMC"）
#   位置 4～7    檔頭的 CRC（算的時候這 4 格先當 0）
#   位置 8～11   建立時間（Unix 秒數）
#   位置 12～15  內容長度
#   位置 16～19  內容（解密後）的 CRC
#   位置 20      檔案類型（下面的 TYPE_*）
#   位置 24～31  名稱（最多 8 個字元）
#   位置 32 以後 加密過的內容
MAGIC = 0x434D4631
TYPE_PROFILE = 1
TYPE_LIGHT = 2
TYPE_MACRO = 5
_TYPE_NAMES = ['_', 'PROFILE', 'LIGHT', 'STATASTIC', 'APPCONF', 'MACRO']


def _init_crc(type_, name):
    """加密金鑰的起始值：先算類型名稱的 CRC，再接著算 8 位元組的檔名。"""
    g = crc16(_TYPE_NAMES[type_].encode('latin1'))
    nb = bytearray(8)
    raw = name.encode('latin1')[:8]
    nb[:len(raw)] = raw
    return crc16(nb, g)


def decode(buf):
    """回傳 (header dict, 內容 bytes)。"""
    if len(buf) < 32:
        raise ValueError(_t('檔案太短，不是官方格式'))
    magic, hcrc, t, size, dcrc = struct.unpack_from('<IIIII', buf, 0)
    if magic != MAGIC:
        raise ValueError(_t('不是官方 CMF 格式（檔頭不符）'))
    type_ = buf[20]
    name = buf[24:32].split(b'\0')[0].decode('latin1')
    if type_ >= len(_TYPE_NAMES):
        raise ValueError(_t('未知的檔案類型 %d') % type_)
    g = _init_crc(type_, name)
    body = bytearray(buf[32:])
    # 解密：每個位元組和金鑰的低 8 位元做 XOR，金鑰再用「解出來的明文」更新
    for i in range(len(body)):
        body[i] ^= g & 0xFF
        g = crc16(body[i:i + 1], g)
    return {'type': type_, 'name': name, 'time': t, 'size': size, 'dcrc': dcrc}, bytes(body)


def encode(type_, name, content, timestamp=None):
    """把內容（文字或 bytes）包成官方格式。和 decode 互為反向。"""
    if isinstance(content, str):
        content = content.encode('utf-8')
    data = bytearray(content)
    t = int(time.time()) if timestamp is None else int(timestamp)
    dcrc = crc16(data)
    hdr = bytearray(32)
    struct.pack_into('<IIIII', hdr, 0, MAGIC, 0, t, len(data), dcrc)
    hdr[20] = type_
    raw = name.encode('latin1')[:8]
    hdr[24:24 + len(raw)] = raw
    hcrc = crc16(hdr)
    struct.pack_into('<I', hdr, 4, hcrc)
    g = _init_crc(type_, name)
    out = bytearray(len(data))
    # 加密：和 decode 相同，金鑰也是用「明文」更新，所以兩邊才對得起來
    for i in range(len(data)):
        out[i] = data[i] ^ (g & 0xFF)
        g = crc16(data[i:i + 1], g)
    return bytes(hdr) + bytes(out)


def read_text(path):
    """讀官方檔案，回傳解密後的文字。"""
    with open(path, 'rb') as f:
        _, body = decode(f.read())
    return body.decode('utf-8', 'replace')


def write_text(path, type_, name, text):
    """把文字存成官方格式的檔案（例如匯出 .le 燈效）。"""
    with open(path, 'wb') as f:
        f.write(encode(type_, name, text))
