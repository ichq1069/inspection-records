# -*- coding: utf-8 -*-
"""局域网用户管理：电脑端管理员新增/编辑/停用/删除手机端登录账号。"""
import tkinter as tk

import db
import tkutil as T


class LanUserEditDialog:
    """新增 / 编辑局域网用户。"""

    def __init__(self, app, user=None, on_done=None):
        self.app = app
        self.user = user
        self.on_done = on_done
        self.closed = False
        self.created = None
        title = "编辑局域网用户" if user else "新增局域网用户"
        win = T.make_dialog(app.root, title, 460, 430)
        win.minsize(400, 380)
        self.win = win
        panel = T.COLORS["panel"]
        bg = T.COLORS["bg"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=20, pady=12)
        tk.Label(hp, text="局域网用户 · 手机登录账号", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(hp, text=title, bg=panel, fg=T.COLORS["ink"], font=T.f(13, True), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(hp, text="用户使用此用户名和密码在手机端登录；登录后只能查看和管理自己录入的记录。", bg=panel,
                 fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=400).pack(fill="x", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        self.btn_save = T.button(fp, "保存", self.save, kind="primary")
        self.btn_save.pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        fsep.pack(side="bottom", fill="x")
        foot.pack(side="bottom", fill="x")
        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=18, pady=10)
        card = T.card(body)
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=panel)
        inner.pack(fill="x", padx=18, pady=14)
        self.username_var = tk.StringVar(value=(user or {}).get("username", ""))
        self.display_var = tk.StringVar(value=(user or {}).get("display_name", ""))
        self.pass_var = tk.StringVar()
        self.note_var = tk.StringVar(value=(user or {}).get("note", ""))
        self.enabled_var = tk.BooleanVar(value=bool((user or {}).get("enabled", 1)))

        def row(label, var, width=28, show=None):
            r = tk.Frame(inner, bg=panel)
            r.pack(fill="x", pady=(0, 10))
            tk.Label(r, text=label, bg=panel, fg=T.COLORS["ink2"], font=T.f(9), width=10, anchor="w").pack(side="left")
            e = T.entry(r, textvariable=var, width=width)
            if show:
                try:
                    e.configure(show=show)
                except Exception:
                    pass
            e.pack(side="left", fill="x", expand=True, ipady=5)
            return e
        row("用户名 *", self.username_var)
        row("显示名称", self.display_var)
        self.pass_entry = row("密码" + ("" if not user else "（留空不改）"), self.pass_var, show="*")
        row("备注", self.note_var)
        tk.Checkbutton(inner, text="启用该账号（停用后手机端无法登录）", variable=self.enabled_var, bg=panel,
                       activebackground=panel, selectcolor="#ffffff", font=T.f(9), anchor="w",
                       highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", pady=(2, 0))
        self.err = tk.Label(inner, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(8), anchor="w", justify="left", wraplength=380)
        self.err.pack(fill="x", pady=(8, 0))
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self

    def _set_err(self, text):
        try:
            self.err.configure(text=text)
        except Exception:
            pass

    def save(self):
        if self.closed:
            return None
        username = self.username_var.get().strip()
        password = self.pass_var.get()
        display_name = self.display_var.get().strip()
        note = self.note_var.get().strip()
        enabled = bool(self.enabled_var.get())
        try:
            if self.user is None:
                if not password:
                    self._set_err("请设置密码（至少 4 位）")
                    return None
                rec = db.create_lan_user(username, password, display_name, note, enabled)
            else:
                rec = db.update_lan_user(self.user["id"], username=username,
                                         password=(password if password else None),
                                         display_name=display_name, note=note, enabled=enabled)
        except ValueError as e:
            self._set_err(str(e))
            if not T.SILENT:
                T.show_warning(self.win, "无法保存", str(e))
            return None
        except Exception as e:
            self._set_err("保存失败：%s" % e)
            if not T.SILENT:
                T.show_error(self.win, "保存失败", "保存局域网用户失败：%s" % e)
            return None
        self.created = rec
        self.closed = True
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass
        T.toast(self.app.root, "已保存局域网用户「%s」" % rec.get("username"), "success")
        if self.on_done is not None:
            try:
                self.on_done(rec)
            except Exception:
                pass
        return rec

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


class LanUsersDialog:
    """局域网用户列表管理窗口。"""

    def __init__(self, app, on_changed=None):
        self.app = app
        self.on_changed = on_changed
        self.closed = False
        self.items = []
        self.items_by_id = {}
        self.edit_dialog = None
        win = T.make_dialog(app.root, "局域网用户管理", 780, 560)
        win.minsize(680, 440)
        self.win = win
        panel = T.COLORS["panel"]
        bg = T.COLORS["bg"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=20, pady=12)
        tk.Label(hp, text="局域网访问 · 手机登录账号", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(hp, text="局域网用户管理", bg=panel, fg=T.COLORS["ink"], font=T.f(13, True), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(hp, text="手机端需用这里的用户名和密码登录；局域网用户只能查看、录入和管理自己提交的记录；手机端申请删除为软删除，需管理员在「删除确认」中确认；修改都会写入改动日志。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=720).pack(fill="x", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        T.button(fp, "关闭", self.close, kind="primary").pack(side="right")
        fsep.pack(side="bottom", fill="x")
        foot.pack(side="bottom", fill="x")
        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=18, pady=10)
        card = T.card(body)
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=panel)
        inner.pack(fill="both", expand=True, padx=16, pady=10)
        bar = tk.Frame(inner, bg=panel)
        bar.pack(fill="x", pady=(0, 8))
        self.btn_add = T.button(bar, "＋ 新增用户", self.on_add, kind="primary", small=True)
        self.btn_add.pack(side="left")
        self.btn_edit = T.button(bar, "编辑 / 重置密码", self.on_edit, small=True)
        self.btn_edit.pack(side="left", padx=(6, 0))
        self.btn_toggle = T.button(bar, "启用 / 停用", self.on_toggle, small=True)
        self.btn_toggle.pack(side="left", padx=(6, 0))
        self.btn_del = T.button(bar, "删除用户", self.on_delete, kind="danger_ghost", small=True)
        self.btn_del.pack(side="left", padx=(6, 0))
        self.hint = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8))
        self.hint.pack(side="right")
        self.tree_frame, self.tree = T.make_tree(inner, ("username", "display", "status", "records", "note", "created"),
                                                 ("用户名", "显示名称", "状态", "本人记录数", "备注", "创建时间"),
                                                 widths=(130, 120, 70, 86, 180, 130), height=11)
        self.tree_frame.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions())
        self.tree.bind("<Double-1>", lambda e: self.on_edit())
        self._update_actions()
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self
        self.reload()

    def reload(self):
        self.items = db.list_lan_users()
        self.items_by_id = {u["id"]: u for u in self.items}
        self.tree.delete(*self.tree.get_children())
        for u in self.items:
            self.tree.insert("", "end", iid=str(u["id"]), values=(
                u.get("username") or "", u.get("display_name") or "",
                "启用" if int(u.get("enabled") or 0) else "停用",
                str(int(u.get("record_count") or 0)), u.get("note") or "", T.fmt_time(u.get("created_at")),
            ))
        n = len(self.items)
        en = len([u for u in self.items if int(u.get("enabled") or 0)])
        self.hint.configure(text=("共 %d 个用户（启用 %d 个）" % (n, en)) if n else "还没有局域网用户，点击左侧「＋ 新增用户」创建")
        self._update_actions()

    def _selected_id(self):
        try:
            sel = self.tree.selection()
            return int(sel[0]) if sel else None
        except Exception:
            return None

    def _update_actions(self):
        has = self._selected_id() is not None
        for b in (self.btn_edit, self.btn_toggle, self.btn_del):
            T.set_enabled(b, has)

    def _changed(self):
        self.reload()
        if self.on_changed is not None:
            try:
                self.on_changed()
            except Exception:
                pass

    def on_add(self):
        self.edit_dialog = LanUserEditDialog(self.app, user=None, on_done=lambda rec: self._changed())
        return self.edit_dialog

    def on_edit(self):
        uid = self._selected_id()
        if uid is None:
            return None
        user = self.items_by_id.get(uid)
        if user is None:
            return None
        self.edit_dialog = LanUserEditDialog(self.app, user=user, on_done=lambda rec: self._changed())
        return self.edit_dialog

    def on_toggle(self):
        uid = self._selected_id()
        if uid is None:
            return False
        user = self.items_by_id.get(uid)
        if user is None:
            return False
        new_enabled = not bool(int(user.get("enabled") or 0))
        try:
            db.update_lan_user(uid, enabled=new_enabled)
        except Exception as e:
            T.show_error(self.win, "操作失败", str(e))
            return False
        T.toast(self.app.root, "已%s局域网用户「%s」" % ("启用" if new_enabled else "停用", user.get("username") or ""), "success")
        self._changed()
        return True

    def on_delete(self):
        uid = self._selected_id()
        if uid is None:
            return False
        user = self.items_by_id.get(uid)
        if user is None:
            return False
        msg = "确定删除局域网用户「%s」吗？\n删除后该用户不能再登录手机端；其已录入的记录会保留在软件中（归属信息仍保留）。" % (user.get("username") or "")
        if not T.ask_confirm(self.win, "删除局域网用户", msg, danger=True):
            return False
        try:
            db.delete_lan_user(uid)
        except Exception as e:
            T.show_error(self.win, "删除失败", str(e))
            return False
        T.toast(self.app.root, "已删除局域网用户「%s」" % (user.get("username") or ""), "success")
        self._changed()
        return True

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
