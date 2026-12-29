# -*- coding: utf-8 -*-
"""表单快速录入：按模板配置全局快捷键、创建桌面/开始菜单快捷方式，并直接打开该表单的录入窗口。"""
import ctypes
import os
import re
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog

import db
import tkutil as T

# 修饰键组合（按显示顺序）
HOTKEY_MODS = [
    ("Ctrl+Alt", 0x0002 | 0x0001),
    ("Ctrl+Shift", 0x0002 | 0x0004),
    ("Alt+Shift", 0x0001 | 0x0004),
    ("Ctrl+Alt+Shift", 0x0002 | 0x0001 | 0x0004),
]
MOD_BITS = [(k.lower(), v) for k, v in (("ctrl", 0x0002), ("alt", 0x0001), ("shift", 0x0004))]
MOD_ORDER = [(0x0002, "Ctrl"), (0x0001, "Alt"), (0x0004, "Shift")]

HOTKEY_KEYS = [chr(c) for c in range(ord("A"), ord("Z") + 1)] + [str(d) for d in range(0, 10)] + \
              ["F%d" % i for i in range(1, 13)]

BUILTIN_HOTKEYS = {
    "Ctrl+Alt+1": "呼出主界面",
    "Ctrl+Alt+2": "快速录入（选择表单）",
}


def _vk_for(key):
    k = str(key or "").strip().upper()
    if len(k) == 1 and ("A" <= k <= "Z" or "0" <= k <= "9"):
        return ord(k)
    m = re.match(r"^F(\d{1,2})$", k)
    if m:
        n = int(m.group(1))
        if 1 <= n <= 12:
            return 0x70 + (n - 1)
    return None


def parse_hotkey(spec):
    """解析快捷键文本（如 Ctrl+Alt+3）为 (mods, vk)；无效返回 None。"""
    s = str(spec or "").strip().upper().replace(" ", "")
    if not s:
        return None
    parts = [p for p in s.split("+") if p]
    if len(parts) < 2:
        return None
    key = parts[-1]
    vk = _vk_for(key)
    if vk is None:
        return None
    mods = 0
    for p in parts[:-1]:
        hit = None
        for name, bit in MOD_BITS:
            if p == name.upper() or (name == "ctrl" and p in ("CONTROL", "CTL")):
                hit = bit
                break
        if hit is None:
            return None
        mods |= hit
    if mods == 0:
        return None
    return (mods, vk)


def canonical_hotkey(spec):
    """规范化为显示文本（Ctrl+Alt+3）；无效返回空字符串。"""
    parsed = parse_hotkey(spec)
    if not parsed:
        return ""
    mods, vk = parsed
    mod_names = [name for bit, name in MOD_ORDER if mods & bit]
    key = ""
    if vk >= 0x70 and vk <= 0x7B:
        key = "F%d" % (vk - 0x70 + 1)
    elif 48 <= vk <= 57 or 65 <= vk <= 90:
        key = chr(vk)
    return "%s+%s" % ("+".join(mod_names), key)


def split_hotkey(spec):
    canon = canonical_hotkey(spec)
    if not canon:
        return ("Ctrl+Alt", "3")
    idx = canon.rfind("+")
    return canon[:idx], canon[idx + 1:]


def hotkey_to_tray_specs(quick_map):
    """把 {tid: spec} 转为 [ (tid, mods, vk), ... ]，跳过无效项。"""
    out = []
    for k, v in (quick_map or {}).items():
        try:
            tid = int(k)
        except Exception:
            continue
        parsed = parse_hotkey(v)
        if parsed:
            out.append((tid, parsed[0], parsed[1]))
    return out


# ---------------------------------------------------------------------------
# Windows 文件夹与 .lnk 快捷方式
# ---------------------------------------------------------------------------

CSIDL_DESKTOPDIRECTORY = 0x0010
CSIDL_PROGRAMS = 0x0002


