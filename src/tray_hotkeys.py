# -*- coding: utf-8 -*-
"""系统托盘图标与全局快捷键（纯 ctypes Win32 调用，兼容 Windows 7 / 8 / 10 / 11）。"""
import ctypes
import os
import queue
import threading
import traceback

WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_NULL = 0x0000
WM_HOTKEY = 0x0312
WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_TRAY_REFRESH = WM_APP + 2
WM_TRAY_NOTIFY = WM_APP + 3
WM_TRAY_STOP = WM_APP + 4

WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B
NIN_BALLOONUSERCLICK = 0x0405

NIM_ADD = 0x0000
NIM_MODIFY = 0x0001
NIM_DELETE = 0x0002
NIF_MESSAGE = 0x0001
NIF_ICON = 0x0002
NIF_TIP = 0x0004
NIF_INFO = 0x0010
NIIF_INFO = 0x00000001
NIIF_WARNING = 0x00000002

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_1 = 0x31
VK_2 = 0x32
HOTKEY_SHOW_ID = 1
HOTKEY_QUICK_ID = 2

MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
TPM_RIGHTBUTTON = 0x0002
TPM_NONOTIFY = 0x0080
TPM_RETURNCMD = 0x0100

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
IDI_APPLICATION = 32512
SM_CXSMICON = 49
SM_CYSMICON = 50


def available():
    """当前环境是否支持托盘与全局快捷键（仅 Windows 桌面）。"""
    try:
        import sys
        return sys.platform.startswith("win")
    except Exception:
        return False


if available():
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32
    LRESULT = ctypes.c_ssize_t

    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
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

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uTimeoutOrVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", ctypes.c_byte * 16),
            ("hBalloonIcon", wintypes.HICON),
        ]

    HINSTANCE = wintypes.HINSTANCE
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM if hasattr(wintypes, "ATOM") else wintypes.WORD
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wintypes.HWND, wintypes.HMENU, HINSTANCE, wintypes.LPVOID]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.LoadImageW.argtypes = [HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadIconW.argtypes = [HINSTANCE, wintypes.LPCWSTR]
    user32.LoadIconW.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      wintypes.HWND, ctypes.c_void_p]
    user32.TrackPopupMenu.restype = ctypes.c_int
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = HINSTANCE
    _TASKBAR_CREATED = user32.RegisterWindowMessageW("TaskbarCreated")


