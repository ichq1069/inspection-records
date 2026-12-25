# -*- coding: utf-8 -*-
"""待确认入库页面：管理员查看游客提交的记录，批量确认或拒绝。"""
import tkinter as tk
from tkinter import simpledialog

import db
import fill_store
import tkutil as T
from record_dialogs import show_record_detail


class PendingPage:
    def __init__(self, app):
        self.app = app
        self.host = app.page_host
        self.items = []
        self.items_by_id = {}
        self.tree = None
        self.q_var = tk.StringVar()
        self._page = 1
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
        tk.Label(left, text="待确认入库", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="游客无需密码提交的记录会先进入这里，管理员确认后才计入正式记录（参与统计与导出）",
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
        self.btn_confirm = T.button(act, "批量确认入库", self.on_confirm, kind="primary", small=True)
        self.btn_confirm.pack(side="right")
        self.btn_reject = T.button(act, "拒绝（移入回收站）", self.on_reject, kind="danger_ghost", small=True)
        self.btn_reject.pack(side="right", padx=(0, 6))
        self.btn_view = T.button(act, "查看详情", self.on_view, small=True)
        self.btn_view.pack(side="right", padx=(0, 6))
        T.button(act, "全选", self.select_all, small=True).pack(side="left", padx=(10, 0))

        frame, tree = T.make_tree(card, ("id", "tpl", "summary", "time"),
                                  ("记录ID", "所属表单", "记录摘要", "提交时间"),
                                  widths=(80, 160, 470, 140), height=14)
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
        res = db.list_pending(self.q_var.get().strip(), page=self._page, page_size=200)
        self._page = res["page"]
        self.items = res["items"]
        self.items_by_id = {r["id"]: r for r in self.items}
        if self.tree is None:
            return
        self.tree.delete(*self.tree.get_children())
        for r in self.items:
            self.tree.insert("", "end", iid=str(r["id"]),
                             values=("#%d" % r["id"], r["template_name"], T.truncate(r.get("summary") or "（空记录）", 70),
                                     T.fmt_time(r.get("created_at"))))
        total = db.pending_count()
        self.hint_label.configure(text=("共 %d 条待确认" % total) if total else "暂无待确认的游客提交")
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

    def select_all(self):
        if self.tree is None:
            return
        self.tree.selection_set(self.tree.get_children())
        self._update_actions()

    def on_confirm(self):
        ids = self._selected_ids()
        if not ids:
            T.show_warning(self.app.root, "提示", "请先在列表中选择要确认入库的记录。")
            return 0
        if len(ids) == 1:
            msg = "确定将记录 #%d 确认入库吗？\n确认后该记录将计入正式记录，可参与查询、统计和导出。" % ids[0]
        else:
            msg = "确定将选中的 %d 条游客记录批量确认入库吗？\n确认后这些记录将计入正式记录，可参与查询、统计和导出。" % len(ids)
        if not T.ask_confirm(self.app.root, "确认入库", msg):
            return 0
        n = db.confirm_pending(ids)
        T.toast(self.app.root, "已确认入库 %d 条记录" % n, "success")
        self.app.refresh_badge()
        self.reload()
        return n

    def on_reject(self):
        ids = self._selected_ids()
        if not ids:
            T.show_warning(self.app.root, "提示", "请先在列表中选择要拒绝的记录。")
            return 0
        fill_ids = []
        for rid in ids:
            try:
                if fill_store.find_submission_by_record(rid) is not None:
                    fill_ids.append(rid)
            except Exception:
                pass
        reason = ""
        if fill_ids:
            reason = simpledialog.askstring(
                "退回给队员",
                "选中的 %d 条队员记录会退回给提交的队员（并移入回收站）。\n请填写退回原因（会显示在队员端，方便其修改后重新提交）：" % len(fill_ids),
                parent=self.app.root, initialvalue="请核对并修改后重新提交")
            if reason is None:
                return 0
            reason = str(reason).strip()[:200] or "管理员未通过，请核对后修改并重新提交"
            if len(ids) == len(fill_ids):
                msg = "确定拒绝并退回选中的 %d 条队员记录吗？\n\n退回原因：%s\n\n记录会移入回收站；队员端下次同步时会在「待同步」看到退回记录和原因，修改后可重新提交。" % (len(fill_ids), reason)
            else:
                msg = "确定拒绝选中的 %d 条记录吗？\n其中 %d 条队员记录会退回给队员（原因：%s），其余移入回收站。" % (len(ids), len(fill_ids), reason)
            if not T.ask_confirm(self.app.root, "拒绝并退回队员", msg, danger=True):
                return 0
        else:
            msg = ("确定拒绝这条游客提交并移入回收站吗？\n移入后仍可在「回收站」中查看或恢复。" if len(ids) == 1
                   else "确定拒绝选中的 %d 条游客提交并移入回收站吗？\n移入后仍可在「回收站」中查看或恢复。" % len(ids))
            if not T.ask_confirm(self.app.root, "拒绝游客提交", msg, danger=True):
                return 0
        n = db.soft_delete_records(ids)
        returned = 0
        for rid in fill_ids:
            try:
                if fill_store.return_pending_record(rid, reason):
                    returned += 1
            except Exception:
                pass
        if returned:
            T.toast(self.app.root, "已拒绝 %d 条（其中 %d 条已退回给队员并附原因）" % (n, returned), "success")
        else:
            T.toast(self.app.root, "已拒绝 %d 条记录（移入回收站）" % n, "success")
        self.app.refresh_badge()
        self.reload()
        return n

    def on_view(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            return None
        return show_record_detail(self.app, ids[0], on_changed=self._on_changed)

    def _on_changed(self):
        self.app.refresh_badge()
        self.reload()
