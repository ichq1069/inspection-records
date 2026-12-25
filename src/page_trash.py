# -*- coding: utf-8 -*-
"""回收站页"""
import tkinter as tk

import db
import tkutil as T
from record_dialogs import show_record_detail


class TrashPage:
    def __init__(self, app):
        self.app = app
        self.host = app.page_host
        self.state = {"q": "", "page": 1, "pagesize": 20}
        self.items_by_id = {}
        self._after = None
        self._suppress = False
        self._build()
        self.reload()

    def _build(self):
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        hdr = tk.Frame(self.frame, bg=bg)
        hdr.pack(fill="x", pady=(0, 14))
        left = tk.Frame(hdr, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="回收站", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="删除的记录会暂存在这里，可恢复到原表单，也可彻底删除；按住 Ctrl / Shift 可多选，Ctrl+A 全选本页", bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        self.btn_empty = T.button(hdr, "清空回收站", self.on_empty, kind="danger_ghost")
        self.btn_empty.pack(side="right", anchor="n")

        self.card = T.card(self.frame)
        self.card.pack(fill="both", expand=True)
        bar = tk.Frame(self.card, bg=panel)
        bar.pack(fill="x", padx=16, pady=(12, 8))
        self.search_var = tk.StringVar()
        self.search_entry = T.entry(bar, textvariable=self.search_var, width=30)
        self.search_entry.pack(side="left", ipady=5)
        self.search_entry.bind("<Return>", lambda e: self.apply_search())
        self.search_var.trace_add("write", self._on_search_write)
        self.btn_clear = T.button(bar, "清除条件", self.clear_search, kind="ghost")
        self.btn_clear.pack(side="left", padx=(6, 0))
        self.hint = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.hint.pack(side="right")

        self.tree_frame, self.tree = T.make_tree(self.card, ("template", "summary", "deleted", "created"),
                                                 ("所属表单", "内容摘要", "删除时间", "录入时间"),
                                                 widths=(170, 520, 132, 132), height=14, selectmode="extended")
        self.tree_frame.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions())
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Control-a>", self._select_all)
        self.tree.bind("<Control-A>", self._select_all)

        bar2 = tk.Frame(self.card, bg=panel)
        bar2.pack(fill="x", padx=16, pady=(0, 6))
        self.sel_label = tk.Label(bar2, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.sel_label.pack(side="left")
        self.btn_view = T.button(bar2, "查看详情", self.on_view, small=True)
        self.btn_view.pack(side="left", padx=(10, 0))
        self.btn_all = T.button(bar2, "全选本页", self._select_all, small=True)
        self.btn_all.pack(side="left", padx=(6, 0))
        self.btn_restore = T.button(bar2, "恢复选中", self.on_restore, small=True)
        self.btn_restore.pack(side="left", padx=(6, 0))
        self.btn_purge = T.button(bar2, "彻底删除选中", self.on_purge, kind="danger_ghost", small=True)
        self.btn_purge.pack(side="left", padx=(6, 0))

        pg = tk.Frame(self.card, bg=panel)
        pg.pack(fill="x", padx=16, pady=(0, 12))
        self.pager_label = tk.Label(pg, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.pager_label.pack(side="left")
        self.btn_next = T.button(pg, "下一页 ›", self.next_page, small=True)
        self.btn_next.pack(side="right")
        self.btn_prev = T.button(pg, "‹ 上一页", self.prev_page, small=True)
        self.btn_prev.pack(side="right", padx=(0, 6))
        self._update_actions()

    def reload(self):
        res = db.list_trash(q=self.state["q"], page=self.state["page"], page_size=self.state["pagesize"])
        self.state["page"] = res["page"]
        self.items_by_id = {r["id"]: r for r in res["items"]}
        self.tree.delete(*self.tree.get_children())
        for r in res["items"]:
            self.tree.insert("", "end", iid=str(r["id"]),
                             values=(r.get("template_name", ""), T.truncate(r.get("summary") or "（空记录）", 60),
                                     T.fmt_time(r.get("deleted_at")), T.fmt_time(r.get("created_at"))))
        q = self.state["q"].strip()
        if res["total"] == 0:
            self.hint.configure(text=("没有找到匹配的记录" if q else "回收站是空的"))
        else:
            self.hint.configure(text=("找到 %d 条" % res["total"]) if q else ("共 %d 条" % res["total"]))
        self.pager_label.configure(text="共 %d 条已删除记录 · 第 %d / %d 页" % (res["total"], res["page"], res["pages"]))
        T.set_enabled(self.btn_prev, res["page"] > 1)
        T.set_enabled(self.btn_next, res["page"] < res["pages"])
        T.set_enabled(self.btn_clear, bool(q))
        if getattr(self, "btn_all", None) is not None:
            T.set_enabled(self.btn_all, bool(res["items"]))
        total_all = res["total"] if not q else db.list_trash(q="", page=1, page_size=1)["total"]
        T.set_enabled(self.btn_empty, total_all > 0)
        self._update_actions()

    def _on_search_write(self, *args):
        if self._suppress:
            return
        if self._after is not None:
            try:
                self.frame.after_cancel(self._after)
            except Exception:
                pass
        self._after = self.frame.after(350, self.apply_search)

    def apply_search(self):
        self._after = None
        self.state["q"] = self.search_var.get().strip()
        self.state["page"] = 1
        self.reload()

    def clear_search(self):
        self._suppress = True
        self.search_var.set("")
        self._suppress = False
        self.state["q"] = ""
        self.state["page"] = 1
        self.reload()

    def _selected_ids(self):
        try:
            return [int(x) for x in self.tree.selection()]
        except Exception:
            return []

    def _update_actions(self):
        n = len(self._selected_ids()) if self.tree is not None else 0
        self.sel_label.configure(text=("已选 %d 条" % n) if n else "")
        T.set_enabled(self.btn_view, n == 1)
        T.set_enabled(self.btn_restore, n >= 1)
        T.set_enabled(self.btn_purge, n >= 1)

    def _select_all(self, event=None):
        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children)
            try:
                self.tree.focus_set()
            except Exception:
                pass
        self._update_actions()
        return "break"

    def _on_double(self, e):
        try:
            if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.identify_row(e.y):
                self.on_view()
        except Exception:
            pass

    def prev_page(self):
        if self.state["page"] > 1:
            self.state["page"] -= 1
            self.reload()

    def next_page(self):
        self.state["page"] += 1
        self.reload()

    def _after_change(self):
        self.reload()

    def on_view(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            return None
        return show_record_detail(self.app, ids[0], on_changed=self._after_change)

    def on_restore(self):
        ids = self._selected_ids()
        if not ids:
            return 0
        n = db.restore_records(ids)
        T.toast(self.app.root, "已恢复 %d 条记录" % n, "success")
        self.app.refresh_badge()
        self.reload()
        return n

    def on_purge(self):
        ids = self._selected_ids()
        if not ids:
            return 0
        if not T.ask_confirm(self.app.root, "彻底删除", "彻底删除后无法恢复，确定删除选中的 %d 条记录吗？" % len(ids), danger=True):
            return 0
        n = db.purge_records(ids)
        T.toast(self.app.root, "已彻底删除 %d 条记录" % n, "success")
        self.app.refresh_badge()
        self.reload()
        return n

    def on_empty(self):
        total = db.list_trash(q="", page=1, page_size=1)["total"]
        if not total:
            T.toast(self.app.root, "回收站已经是空的", "info")
            return 0
        if not T.ask_confirm(self.app.root, "清空回收站", "确定永久删除回收站中的全部 %d 条记录吗？\n此操作不可恢复。" % total, danger=True):
            return 0
        n = db.empty_trash()
        self._suppress = True
        self.search_var.set("")
        self._suppress = False
        self.state["q"] = ""
        self.state["page"] = 1
        T.toast(self.app.root, "回收站已清空（共 %d 条）" % n, "success")
        self.app.refresh_badge()
        self.reload()
        return n
