# -*- coding: utf-8 -*-
"""Windows 原生文件拖拽支持（WM_DROPFILES，仅依赖系统自带 API，兼容 Windows 7 x64）。

用法：
    token = windnd.register_drop_target(toplevel, callback)
    # callback(paths, screen_x, screen_y) 会在 Tk 空闲时被调用
    windnd.unregister_drop_target(token)
"""
import ctypes
import sys

try:
    import ctypes.wintypes as wt
except Exception:
    wt = None

IS_WINDOWS = sys.platform.startswith("win")
WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4
GA_ROOT = 2
CF_HDROP = 15
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

if IS_WINDOWS:
    _user32 = ctypes.windll.user32
    _shell32 = ctypes.windll.shell32
    _kernel32 = ctypes.windll.kernel32
    _LRESULT = ctypes.c_ssize_t
    _WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class _POINT(ctypes.Structure):
        _fields_ = [("x", wt.LONG), ("y", wt.LONG)]

    class _DROPFILES(ctypes.Structure):
        _fields_ = [("pFiles", wt.DWORD), ("pt", _POINT), ("fNC", wt.BOOL), ("fWide", wt.BOOL)]

    _GetAncestor = _user32.GetAncestor
    _GetAncestor.argtypes = [wt.HWND, wt.UINT]
    _GetAncestor.restype = wt.HWND

    _GetParent = _user32.GetParent
    _GetParent.argtypes = [wt.HWND]
    _GetParent.restype = wt.HWND

    _IsWindow = _user32.IsWindow
    _IsWindow.argtypes = [wt.HWND]
    _IsWindow.restype = wt.BOOL

    _GetCursorPos = _user32.GetCursorPos
    _GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
    _GetCursorPos.restype = wt.BOOL

    _IsClipboardFormatAvailable = _user32.IsClipboardFormatAvailable
    _IsClipboardFormatAvailable.argtypes = [wt.UINT]
    _IsClipboardFormatAvailable.restype = wt.BOOL

    if ctypes.sizeof(ctypes.c_void_p) == 8:
        _SetWindowLongPtr = _user32.SetWindowLongPtrW
        _GetWindowLongPtr = _user32.GetWindowLongPtrW
    else:
        _SetWindowLongPtr = _user32.SetWindowLongW
        _GetWindowLongPtr = _user32.GetWindowLongW
    _SetWindowLongPtr.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_void_p]
    _SetWindowLongPtr.restype = ctypes.c_void_p
    _GetWindowLongPtr.argtypes = [wt.HWND, ctypes.c_int]
    _GetWindowLongPtr.restype = ctypes.c_void_p

    _CallWindowProc = _user32.CallWindowProcW
    _CallWindowProc.argtypes = [ctypes.c_void_p, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _CallWindowProc.restype = _LRESULT

    _DefWindowProc = _user32.DefWindowProcW
    _DefWindowProc.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _DefWindowProc.restype = _LRESULT

    _SendMessage = _user32.SendMessageW
    _SendMessage.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _SendMessage.restype = _LRESULT

    _DragAcceptFiles = _shell32.DragAcceptFiles
    _DragAcceptFiles.argtypes = [wt.HWND, wt.BOOL]
    _DragAcceptFiles.restype = None

    _DragQueryFile = _shell32.DragQueryFileW
    _DragQueryFile.argtypes = [wt.HANDLE, wt.UINT, wt.LPWSTR, wt.UINT]
    _DragQueryFile.restype = wt.UINT

    _DragFinish = _shell32.DragFinish
    _DragFinish.argtypes = [wt.HANDLE]
    _DragFinish.restype = None

    _GlobalAlloc = _kernel32.GlobalAlloc
    _GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
    _GlobalAlloc.restype = wt.HGLOBAL
    _GlobalLock = _kernel32.GlobalLock
    _GlobalLock.argtypes = [wt.HGLOBAL]
    _GlobalLock.restype = ctypes.c_void_p
    _GlobalUnlock = _kernel32.GlobalUnlock
    _GlobalUnlock.argtypes = [wt.HGLOBAL]
    _GlobalUnlock.restype = wt.BOOL

    _targets = {}
    _drop_proc = None


def clipboard_has_text():
    """剪贴板中是否有纯文本（用于决定 Ctrl+V 是粘贴文本还是粘贴图片/文件）。"""
    if not IS_WINDOWS:
        return False
    try:
        return bool(_IsClipboardFormatAvailable(CF_UNICODETEXT))
    except Exception:
        return False


def _toplevel_hwnd(win):
    try:
        child = int(win.winfo_id())
    except Exception:
        return 0
    try:
        root = _GetAncestor(child, GA_ROOT)
        if root:
            return int(root)
        par = _GetParent(child)
        if par:
            return int(par)
    except Exception:
        pass
    return child


def _extract_paths(hdrop):
    paths = []
    try:
        count = int(_DragQueryFile(hdrop, 0xFFFFFFFF, None, 0))
    except Exception:
        count = 0
    for i in range(count):
        try:
            ln = int(_DragQueryFile(hdrop, i, None, 0))
            if ln <= 0:
                continue
            buf = ctypes.create_unicode_buffer(ln + 1)
            _DragQueryFile(hdrop, i, buf, ln + 1)
            if buf.value:
                paths.append(buf.value)
        except Exception:
            continue
    return paths


def _wndproc(hwnd, msg, wparam, lparam):
    try:
        key = int(hwnd)
        tgt = _targets.get(key)
        if tgt is None:
            return _DefWindowProc(hwnd, msg, wparam, lparam)
        if msg == WM_DROPFILES:
            hdrop = wparam
            paths = _extract_paths(hdrop)
            try:
                _DragFinish(hdrop)
            except Exception:
                pass
            sx = sy = -1
            try:
                pt = _POINT()
                if _GetCursorPos(ctypes.byref(pt)):
                    sx, sy = int(pt.x), int(pt.y)
            except Exception:
                pass
            win, cb = tgt["win"], tgt["callback"]
            if paths and cb is not None:
                def _deliver():
                    try:
                        if win.winfo_exists():
                            cb(paths, sx, sy)
                    except Exception:
                        pass
                try:
                    win.after_idle(_deliver)
                except Exception:
                    try:
                        cb(paths, sx, sy)
                    except Exception:
                        pass
            return 0
        old = tgt.get("old_proc")
        if old:
            return _CallWindowProc(ctypes.c_void_p(int(old)), hwnd, msg, wparam, lparam)
    except Exception:
        pass
    try:
        return _DefWindowProc(hwnd, msg, wparam, lparam)
    except Exception:
        return 0


def register_drop_target(win, callback):
    """把 Tk Toplevel 注册为文件拖放目标，返回令牌（非 Windows 返回 None）。"""
    global _drop_proc
    if not IS_WINDOWS:
        return None
    try:
        win.update_idletasks()
    except Exception:
        pass
    hwnd = _toplevel_hwnd(win)
    if not hwnd:
        return None
    if hwnd in _targets:
        _targets[hwnd]["callback"] = callback
        _targets[hwnd]["win"] = win
        try:
            _DragAcceptFiles(hwnd, True)
        except Exception:
            pass
        return hwnd
    if _drop_proc is None:
        _drop_proc = _WNDPROC(_wndproc)
    try:
        old = int(_GetWindowLongPtr(hwnd, GWLP_WNDPROC) or 0)
        _targets[hwnd] = {"win": win, "callback": callback, "old_proc": old, "hwnd": hwnd}
        _DragAcceptFiles(hwnd, True)
        _SetWindowLongPtr(hwnd, GWLP_WNDPROC, ctypes.cast(_drop_proc, ctypes.c_void_p))
    except Exception:
        _targets.pop(hwnd, None)
        return None
    token = hwnd

    def _cleanup(event=None):
        try:
            if event is not None and getattr(event, "widget", None) is not win:
                return
        except Exception:
            pass
        unregister_drop_target(token)

    try:
        win.bind("<Destroy>", _cleanup, add="+")
    except Exception:
        pass
    return token


def unregister_drop_target(token):
    if not IS_WINDOWS or not token:
        return
    try:
        key = int(token)
    except Exception:
        return
    tgt = _targets.pop(key, None)
    if not tgt:
        return
    try:
        hwnd = int(tgt["hwnd"])
        if _IsWindow(hwnd):
            try:
                _DragAcceptFiles(hwnd, False)
            except Exception:
                pass
            old = tgt.get("old_proc")
            if old:
                _SetWindowLongPtr(hwnd, GWLP_WNDPROC, ctypes.c_void_p(int(old)))
    except Exception:
        pass


def send_test_drop(win_or_hwnd, paths):
    """自检用：向窗口投递一个模拟的 WM_DROPFILES 消息（不影响系统剪贴板）。"""
    if not IS_WINDOWS:
        return False
    if hasattr(win_or_hwnd, "winfo_id"):
        hwnd = _toplevel_hwnd(win_or_hwnd)
    else:
        hwnd = int(win_or_hwnd)
    if not hwnd:
        return False
    text = "\0".join([str(p) for p in (paths or [])]) + "\0\0"
    payload = text.encode("utf-16le")
    hdr = _DROPFILES(pFiles=ctypes.sizeof(_DROPFILES), pt=_POINT(0, 0), fNC=False, fWide=True)
    raw = bytes(hdr) + payload
    hmem = _GlobalAlloc(GMEM_MOVEABLE, len(raw))
    if not hmem:
        return False
    ptr = _GlobalLock(hmem)
    if not ptr:
        return False
    try:
        ctypes.memmove(ptr, raw, len(raw))
    finally:
        _GlobalUnlock(hmem)
    _SendMessage(hwnd, WM_DROPFILES, hmem, 0)
    return True
