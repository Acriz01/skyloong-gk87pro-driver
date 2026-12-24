"""USB HID 存取。

依序嘗試：
  1. hidapi 套件（pip install hidapi，最穩定）
  2. 內建的 Windows 原生方式（用 ctypes 直接呼叫 Windows 的 hid.dll，免安裝）
  3. 模擬鍵盤（沒有鍵盤時用來熟悉介面）

所有後端都提供相同介面：
  list_devices() -> [DeviceInfo]
  open(info)     -> Transport（write(64 位元組) / read(逾時毫秒) / close()）

名詞：
  HID      USB 上「人機介面裝置」的標準，鍵盤、滑鼠都是；不用另外裝驅動程式就能存取。
  報告     HID 一次傳的一包資料。這把鍵盤每包 64 位元組，送出時前面要多加 1 個「報告編號 0」，
           所以作業系統看到的長度是 65。
  用途頁   每個 HID 介面會標示自己是做什麼的：0x01＝一般桌面（鍵盤、滑鼠），0x0C＝多媒體鍵，
           0xFF00 以上＝廠商自訂。鍵盤設定、螢幕傳圖都走廠商自訂或多媒體那個介面。

想支援 macOS／Linux：hidapi 後端本來就跨平台，裝好 hidapi 套件應該就能用（沒有實測）。
"""
import sys
import threading
import time
from .i18n import _t


class DeviceInfo(object):
    """一個 USB HID 介面的資訊（還沒打開）。path 是作業系統給的裝置路徑，open() 時要用。"""

    def __init__(self, path, vid, pid, usage_page=0, usage=0, interface=-1, product='', manufacturer='',
                 serial='', in_len=0, out_len=0, backend=''):
        self.path = path
        self.vid = vid
        self.pid = pid
        self.usage_page = usage_page
        self.usage = usage
        self.interface = interface
        self.product = product or ''
        self.manufacturer = manufacturer or ''
        self.serial = serial or ''
        self.in_len = in_len
        self.out_len = out_len
        self.backend = backend

    def is_vendor(self):
        """廠商自訂的介面（設定封包走這裡）。"""
        return self.usage_page >= 0xFF00

    def is_protected(self):
        # Windows 會獨占鍵盤與滑鼠介面，打不開是正常的
        return self.usage_page == 0x01 and self.usage in (0x02, 0x06)

    def describe(self):
        """一行白話說明，顯示在「診斷」頁和執行記錄裡。"""
        kind = _t('廠商自訂（設定用）') if self.is_vendor() else (
            _t('鍵盤輸入') if (self.usage_page, self.usage) == (1, 6) else
            _t('滑鼠') if (self.usage_page, self.usage) == (1, 2) else
            _t('多媒體鍵') if self.usage_page == 0x0C else
            _t('系統控制') if (self.usage_page, self.usage) == (1, 0x80) else _t('其他'))
        return _t('%04X:%04X 介面%s 用途頁0x%04X/0x%04X（%s）%s') % (
            self.vid, self.pid, self.interface, self.usage_page, self.usage, kind,
            (_t(' 「%s」') % self.product) if self.product else '')


class HidError(Exception):
    """USB 存取失敗（打不開、寫入失敗、讀取中斷）。"""
    pass


# =================================================================== hidapi
class _HidapiTransport(object):
    """用 hidapi 套件打開的裝置。pip 上有兩種同名套件（hidapi 與 hid），寫法不同，這裡兩種都支援。"""

    def __init__(self, mod, info):
        self._mod = mod
        path = info.path
        if isinstance(path, str):
            path = path.encode('utf-8')
        if hasattr(mod, 'device'):          # cython-hidapi
            self._dev = mod.device()
            self._dev.open_path(path)
            self._kind = 'cython'
        else:                               # pyhidapi (hid.Device)
            self._dev = mod.Device(path=path)
            self._kind = 'ctypes'
        try:
            if self._kind == 'cython':
                self._dev.set_nonblocking(0)
        except Exception:
            pass

    def write(self, data64):
        report = bytes([0]) + bytes(data64)          # 前面加報告編號 0
        n = self._dev.write(list(report) if self._kind == 'cython' else report)
        if n is not None and n < 0:
            raise HidError(_t('寫入失敗'))

    def read(self, timeout_ms):
        if self._kind == 'cython':
            d = self._dev.read(64, timeout_ms)
        else:
            d = self._dev.read(64, timeout_ms)
        if not d:
            return None
        return bytes(d)

    def close(self):
        try:
            self._dev.close()
        except Exception:
            pass


