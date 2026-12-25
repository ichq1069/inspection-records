# -*- coding: utf-8 -*-
"""单实例消息中转：第二个进程通过 WM_COPYDATA 通知已运行实例直接打开某个表单录入窗口。"""
import ctypes
import queue
import sys
import threading
import traceback

WM_COPYDATA = 0x004A
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
SMTO_ABORTIFHUNG = 0x0002

QUICK_HUB_CLASS = "InspectionRecordsQuickHubW"
QUICK_HUB_TITLE = "InspectionRecordsQuickHub"

COMMAND_PREFIX = "quick-form:"


def available():
    try:
        return sys.platform.startswith("win")
    except Exception:
        return False


if available():
    from ctypes import wintypes
    # 使用独立的 WinDLL 实例，避免与其他模块（如 tray_hotkeys）共享 argtypes 定义导致结构体类型冲突
    _user32 = ctypes.WinDLL("user32")
    _kernel32 = ctypes.WinDLL("kernel32")
    _LRESULT = ctypes.c_ssize_t
    _WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class _WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", _WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class _COPYDATASTRUCT(ctypes.Structure):
        _fields_ = [("dwData", ctypes.c_void_p),
                    ("cbData", wintypes.DWORD),
                    ("lpData", ctypes.c_void_p)]

    _user32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
    _user32.RegisterClassExW.restype = wintypes.WORD
    _user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    _user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    _user32.CreateWindowExW.restype = wintypes.HWND
    _user32.DestroyWindow.argtypes = [wintypes.HWND]
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    _user32.GetMessageW.restype = ctypes.c_int
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.DispatchMessageW.restype = _LRESULT
    _user32.PostQuitMessage.argtypes = [ctypes.c_int]
    _user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.DefWindowProcW.restype = _LRESULT
    _user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowW.restype = wintypes.HWND
    _user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                            wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    _user32.SendMessageTimeoutW.restype = wintypes.LPARAM
    _kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    _kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE


def parse_payload(text):
    """把收到的文本命令解析为模板 ID（int）；无法识别返回 None。"""
    s = str(text or "").strip()
    if not s.startswith(COMMAND_PREFIX):
        return None
    raw = s[len(COMMAND_PREFIX):].strip()
    try:
        tid = int(raw)
    except Exception:
        return None
    return tid if tid > 0 else None


def send_quick(tid, timeout_ms=1500, hwnd=None):
    """向正在运行的实例发送「直接打开表单录入」命令；成功返回 True。

    可传入 hwnd 指定目标消息窗口（自检时避免命中其他正在运行的实例）。
    """
    if not available():
        return False
    try:
        if not hwnd:
            hwnd = _user32.FindWindowW(QUICK_HUB_CLASS, None)
        if not hwnd:
            return False
        data = (COMMAND_PREFIX + str(int(tid))).encode("utf-8")
        buf = ctypes.create_string_buffer(data, len(data) + 1)
        cds = _COPYDATASTRUCT()
        cds.dwData = 0
        cds.cbData = len(data)
        cds.lpData = ctypes.cast(buf, ctypes.c_void_p).value
        result = ctypes.c_size_t(0)
        ok = _user32.SendMessageTimeoutW(hwnd, WM_COPYDATA, 0, ctypes.addressof(cds), SMTO_ABORTIFHUNG,
                                         int(timeout_ms), ctypes.byref(result))
        return bool(ok) and int(result.value) != 0
    except Exception:
        return False


class QuickHub:
    """在后台线程中创建隐藏消息窗口，接收其他进程发来的快速录入命令并转交 Tk 主线程。"""

    def __init__(self, root, on_command=None):
        self.root = root
        self.on_command = on_command
        self.hwnd = None
        self._queue = queue.Queue()
        self._ready = threading.Event()
        self._stopped = False
        self._after_id = None
        self._thread = None
        self._wndproc = None
        if not available():
            return
        self._wndproc = _WNDPROC(self._wndproc_impl)
        self._thread = threading.Thread(target=self._run, name="inspection-quickhub", daemon=True)
        self._thread.start()
        try:
            self._ready.wait(1.5)
        except Exception:
            pass
        try:
            self._after_id = self.root.after(120, self._poll)
        except Exception:
            pass

    def _poll(self):
        if self._stopped:
            return
        try:
            while True:
                try:
                    item = self._queue.get_nowait()
                except queue.Empty:
                    break
                if self.on_command is not None:
                    try:
                        self.on_command(item)
                    except Exception:
                        traceback.print_exc()
        except Exception:
            pass
        try:
            self._after_id = self.root.after(120, self._poll)
        except Exception:
            pass

    def _run(self):
        try:
            hinst = _kernel32.GetModuleHandleW(None)
            wc = _WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = QUICK_HUB_CLASS
            try:
                _user32.RegisterClassExW(ctypes.byref(wc))
            except Exception:
                pass
            hwnd = _user32.CreateWindowExW(0, QUICK_HUB_CLASS, QUICK_HUB_TITLE, 0, 0, 0, 0, 0, None, None, hinst, None)
            self.hwnd = hwnd
            self._ready.set()
            if not hwnd:
                return
            msg = wintypes.MSG()
            while True:
                r = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r <= 0:
                    break
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
            self.hwnd = None
        except Exception:
            traceback.print_exc()
            try:
                self._ready.set()
            except Exception:
                pass

    def _wndproc_impl(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_COPYDATA:
                cds = ctypes.cast(ctypes.c_void_p(lparam), ctypes.POINTER(_COPYDATASTRUCT)).contents
                raw = ctypes.string_at(cds.lpData, cds.cbData) if cds.lpData and cds.cbData else b""
                try:
                    text = raw.decode("utf-8", "ignore")
                except Exception:
                    text = ""
                tid = parse_payload(text)
                if tid is not None:
                    self._queue.put(tid)
                    return 1
                return 0
            if msg == WM_CLOSE:
                _user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                _user32.PostQuitMessage(0)
                return 0
        except Exception:
            traceback.print_exc()
        return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def stop(self):
        if self._stopped:
            return
        self._stopped = True
        try:
            if self._after_id is not None:
                self.root.after_cancel(self._after_id)
        except Exception:
            pass
        self._after_id = None
        try:
            if self.hwnd:
                _user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
        except Exception:
            pass
        try:
            if self._thread is not None and self._thread.is_alive():
                self._thread.join(timeout=1.2)
        except Exception:
            pass
        self.hwnd = None