def _known_folder(csidl, fallback):
    try:
        if sys.platform.startswith("win"):
            shell32 = ctypes.windll.shell32
            shell32.SHGetFolderPathW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p]
            shell32.SHGetFolderPathW.restype = ctypes.c_long
            buf = ctypes.create_unicode_buffer(260)
            hr = shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
            if hr == 0 and buf.value:
                return buf.value
    except Exception:
        pass
    try:
        return fallback()
    except Exception:
        return ""


def _is_windows():
    return sys.platform.startswith("win")


def _linux_user_dir(kind, fallback_names):
    home = os.path.expanduser("~")
    exe = shutil.which("xdg-user-dir")
    if exe:
        try:
            p = subprocess.check_output([exe, kind], stderr=subprocess.DEVNULL, timeout=4).decode("utf-8", "replace").strip()
            if p and os.path.abspath(p) != os.path.abspath(home):
                return p
        except Exception:
            pass
    cfg = os.path.join(home, ".config", "user-dirs.dirs")
    key = "XDG_%s_DIR" % kind
    if os.path.isfile(cfg):
        try:
            with open(cfg, "r", encoding="utf-8", errors="replace") as fh:
                for ln in fh:
                    s = ln.strip()
                    if s.startswith(key + "="):
                        val = s.split("=", 1)[1].strip().strip('"')
                        val = val.replace("$HOME", home)
                        if val and os.path.abspath(val) != os.path.abspath(home):
                            return val
        except Exception:
            pass
    for nm in fallback_names:
        p = os.path.join(home, nm)
        if os.path.isdir(p):
            return p
    return os.path.join(home, fallback_names[0] if fallback_names else "Desktop")


def desktop_dir():
    if not _is_windows():
        return _linux_user_dir("DESKTOP", ("桌面", "Desktop"))
    return _known_folder(CSIDL_DESKTOPDIRECTORY,
                         lambda: os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"), "Desktop"))


def programs_dir():
    if not _is_windows():
        p = os.path.join(os.path.expanduser("~"), ".local", "share", "applications")
        os.makedirs(p, exist_ok=True)
        return p
    return _known_folder(CSIDL_PROGRAMS,
                         lambda: os.path.join(os.environ.get("APPDATA") or "", "Microsoft", "Windows", "Start Menu", "Programs"))


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text):
    g = _GUID()
    ole32 = ctypes.windll.ole32
    ole32.CLSIDFromString.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(_GUID)]
    ole32.CLSIDFromString.restype = ctypes.c_long
    hr = ole32.CLSIDFromString(text, ctypes.byref(g))
    if hr != 0:
        raise OSError("CLSIDFromString 失败：0x%08X" % (hr & 0xFFFFFFFF))
    return g


def _vcall(ptr, index, restype, argtypes, *args):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    fn = proto(vtbl[index])
    return fn(ptr, *args)


def _release(ptr):
    try:
        if ptr:
            _vcall(ptr, 2, ctypes.c_uint32, [])
    except Exception:
        pass


def _desktop_exec_token(s):
    s = str(s or "")
    if re.match(r"^[A-Za-z0-9_./+:@=%-]+$", s):
        return s.replace("%", "%%")
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$").replace("%", "%%") + '"'


def build_desktop_entry(path, target, arguments="", working_dir="", icon_path="", description="", name=None):
    """生成 Linux / UOS 可用的 .desktop 快捷方式文本。"""
    nm = str(name or os.path.splitext(os.path.basename(str(path or "")))[0] or "检查记录管理").replace("\n", " ").strip()
    exec_line = _desktop_exec_token(target)
    args = str(arguments or "").strip()
    if args:
        exec_line += " " + args
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=" + nm,
        "Comment=" + str(description or "检查记录管理").replace("\n", " "),
        "Exec=" + exec_line,
        "Terminal=false",
        "Categories=Office;Utility;",
        "StartupNotify=true",
    ]
    if working_dir:
        lines.append("Path=" + str(working_dir))
    if icon_path and os.path.isfile(str(icon_path)):
        lines.append("Icon=" + str(icon_path))
    return "\n".join(lines) + "\n"


