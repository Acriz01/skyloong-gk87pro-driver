"""CRC16-CCITT（多項式 0x1021，起始值 0xFFFF），和官方驅動 utils.js 完全相同。

用在兩個地方：
  - 每個送給鍵盤的 64 位元組封包，都要帶這個檢查碼（見 protocol.py）
  - 官方檔案格式的加密金鑰（見 cmf.py）
"""

# 先算好 256 個值的查表，之後每個位元組只要查一次表（比逐位元計算快很多）
_TABLE = []
for _i in range(256):
    _c = _i << 8
    for _ in range(8):
        _c = ((_c << 1) ^ 0x1021) if (_c & 0x8000) else (_c << 1)
        _c &= 0xFFFF
    _TABLE.append(_c)


def crc16(data, init=0xFFFF):
    """算 data（bytes 或整數串列）的 CRC16。init 可以接著上一段的結果繼續算。"""
    crc = init
    for b in data:
        crc = ((crc << 8) ^ _TABLE[((crc >> 8) ^ b) & 0xFF]) & 0xFFFF
    return crc