class TrayHotkeys:
    """托盘图标 + 全局快捷键控制器。

    在后台线程中创建隐藏的 Win32 窗口并运行消息循环，所有回调都通过队列投递到 Tk 主线程执行。
    on_show: 呼出主界面（Ctrl+Alt+1 / 左键单击托盘图标）
    on_quick: 呼出主界面并打开快速录入（Ctrl+Alt+2）
    on_exit: 退出程序（托盘菜单）
    """

    def __init__(self, root, icon_path=None, title="检查记录管理", on_show=None, on_quick=None, on_exit=None,
                 background=True, hotkeys=True, on_form=None, extra_hotkeys=None):
        self.root = root
        self.icon_path = icon_path
        self.title = title or "检查记录管理"
        self.on_show = on_show
        self.on_quick = on_quick
        self.on_exit = on_exit
        self.on_form = on_form
        self._extra_specs = list(extra_hotkeys or [])
        self._extra_active = {}
        self._extra_status = {}
        self._extra_ids = []
        self.background = bool(background)
        self._want_hotkeys = bool(hotkeys)
        self._events = queue.Queue()
        self._lock = threading.Lock()
        self._pending_notify = None
        self._stopped = False
        self._after_id = None
        self._thread = None
        self.hwnd = None
        self._wndproc = None
        self._className = "InspectionTrayWnd_%d_%d" % (os.getpid(), id(self))
        self._icon = None
        self._nid = None
        self._hk_show = False
        self._hk_quick = False
        self._hotkeys_synced = False
        self._ready = threading.Event()
        if not available():
            return
        self._wndproc = WNDPROC(self._wndproc_impl)
        self._thread = threading.Thread(target=self._run, name="inspection-tray", daemon=True)
        self._thread.start()
        try:
            self._ready.wait(1.5)
        except Exception:
            pass
        try:
            self._after_id = self.root.after(120, self._poll)
        except Exception:
            pass

    # ------------------------------------------------------------ Tk 主线程轮询
    def _poll(self):
        if self._stopped:
            return
        try:
            while True:
                try:
                    act = self._events.get_nowait()
                except queue.Empty:
                    break
                if isinstance(act, tuple) and act and act[0] == "form":
                    if self.on_form is not None:
                        try:
                            self.on_form(act[1])
                        except Exception:
                            traceback.print_exc()
                    continue
                fn = {"show": self.on_show, "quick": self.on_quick, "exit": self.on_exit}.get(act)
                if fn is not None:
                    try:
                        fn()
                    except Exception:
                        traceback.print_exc()
        except Exception:
            pass
        try:
            self._after_id = self.root.after(120, self._poll)
        except Exception:
            pass

    def _post(self, act):
        self._events.put(act)

    # ------------------------------------------------------------ 后台线程
    def _run(self):
        try:
            hinst = kernel32.GetModuleHandleW(None)
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = self._className
            try:
                user32.RegisterClassExW(ctypes.byref(wc))
            except Exception:
                pass
            hwnd = user32.CreateWindowExW(0, self._className, "InspectionTray", 0, 0, 0, 0, 0, None, None, hinst, None)
            self.hwnd = hwnd
            if not hwnd:
                self._ready.set()
                return
            self._load_icon()
            self._add_icon()
            if self._want_hotkeys:
                self._register_hotkeys()
            self._ready.set()
            msg = wintypes.MSG()
            while True:
                r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            self._cleanup()
            try:
                user32.UnregisterClassW(self._className, hinst)
            except Exception:
                pass
        except Exception:
            traceback.print_exc()
            try:
                self._ready.set()
            except Exception:
                pass

    def _cleanup(self):
        try:
            self._remove_icon()
        except Exception:
            pass
        try:
            self._unregister_hotkeys()
        except Exception:
            pass
        try:
            if self._icon:
                user32.DestroyIcon(self._icon)
                self._icon = None
        except Exception:
            pass
        self.hwnd = None

    def _load_icon(self):
        try:
            cx = user32.GetSystemMetrics(SM_CXSMICON) or 16
            cy = user32.GetSystemMetrics(SM_CYSMICON) or 16
            if self.icon_path and os.path.exists(self.icon_path):
                h = user32.LoadImageW(None, self.icon_path, IMAGE_ICON, cx, cy, LR_LOADFROMFILE)
                if h:
                    self._icon = h
                    return
            h = user32.LoadIconW(None, wintypes.LPCWSTR(IDI_APPLICATION))
            if not h:
                h = user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, wintypes.LPCWSTR))
            self._icon = h
        except Exception:
            self._icon = None

    def _base_nid(self):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        return nid

    def _add_icon(self):
        if not self.hwnd:
            return False
        ok = False
        for attempt in range(4):
            nid = self._base_nid()
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAY
            nid.hIcon = self._icon
            nid.szTip = str(self.title)[:120]
            ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
            if ok:
                self._nid = nid
                break
            time_sleep = 0.25
            try:
                import time as _t
                _t.sleep(time_sleep)
            except Exception:
                pass
        return ok

    def _update_tip(self):
        if not self.hwnd:
            return
        try:
            nid = self._base_nid()
            nid.uFlags = NIF_TIP
            nid.szTip = str(self.title)[:120]
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
        except Exception:
            pass

    def _remove_icon(self):
        if not self.hwnd:
            return
        try:
            nid = self._base_nid()
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        except Exception:
            pass

    def _register_hotkeys(self):
        if not self.hwnd:
            return
        mods = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
        self._hk_show = False
        self._hk_quick = False
        for hk_id, vk in ((HOTKEY_SHOW_ID, VK_1), (HOTKEY_QUICK_ID, VK_2)):
            ok = bool(user32.RegisterHotKey(self.hwnd, hk_id, mods, vk))
            if not ok:
                ok = bool(user32.RegisterHotKey(self.hwnd, hk_id, MOD_CONTROL | MOD_ALT, vk))
            if hk_id == HOTKEY_SHOW_ID:
                self._hk_show = ok
            else:
                self._hk_quick = ok
        self._extra_active = {}
        self._extra_status = {}
        self._extra_ids = []
        for idx, item in enumerate(list(self._extra_specs)):
            try:
                tid, emods, vk = item
                tid = int(tid)
            except Exception:
                continue
            hid = 100 + idx
            self._extra_ids.append(hid)
            ok = bool(user32.RegisterHotKey(self.hwnd, hid, int(emods) | MOD_NOREPEAT, int(vk)))
            if not ok:
                ok = bool(user32.RegisterHotKey(self.hwnd, hid, int(emods), int(vk)))
            self._extra_status[tid] = ok
            if ok:
                self._extra_active[hid] = tid
        self._hotkeys_synced = True

    def _unregister_hotkeys(self):
        if not self.hwnd:
            return
        try:
            user32.UnregisterHotKey(self.hwnd, HOTKEY_SHOW_ID)
            user32.UnregisterHotKey(self.hwnd, HOTKEY_QUICK_ID)
        except Exception:
            pass
        for hid in list(self._extra_ids or []) + list((self._extra_active or {}).keys()):
            try:
                user32.UnregisterHotKey(self.hwnd, int(hid))
            except Exception:
                pass
        self._hk_show = False
        self._hk_quick = False
        self._extra_ids = []
        self._extra_active = {}
        self._extra_status = {}

    def _show_menu(self, hwnd):
        try:
            menu = user32.CreatePopupMenu()
            if not menu:
                return
            user32.AppendMenuW(menu, MF_STRING, 1, "打开主界面")
            user32.AppendMenuW(menu, MF_STRING, 2, "快速录入 (Ctrl+Alt+2)")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, 3, "退出程序")
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = user32.TrackPopupMenu(menu, TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_NONOTIFY, pt.x, pt.y, 0, hwnd, None)
            try:
                user32.PostMessageW(hwnd, WM_NULL, 0, 0)
            except Exception:
                pass
            user32.DestroyMenu(menu)
            if cmd == 1:
                self._post("show")
            elif cmd == 2:
                self._post("quick")
            elif cmd == 3:
                self._post("exit")
        except Exception:
            traceback.print_exc()

    def _apply_refresh(self):
        try:
            self._update_tip()
            if self._want_hotkeys:
                self._unregister_hotkeys()
                self._register_hotkeys()
            else:
                self._unregister_hotkeys()
            self._hotkeys_synced = True
        except Exception:
            pass

    def _show_balloon(self):
        if not self.hwnd:
            return
        with self._lock:
            data = self._pending_notify
            self._pending_notify = None
        if not data:
            return
        title, text, kind = data
        try:
            nid = self._base_nid()
            nid.uFlags = NIF_INFO
            nid.szInfoTitle = str(title)[:60]
            nid.szInfo = str(text)[:250]
            nid.dwInfoFlags = NIIF_WARNING if kind == "warning" else NIIF_INFO
            nid.uTimeoutOrVersion = 8000
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
        except Exception:
            pass

    def _wndproc_impl(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                lp = int(lparam)
                if lp in (WM_LBUTTONUP, WM_LBUTTONDBLCLK, NIN_BALLOONUSERCLICK):
                    self._post("show")
                    return 0
                if lp in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._show_menu(hwnd)
                    return 0
                return 0
            if msg == WM_HOTKEY:
                wid = int(wparam)
                if wid == HOTKEY_SHOW_ID:
                    self._post("show")
                elif wid == HOTKEY_QUICK_ID:
                    self._post("quick")
                elif wid in self._extra_active:
                    self._events.put(("form", self._extra_active[wid]))
                return 0
            if msg == _TASKBAR_CREATED:
                self._add_icon()
                return 0
            if msg == WM_TRAY_REFRESH:
                self._apply_refresh()
                return 0
            if msg == WM_TRAY_NOTIFY:
                self._show_balloon()
                return 0
            if msg == WM_TRAY_STOP:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_CLOSE:
                self._remove_icon()
                self._unregister_hotkeys()
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            traceback.print_exc()
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    # ------------------------------------------------------------ 外部接口（Tk 主线程调用）
    def set_title(self, title):
        self.title = title or "检查记录管理"
        try:
            if self.hwnd:
                user32.PostMessageW(self.hwnd, WM_TRAY_REFRESH, 0, 0)
        except Exception:
            pass

    def set_hotkeys(self, enabled):
        self._want_hotkeys = bool(enabled)
        try:
            if self.hwnd:
                user32.PostMessageW(self.hwnd, WM_TRAY_REFRESH, 0, 0)
        except Exception:
            pass

    def set_extra_hotkeys(self, specs):
        self._extra_specs = list(specs or [])
        try:
            if self.hwnd:
                user32.PostMessageW(self.hwnd, WM_TRAY_REFRESH, 0, 0)
        except Exception:
            pass

    def hotkeys_active(self):
        return {"show": self._hk_show, "quick": self._hk_quick, "forms": dict(self._extra_status)}

    def notify(self, title, text, kind="info"):
        self._pending_notify = (title, text, kind)
        try:
            if self.hwnd:
                user32.PostMessageW(self.hwnd, WM_TRAY_NOTIFY, 0, 0)
        except Exception:
            pass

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
                user32.PostMessageW(self.hwnd, WM_TRAY_STOP, 0, 0)
        except Exception:
            pass
        try:
            if self._thread is not None and self._thread.is_alive():
                self._thread.join(timeout=1.2)
        except Exception:
            pass
        self.hwnd = None