def create_lnk(path, target, arguments="", working_dir="", icon_path="", icon_index=0, description=""):
    """创建快捷方式：Windows 使用自带 COM 接口生成 .lnk；Linux / UOS 生成可执行 .desktop 文件。"""
    if not _is_windows():
        if not str(path).lower().endswith(".desktop"):
            path = str(path) + ".desktop"
        parent = os.path.dirname(os.path.abspath(path))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        text = build_desktop_entry(path, target, arguments=arguments, working_dir=working_dir,
                                   icon_path=icon_path, description=description)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        try:
            os.chmod(path, 0o755)
        except Exception:
            pass
        # 尽量把桌面启动器标记为可信（没有 gio / 元数据不支持时忽略）
        gio = shutil.which("gio")
        if gio:
            try:
                subprocess.run([gio, "set", path, "metadata::trusted", "true"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4)
            except Exception:
                pass
        return path
    if not path.lower().endswith(".lnk"):
        path = path + ".lnk"
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    ole32 = ctypes.windll.ole32
    ole32.CLSIDFromString.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(_GUID)]
    ole32.CLSIDFromString.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_uint32,
                                       ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoCreateInstance.restype = ctypes.c_long
    hr_init = ole32.CoInitializeEx(None, 0x2)
    need_uninit = hr_init in (0, 1)
    sl = ctypes.c_void_p()
    pf = ctypes.c_void_p()
    try:
        clsid = _guid("{00021401-0000-0000-C000-000000000046}")
        iid_sl = _guid("{000214F9-0000-0000-C000-000000000046}")
        iid_pf = _guid("{0000010b-0000-0000-C000-000000000046}")
        hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, 0x1, ctypes.byref(iid_sl), ctypes.byref(sl))
        if hr != 0 or not sl:
            raise OSError("创建 ShellLink 对象失败：0x%08X" % (hr & 0xFFFFFFFF))
        HR = ctypes.c_long
        _vcall(sl, 20, HR, [ctypes.c_wchar_p], ctypes.c_wchar_p(str(target)))  # SetPath
        if arguments:
            _vcall(sl, 11, HR, [ctypes.c_wchar_p], ctypes.c_wchar_p(str(arguments)))  # SetArguments
        if working_dir:
            _vcall(sl, 9, HR, [ctypes.c_wchar_p], ctypes.c_wchar_p(str(working_dir)))  # SetWorkingDirectory
        if description:
            _vcall(sl, 7, HR, [ctypes.c_wchar_p], ctypes.c_wchar_p(str(description)))  # SetDescription
        if icon_path:
            _vcall(sl, 17, HR, [ctypes.c_wchar_p, ctypes.c_int], ctypes.c_wchar_p(str(icon_path)), int(icon_index))  # SetIconLocation
        hr = _vcall(sl, 0, HR, [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
                    ctypes.byref(iid_pf), ctypes.byref(pf))
        if hr != 0 or not pf:
            raise OSError("获取 IPersistFile 接口失败：0x%08X" % (hr & 0xFFFFFFFF))
        hr = _vcall(pf, 6, HR, [ctypes.c_wchar_p, ctypes.c_int], ctypes.c_wchar_p(os.path.abspath(path)), 1)  # Save
        if hr != 0:
            raise OSError("写入快捷方式失败：0x%08X" % (hr & 0xFFFFFFFF))
    finally:
        _release(pf)
        _release(sl)
        if need_uninit:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass
    return path


def shortcut_target(template_id):
    """返回 (target, arguments, working_dir, icon_path)。"""
    if getattr(sys, "frozen", False):
        exe = os.path.abspath(sys.executable)
        return exe, "--quick-form %d" % int(template_id), os.path.dirname(exe), exe
    here = os.path.dirname(os.path.abspath(__file__))
    main_py = os.path.join(here, "main.py")
    if not _is_windows():
        root = os.path.dirname(here)
        start_sh = os.path.join(root, "start_uos.sh")
        icon = os.path.join(here, "app.png")
        if not os.path.isfile(icon):
            icon = os.path.join(root, "assets", "icon.png")
        if not os.path.isfile(icon):
            icon = os.path.join(here, "app.ico")
        if os.path.isfile(start_sh):
            bash = shutil.which("bash") or "/bin/bash"
            return bash, '"%s" --quick-form %d' % (start_sh, int(template_id)), root, icon
        target = os.path.abspath(sys.executable)
        return target, '"%s" --quick-form %d' % (main_py, int(template_id)), here, icon
    icon = os.path.join(here, "app.ico")
    target = os.path.abspath(sys.executable)
    args = '"%s" --quick-form %d' % (main_py, int(template_id))
    return target, args, here, icon


def _safe_filename(name):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(name or "").strip())
    return (s or "检查记录管理")[:60]


