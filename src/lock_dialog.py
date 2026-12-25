# -*- coding: utf-8 -*-
"""锁定窗口：手动锁定 / 空闲自动锁定后，输入启动密码解锁。"""
import tkinter as tk

import db
import tkutil as T


class LockDialog:
    def __init__(self, app, auto=False):
        self.app = app
        self.auto = bool(auto)
        self.closed = False
        win = T.make_dialog(app.root, "已锁定 · %s" % (app.app_title or "检查记录管理"), 430, 360)
        win.minsize(390, 320)
        win.resizable(False, False)
        self.win = win
        panel = T.COLORS["panel"]
        bg = T.COLORS["bg"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=24, pady=14)
        seal = tk.Frame(hp, bg=T.COLORS["seal"], width=42, height=42)
        seal.pack(side="left")
        seal.pack_propagate(False)
        tk.Label(seal, text="检", bg=T.COLORS["seal"], fg="#ffffff", font=T.f(17, True)).pack(expand=True)
        ht = tk.Frame(hp, bg=panel)
        ht.pack(side="left", padx=(12, 0))
        tk.Label(ht, text=app.app_title or "检查记录管理", bg=panel, fg=T.COLORS["ink"], font=T.f(13, True), anchor="w").pack(anchor="w")
        tk.Label(ht, text="程序已锁定", bg=panel, fg=T.COLORS["seal"], font=T.f(9, True), anchor="w").pack(anchor="w", pady=(2, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")
        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=20, pady=14)
        card = T.card(body)
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=panel)
        inner.pack(fill="x", padx=20, pady=16)
        if self.auto:
            try:
                mins = db.get_auto_lock_minutes()
            except Exception:
                mins = 10
            sub = "已空闲 %d 分钟，程序已自动锁定；输入启动密码后继续使用。" % mins
        else:
            sub = "已手动锁定；输入启动密码后继续使用，避免他人直接查看记录。"
        self.sub_text = sub
        tk.Label(inner, text=sub, bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left",
                 wraplength=320).pack(fill="x", pady=(0, 12))
        tk.Label(inner, text="启动密码", bg=panel, fg=T.COLORS["ink2"], font=T.f(9), anchor="w").pack(fill="x")
        self.pw_var = tk.StringVar()
        self.pw_entry = T.entry(inner, textvariable=self.pw_var, width=24)
        self.pw_entry.configure(show="*")
        self.pw_entry.pack(fill="x", pady=(5, 6), ipady=6)
        self.pw_entry.bind("<Return>", lambda e: self.submit())
        self.err = tk.Label(inner, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(8), anchor="w")
        self.err.pack(fill="x")
        self.btn_unlock = T.button(inner, "解锁", self.submit, kind="primary")
        self.btn_unlock.pack(fill="x", pady=(10, 0))
        row = tk.Frame(inner, bg=panel)
        row.pack(fill="x", pady=(8, 0))
        T.button(row, "退出程序", self._exit_app, kind="ghost", small=True).pack(side="right")
        tk.Label(row, text="如需离开，可退出程序；再次打开需输入启动密码。", bg=panel, fg=T.COLORS["ink3"],
                 font=T.f(8), anchor="w").pack(side="left")
        win.protocol("WM_DELETE_WINDOW", self._blocked_close)
        win.bind("<Escape>", lambda e: "break")
        if not T.SILENT:
            try:
                win.grab_set()
                win.lift()
                win.focus_force()
                win.after(100, lambda: self._focus_entry())
            except Exception:
                pass
        app.last_dialog = self

    def _focus_entry(self):
        try:
            if self.win.winfo_exists():
                self.pw_entry.focus_set()
        except Exception:
            pass

    def _blocked_close(self):
        try:
            self.win.bell()
            self.err.configure(text="程序已锁定，请输入启动密码解锁。")
        except Exception:
            pass

    def _exit_app(self):
        try:
            self.app._do_exit()
        except Exception:
            pass

    def submit(self):
        if self.closed:
            return False
        pw = self.pw_var.get()
        ok = (not db.has_password()) or db.verify_password(pw)
        if ok:
            self.app.unlock_app()
            return True
        try:
            self.err.configure(text="密码不正确，请重新输入。")
            self.pw_var.set("")
            self.win.bell()
            self._focus_entry()
        except Exception:
            pass
        return False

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
