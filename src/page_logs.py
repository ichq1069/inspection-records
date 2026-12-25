# -*- coding: utf-8 -*-
"""改动日志页：审查记录的新增、编辑、导入覆盖、确认入库、删除与恢复等改动（每条记录保留最近 5 次）。"""
import tkinter as tk

import db
import tkutil as T

PAGE_SIZE = 20


class LogDetailDialog:
    """单条改动日志详情，支持用改动后的版本覆盖当前记录。"""

    def __init__(self, app, log_id, on_changed=None):
        self.app = app
        self.on_changed = on_changed
        self.log_id = log_id
        self.closed = False
        self.tree = None
        try:
            self.log = db.get_log(log_id)
        except ValueError as e:
            T.show_error(app.root, "无法打开日志", str(e))
            self.log = None
            self.closed = True
            return
        log = self.log
        win = T.make_dialog(app.root, "改动详情 #%s" % log["id"], 680, 560)
        win.minsize(560, 420)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=20, pady=(12, 10))
        tk.Label(hp, text="%s  ·  记录 #%s" % (log.get("action_label") or log.get("action"), log.get("record_id")),
                 bg=panel, fg=T.COLORS["ink"], font=T.f(13, True)).pack(anchor="w")
        meta = "%s  ·  表单：%s  ·  %s" % (log.get("action_label") or log.get("action"), log.get("template_name") or "（已删除）",
                                        T.fmt_time(log.get("created_at")))
        tk.Label(hp, text=meta, bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        self.btn_overwrite = T.button(fp, "用此版本覆盖当前记录", self.overwrite, kind="primary")
        self.btn_overwrite.pack(side="right")
        T.button(fp, "关闭", self.close).pack(side="right", padx=(0, 8))
        has_after = isinstance(log.get("after"), dict)
        T.set_enabled(self.btn_overwrite, has_after)
        if not has_after:
            tk.Label(fp, text="该操作（%s）没有可恢复的内容版本。" % (log.get("action_label") or log.get("action")),
                     bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")

        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=18, pady=10)
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        tk.Label(body, text="摘要：%s" % (log.get("summary") or "—"), bg=bg, fg=T.COLORS["ink2"], font=T.f(9, True),
                 anchor="w", justify="left", wraplength=630).pack(fill="x")
        tk.Label(body, text="变更内容：%s" % (log.get("detail") or "—"), bg=bg, fg=T.COLORS["ink2"], font=T.f(9),
                 anchor="w", justify="left", wraplength=630).pack(fill="x", pady=(4, 10))

        before = log.get("before") if isinstance(log.get("before"), dict) else None
        after = log.get("after") if isinstance(log.get("after"), dict) else None
        rows = self._diff_rows(log, before, after)
        hdr = "字段内容对照（改动前 → 改动后）" if before is not None else ("本次记录内容" if after is not None else "操作前的记录内容")
        tk.Label(body, text=hdr, bg=bg, fg=T.COLORS["ink"], font=T.f(9, True), anchor="w").pack(fill="x", pady=(0, 4))
        frame, tree = T.make_tree(body, ("field", "before", "after"), ("字段", "改动前", "改动后"),
                                  widths=(140, 250, 250), height=10)
        frame.pack(fill="both", expand=True)
        self.tree = tree
        for label, btxt, atxt, changed in rows:
            iid = tree.insert("", "end", values=(label, btxt, atxt))
            if changed:
                try:
                    tree.item(iid, tags=("changed",))
                except Exception:
                    pass
        try:
            tree.tag_configure("changed", background="#fff6e6")
        except Exception:
            pass
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self

    def _diff_rows(self, log, before, after):
        fields = []
        try:
            tpl = db.get_template(log.get("template_id"))
            fields = tpl.get("fields") or []
        except Exception:
            fields = []
        rows = []
        if fields:
            for fd in fields:
                fid = fd["id"]
                b = before.get(fid) if isinstance(before, dict) else None
                a = after.get(fid) if isinstance(after, dict) else None
                btxt = T.plain_value(fd, b) if before is not None else "（无）"
                atxt = T.plain_value(fd, a) if after is not None else "（无）"
                if before is None and after is None:
                    continue
                rows.append((fd.get("label") or fid, btxt or "—", atxt or "—", btxt != atxt))
            return rows
        keys = []
        for src in (before or {}, after or {}):
            for k in src.keys():
                if k not in keys:
                    keys.append(k)
        for k in keys:
            b = (before or {}).get(k)
            a = (after or {}).get(k)
            btxt = "、".join(str(x) for x in b) if isinstance(b, list) else ("" if b is None else str(b))
            atxt = "、".join(str(x) for x in a) if isinstance(a, list) else ("" if a is None else str(a))
            rows.append((k, btxt or "—", atxt or "—", btxt != atxt))
        return rows

    def overwrite(self):
        if self.closed or not self.log:
            return None
        after = self.log.get("after")
        if not isinstance(after, dict):
            return None
        rid = int(self.log.get("record_id") or 0)
        if not T.ask_confirm(self.win, "用此版本覆盖当前记录",
                             "确定将记录 #%d 的内容恢复为这次改动后的版本吗？\n当前内容会被覆盖，并写入一条新的改动日志。" % rid):
            return None
        try:
            saved = db.update_record(rid, after)
        except ValueError as e:
            T.show_error(self.win, "无法覆盖", str(e))
            return None
        except Exception as e:
            T.show_error(self.win, "无法覆盖", "覆盖记录时发生错误：%s" % e)
            return None
        T.toast(self.app.root, "已用该版本覆盖记录 #%d" % rid, "success")
        self.close()
        if self.on_changed:
            self.on_changed(saved)
        return saved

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


class LogsPage:
    def __init__(self, app, q=""):
        self.app = app
        self.host = app.page_host
        self.q_var = tk.StringVar(value=q or "")
        self.action_var = tk.StringVar(value="全部动作")
        self.items = []
        self.tree = None
        self._page = 1
        self.detail_dialog = None
        self._build()
        self.reload()

    def _build(self):
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        head = tk.Frame(self.frame, bg=bg)
        head.pack(fill="x", pady=(0, 14))
        left = tk.Frame(head, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="改动日志", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="审查记录新增、编辑、导入覆盖、确认入库、删除与恢复等改动；每条记录保留最近 %d 次" % db.LOG_KEEP,
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))

        card = T.card(self.frame)
        card.pack(fill="both", expand=True)
        bar = tk.Frame(card, bg=panel)
        bar.pack(fill="x", padx=16, pady=(12, 8))
        self.search_entry = T.entry(bar, textvariable=self.q_var, width=26)
        self.search_entry.pack(side="left", ipady=5)
        self.search_entry.bind("<Return>", lambda e: self.reload(1))
        tk.Label(bar, text="动作", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left", padx=(10, 5))
        self.action_disp = ["全部动作"] + [lab for _, lab in db.LOG_ACTIONS]
        self.action_combo = T.combo(bar, values=self.action_disp, width=12, textvariable=self.action_var)
        self.action_combo.pack(side="left")
        self.action_combo.bind("<<ComboboxSelected>>", lambda e: self.reload(1))
        T.button(bar, "搜索", lambda: self.reload(1), small=True).pack(side="left", padx=(6, 0))
        T.button(bar, "清除条件", self.clear_conditions, kind="ghost", small=True).pack(side="left", padx=(4, 0))
        self.hint_label = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.hint_label.pack(side="right")

        frame, tree = T.make_tree(card, ("time", "action", "rid", "tpl", "summary", "detail"),
                                  ("时间", "动作", "记录ID", "所属表单", "记录摘要", "变更内容"),
                                  widths=(128, 84, 64, 120, 150, 330), height=14)
        frame.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        self.tree_frame = frame
        self.tree = tree
        tree.bind("<Double-1>", lambda e: self.on_view())
        tree.bind("<Return>", lambda e: self.on_view())
        tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions())

        foot = tk.Frame(card, bg=panel)
        foot.pack(fill="x", padx=16, pady=(0, 12))
        self.pager_label = tk.Label(foot, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.pager_label.pack(side="left")
        self.btn_view = T.button(foot, "查看详情 / 恢复版本", self.on_view, kind="primary", small=True)
        self.btn_view.pack(side="right")
        self.btn_next = T.button(foot, "下一页 ›", lambda: self.go(1), small=True)
        self.btn_next.pack(side="right", padx=(0, 6))
        self.btn_prev = T.button(foot, "‹ 上一页", lambda: self.go(-1), small=True)
        self.btn_prev.pack(side="right", padx=(0, 6))
        self._update_actions()

    def clear_conditions(self):
        self.q_var.set("")
        self.action_var.set("全部动作")
        self.reload(1)

    def _action_code(self):
        disp = self.action_var.get()
        for code, lab in db.LOG_ACTIONS:
            if lab == disp:
                return code
        return ""

    def reload(self, page=None):
        if page is not None:
            self._page = page
        res = db.list_logs(self.q_var.get().strip(), self._action_code(), page=self._page, page_size=PAGE_SIZE)
        self._page = res["page"]
        self.items = res["items"]
        if self.tree is None:
            return
        self.tree.delete(*self.tree.get_children())
        for it in self.items:
            self.tree.insert("", "end", iid=str(it["id"]),
                             values=(T.fmt_time(it.get("created_at")), it.get("action_label") or it.get("action"),
                                     "#%s" % it.get("record_id"), it.get("template_name") or "—",
                                     T.truncate(it.get("summary") or "—", 22), T.truncate(it.get("detail") or "—", 52)))
        self.hint_label.configure(text="共 %d 条改动记录" % res["total"] if res["total"] else "暂无符合条件的改动日志")
        self.pager_label.configure(text="共 %d 条 · 第 %d / %d 页" % (res["total"], res["page"], res["pages"]))
        T.set_enabled(self.btn_prev, res["page"] > 1)
        T.set_enabled(self.btn_next, res["page"] < res["pages"])
        self._update_actions()

    def go(self, delta):
        target = self._page + delta
        if target < 1:
            return
        self._page = target
        self.reload()

    def _selected_id(self):
        try:
            sel = self.tree.selection()
            return int(sel[0]) if sel else None
        except Exception:
            return None

    def _update_actions(self):
        if self.tree is None:
            return
        T.set_enabled(self.btn_view, self._selected_id() is not None)

    def on_view(self):
        lid = self._selected_id()
        if lid is None:
            return None
        return self.open_detail(lid)

    def open_detail(self, log_id):
        self.detail_dialog = LogDetailDialog(self.app, log_id, on_changed=lambda saved: self._on_changed())
        return self.detail_dialog

    def _on_changed(self):
        self.reload()
