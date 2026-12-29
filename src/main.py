# -*- coding: utf-8 -*-
"""检查记录管理（Win7 兼容版）入口：主窗口、侧边栏、页面切换与自检。"""
import os
import queue
import sys
import time
import traceback
import tkinter as tk

# Linux / UOS 包内置 vendor 纯 Python 依赖（openpyxl / et_xmlfile）
if sys.platform.startswith("linux"):
    _base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _vendor_dir = os.path.join(_base_dir, "vendor")
    if os.path.isdir(_vendor_dir) and _vendor_dir not in sys.path:
        sys.path.insert(0, _vendor_dir)

import db
import tkutil as T
import page_home
import page_records
import page_design
import page_io
import page_trash
import page_settings
import page_units
import page_pending
import page_delete_requests
import page_stats
import page_logs
import page_archive
import page_fill
import login_dialog
import guest_entry
import reminder_dialog
import quick_access
import quick_hub

APP_TITLE = "检查记录管理"


def resource_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


class App:
    PAGES = {
        "home": lambda self, **kw: page_home.HomePage(self),
        "records": lambda self, template_id=None, **kw: page_records.RecordsPage(self, template_id=template_id),
        "design": lambda self, template_id=None, **kw: page_design.DesignPage(self, template_id=template_id),
        "fill": lambda self, **kw: page_fill.FillPage(self),
        "io": lambda self, template_id=None, focus_import=False, **kw: page_io.IoPage(self, template_id=template_id, focus_import=focus_import),
        "trash": lambda self, **kw: page_trash.TrashPage(self),
        "archive": lambda self, **kw: page_archive.ArchivePage(self),
        "settings": lambda self, **kw: page_settings.SettingsPage(self),
        "units": lambda self, **kw: page_units.UnitsPage(self),
        "pending": lambda self, **kw: page_pending.PendingPage(self),
        "delete_req": lambda self, **kw: page_delete_requests.DeleteRequestsPage(self),
        "stats": lambda self, period="month", **kw: page_stats.StatsPage(self, period=period),
        "logs": lambda self, q="", **kw: page_logs.LogsPage(self, q=q),
    }

    PAGE_TITLES = {
        "home": "概览", "records": "记录管理", "pending": "待确认入库", "design": "表单设计", "fill": "队员填报",
        "units": "单位库", "io": "导入导出", "stats": "数据统计", "logs": "改动日志",
        "trash": "回收站", "archive": "归档", "delete_req": "删除确认", "settings": "设置",
    }

    def __init__(self, root, start_hidden=False, quick_mode=False):
        self.root = root
        T.setup_theme(root)
        self.app_title = db.get_app_title()
        self.templates = []
        self.current_page = None
        self.current_obj = None
        self._guard = None
        self.last_dialog = None
        self.last_form_dialog = None
        self.tray = None
        self.hub = None
        self.lan_server = None
        self.lan_error = ""
        self._lan_queue = queue.Queue()
        self.locked = False
        self.lock_dialog = None
        self._lock_hidden = []
        self._last_activity = time.time()
        self.json_import_dialog = None
        self.reminder_dialog = None
        self._reminder_shown = False
        self._nav = {}
        self._quick_dlgs = []
        self._quick_launch = bool(quick_mode)
        self._quick_mode = bool(quick_mode)
        self._build_shell()
        if start_hidden:
            try:
                self.root.withdraw()
            except Exception:
                pass
        self.refresh_templates()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        try:
            T.ensure_wheel_binding(self.root)
        except Exception:
            pass
        self.show_page("home")
        self._init_tray()
        self._init_hub()
        self._init_lan()
        self._init_lock_watch()
        if not self._quick_mode:
            try:
                self.root.after(650, self._startup_reminders)
            except Exception:
                pass

    # ------------------------------------------------------------------ shell
    def _build_shell(self):
        root = self.root
        root.title(self.app_title)
        root.configure(bg=T.COLORS["bg"])
        T.center_window(root, 1240, 790)
        root.minsize(1020, 700)
        try:
            ico = resource_path("app.ico")
            if os.path.exists(ico):
                try:
                    root.iconbitmap(default=ico)
                except Exception:
                    png = resource_path("app.png")
                    if os.path.exists(png):
                        self._icon_img = tk.PhotoImage(file=png)
                        root.iconphoto(True, self._icon_img)
        except Exception:
            pass
        sb_bg = T.COLORS["sidebar"]
        self.sidebar = tk.Frame(root, bg=sb_bg, width=208)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        brand = tk.Frame(self.sidebar, bg=sb_bg)
        brand.pack(fill="x", padx=16, pady=(16, 12))
        seal = tk.Frame(brand, bg=T.COLORS["seal"], width=36, height=36)
        seal.pack(side="left")
        seal.pack_propagate(False)
        tk.Label(seal, text="检", bg=T.COLORS["seal"], fg="#ffffff", font=T.f(15, True)).pack(expand=True)
        bt = tk.Frame(brand, bg=sb_bg)
        bt.pack(side="left", padx=(11, 0))
        self.brand_label = tk.Label(bt, text=self.app_title, bg=sb_bg, fg="#ffffff", font=T.f(11, True), wraplength=122, justify="left", anchor="w")
        self.brand_label.pack(anchor="w")
        tk.Label(bt, text="本地检查记录台账", bg=sb_bg, fg=T.COLORS["sidebar_muted"], font=T.f(8)).pack(anchor="w", pady=(2, 0))
        tk.Frame(self.sidebar, bg="#1c3153", height=1).pack(fill="x", padx=16, pady=(0, 10))
        tk.Label(self.sidebar, text="工作台", bg=sb_bg, fg="#5f7396", font=T.f(8, True)).pack(anchor="w", padx=20, pady=(0, 5))
        nav_defs = [("home", "概览"), ("records", "记录管理"), ("pending", "待确认入库"), ("delete_req", "删除确认"),
                    ("design", "表单设计"), ("fill", "队员填报"), ("units", "单位库"), ("io", "导入导出"), ("stats", "数据统计"),
                    ("logs", "改动日志"), ("trash", "回收站"), ("archive", "归档"), ("settings", "设置")]
        for key, text in nav_defs:
            row = tk.Frame(self.sidebar, bg=sb_bg, cursor="hand2")
            row.pack(fill="x", padx=10, pady=1)
            row.columnconfigure(1, weight=1)
            bar = tk.Frame(row, bg=sb_bg, width=3)
            bar.grid(row=0, column=0, sticky="ns")
            lbl = tk.Label(row, text=text, bg=sb_bg, fg=T.COLORS["sidebar_ink"], font=T.f(10), anchor="w", padx=11, pady=7)
            lbl.grid(row=0, column=1, sticky="ew")
            badge = None
            if key in ("trash", "pending", "delete_req"):
                _bbg = "#b7791f" if key == "pending" else ("#c43d32" if key == "delete_req" else "#2a446e")
                badge = tk.Label(row, text="", bg=_bbg, fg="#ffffff", font=T.f(8, True), padx=5, pady=1)
                badge.grid(row=0, column=2, padx=(0, 10))
                badge.grid_remove()
            widgets = [row, lbl, bar] + ([badge] if badge is not None else [])
            for w in widgets:
                w.bind("<Button-1>", lambda e, k=key: self.show_page(k))
                w.bind("<Enter>", lambda e, k=key: self._nav_hover(k, True))
                w.bind("<Leave>", lambda e, k=key: self._nav_hover(k, False))
            self._nav[key] = {"row": row, "lbl": lbl, "badge": badge, "bar": bar}
        foot = tk.Frame(self.sidebar, bg=sb_bg)
        foot.pack(side="bottom", fill="x", padx=12, pady=10)
        tk.Frame(foot, bg="#1c3153", height=1).pack(fill="x", pady=(0, 6))
        self._side_button(foot, "打开数据目录", self.open_data_dir).pack(fill="x", pady=1)
        self._side_button(foot, "退出程序", self.request_exit).pack(fill="x", pady=1)
        tk.Label(foot, text="v%s  ·  数据仅保存在本机" % db.APP_VERSION, bg=sb_bg, fg="#586d92", font=T.f(8)).pack(anchor="w", padx=6, pady=(8, 0))
        self.main = tk.Frame(root, bg=T.COLORS["bg"])
        self.main.pack(side="left", fill="both", expand=True)
        bg = T.COLORS["bg"]
        self.topbar = tk.Frame(self.main, bg=bg)
        self.topbar.pack(fill="x", padx=26, pady=(12, 0))
        self.top_title_label = tk.Label(self.topbar, text="工作台  /  概览", bg=bg, fg=T.COLORS["ink3"], font=T.f(9), anchor="w")
        self.top_title_label.pack(side="left")
        top_right = tk.Frame(self.topbar, bg=bg)
        top_right.pack(side="right")
        T.button(top_right, "快速录入", self.quick_entry, small=True).pack(side="right")
        self.btn_top_json_import = T.button(top_right, "JSON 导入", self.open_json_import, kind="primary", small=True)
        self.btn_top_json_import.pack(side="right", padx=(0, 8))
        self.btn_top_lock = T.button(top_right, "锁定", self.lock_app, small=True)
        self.btn_top_lock.pack(side="right", padx=(0, 8))
        tk.Label(top_right, text="快捷键  Ctrl+Alt+1 主界面  ·  Ctrl+Alt+2 快速录入", bg=bg, fg=T.COLORS["ink4"],
                 font=T.f(8)).pack(side="right", padx=(0, 12))
        self.page_host = tk.Frame(self.main, bg=bg)
        self.page_host.pack(fill="both", expand=True, padx=26, pady=(10, 16))

    def _side_button(self, parent, text, command):
        b = tk.Button(parent, text=text, command=command, bg=T.COLORS["sidebar"], fg=T.COLORS["sidebar_ink"],
                      activebackground=T.COLORS["sidebar_hover"], activeforeground="#ffffff", relief="flat", bd=0,
                      highlightthickness=0, font=T.f(9), anchor="w", padx=10, pady=6, cursor="hand2")
        b.bind("<Enter>", lambda e: b.configure(bg=T.COLORS["sidebar_hover"], fg="#ffffff"))
        b.bind("<Leave>", lambda e: b.configure(bg=T.COLORS["sidebar"], fg=T.COLORS["sidebar_ink"]))
        return b

    def _nav_hover(self, key, enter):
        if key == self.current_page:
            return
        item = self._nav.get(key)
        if not item:
            return
        bg = T.COLORS["sidebar_hover"] if enter else T.COLORS["sidebar"]
        item["row"].configure(bg=bg)
        item["lbl"].configure(bg=bg)
        if item.get("bar") is not None:
            item["bar"].configure(bg=bg)

    def _update_nav(self):
        for key, item in self._nav.items():
            active = (key == self.current_page)
            bg = T.COLORS["sidebar_active"] if active else T.COLORS["sidebar"]
            fg = "#ffffff" if active else T.COLORS["sidebar_ink"]
            item["row"].configure(bg=bg)
            item["lbl"].configure(bg=bg, fg=fg, font=T.f(10, True) if active else T.f(10))
            if item.get("bar") is not None:
                item["bar"].configure(bg=(T.COLORS["gold"] if active else bg))

    def _update_topbar(self):
        lab = getattr(self, "top_title_label", None)
        if lab is not None:
            try:
                lab.configure(text="工作台  /  %s" % self.PAGE_TITLES.get(self.current_page, "概览"))
            except Exception:
                pass

    # ------------------------------------------------------------------ 状态
    def set_guard(self, fn):
        self._guard = fn

    def check_guard(self):
        if self._guard is None:
            return True
        try:
            return bool(self._guard())
        except Exception:
            return True

    def refresh_templates(self):
        self.templates = db.list_templates()

    def apply_app_title(self, title=None):
        if title is not None:
            self.app_title = title or db.DEFAULT_APP_TITLE
        else:
            self.app_title = db.get_app_title()
        try:
            self.root.title(self.app_title)
        except Exception:
            pass
        bl = getattr(self, "brand_label", None)
        if bl is not None:
            try:
                bl.configure(text=self.app_title)
            except Exception:
                pass
        tray = getattr(self, "tray", None)
        if tray is not None:
            try:
                tray.set_title(self.app_title)
            except Exception:
                pass

    def refresh_badge(self):
        counts = {}
        try:
            counts["trash"] = db.list_trash(q="", page=1, page_size=1)["total"]
        except Exception:
            counts["trash"] = 0
        try:
            counts["pending"] = db.pending_count()
        except Exception:
            counts["pending"] = 0
        try:
            counts["delete_req"] = db.delete_pending_count()
        except Exception:
            counts["delete_req"] = 0
        for key, n in counts.items():
            item = self._nav.get(key)
            if not item or item["badge"] is None:
                continue
            if n > 0:
                item["badge"].configure(text=("99+" if n > 99 else str(n)))
                item["badge"].grid()
            else:
                item["badge"].grid_remove()

    def show_page(self, name, **kwargs):
        force = bool(kwargs.pop("_force", False))
        if name not in self.PAGES:
            name = "home"
        if self.current_page == name and not force:
            return True
        if not self.check_guard():
            return False
        self._guard = None
        self.current_page = name
        self._update_nav()
        self._update_topbar()
        T.dismiss_toasts()
        for w in self.page_host.winfo_children():
            w.destroy()
        obj = self.PAGES[name](self, **kwargs)
        self.current_obj = obj
        self.refresh_badge()
        return True

    def open_data_dir(self):
        if T.open_external_path(db.DATA_DIR):
            return
        T.ask_ok(self.root, "数据目录", "无法自动打开文件夹，请在文件管理器中手动打开：\n%s" % db.DATA_DIR)

    # ------------------------------------------------------------------ 托盘 / 快捷键 / 提醒
    def _init_tray(self):
        self.tray = None
        if T.SILENT:
            return
        if not (db.get_background_enabled() or db.get_hotkeys_enabled()):
            return
        try:
            import tray_hotkeys
            if not tray_hotkeys.available():
                return
            self.tray = tray_hotkeys.TrayHotkeys(
                self.root, icon_path=resource_path("app.ico"), title=self.app_title,
                on_show=self.show_main, on_quick=lambda: self.show_main(then_quick=True),
                on_exit=self.request_exit, background=db.get_background_enabled(),
                hotkeys=db.get_hotkeys_enabled(), on_form=self.open_quick_form,
                extra_hotkeys=self._tray_extra_specs())
        except Exception:
            self.tray = None

    def _tray_extra_specs(self):
        try:
            if not db.get_hotkeys_enabled():
                return []
            return quick_access.hotkey_to_tray_specs(db.get_quick_hotkeys())
        except Exception:
            return []

    def _init_hub(self):
        self.hub = None
        if T.SILENT:
            return
        try:
            if not quick_hub.available():
                return
            self.hub = quick_hub.QuickHub(self.root, on_command=self.open_quick_form)
        except Exception:
            self.hub = None

    def _init_lan(self):
        if T.SILENT:
            return
        self.apply_lan_settings()
        try:
            self.root.after(1500, self._poll_lan_events)
        except Exception:
            pass

    def apply_lan_settings(self):
        """按当前设置启动 / 停止 / 重启局域网访问服务。"""
        if getattr(self, "lan_server", None) is not None:
            try:
                self.lan_server.stop()
            except Exception:
                pass
            self.lan_server = None
        self.lan_error = ""
        try:
            enabled = bool(db.get_lan_enabled())
        except Exception:
            enabled = False
        try:
            if db.get_fill_sync_enabled():
                enabled = True
        except Exception:
            pass
        if not enabled:
            return None
        try:
            import lan_server
            srv = lan_server.LanServer(port=db.get_lan_port(), code=db.get_lan_code(), on_event=self._on_lan_event)
            srv.start()
            self.lan_server = srv
            return srv
        except Exception as e:
            self.lan_error = str(e)
            self.lan_server = None
            return None

    def _on_lan_event(self, kind, *args):
        try:
            self._lan_queue.put((kind, args))
        except Exception:
            pass

    def _poll_lan_events(self):
        try:
            changed = False
            while True:
                try:
                    kind, args = self._lan_queue.get_nowait()
                except queue.Empty:
                    break
                if kind in ("record_created", "record_updated", "record_delete_request"):
                    changed = True
                    tid = args[0] if args else None
                    try:
                        self.refresh_badge()
                    except Exception:
                        pass
                    if self.current_page == "records" and getattr(self, "current_obj", None) is not None:
                        try:
                            if tid is None or self.current_obj.tpl["id"] == tid:
                                self.show_page("records", template_id=self.current_obj.tpl["id"], _force=True)
                        except Exception:
                            pass
                    elif self.current_page in ("home", "pending", "stats", "logs", "delete_req", "archive"):
                        try:
                            self.show_page(self.current_page, _force=True)
                        except Exception:
                            pass
        except Exception:
            pass
        try:
            self.root.after(1500, self._poll_lan_events)
        except Exception:
            pass

    def _stop_tray(self):
        tray = getattr(self, "tray", None)
        self.tray = None
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                pass

    def apply_behavior_settings(self):
        """设置页保存后台运行 / 快捷键设置、或保存表单专属快捷键后立即生效。"""
        bg = db.get_background_enabled()
        hk = db.get_hotkeys_enabled()
        if T.SILENT:
            return
        if self.tray is None:
            if bg or hk:
                self._init_tray()
            return
        if not (bg or hk):
            self._stop_tray()
            return
        try:
            self.tray.background = bg
            self.tray.set_extra_hotkeys(self._tray_extra_specs())
            self.tray.set_hotkeys(hk)
            self.tray.set_title(self.app_title)
        except Exception:
            pass

    def apply_quick_hotkeys(self):
        """表单专属快捷键变更后刷新全局热键注册。"""
        if T.SILENT:
            return
        self.apply_behavior_settings()

    def _init_lock_watch(self):
        if T.SILENT:
            return
        self._last_activity = time.time()
        try:
            for seq in ("<KeyPress>", "<ButtonPress>", "<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.root.bind_all(seq, self._on_user_activity, add="+")
        except Exception:
            pass
        try:
            self.root.after(5000, self._auto_lock_tick)
        except Exception:
            pass

    def _on_user_activity(self, event=None):
        self._last_activity = time.time()

    def _auto_lock_tick(self):
        try:
            if (not getattr(self, "locked", False)) and (not T.SILENT) and db.get_auto_lock_enabled() and db.has_password():
                try:
                    vis = bool(self.root.winfo_viewable())
                except Exception:
                    vis = False
                if vis and (time.time() - getattr(self, "_last_activity", time.time())) >= db.get_auto_lock_minutes() * 60:
                    self.lock_app(auto=True)
        except Exception:
            pass
        try:
            if not T.SILENT:
                self.root.after(5000, self._auto_lock_tick)
        except Exception:
            pass

    def _visible_toplevels(self):
        out = []
        def walk(w):
            try:
                if w is not self.root and isinstance(w, tk.Toplevel):
                    try:
                        if w.winfo_exists() and str(w.state()) not in ("withdrawn", "iconic"):
                            out.append(w)
                    except Exception:
                        pass
            except Exception:
                pass
            try:
                for c in w.winfo_children():
                    walk(c)
            except Exception:
                pass
        walk(self.root)
        return out

    def lock_app(self, auto=False):
        """手动 / 自动锁定主界面并隐藏其他窗口，需输入启动密码解锁。"""
        if getattr(self, "locked", False):
            return False
        try:
            if not db.has_password():
                if not auto and not T.SILENT:
                    T.show_warning(self.root, "无法锁定", "请先到「设置 → 启动密码」设置启动密码，再使用锁定功能。")
                return False
        except Exception:
            return False
        if not auto:
            try:
                if not self.check_guard():
                    return False
            except Exception:
                pass
        self.locked = True
        wins = self._visible_toplevels()
        self._lock_hidden = []
        for w in wins + [self.root]:
            try:
                if w.winfo_exists() and str(w.state()) not in ("withdrawn", "iconic"):
                    w.withdraw()
                    self._lock_hidden.append(w)
            except Exception:
                pass
        self._last_activity = time.time()
        try:
            import lock_dialog
            self.lock_dialog = lock_dialog.LockDialog(self, auto=auto)
        except Exception:
            try:
                self.unlock_app()
            except Exception:
                self.locked = False
            return False
        return True

    def unlock_app(self):
        if not getattr(self, "locked", False):
            return False
        self.locked = False
        self._last_activity = time.time()
        dlg = getattr(self, "lock_dialog", None)
        self.lock_dialog = None
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass
        hidden = list(getattr(self, "_lock_hidden", []) or [])
        self._lock_hidden = []
        root_was_hidden = any(w is self.root for w in hidden)
        if root_was_hidden:
            try:
                self.root.deiconify()
                try:
                    self.root.state("normal")
                except Exception:
                    pass
                self.root.lift()
            except Exception:
                pass
        focus_w = self.root
        for w in hidden:
            if w is self.root:
                continue
            try:
                if w.winfo_exists():
                    w.deiconify()
                    w.lift()
                    focus_w = w
            except Exception:
                pass
        try:
            focus_w.focus_force()
        except Exception:
            pass
        return True

    def hide_to_tray(self):
        tray = getattr(self, "tray", None)
        if tray is None:
            return False
        try:
            self.root.withdraw()
        except Exception:
            pass
        try:
            tray.notify(self.app_title, "已最小化到后台运行。点击托盘图标或按 Ctrl+Alt+1 可重新打开主界面，Ctrl+Alt+2 快速录入。")
        except Exception:
            pass
        return True

    def show_main(self, then_quick=False):
        if T.SILENT:
            return
        if getattr(self, "locked", False):
            dlg = getattr(self, "lock_dialog", None)
            if dlg is not None:
                try:
                    dlg.win.deiconify()
                    dlg.win.lift()
                    dlg.win.focus_force()
                except Exception:
                    pass
            return
        self._quick_launch = False
        try:
            self.root.deiconify()
            try:
                self.root.state("normal")
            except Exception:
                pass
            self.root.lift()
            try:
                self.root.attributes("-topmost", True)
                self.root.after(220, lambda: self._reset_topmost())
            except Exception:
                pass
            self.root.focus_force()
        except Exception:
            pass
        if then_quick:
            try:
                self.root.after(180, self.quick_entry)
            except Exception:
                pass

    def _reset_topmost(self):
        try:
            self.root.attributes("-topmost", False)
        except Exception:
            pass

    def open_quick_form(self, tid):
        """直接打开指定表单的录入窗口（供桌面快捷方式 / 表单专属快捷键 / 消息中转调用）。"""
        if getattr(self, "locked", False):
            self.show_main()
            return None
        try:
            tid = int(tid)
        except Exception:
            tid = 0
        try:
            self.refresh_templates()
        except Exception:
            pass
        tpl = next((t for t in self.templates if t["id"] == tid), None)
        if tpl is None:
            try:
                hidden = (self.root.state() == "withdrawn")
            except Exception:
                hidden = False
            if hidden:
                self.show_main()
            T.show_warning(self.root, "找不到表单", "找不到该快捷方式对应的表单模板，可能已被删除或重命名。")
            return None
        cur = getattr(self, "last_form_dialog", None)
        if cur is not None and not getattr(cur, "closed", True):
            try:
                cur.win.deiconify()
                cur.win.lift()
                cur.win.focus_force()
            except Exception:
                pass
            return cur
        if not (tpl.get("fields") or []):
            try:
                hidden = (self.root.state() == "withdrawn")
            except Exception:
                hidden = False
            if hidden:
                self.show_main()
            T.show_warning(self.root, "该表单还没有字段", "请先到「表单设计」为「%s」添加字段，再录入记录。" % tpl["name"])
            return None

        def _closed(dlg_obj):
            self._after_quick_form_closed(dlg_obj)

        def _saved(rec):
            try:
                if self.root.state() != "withdrawn":
                    if self.current_page == "home":
                        self.show_page("home", _force=True)
                    elif self.current_page == "records":
                        self.show_page("records", template_id=rec.get("template_id"), _force=True)
            except Exception:
                pass

        dlg = page_home.open_form(self, tpl, on_saved=_saved, on_closed=_closed, quick=True)
        if dlg is None:
            return None
        self._quick_dlgs.append(dlg)
        return dlg

    def _after_quick_form_closed(self, dlg):
        try:
            if dlg in self._quick_dlgs:
                self._quick_dlgs.remove(dlg)
        except Exception:
            pass
        if self._quick_dlgs:
            return

        def finish():
            try:
                hidden = (self.root.state() == "withdrawn")
            except Exception:
                hidden = False
            if not hidden:
                return
            if not self._quick_launch:
                return
            if getattr(self, "tray", None) is not None and db.get_background_enabled():
                try:
                    self.tray.notify(self.app_title, "录入窗口已关闭，程序仍在后台运行。按快捷键或双击快捷方式可继续录入。")
                except Exception:
                    pass
            else:
                self._do_exit()

        try:
            self.root.after(90, finish)
        except Exception:
            pass

    def quick_entry(self):
        """快捷键快速录入：选择模板并打开录入表单。"""
        if getattr(self, "locked", False):
            self.show_main()
            return None
        try:
            self.refresh_templates()
        except Exception:
            pass
        if not self.templates:
            T.ask_ok(self.root, "还没有表单模板", "请先到「表单设计」创建一个表单模板，再录入记录。")
            return None
        if len(self.templates) == 1:
            return page_home.open_form(self, self.templates[0])
        page_home.choose_template(self, lambda tpl: page_home.open_form(self, tpl))
        return self.last_dialog

    def open_json_import(self):
        """顶栏 / 概览页入口：直接粘贴或选择 JSON 数据，解析预览后提交导入。"""
        import json_import
        def _done(tpl, res):
            try:
                self.refresh_templates()
            except Exception:
                pass
            self.show_page("records", template_id=tpl["id"], _force=True)
        self.json_import_dialog = json_import.JsonDataImportDialog(self, on_done=_done)
        return self.json_import_dialog

    def _startup_reminders(self):
        if T.SILENT or self._reminder_shown:
            return None
        try:
            if not db.get_remind_enabled():
                return None
            items = db.get_due_reminders()
        except Exception:
            return None
        if not items:
            return None
        self._reminder_shown = True
        self.reminder_dialog = reminder_dialog.ReminderDialog(self, items)
        tray = getattr(self, "tray", None)
        if tray is not None:
            try:
                tray.notify("到期提醒", "有 %d 条记录已逾期或即将到期，点击托盘图标查看。" % len(items), kind="warning")
            except Exception:
                pass
        return self.reminder_dialog

    def _do_exit(self):
        T.dismiss_toasts()
        try:
            if getattr(self, "hub", None) is not None:
                self.hub.stop()
                self.hub = None
        except Exception:
            pass
        try:
            if getattr(self, "lan_server", None) is not None:
                self.lan_server.stop()
                self.lan_server = None
        except Exception:
            pass
        self._stop_tray()
        try:
            self.root.destroy()
        except Exception:
            pass

    def request_exit(self):
        """退出程序（侧栏 / 托盘菜单）：先检查未保存修改。"""
        if not self.check_guard():
            return False
        self._do_exit()
        return True

    def exit_app(self):
        return self.request_exit()

    def on_close(self):
        """点击窗口关闭按钮：开启后台运行时最小化到托盘，否则退出程序。"""
        if not self.check_guard():
            return
        T.dismiss_toasts()
        if getattr(self, "tray", None) is not None and db.get_background_enabled():
            self.hide_to_tray()
            return
        self._do_exit()


_MUTEX_HANDLE = [None]


def _single_instance():
    """同一时间只允许运行一个实例；返回 False 表示已有实例在运行。"""
    if os.environ.get("INSPECTION_ALLOW_MULTI") == "1":
        return True
    if sys.platform.startswith("win"):
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            handle = kernel32.CreateMutexW(None, False, "Local\\InspectionRecords_SingleInstance_Tk_v1")
            if kernel32.GetLastError() == 183:
                return False
            _MUTEX_HANDLE[0] = handle
            return True
        except Exception:
            return True
    # Linux / UOS：用数据目录文件锁实现单实例
    try:
        import fcntl
        lock_path = os.path.join(db.DATA_DIR, ".inspection.lock")
        fh = open(lock_path, "a+")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except Exception:
            try:
                fh.close()
            except Exception:
                pass
            return False
        try:
            fh.seek(0)
            fh.truncate()
            fh.write(str(os.getpid()))
            fh.flush()
        except Exception:
            pass
        _MUTEX_HANDLE[0] = fh
        return True
    except Exception:
        return True


def _ensure_streams():
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        fh = open(os.path.join(db.DATA_DIR, "app.log"), "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = fh
        if sys.stderr is None:
            sys.stderr = fh
    except Exception:
        pass


def _parse_quick_arg(argv):
    """解析 --quick-form <模板ID> / --quick-form=<模板ID> 参数；未指定返回 None。"""
    for i, a in enumerate(argv):
        if a == "--quick-form":
            return argv[i + 1] if i + 1 < len(argv) else ""
        if a.startswith("--quick-form="):
            return a.split("=", 1)[1]
    return None


def main():
    if "--apply-upgrade" in sys.argv:
        _idx = sys.argv.index("--apply-upgrade")
        _plan = sys.argv[_idx + 1] if len(sys.argv) > _idx + 1 else ""
        try:
            import app_upgrade
            sys.exit(app_upgrade.run_apply_upgrade(_plan))
        except Exception:
            sys.exit(1)
    if "--selftest" in sys.argv:
        idx = sys.argv.index("--selftest")
        out = sys.argv[idx + 1] if len(sys.argv) > idx + 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "selftest.json")
        from selftest import run_selftest
        sys.exit(run_selftest(out, App))
    quick_arg = _parse_quick_arg(sys.argv)
    if not _single_instance():
        sent = False
        if quick_arg:
            try:
                import time as _time
                for _ in range(12):
                    if quick_hub.send_quick(quick_arg):
                        sent = True
                        break
                    _time.sleep(0.2)
            except Exception:
                sent = False
        if sent:
            sys.exit(0)
        _msg = "「检查记录管理」已经在运行中。\n如果它已最小化到系统托盘，请点击托盘图标，或按 Ctrl+Alt+1 呼出主界面、Ctrl+Alt+2 快速录入。"
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, _msg, "检查记录管理", 0x40)
        except Exception:
            try:
                print(_msg, file=sys.stderr)
            except Exception:
                pass
        sys.exit(0)
    db.init_db()
    _ensure_streams()
    try:
        db.auto_backup_daily()
    except Exception:
        pass
    root = tk.Tk()

    def _tk_exception(exc, val, tb):
        try:
            import applog
            applog.log_error("Tk callback: %s" % getattr(exc, "__name__", str(exc)), val)
        except Exception:
            pass
        try:
            traceback.print_exception(exc, val, tb)
        except Exception:
            pass

    root.report_callback_exception = _tk_exception
    role = "admin"
    if db.has_password():
        role = login_dialog.require_login(root, db.get_app_title(), icon_path=resource_path("app.ico"))
        if not role:
            try:
                root.destroy()
            except Exception:
                pass
            sys.exit(0)
    if role == "guest":
        guest_entry.run_guest(root, db.get_app_title(), icon_path=resource_path("app.ico"))
        sys.exit(0)
    if quick_arg is not None:
        # 通过桌面快捷方式 / 命令行直接打开指定表单录入窗口，不显示主界面
        app = App(root, start_hidden=True, quick_mode=True)
        try:
            tid_val = int(str(quick_arg).strip())
        except Exception:
            tid_val = 0
        root.after(160, lambda: app.open_quick_form(tid_val))
    else:
        app = App(root)
        # 仅供截图 / 调试：INSPECTION_START_PAGE=records|design|io|trash|settings|form 可直接打开指定页面
        start = os.environ.get("INSPECTION_START_PAGE", "").strip()
        if start == "form":
            if app.templates:
                page_home.open_form(app, app.templates[0])
        elif start and start in app.PAGES and start != "home":
            app.show_page(start)
    root.mainloop()


if __name__ == "__main__":
    main()