class HidapiBackend(object):
    """首選的後端：pip install hidapi。沒裝時建立物件會丟 ImportError，程式就改用 Windows 內建的方式。"""
    name = 'hidapi 套件'

    def __init__(self):
        import hid  # noqa
        self._mod = hid
        if not hasattr(hid, 'enumerate'):
            raise ImportError(_t('hid 模組不完整'))
        hid.enumerate(0x1EA7, 0x0907)   # 確認底層 DLL 能用

    def list_devices(self, vid=0, pid=0):
        out = []
        for d in self._mod.enumerate(vid, pid):
            path = d.get('path')
            if isinstance(path, bytes):
                path = path.decode('utf-8', 'replace')
            out.append(DeviceInfo(path, d.get('vendor_id', 0), d.get('product_id', 0), d.get('usage_page', 0),
                                  d.get('usage', 0), d.get('interface_number', -1), d.get('product_string'),
                                  d.get('manufacturer_string'), d.get('serial_number'), 0, 0, self.name))
        return out

    def open(self, info):
        try:
            return _HidapiTransport(self._mod, info)
        except Exception as e:
            raise HidError(_t('無法開啟裝置：%s') % e)


# =================================================================== Windows 原生
class WinHidBackend(object):
    """不用裝任何套件的後端：用 ctypes 直接呼叫 Windows 的 hid.dll、setupapi.dll、kernel32.dll。

    流程：SetupDi* 列出所有 HID 裝置路徑 → CreateFileW 打開 → HidD_GetAttributes 讀廠商／產品編號
    → HidP_GetCaps 讀用途頁和報告長度。讀寫用「重疊 I/O」（OVERLAPPED），才能設定逾時。
    """
    name = 'Windows 內建（免安裝）'

    def __init__(self):
        if sys.platform != 'win32':
            raise ImportError(_t('只能在 Windows 使用'))
        import ctypes
        from ctypes import wintypes
        self.ct = ctypes
        self.wt = wintypes
        self.k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        self.hid = ctypes.WinDLL('hid', use_last_error=True)
        self.sa = ctypes.WinDLL('setupapi', use_last_error=True)
        self._define()

    def _define(self):
        """宣告用到的 Windows 結構與函式參數型別（照 Windows SDK 的定義）。
        一定要宣告 argtypes／restype，否則 64 位元 Python 會把指標截斷而當掉。"""
        ct, wt = self.ct, self.wt

        class GUID(ct.Structure):
            _fields_ = [('Data1', wt.DWORD), ('Data2', wt.WORD), ('Data3', wt.WORD), ('Data4', ct.c_ubyte * 8)]

        class SP_DEVICE_INTERFACE_DATA(ct.Structure):
            _fields_ = [('cbSize', wt.DWORD), ('InterfaceClassGuid', GUID), ('Flags', wt.DWORD),
                        ('Reserved', ct.c_void_p)]

        class HIDD_ATTRIBUTES(ct.Structure):
            _fields_ = [('Size', wt.ULONG), ('VendorID', wt.USHORT), ('ProductID', wt.USHORT),
                        ('VersionNumber', wt.USHORT)]

        class HIDP_CAPS(ct.Structure):
            _fields_ = [('Usage', wt.USHORT), ('UsagePage', wt.USHORT), ('InputReportByteLength', wt.USHORT),
                        ('OutputReportByteLength', wt.USHORT), ('FeatureReportByteLength', wt.USHORT),
                        ('Reserved', wt.USHORT * 17), ('NumberLinkCollectionNodes', wt.USHORT),
                        ('NumberInputButtonCaps', wt.USHORT), ('NumberInputValueCaps', wt.USHORT),
                        ('NumberInputDataIndices', wt.USHORT), ('NumberOutputButtonCaps', wt.USHORT),
                        ('NumberOutputValueCaps', wt.USHORT), ('NumberOutputDataIndices', wt.USHORT),
                        ('NumberFeatureButtonCaps', wt.USHORT), ('NumberFeatureValueCaps', wt.USHORT),
                        ('NumberFeatureDataIndices', wt.USHORT)]

        class OVERLAPPED(ct.Structure):
            _fields_ = [('Internal', ct.c_void_p), ('InternalHigh', ct.c_void_p), ('Offset', wt.DWORD),
                        ('OffsetHigh', wt.DWORD), ('hEvent', wt.HANDLE)]

        self.GUID, self.SPDID, self.ATTR, self.CAPS, self.OVL = GUID, SP_DEVICE_INTERFACE_DATA, HIDD_ATTRIBUTES, HIDP_CAPS, OVERLAPPED
        k, h, s = self.k32, self.hid, self.sa
        h.HidD_GetHidGuid.argtypes = [ct.POINTER(GUID)]
        h.HidD_GetAttributes.argtypes = [wt.HANDLE, ct.POINTER(HIDD_ATTRIBUTES)]
        h.HidD_GetAttributes.restype = wt.BOOLEAN
        h.HidD_GetPreparsedData.argtypes = [wt.HANDLE, ct.POINTER(ct.c_void_p)]
        h.HidD_GetPreparsedData.restype = wt.BOOLEAN
        h.HidD_FreePreparsedData.argtypes = [ct.c_void_p]
        h.HidD_FreePreparsedData.restype = wt.BOOLEAN
        h.HidP_GetCaps.argtypes = [ct.c_void_p, ct.POINTER(HIDP_CAPS)]
        h.HidP_GetCaps.restype = ct.c_long
        for fn in ('HidD_GetProductString', 'HidD_GetManufacturerString', 'HidD_GetSerialNumberString'):
            getattr(h, fn).argtypes = [wt.HANDLE, ct.c_void_p, wt.ULONG]
            getattr(h, fn).restype = wt.BOOLEAN
        s.SetupDiGetClassDevsW.argtypes = [ct.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
        s.SetupDiGetClassDevsW.restype = ct.c_void_p
        s.SetupDiEnumDeviceInterfaces.argtypes = [ct.c_void_p, ct.c_void_p, ct.POINTER(GUID), wt.DWORD,
                                                  ct.POINTER(SP_DEVICE_INTERFACE_DATA)]
        s.SetupDiEnumDeviceInterfaces.restype = wt.BOOL
        s.SetupDiGetDeviceInterfaceDetailW.argtypes = [ct.c_void_p, ct.POINTER(SP_DEVICE_INTERFACE_DATA),
                                                       ct.c_void_p, wt.DWORD, ct.POINTER(wt.DWORD), ct.c_void_p]
        s.SetupDiGetDeviceInterfaceDetailW.restype = wt.BOOL
        s.SetupDiDestroyDeviceInfoList.argtypes = [ct.c_void_p]
        s.SetupDiDestroyDeviceInfoList.restype = wt.BOOL
        k.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
        k.CreateFileW.restype = wt.HANDLE
        k.CloseHandle.argtypes = [wt.HANDLE]
        k.CloseHandle.restype = wt.BOOL
        k.CreateEventW.argtypes = [ct.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
        k.CreateEventW.restype = wt.HANDLE
        k.ResetEvent.argtypes = [wt.HANDLE]
        k.ResetEvent.restype = wt.BOOL
        k.WriteFile.argtypes = [wt.HANDLE, ct.c_void_p, wt.DWORD, ct.POINTER(wt.DWORD), ct.POINTER(OVERLAPPED)]
        k.WriteFile.restype = wt.BOOL
        k.ReadFile.argtypes = [wt.HANDLE, ct.c_void_p, wt.DWORD, ct.POINTER(wt.DWORD), ct.POINTER(OVERLAPPED)]
        k.ReadFile.restype = wt.BOOL
        k.GetOverlappedResult.argtypes = [wt.HANDLE, ct.POINTER(OVERLAPPED), ct.POINTER(wt.DWORD), wt.BOOL]
        k.GetOverlappedResult.restype = wt.BOOL
        k.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
        k.WaitForSingleObject.restype = wt.DWORD
        k.CancelIo.argtypes = [wt.HANDLE]
        k.CancelIo.restype = wt.BOOL
        k.CancelIoEx.argtypes = [wt.HANDLE, ct.POINTER(OVERLAPPED)]
        k.CancelIoEx.restype = wt.BOOL

    def _invalid(self, h):
        """Windows 打開失敗時回傳 INVALID_HANDLE_VALUE（-1）。"""
        return h is None or h == 0 or h == self.ct.c_void_p(-1).value

    def _open_handle(self, path, access):
        """access='query' 只查資訊（不需要讀寫權限，被別的程式占用時也能查）；'rw' 可以讀寫。"""
        GENERIC_READ, GENERIC_WRITE = 0x80000000, 0x40000000
        FILE_SHARE_READ, FILE_SHARE_WRITE, OPEN_EXISTING, FILE_FLAG_OVERLAPPED = 1, 2, 3, 0x40000000
        acc = 0 if access == 'query' else (GENERIC_READ | GENERIC_WRITE)
        h = self.k32.CreateFileW(path, acc, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING,
                                 FILE_FLAG_OVERLAPPED, None)
        return None if self._invalid(h) else h

    def _string(self, h, fn):
        buf = self.ct.create_unicode_buffer(256)
        if getattr(self.hid, fn)(h, buf, self.ct.sizeof(buf)):
            return buf.value
        return ''

    def list_devices(self, vid=0, pid=0):
        ct, wt = self.ct, self.wt
        guid = self.GUID()
        self.hid.HidD_GetHidGuid(ct.byref(guid))
        DIGCF_PRESENT, DIGCF_DEVICEINTERFACE = 0x2, 0x10
        hset = self.sa.SetupDiGetClassDevsW(ct.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
        if self._invalid(hset):
            return []
        out = []
        try:
            idx = 0
            while idx < 512:
                did = self.SPDID()
                did.cbSize = ct.sizeof(self.SPDID)
                if not self.sa.SetupDiEnumDeviceInterfaces(hset, None, ct.byref(guid), idx, ct.byref(did)):
                    break
                idx += 1
                need = wt.DWORD(0)
                self.sa.SetupDiGetDeviceInterfaceDetailW(hset, ct.byref(did), None, 0, ct.byref(need), None)
                if need.value == 0:
                    continue
                buf = ct.create_string_buffer(need.value + 4)
                # SP_DEVICE_INTERFACE_DETAIL_DATA_W.cbSize：64 位元是 8，32 位元是 6
                ct.cast(buf, ct.POINTER(wt.DWORD))[0] = 8 if ct.sizeof(ct.c_void_p) == 8 else 6
                if not self.sa.SetupDiGetDeviceInterfaceDetailW(hset, ct.byref(did), buf, need, None, None):
                    continue
                path = ct.wstring_at(ct.addressof(buf) + 4)
                h = self._open_handle(path, 'query')
                if h is None:
                    continue
                try:
                    attr = self.ATTR()
                    attr.Size = ct.sizeof(self.ATTR)
                    if not self.hid.HidD_GetAttributes(h, ct.byref(attr)):
                        continue
                    if vid and attr.VendorID != vid:
                        continue
                    if pid and attr.ProductID != pid:
                        continue
                    caps = self.CAPS()
                    pp = ct.c_void_p()
                    up = us = inl = outl = 0
                    if self.hid.HidD_GetPreparsedData(h, ct.byref(pp)):
                        if self.hid.HidP_GetCaps(pp, ct.byref(caps)) == 0x110000:   # HIDP_STATUS_SUCCESS
                            up, us = caps.UsagePage, caps.Usage
                            inl, outl = caps.InputReportByteLength, caps.OutputReportByteLength
                        self.hid.HidD_FreePreparsedData(pp)
                    # 裝置路徑裡的「&mi_01」代表 USB 介面編號 1
                    iface = -1
                    low = path.lower()
                    if '&mi_' in low:
                        try:
                            iface = int(low.split('&mi_')[1][:2], 16)
                        except ValueError:
                            pass
                    out.append(DeviceInfo(path, attr.VendorID, attr.ProductID, up, us, iface,
                                          self._string(h, 'HidD_GetProductString'),
                                          self._string(h, 'HidD_GetManufacturerString'),
                                          self._string(h, 'HidD_GetSerialNumberString'), inl, outl, self.name))
                finally:
                    self.k32.CloseHandle(h)
        finally:
            self.sa.SetupDiDestroyDeviceInfoList(hset)
        return out

    def open(self, info):
        h = self._open_handle(info.path, 'rw')
        if h is None:
            raise HidError(_t('無法開啟裝置（錯誤碼 %d）。如果官方驅動還開著，請先從右下角系統匣把它結束。')
                           % self.ct.get_last_error())
        return _WinTransport(self, h, info)


class _WinTransport(object):
    """用 Windows 內建方式打開的裝置。讀取時保留一個「還在等」的讀取要求（_pending），
    逾時就先回傳 None，下次再接著等同一個要求，這樣不會漏掉鍵盤的回應。"""

    def __init__(self, be, handle, info):
        self.be = be
        self.h = handle
        self.out_len = max(info.out_len or 65, 65)
        self.in_len = max(info.in_len or 65, 65)
        ct = be.ct
        self._wev = be.k32.CreateEventW(None, True, False, None)
        self._rev = be.k32.CreateEventW(None, True, False, None)
        self._rbuf = ct.create_string_buffer(self.in_len)
        self._rovl = be.OVL()
        self._pending = False
        self._lock = threading.Lock()

    def write(self, data64):
        ct, wt, k = self.be.ct, self.be.wt, self.be.k32
        report = bytes([0]) + bytes(data64)
        report += bytes(self.out_len - len(report))
        buf = ct.create_string_buffer(report, len(report))
        ovl = self.be.OVL()
        ovl.hEvent = self._wev
        k.ResetEvent(self._wev)
        written = wt.DWORD(0)
        ok = k.WriteFile(self.h, buf, len(report), None, ct.byref(ovl))
        if not ok:
            err = ct.get_last_error()
            if err != 997:   # ERROR_IO_PENDING
                raise HidError(_t('寫入失敗（錯誤碼 %d）') % err)
            if k.WaitForSingleObject(self._wev, 2000) != 0:
                k.CancelIo(self.h)
                k.GetOverlappedResult(self.h, ct.byref(ovl), ct.byref(written), True)  # 等取消完成
                raise HidError(_t('寫入逾時'))
        if not k.GetOverlappedResult(self.h, ct.byref(ovl), ct.byref(written), False):
            raise HidError(_t('寫入失敗（錯誤碼 %d）') % ct.get_last_error())

    def read(self, timeout_ms):
        ct, wt, k = self.be.ct, self.be.wt, self.be.k32
        with self._lock:
            if not self._pending:
                self._rovl = self.be.OVL()
                self._rovl.hEvent = self._rev
                k.ResetEvent(self._rev)
                ok = k.ReadFile(self.h, self._rbuf, self.in_len, None, ct.byref(self._rovl))
                if not ok:
                    err = ct.get_last_error()
                    if err != 997:
                        raise HidError(_t('讀取失敗（錯誤碼 %d）') % err)
                self._pending = True
            r = k.WaitForSingleObject(self._rev, int(timeout_ms))
            if r != 0:
                return None
            n = wt.DWORD(0)
            ok = k.GetOverlappedResult(self.h, ct.byref(self._rovl), ct.byref(n), False)
            self._pending = False
            if not ok:
                raise HidError(_t('讀取失敗（錯誤碼 %d）') % ct.get_last_error())
            raw = self._rbuf.raw[:n.value]
            if not raw:
                return None
            return raw[1:65]   # 去掉報告編號 0

    def close(self):
        k, ct, wt = self.be.k32, self.be.ct, self.be.wt
        with self._lock:
            try:
                if self._pending:
                    # 讀取要求是背景執行緒送出的；CancelIo 只能取消「自己這條執行緒」的要求，
                    # 要用 CancelIoEx，否則下一行可能永遠等不到、整個程式卡死
                    k.CancelIoEx(self.h, ct.byref(self._rovl))
                    n = wt.DWORD(0)
                    k.GetOverlappedResult(self.h, ct.byref(self._rovl), ct.byref(n), True)
                    self._pending = False
            except Exception:
                pass
        for hh in (self.h, self._wev, self._rev):
            try:
                k.CloseHandle(hh)
            except Exception:
                pass


# =================================================================== 選擇後端
def available_backends():
    """回傳 [(名稱, 後端物件或 None, 失敗原因)]。"""
    res = []
    for cls in (HidapiBackend, WinHidBackend):
        try:
            res.append((cls.name, cls(), ''))
        except Exception as e:  # noqa
            res.append((cls.name, None, str(e) or e.__class__.__name__))
    return res


def default_backend():
    """回傳第一個能用的後端（hidapi 優先），都不能用時回傳 None。"""
    for name, be, err in available_backends():
        if be is not None:
            return be
    return None