def shortcut_filename(template_name=None, custom_name=None):
    if custom_name and str(custom_name).strip():
        base = str(custom_name).strip()
    elif template_name:
        base = "检查记录管理 - %s" % template_name
    else:
        base = "检查记录管理"
    base = _safe_filename(base)
    for _ext in (".lnk", ".desktop"):
        if base.lower().endswith(_ext):
            base = base[:-len(_ext)]
    return base + (".lnk" if _is_windows() else ".desktop")


def create_template_shortcut(template_id, template_name, filename=None, directory=None):
    """创建直接打开指定表单录入窗口的快捷方式，返回快捷方式完整路径（Windows .lnk / UOS .desktop）。"""
    target_dir = directory or desktop_dir()
    if not target_dir:
        raise ValueError("无法确定快捷方式保存位置")
    _ext = ".lnk" if _is_windows() else ".desktop"
    if filename is None:
        filename = shortcut_filename(template_name)
    else:
        _low = filename.lower()
        if not _low.endswith(_ext):
            if _low.endswith(".lnk") or _low.endswith(".desktop"):
                filename = filename[:-len(os.path.splitext(filename)[1])]
            filename = _safe_filename(filename) + _ext
    path = os.path.join(target_dir, filename)
    target, args, workdir, icon = shortcut_target(template_id)
    create_lnk(path, target, arguments=args, working_dir=workdir, icon_path=icon,
               description="直接打开「%s」的录入窗口（检查记录管理）" % (template_name or "表单"))
    return path


# ---------------------------------------------------------------------------
# 快速录入设置对话框
# ---------------------------------------------------------------------------

