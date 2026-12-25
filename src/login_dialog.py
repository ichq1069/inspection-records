# -*- coding: utf-8 -*-
"""启动密码登录对话框与密码还原（忘记密码恢复无密码启动）"""
import time
import tkinter as tk

import db
import tkutil as T


class PasswordRecoveryDialog:
    """还原启动密码：输入还原口令后去除启动密码（恢复为无密码启动）。"""

    def __init__(self, parent, on_recovered=None):
        self.on_recovered = on_recovered
        self.parent_dialog = parent
        self.ok = False
        self.closed = False
        win = T.make_dialog(parent, "还原密码", 460, 368)
        win.minsize(400, 330)
        win.resizable(False, False)
        self.win = win
        panel = T.COLORS["panel"]
        card = T.card(win)
        card.pack(fill="both", expand=True, padx=18, pady=18)
        inner = tk.Frame(card, bg=panel)
        inner.pack(fill="both", expand=True, padx=22, pady=16)
        head = tk.Frame(inner, bg=panel)
        head.pack(fill="x")
        seal = tk.Frame(head, bg=T.COLORS["seal"], width=36, height=36)
        seal.pack(side="left")
        seal.pack_propagate(False)
        tk.Label(seal, text="检", bg=T.COLORS["seal"], fg="#ffffff", font=T.f(15, True)).pack(expand=True)
        ht = tk.Frame(head, bg=panel)
        ht.pack(side="left", padx=(11, 0), fill="x", expand=True)
        tk.Label(ht, text="密码恢复", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(ht, text="还原启动密码", bg=panel, fg=T.COLORS["ink"], font=T.f(14, True), anchor="w").pack(fill="x", pady=(1, 0))
        tk.Label(inner, text="输入还原口令即可去除启动密码（恢复为无密码启动），已有数据不受影响。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=340).pack(fill="x", pady=(12, 10))
        tk.Label(inner, text="还原口令", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x")
        self.code_var = tk.StringVar()
        self.entry = tk.Entry(inner, textvariable=self.code_var, show="●", font=T.f(11), relief="flat", bd=0, highlightthickness=1,
                              highlightbackground=T.COLORS["field"], highlightcolor=T.COLORS["primary_line"], bg=T.COLORS["field"],
                              fg=T.COLORS["ink"], insertbackground=T.COLORS["ink"])
        self.entry.pack(fill="x", ipady=6, pady=(4, 0))
        self.entry.bind("<Return>", lambda e: self.submit())
        self.err = tk.Label(inner, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(9), anchor="w")
        self.err.pack(fill="x", pady=(5, 0))
        btns = tk.Frame(inner, bg=panel)
        btns.pack(fill="x", pady=(10, 0))
        self.btn_ok = T.button(btns, "去除启动密码", self.submit, kind="danger")
        self.btn_ok.pack(side="right")
        self.btn_cancel = T.button(btns, "取消", self.cancel)
        self.btn_cancel.pack(side="right", padx=(0, 8))
        win.protocol("WM_DELETE_WINDOW", self.cancel)
        win.bind("<Escape>", lambda e: self.cancel())
        if T.SILENT:
            try:
                win.withdraw()
            except Exception:
                pass
        else:
            try:
                win.grab_set()
                win.focus_set()
                win.after(70, lambda: self._focus())
            except Exception:
                pass

    def _focus(self):
        try:
            if not self.closed:
                self.entry.focus_set()
        except Exception:
            pass

    def submit(self):
        if self.closed:
            return False
        val = (self.code_var.get() or "").strip()
        if val.lower() != "root":
            self.err.configure(text="还原口令不正确")
            self.code_var.set("")
            self._focus()
            return False
        try:
            db.clear_password()
        except Exception as e:
            self.err.configure(text="去除密码失败：%s" % e)
            return False
        self.ok = True
        self.close()
        if self.on_recovered is not None:
            try:
                self.on_recovered()
            except Exception:
                pass
        return True

    def cancel(self):
        self.close()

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
        parent = getattr(self, "parent_dialog", None)
        if parent is not None and not getattr(parent, "closed", True):
            try:
                parent.win.grab_set()
                parent.win.focus_set()
            except Exception:
                pass


class LoginDialog:
    def __init__(self, root, title, icon_path=None):
        self.root = root
        self.ok = False
        self.guest = False
        self.role = None
        self.closed = False
        self.recovery_dialog = None
        self._version_clicks = 0
        self._last_version_click = 0.0
        win = tk.Toplevel(root)
        self.win = win
        win.title(title)
        win.configure(bg=T.COLORS["bg"])
        win.resizable(False, False)
        T.center_window(win, 440, 464, None)
        try:
            if icon_path:
                win.iconbitmap(default=icon_path)
        except Exception:
            pass
        card = T.card(win)
        card.pack(fill="both", expand=True, padx=18, pady=18)
        panel = T.COLORS["panel"]
        inner = tk.Frame(card, bg=panel)
        inner.pack(fill="both", expand=True, padx=22, pady=16)
        top = tk.Frame(inner, bg=panel)
        top.pack(fill="x")
        seal = tk.Frame(top, bg=T.COLORS["seal"], width=40, height=40)
        seal.pack(side="left")
        seal.pack_propagate(False)
        tk.Label(seal, text="检", bg=T.COLORS["seal"], fg="#ffffff", font=T.f(17, True)).pack(expand=True)
        tt = tk.Frame(top, bg=panel)
        tt.pack(side="left", padx=(12, 0), fill="x", expand=True)
        tk.Label(tt, text="安全验证", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(tt, text=title.split(" · ")[0], bg=panel, fg=T.COLORS["ink"], font=T.f(14, True), anchor="w").pack(fill="x", pady=(1, 0))
        tk.Label(tt, text="软件已设置启动密码，请输入密码后进入", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(inner, text="启动密码", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(14, 4))
        self.pw_var = tk.StringVar()
        self.entry = tk.Entry(inner, textvariable=self.pw_var, show="●", font=T.f(11), relief="flat", bd=0, highlightthickness=1,
                              highlightbackground=T.COLORS["field"], highlightcolor=T.COLORS["primary_line"], bg=T.COLORS["field"],
                              fg=T.COLORS["ink"], insertbackground=T.COLORS["ink"])
        self.entry.pack(fill="x", ipady=6)
        self.entry.bind("<Return>", lambda e: self.try_login())
        self.err = tk.Label(inner, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(9), anchor="w")
        self.err.pack(fill="x", pady=(5, 0))
        btns = tk.Frame(inner, bg=panel)
        btns.pack(fill="x", pady=(8, 0))
        T.button(btns, "退出程序", self.cancel).pack(side="left")
        self.btn_guest = None
        try:
            has_tpl = bool(db.list_templates())
        except Exception:
            has_tpl = False
        if has_tpl:
            self.btn_guest = T.button(btns, "游客录入（免密码）", self.try_guest, kind="ghost")
            self.btn_guest.pack(side="left", padx=(8, 0))
        T.button(btns, "进入软件", self.try_login, kind="primary").pack(side="right")
        note_txt = "密码只保存在本机数据库中，请妥善保管。"
        if self.btn_guest is not None:
            note_txt += "\n无需密码录入：点击「游客录入（免密码）」，提交的记录需由管理员确认后入库。"
        tk.Label(inner, text=note_txt, bg=panel, fg=T.COLORS["ink4"],
                 font=T.f(8), anchor="w", justify="left", wraplength=340).pack(fill="x", pady=(12, 0))
        bottom = tk.Frame(inner, bg=panel)
        bottom.pack(fill="x", pady=(9, 0))
        self.forgot_label = tk.Label(bottom, text="忘记密码？", bg=panel, fg=T.COLORS["ink2"], font=T.f(8), cursor="hand2")
        self.forgot_label.pack(side="left")
        self.forgot_label.bind("<Button-1>", lambda e: self.on_forgot())
        self.version_label = tk.Label(bottom, text="v%s" % db.APP_VERSION, bg=panel, fg=T.COLORS["ink4"],
                                      font=T.mono(8), cursor="hand2")
        self.version_label.pack(side="right")
        self.version_label.bind("<Button-1>", lambda e: self._on_version_click())
        win.protocol("WM_DELETE_WINDOW", self.cancel)
        win.bind("<Escape>", lambda e: self.cancel())
        if T.SILENT:
            try:
                win.withdraw()
            except Exception:
                pass
        else:
            try:
                win.grab_set()
                win.focus_set()
                win.after(80, self._focus)
            except Exception:
                pass
        self.win = win
        self.app_dialog = True

    def _focus(self):
        try:
            if not self.closed:
                self.entry.focus_set()
        except Exception:
            pass

    def on_forgot(self):
        """忘记密码：提示通过版本号入口进入还原密码页面。"""
        T.ask_ok(self.win, "忘记密码",
                 "如需重置启动密码，请连续点击右下角版本号 10 次进入还原密码页面。")

    def _on_version_click(self, event=None):
        """连续点击版本号 10 次进入还原密码页面；返回是否触发了还原页面。"""
        now = time.time()
        if now - self._last_version_click > 1.5:
            self._version_clicks = 0
        self._last_version_click = now
        self._version_clicks += 1
        if self._version_clicks >= 10:
            self._version_clicks = 0
            self.open_recovery()
            return True
        return False

    def open_recovery(self):
        if self.closed:
            return None
        rd = self.recovery_dialog
        if rd is not None and not rd.closed:
            try:
                rd.win.lift()
                rd.win.focus_force()
            except Exception:
                pass
            return rd
        self.recovery_dialog = PasswordRecoveryDialog(self.win, on_recovered=self._on_recovered)
        return self.recovery_dialog

    def _on_recovered(self):
        self.ok = True
        self.guest = False
        self.role = "admin"
        self.close()

    def try_login(self):
        if self.closed:
            return False
        if db.verify_password(self.pw_var.get()):
            self.ok = True
            self.guest = False
            self.role = "admin"
            self.close()
            return True
        self.err.configure(text="密码不正确，请重新输入")
        self.pw_var.set("")
        self._focus()
        return False

    def try_guest(self):
        """游客录入：免密码进入，提交的记录需管理员确认入库。"""
        if self.closed:
            return False
        self.ok = False
        self.guest = True
        self.role = "guest"
        self.close()
        return True

    def cancel(self):
        self.ok = False
        self.guest = False
        self.role = None
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        rd = getattr(self, "recovery_dialog", None)
        if rd is not None and not rd.closed:
            try:
                rd.close()
            except Exception:
                pass
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass


def require_login(root, app_title, icon_path=None):
    """启动时校验密码。

    返回值："admin" 管理员进入主界面；"guest" 游客录入（免密码）；
    空字符串表示用户取消（退出程序）。未设置密码时直接返回 "admin"。
    """
    if not db.has_password():
        return "admin"
    try:
        root.withdraw()
    except Exception:
        pass
    dlg = LoginDialog(root, "%s · 请输入启动密码" % app_title, icon_path=icon_path)
    try:
        root.wait_window(dlg.win)
    except Exception:
        pass
    role = dlg.role or ""
    if role == "admin":
        try:
            root.deiconify()
            try:
                root.state("normal")
            except Exception:
                pass
        except Exception:
            pass
    return role
