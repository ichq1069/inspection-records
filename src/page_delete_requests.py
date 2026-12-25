# -*- coding: utf-8 -*-
"""删除确认页：管理员确认或拒绝局域网用户提交的软删除申请。"""
import tkinter as tk

import db
import tkutil as T
from record_dialogs import show_record_detail


class DeleteRequestsPage:
    def __init__(self, app):
        self.app = app
        self.host = app.page_host
        self.items = []
        self.items_by_id = {}
        self.tree = None
        self.q_var = tk.StringVar()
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
        tk.Label(left, text="删除确认", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="局域网用户申请删除的记录会先进入这里（软删除）；管理员确认后才彻底删除，拒绝则恢复原记录",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        card = T.card(self.frame)
        card.pack(fill="both", expand=True)
        bar = tk.Frame(card, bg=panel)
        bar.pack(fill="x", padx=16, pady=(12, 8))
        self.search_entry = T.entry(bar, textvariable=self.q_var, width=26)
        self.search_entry.pack(side="left", ipady=5)
        self.search_entry.bind("<Return>", lambda e: self.reload())
        T.button(bar, "搜索", self.reload, small=True).pack(side="left", padx=(6, 0))
        T.button(bar, "清除", self.clear_search, kind="ghost", small=True).pack(side="left", padx=(4, 0))
        self.hint_label = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.hint_label.pack(side="right")
        act = tk.Frame(card, bg=panel)
        act.pack(fill="x", padx=16, pady=(0, 8))
        self.sel_label = tk.Label(act, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.sel_label.pack(side="left")
        self.btn_confirm = T.button(act, "确认彻底删除", self.on_confirm, kind="danger_ghost", small=True)
        self.btn_confirm.pack(side="right")
        self.btn_reject = T.button(act, "拒绝并恢复", self.on_reject, kind="primary", small=True)
        self.btn_reject.pack(side="right", padx=(0, 6))
        self.btn_view = T.button(act, "查看详情", self.on_view, small=True)
        self.btn_view.pack(side="right", padx=(0, 6))
        T.button(act, "全选", self.select_all, small=True).pack(side="left", padx=(10, 0))
        frame, tree = T.make_tree(card, ("id", "owner", "tpl", "summary", "time"),
                                  ("记录ID", "申请人", "所属表单", "记录摘要", "申请删除时间"),
                                  widths=(80, 110, 160, 430, 140), height=14)
        frame.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self.tree_frame = frame
        self.tree = tree
        tree.bind("<Double-1>", lambda e: self.on_view())
        tree.bind("<Return>", lambda e: self.on_view())
        tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions())
        tree.bind("<Control-a>", lambda e: self.select_all())
        tree.bind("<Control-A>", lambda e: self.select_all())
        self._update_actions()

    def clear_search(self):
        self.q_var.set("")
        self.reload()

    def reload(self):
        res = db.list_delete_requests(self.q_var.get().strip())
        self.items = res.get("items") or []
        self.items_by_id = {r["id"]: r for r in self.items}
        if self.tree is None:
            return
        self.tree.delete(*self.tree.get_children())
        for r in self.items:
            self.tree.insert("", "end", iid=str(r["id"]), values=(
                "#%d" % r["id"], r.get("owner_name") or "—", r.get("template_name") or "",
                T.truncate(r.get("summary") or "（空记录）", 68), T.fmt_time(r.get("deleted_at"))))
        total = db.delete_pending_count()
        self.hint_label.configure(text=("共 %d 条待确认删除" % total) if total else "暂无待确认删除申请")
        self._update_actions()

    def _selected_ids(self):
        try:
            return [int(x) for x in self.tree.selection()]
        except Exception:
            return []

    def _update_actions(self):
        if self.tree is None:
            return
        n = len(self._selected_ids())
        self.sel_label.configure(text=("已选 %d 条" % n) if n else "")
        T.set_enabled(self.btn_confirm, n >= 1)
        T.set_enabled(self.btn_reject, n >= 1)
        T.set_enabled(self.btn_view, n == 1)

    def select_all(self, event=None):
        if self.tree is not None:
            self.tree.selection_set(self.tree.get_children())
            self._update_actions()
        return "break" if event is not None else None

    def on_view(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            return None
        return show_record_detail(self.app, ids[0], on_changed=self._after_change)

    def _after_change(self):
        self.app.refresh_badge()
        self.reload()

    def on_reject(self):
        ids = self._selected_ids()
        if not ids:
            return 0
        msg = ("确定拒绝这条删除申请并恢复记录吗？\n恢复后记录会回到原表单，手机端用户可继续查看。" if len(ids) == 1
               else "确定拒绝选中的 %d 条删除申请并恢复记录吗？" % len(ids))
        if not T.ask_confirm(self.app.root, "拒绝删除并恢复", msg):
            return 0
        n = db.restore_records(ids)
        T.toast(self.app.root, "已拒绝删除并恢复 %d 条记录" % n, "success")
        self.app.refresh_badge()
        self.reload()
        return n

    def on_confirm(self):
        ids = self._selected_ids()
        if not ids:
            return 0
        msg = ("确定确认删除这条记录吗？\n彻底删除后无法恢复。" if len(ids) == 1
               else "确定确认彻底删除选中的 %d 条记录吗？\n彻底删除后无法恢复。" % len(ids))
        if not T.ask_confirm(self.app.root, "确认彻底删除", msg, danger=True):
            return 0
        n = db.purge_records(ids)
        T.toast(self.app.root, "已确认删除 %d 条记录" % n, "success")
        self.app.refresh_badge()
        self.reload()
        return n