class QuickAccessDialog:
    def __init__(self, app, template_id=None, on_done=None):
        self.app = app
        self.on_done = on_done
        self.preferred_id = template_id
        self.templates = []
        self.tpl_by_name = {}
        self.closed = False
        self.last_shortcut = None
        self.saved_hotkey = None
        win = T.make_dialog(app.root, "表单快速录入设置", 700, 815)
        win.minsize(620, 560)
        win.resizable(True, True)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]

        # 页头
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=24, pady=15)
        tk.Label(hp, text="快速录入 · 快捷键与快捷方式", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(hp, text="表单快速录入设置", bg=panel, fg=T.COLORS["ink"], font=T.f(15, True), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(hp, text="为常用表单设置专属全局快捷键或桌面快捷方式：按下快捷键、双击快捷方式即可直接打开该表单的录入窗口，无需进入主界面。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=620).pack(fill="x", pady=(4, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        # 底部按钮栏
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=24, pady=12)
        self.btn_open = T.button(fp, "立即打开此表单录入", self.open_selected, kind="primary")
        self.btn_open.pack(side="left")
        self.btn_close = T.button(fp, "关闭", self.close)
        self.btn_close.pack(side="right")
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")

        self.scroll = T.Scrollable(win, bg=bg)
        self.scroll.pack(fill="both", expand=True)
        body = tk.Frame(self.scroll.inner, bg=bg)
        body.pack(fill="both", expand=True, padx=22, pady=14)

        def card(title, desc):
            c = T.card(body)
            c.pack(fill="x", pady=(0, 11))
            inner = tk.Frame(c, bg=panel)
            inner.pack(fill="x", padx=18, pady=13)
            hr = tk.Frame(inner, bg=panel)
            hr.pack(fill="x")
            tk.Frame(hr, bg=T.COLORS["gold"], width=3, height=14).pack(side="left")
            tk.Label(hr, text=title, bg=panel, fg=T.COLORS["ink"], font=T.f(10, True)).pack(side="left", padx=(8, 0))
            tk.Label(inner, text=desc, bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left",
                     wraplength=590).pack(fill="x", pady=(5, 0))
            return inner

        # 1) 选择表单
        c1 = card("选择表单", "快捷键与快捷方式按表单分别设置；同一个快捷键只能分配给一个表单。")
        row1 = tk.Frame(c1, bg=panel)
        row1.pack(fill="x", pady=(10, 0))
        tk.Label(row1, text="表单", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.tpl_var = tk.StringVar()
        self.tpl_combo = T.combo(row1, values=[], width=36, textvariable=self.tpl_var)
        self.tpl_combo.pack(side="left", padx=(10, 0))
        self.tpl_combo.bind("<<ComboboxSelected>>", lambda e: self._on_tpl_change())
        self.tpl_info = tk.Label(c1, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w")
        self.tpl_info.pack(fill="x", pady=(8, 0))

        # 2) 全局快捷键
        c2 = card("全局快捷键", "选择修饰键与按键后点击「保存快捷键」。在任何程序中按下该组合，都会直接弹出此表单的录入窗口（程序需在运行中，可在后台托盘）。")
        row2 = tk.Frame(c2, bg=panel)
        row2.pack(fill="x", pady=(10, 0))
        tk.Label(row2, text="组合", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.mod_var = tk.StringVar(value="Ctrl+Alt")
        self.mod_combo = T.combo(row2, values=[m for m, _ in HOTKEY_MODS], width=13, textvariable=self.mod_var)
        self.mod_combo.pack(side="left", padx=(8, 0))
        tk.Label(row2, text="+", bg=panel, fg=T.COLORS["ink3"], font=T.f(10, True)).pack(side="left", padx=(6, 6))
        self.key_var = tk.StringVar(value="3")
        self.key_combo = T.combo(row2, values=HOTKEY_KEYS, width=5, textvariable=self.key_var)
        self.key_combo.pack(side="left")
        self.btn_save_hotkey = T.button(row2, "保存快捷键", self.save_hotkey, kind="primary", small=True)
        self.btn_save_hotkey.pack(side="left", padx=(12, 0))
        self.btn_clear_hotkey = T.button(row2, "清除快捷键", self.clear_hotkey, kind="ghost", small=True)
        self.btn_clear_hotkey.pack(side="left", padx=(6, 0))
        self.hotkey_status = tk.Label(c2, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left")
        self.hotkey_status.pack(fill="x", pady=(8, 0))
        tk.Label(c2, text="提示：Ctrl+Alt+1（呼出主界面）与 Ctrl+Alt+2（快速录入并选择表单）为系统保留组合，不能占用。",
                 bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w").pack(fill="x", pady=(2, 0))

        # 3) 快捷方式
        c3 = card("桌面 / 开始菜单快捷方式", "创建一个快捷方式，双击后直接打开此表单的录入窗口，跳过主界面；保存或关闭录入窗口后，程序会保持后台运行（可在托盘退出）。")
        row3 = tk.Frame(c3, bg=panel)
        row3.pack(fill="x", pady=(10, 0))
        tk.Label(row3, text="创建到", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.loc_var = tk.StringVar(value="desktop")
        _loc_opts = (("desktop", "桌面"), ("start_menu", "开始菜单" if _is_windows() else "应用菜单"), ("custom", "指定文件夹…"))
        for val, text in _loc_opts:
            tk.Radiobutton(row3, text=text, value=val, variable=self.loc_var, bg=panel, activebackground=panel,
                           selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0,
                           cursor="hand2").pack(side="left", padx=(8, 0))
        row4 = tk.Frame(c3, bg=panel)
        row4.pack(fill="x", pady=(9, 0))
        tk.Label(row4, text="名称", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.name_var = tk.StringVar()
        self.name_entry = T.entry(row4, textvariable=self.name_var, width=34)
        self.name_entry.pack(side="left", padx=(10, 0), ipady=4)
        self.btn_shortcut = T.button(row4, "创建快捷方式", self.create_shortcut, kind="primary", small=True)
        self.btn_shortcut.pack(side="left", padx=(10, 0))
        self.shortcut_hint = tk.Label(c3, text="尚未创建快捷方式。", bg=panel, fg=T.COLORS["ink3"], font=T.f(8),
                                      anchor="w", justify="left", wraplength=590)
        self.shortcut_hint.pack(fill="x", pady=(8, 0))

        self._load_templates(template_id)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self

    # ------------------------------------------------------------------ 数据
    def _load_templates(self, prefer_id=None):
        self.templates = db.list_templates()
        self.tpl_by_name = {t["name"]: t for t in self.templates}
        self.tpl_combo["values"] = [t["name"] for t in self.templates]
        pick = None
        if prefer_id is not None:
            pick = next((t for t in self.templates if t["id"] == prefer_id), None)
        if pick is None and self.templates:
            pick = self.templates[0]
        if pick is not None:
            self.tpl_var.set(pick["name"])
        self._on_tpl_change()

    def selected_template(self):
        return self.tpl_by_name.get(self.tpl_var.get())

    def _on_tpl_change(self):
        tpl = self.selected_template()
        if tpl is None:
            self.tpl_info.configure(text="还没有表单模板，请先到「表单设计」创建一个表单。")
            self.hotkey_status.configure(text="")
            self.shortcut_hint.configure(text="尚未创建快捷方式。")
            return
        hks = db.get_quick_hotkeys()
        spec = hks.get(tpl["id"]) or ""
        self.tpl_info.configure(text="%d 个字段 · %d 条正式记录 · 全局快捷键：%s" % (
            len(tpl.get("fields") or []), tpl.get("record_count", 0), spec or "未设置"))
        if spec and canonical_hotkey(spec):
            mod_txt, key_txt = split_hotkey(spec)
            self.mod_var.set(mod_txt)
            self.key_var.set(key_txt)
        else:
            self.mod_var.set("Ctrl+Alt")
            self.key_var.set("3")
        self.name_var.set("检查记录管理 - %s" % tpl["name"])
        self.shortcut_hint.configure(text="尚未创建快捷方式。")
        self.last_shortcut = None
        self._refresh_hotkey_status()

    def _refresh_hotkey_status(self):
        try:
            if self.closed:
                return
        except Exception:
            pass
        tpl = self.selected_template()
        if tpl is None:
            return
        hks = db.get_quick_hotkeys()
        spec = hks.get(tpl["id"]) or ""
        if not spec:
            self.hotkey_status.configure(text="当前表单尚未设置专属快捷键。", fg=T.COLORS["ink3"])
            return
        msg = "当前已保存：%s" % spec
        color = T.COLORS["ink3"]
        if not db.get_hotkeys_enabled():
            msg += "  ·  全局快捷键总开关已关闭（保存时会自动开启）"
        else:
            tray = getattr(self.app, "tray", None)
            if tray is not None and getattr(tray, "_hotkeys_synced", False):
                try:
                    act = (tray.hotkeys_active() or {}).get("forms") or {}
                except Exception:
                    act = {}
                ok = bool(act.get(tpl["id"]) or act.get(str(tpl["id"])))
                if ok:
                    msg += "  ·  已生效，按下即可直接打开录入窗口"
                    color = T.COLORS["success"]
                else:
                    msg += "  ·  未注册成功（可能被其他程序占用，请换一个组合）"
                    color = T.COLORS["danger"]
            else:
                msg += "  ·  已保存，将在后台服务启动后生效"
        self.hotkey_status.configure(text=msg, fg=color)

    def _after_refresh(self, delay=450):
        try:
            if not self.closed:
                self.win.after(delay, self._refresh_hotkey_status)
        except Exception:
            pass

    # ------------------------------------------------------------------ 操作
    def save_hotkey(self):
        tpl = self.selected_template()
        if tpl is None:
            T.show_warning(self.win, "提示", "请先创建表单模板。")
            return None
        spec = canonical_hotkey("%s+%s" % (self.mod_var.get(), self.key_var.get()))
        if not spec:
            T.show_warning(self.win, "快捷键无效", "请选择修饰键和按键后再保存。")
            return None
        if spec in BUILTIN_HOTKEYS:
            T.show_warning(self.win, "快捷键被占用", "「%s」是系统保留快捷键（%s），请换一个组合。" % (spec, BUILTIN_HOTKEYS[spec]))
            return None
        for otid, ospec in db.get_quick_hotkeys().items():
            try:
                oid = int(otid)
            except Exception:
                continue
            if oid != tpl["id"] and canonical_hotkey(ospec) == spec:
                other = next((t["name"] for t in self.templates if t["id"] == oid), "#%d" % oid)
                T.show_warning(self.win, "快捷键重复", "快捷键「%s」已分配给表单「%s」，请先清除或换一个组合。" % (spec, other))
                return None
        if not db.get_hotkeys_enabled():
            db.set_hotkeys_enabled(True)
            if hasattr(self.app, "apply_behavior_settings"):
                self.app.apply_behavior_settings()
        db.set_quick_hotkey(tpl["id"], spec)
        if hasattr(self.app, "apply_quick_hotkeys"):
            try:
                self.app.apply_quick_hotkeys()
            except Exception:
                pass
        self.saved_hotkey = spec
        self.tpl_info.configure(text="%d 个字段 · %d 条正式记录 · 全局快捷键：%s" % (
            len(tpl.get("fields") or []), tpl.get("record_count", 0), spec))
        self._refresh_hotkey_status()
        self._after_refresh(450)
        T.toast(self.app.root, "已保存快捷键 %s：%s" % (spec, tpl["name"]), "success")
        return spec

    def clear_hotkey(self):
        tpl = self.selected_template()
        if tpl is None:
            return False
        db.set_quick_hotkey(tpl["id"], "")
        if hasattr(self.app, "apply_quick_hotkeys"):
            try:
                self.app.apply_quick_hotkeys()
            except Exception:
                pass
        self._on_tpl_change()
        T.toast(self.app.root, "已清除该表单的快捷键", "info")
        return True

    def create_shortcut(self, location=None, directory=None, filename=None, overwrite=None):
        tpl = self.selected_template()
        if tpl is None:
            T.show_warning(self.win, "提示", "请先创建表单模板。")
            return None
        loc = location or self.loc_var.get() or "desktop"
        if directory is None and loc == "custom":
            try:
                directory = filedialog.askdirectory(parent=self.win, title="选择快捷方式保存位置") or ""
            except Exception:
                directory = ""
            if not directory:
                return None
        if directory is None:
            directory = desktop_dir() if loc == "desktop" else programs_dir()
        if not directory:
            T.show_warning(self.win, "提示", "无法确定快捷方式保存位置。")
            return None
        fname = filename or shortcut_filename(tpl["name"], self.name_var.get())
        path = os.path.join(directory, fname)
        if os.path.exists(path):
            ask = overwrite if overwrite is not None else T.ask_confirm(
                self.win, "覆盖快捷方式", "已存在同名快捷方式：\n%s\n\n确定覆盖吗？" % path)
            if not ask:
                return None
        try:
            saved = create_template_shortcut(tpl["id"], tpl["name"], filename=fname, directory=directory)
        except Exception as e:
            T.show_error(self.win, "创建快捷方式失败", "无法创建快捷方式：%s" % e)
            return None
        self.last_shortcut = saved
        _hint = "已创建：%s\n双击该快捷方式即可直接打开「%s」的录入窗口。" % (saved, tpl["name"])
        if not _is_windows():
            _hint += "\n如桌面提示「未信任的启动器」或不显示图标，右键该文件选择「允许启动」即可（文件已设置可执行权限）。"
        self.shortcut_hint.configure(text=_hint, fg=T.COLORS["success"])
        T.toast(self.app.root, "已创建快捷方式：%s" % os.path.basename(saved), "success")
        return saved

    def open_selected(self):
        tpl = self.selected_template()
        if tpl is None:
            T.show_warning(self.win, "提示", "请先创建表单模板。")
            return None
        self.close()
        if hasattr(self.app, "open_quick_form"):
            return self.app.open_quick_form(tpl["id"])
        return None

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass
        if self.on_done is not None:
            try:
                self.on_done()
            except Exception:
                pass
