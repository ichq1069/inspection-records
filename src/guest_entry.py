# -*- coding: utf-8 -*-
"""游客录入窗口：无需密码，提交后进入「待确认入库」，由管理员确认。"""
import os
import tkinter as tk

import db
import tkutil as T
from record_dialogs import RecordFormDialog


class GuestApp:
    def __init__(self, root, app_title):
        self.root = root
        self.app_title = app_title or db.DEFAULT_APP_TITLE
        self.last_dialog = None
        self.last_form_dialog = None
        self.templates = db.list_templates()
        self.page_host = tk.Frame(root, bg=T.COLORS["bg"])
        self.page_host.pack(fill="both", expand=True)


class GuestPage:
    def __init__(self, app):
        self.app = app
        self.submitted = 0
        self.form_dialog = None
        self.outer = None
        self._build()

    def _build(self):
        app = self.app
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        self.outer = T.Scrollable(app.page_host, bg=bg)
        self.outer.pack(fill="both", expand=True)
        wrap = tk.Frame(self.outer.inner, bg=bg)
        wrap.pack(fill="both", expand=True, padx=26, pady=20)
        hdr = tk.Frame(wrap, bg=bg)
        hdr.pack(fill="x", pady=(0, 12))
        left = tk.Frame(hdr, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="游客录入", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="%s · 无需密码，填写并提交后等待管理员确认入库" % app.app_title,
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        T.button(hdr, "退出", self.on_exit).pack(side="right", anchor="n")

        note = tk.Frame(wrap, bg=T.COLORS["warn_soft"], highlightbackground="#f0dcbc", highlightthickness=1)
        note.pack(fill="x", pady=(0, 12))
        tk.Label(note, text="提示：游客提交的记录不会直接进入正式记录，需由管理员在登录后的「待确认入库」页面确认。",
                 bg=T.COLORS["warn_soft"], fg="#8a5a10", font=T.f(9), padx=12, pady=8, anchor="w").pack(fill="x")

        self.submitted_label = tk.Label(wrap, text="已提交 0 条，等待管理员确认入库", bg=bg, fg=T.COLORS["ink3"], font=T.f(9), anchor="w")
        self.submitted_label.pack(fill="x", pady=(0, 8))

        templates = app.templates
        if not templates:
            c = T.card(wrap)
            c.pack(fill="x")
            box = tk.Frame(c, bg=panel)
            box.pack(pady=34)
            tk.Label(box, text="暂时没有可填写的表单", bg=panel, fg=T.COLORS["ink2"], font=T.f(11, True)).pack()
            tk.Label(box, text="请先由管理员在软件中创建表单模板。", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(pady=(4, 0))
            return
        grid = tk.Frame(wrap, bg=bg)
        grid.pack(fill="x")
        cols = 2
        for i in range(cols):
            grid.columnconfigure(i, weight=1, uniform="gt")
        self.tpl_buttons = {}
        for i, tpl in enumerate(templates):
            ci = i % cols
            c = T.card(grid)
            c.grid(row=i // cols, column=ci, sticky="nsew", padx=(0 if ci == 0 else 6, 0 if ci == cols - 1 else 6), pady=(0, 10))
            body = tk.Frame(c, bg=panel)
            body.pack(fill="both", expand=True, padx=15, pady=13)
            tk.Label(body, text=tpl["name"], bg=panel, fg=T.COLORS["ink"], font=T.f(11, True), anchor="w").pack(fill="x")
            tk.Label(body, text="%d 个字段" % len(tpl.get("fields") or []), bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w").pack(fill="x", pady=(2, 0))
            tk.Label(body, text=tpl.get("description") or "暂无说明", bg=panel, fg=T.COLORS["ink3"], font=T.f(9),
                     anchor="w", justify="left", wraplength=360, height=2).pack(fill="x", pady=(8, 8))
            btn = T.button(body, "填写并提交", lambda tp=tpl: self.open_form(tp), kind="primary", small=True)
            btn.pack(anchor="w")
            self.tpl_buttons[tpl["id"]] = btn

    def on_exit(self):
        try:
            self.app.root.destroy()
        except Exception:
            pass

    def open_form(self, tpl):
        if not (tpl.get("fields") or []):
            T.show_warning(self.app.root, "该表单还没有字段", "请稍后再试或联系管理员。")
            return None
        self.form_dialog = RecordFormDialog(self.app, tpl, mode="new", guest=True, on_saved=self._on_saved)
        self.app.last_form_dialog = self.form_dialog
        return self.form_dialog

    def _on_saved(self, rec):
        self.submitted += 1
        try:
            self.submitted_label.configure(text="已提交 %d 条，等待管理员确认入库（最新记录 #%d）" % (self.submitted, rec["id"]))
        except Exception:
            pass


def create_guest(root, app_title, icon_path=None):
    """在给定 Tk root 上搭建游客录入窗口，返回 (guest_app, guest_page)。"""
    title = "%s · 游客录入" % (app_title or db.DEFAULT_APP_TITLE)
    root.title(title)
    root.configure(bg=T.COLORS["bg"])
    T.center_window(root, 900, 640, None)
    root.minsize(640, 420)
    try:
        if icon_path and os.path.exists(icon_path):
            root.iconbitmap(default=icon_path)
    except Exception:
        pass
    try:
        T.ensure_wheel_binding(root)
    except Exception:
        pass
    gapp = GuestApp(root, app_title)
    page = GuestPage(gapp)
    return gapp, page


def run_guest(root, app_title, icon_path=None):
    gapp, page = create_guest(root, app_title, icon_path=icon_path)
    try:
        root.deiconify()
    except Exception:
        pass
    root.mainloop()
    return gapp
