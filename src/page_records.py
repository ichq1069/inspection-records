# -*- coding: utf-8 -*-
"""记录管理页：列表、搜索、筛选、排序、分页、批量操作与导出。"""
import json
import tkinter as tk

import db
import json_import
import ops
import quota_stats_ui
import tkutil as T
from record_dialogs import RecordFormDialog, show_record_detail

STATE = {"tid": 0, "q": "", "page": 1, "pagesize": 20, "sort": "created_at", "order": "desc", "filters": {}}


class ColumnDisplayDialog:
    """记录管理 · 列显示设置：勾选要在列表中显示的字段列（按模板分别保存）。"""

    def __init__(self, app, tpl, current_keys=None, on_apply=None):
        self.app = app
        self.tpl = tpl
        self.on_apply = on_apply
        self.closed = False
        self.fields = tpl.get("fields") or []
        cur = [str(k) for k in (current_keys or []) if str(k) != "__check__"]
        self.vars = {}
        for f in self.fields:
            self.vars[f["id"]] = tk.BooleanVar(value=(f["id"] in cur))
        self.created_var = tk.BooleanVar(value=(("created_at" in cur) or not self.fields))
        win = T.make_dialog(app.root, "列显示设置 · %s" % (tpl.get("name") or ""), 480, 590)
        win.minsize(420, 440)
        self.win = win
        panel = T.COLORS["panel"]
        bg = T.COLORS["bg"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=20, pady=12)
        tk.Label(hp, text="记录管理 · 列显示设置", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(hp, text="选择「%s」列表要显示的列" % (tpl.get("name") or ""), bg=panel, fg=T.COLORS["ink"], font=T.f(13, True), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(hp, text="只影响「记录管理」列表显示哪些列，不会删除或改变表单字段；设置按表单分别保存。", bg=panel,
                 fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=420).pack(fill="x", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        self.btn_ok = T.button(fp, "确定应用", self.apply, kind="primary")
        self.btn_ok.pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        fsep.pack(side="bottom", fill="x")
        foot.pack(side="bottom", fill="x")

        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=18, pady=10)
        card = T.card(body)
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=panel)
        inner.pack(fill="both", expand=True, padx=16, pady=10)
        bar = tk.Frame(inner, bg=panel)
        bar.pack(fill="x", pady=(0, 6))
        T.button(bar, "全选", lambda: self._set_all(True), small=True).pack(side="left")
        T.button(bar, "全不选", lambda: self._set_all(False), small=True).pack(side="left", padx=(6, 0))
        T.button(bar, "恢复默认", self._reset_default, kind="ghost", small=True).pack(side="left", padx=(6, 0))
        self.err = tk.Label(inner, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(8), anchor="w")
        self.err.pack(fill="x")
        self.scroll = T.Scrollable(inner, bg=panel)
        self.scroll.pack(fill="both", expand=True, pady=(4, 0))
        lf = self.scroll.inner
        for f in self.fields:
            tk.Checkbutton(lf, text=f.get("label") or f.get("id"), variable=self.vars[f["id"]], bg=panel,
                           activebackground=panel, selectcolor="#ffffff", font=T.f(9), anchor="w",
                           highlightthickness=0, bd=0, cursor="hand2").pack(fill="x", anchor="w", pady=1)
        tk.Frame(lf, bg=T.COLORS["line2"], height=1).pack(fill="x", pady=4)
        tk.Checkbutton(lf, text="录入时间", variable=self.created_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0,
                       cursor="hand2").pack(fill="x", anchor="w", pady=1)
        if not self.fields:
            tk.Label(lf, text="该表单暂无字段，可先勾选「录入时间」。", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(anchor="w", pady=(6, 0))
        try:
            T.ensure_wheel_binding(app.root)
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

    def _default_keys(self):
        fields = self.fields
        keys = [f["id"] for f in fields if f.get("show_in_list")]
        if not keys and fields:
            keys = [f["id"] for f in fields[:min(4, len(fields))]]
        return keys

    def _set_all(self, flag):
        for v in self.vars.values():
            v.set(bool(flag))
        self.created_var.set(bool(flag))
        self._set_err("")

    def _reset_default(self):
        keys = set(self._default_keys())
        for f in self.fields:
            self.vars[f["id"]].set(f["id"] in keys)
        self.created_var.set(True)
        self._set_err("")

    def _set_err(self, text):
        try:
            self.err.configure(text=text)
        except Exception:
            pass

    def apply(self):
        if self.closed:
            return None
        keys = [f["id"] for f in self.fields if self.vars[f["id"]].get()]
        if self.created_var.get():
            keys.append("created_at")
        if not keys:
            self._set_err("请至少勾选一列后再点击「确定应用」")
            return None
        self.closed = True
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass
        if self.on_apply is not None:
            try:
                self.on_apply(keys)
            except Exception:
                pass
        return keys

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


class RecordsPage:
    def __init__(self, app, template_id=None):
        self.app = app
        self.host = app.page_host
        app.refresh_templates()
        self.templates = app.templates
        self.tpl = None
        self.tree = None
        self.records = []
        self.records_by_id = {}
        self.tree_frame = None
        self.filter_visible = False
        self.filter_vars = {}
        self._suppress_search = False
        self._search_after = None
        self._search_var = None
        self.form_dialog = None
        self.column_dialog = None
        self.column_keys = []
        self.show_created_col = True
        self._build(template_id)

    # ------------------------------------------------------------------ build
    def _build(self, template_id):
        app = self.app
        bg = T.COLORS["bg"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        head = tk.Frame(self.frame, bg=bg)
        head.pack(fill="x", pady=(0, 14))
        left = tk.Frame(head, bg=bg)
        left.pack(side="left")
        tk.Label(left, text="记录管理", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="录入、查询和导出检查记录", bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))

        if not self.templates:
            c = T.card(self.frame)
            c.pack(fill="x")
            box = tk.Frame(c, bg=T.COLORS["panel"])
            box.pack(pady=34)
            tk.Label(box, text="还没有表单模板", bg=T.COLORS["panel"], fg=T.COLORS["ink2"], font=T.f(11, True)).pack()
            tk.Label(box, text="先到「表单设计」创建一个表单模板，就可以开始录入检查记录了。", bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9)).pack(pady=(4, 12))
            T.button(box, "去表单设计", lambda: app.show_page("design"), kind="primary").pack()
            return

        via = None
        if template_id is not None:
            via = next((t for t in self.templates if t["id"] == template_id), None)
        if via is None:
            via = next((t for t in self.templates if t["id"] == STATE["tid"]), None) or self.templates[0]
        if via["id"] != STATE["tid"]:
            STATE.update({"tid": via["id"], "q": "", "page": 1, "filters": {}, "sort": "created_at", "order": "desc"})
        self.tpl = via
        self._build_ui()
        self.reload()

    def _build_ui(self):
        app = self.app
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        self.card = T.card(self.frame)
        self.card.pack(fill="both", expand=True)

        # 顶部：模板切换 + 操作
        top = tk.Frame(self.card, bg=panel)
        top.pack(fill="x", padx=16, pady=(12, 8))
        tk.Label(top, text="当前表单", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left")
        self.tpl_var = tk.StringVar(value=self.tpl["name"])
        self.tpl_combo = T.combo(top, values=[t["name"] for t in self.templates], width=26, textvariable=self.tpl_var)
        self.tpl_combo.pack(side="left", padx=(8, 0))
        self.tpl_combo.bind("<<ComboboxSelected>>", self._on_tpl_change)
        T.button(top, "＋ 新增记录", self.on_add, kind="primary").pack(side="right")
        T.button(top, "导出 ▾", self._show_export_menu).pack(side="right", padx=(0, 8))
        T.button(top, "导入", self.on_import).pack(side="right", padx=(0, 8))
        self.btn_json_import = T.button(top, "JSON 导入", self.on_json_import)
        self.btn_json_import.pack(side="right", padx=(0, 8))
        self.btn_quota_stats = T.button(top, "配额统计表", self.on_quota_stats)
        self.btn_quota_stats.pack(side="right", padx=(0, 8))

        # 搜索栏
        bar = tk.Frame(self.card, bg=panel)
        bar.pack(fill="x", padx=16, pady=(2, 8))
        self.search_var = tk.StringVar(value=STATE["q"])
        self.search_entry = T.entry(bar, textvariable=self.search_var, width=30)
        self.search_entry.pack(side="left", ipady=5)
        self.search_entry.bind("<Return>", lambda e: self.apply_search())
        self.search_var.trace_add("write", self._on_search_write)
        self.btn_filter = T.button(bar, "筛选", self.toggle_filter)
        self.btn_filter.pack(side="left", padx=(8, 0))
        self.btn_clear = T.button(bar, "清除条件", self.clear_conditions, kind="ghost")
        self.btn_clear.pack(side="left", padx=(4, 0))
        self.hint_label = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.hint_label.pack(side="right")
        self.btn_columns = T.button(bar, "列显示", self.on_columns, small=True)
        self.btn_columns.pack(side="right", padx=(0, 8))

        # 筛选面板（默认隐藏，pack before tree_frame）
        self.filter_frame = tk.Frame(self.card, bg=T.COLORS["panel2"], highlightbackground=T.COLORS["line2"], highlightthickness=1)
        self._build_filter_controls()

        # 表格（第 1 列为勾选列，可在「列显示」中选择要显示的字段列）
        fields = self.tpl.get("fields") or []
        self.column_keys = self._load_column_keys()
        by_id = {fd["id"]: fd for fd in fields}
        vis = [by_id[k] for k in self.column_keys if k in by_id]
        show_created = ("created_at" in self.column_keys) or not vis
        self.vis_fields = vis
        self.show_created_col = show_created
        self.col_keys = ["__check__"] + [fd["id"] for fd in vis] + (["created_at"] if show_created else [])
        cols = ["c_check"] + ["c_%s" % fd["id"] for fd in vis] + (["created_at"] if show_created else [])
        heads = ["选"] + [fd["label"] for fd in vis] + (["录入时间"] if show_created else [])
        widths = [44]
        for fd in vis:
            t = fd["type"]
            w = {"date": 104, "number": 84, "select": 104, "radio": 100, "checkbox": 150, "textarea": 190}.get(t, 150)
            widths.append(max(w, min(220, 14 * len(fd["label"]) + 44)))
        if show_created:
            widths.append(128)
        try:
            self.btn_columns.configure(text="列显示（%d）" % (len(vis) + (1 if show_created else 0)))
        except Exception:
            pass
        self.tree_frame, self.tree = T.make_tree(self.card, cols, heads, widths=widths, height=12)
        self.tree_frame.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double)
        self.tree.bind("<Button-3>", self._on_tree_right)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Control-a>", self._select_all)
        self.tree.bind("<Control-A>", self._select_all)

        # 选中操作栏
        sel_bar = tk.Frame(self.card, bg=panel)
        sel_bar.pack(fill="x", padx=16, pady=(0, 6))
        self.sel_label = tk.Label(sel_bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.sel_label.pack(side="left")
        self.btn_sel_all = T.button(sel_bar, "全选本页", self._toggle_select_all, small=True)
        self.btn_sel_all.pack(side="left", padx=(10, 0))
        self.btn_sel_clear = T.button(sel_bar, "取消选择", self._clear_selection, small=True)
        self.btn_sel_clear.pack(side="left", padx=(6, 0))
        self.btn_view = T.button(sel_bar, "查看详情", self.on_view, small=True)
        self.btn_view.pack(side="left", padx=(10, 0))
        self.btn_edit = T.button(sel_bar, "编辑", self.on_edit, small=True)
        self.btn_edit.pack(side="left", padx=(6, 0))
        self.btn_dup = T.button(sel_bar, "复制为新记录", self.on_duplicate, small=True)
        self.btn_dup.pack(side="left", padx=(6, 0))
        self.btn_del = T.button(sel_bar, "删除选中", self.on_delete, kind="danger_ghost", small=True)
        self.btn_del.pack(side="left", padx=(6, 0))
        self.btn_sel_export = T.button(sel_bar, "导出选中（Excel）", self.on_export_selected, small=True)
        self.btn_sel_export.pack(side="left", padx=(6, 0))

        # 分页栏
        pg = tk.Frame(self.card, bg=panel)
        pg.pack(fill="x", padx=16, pady=(0, 12))
        self.pager_label = tk.Label(pg, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.pager_label.pack(side="left")
        self.btn_next = T.button(pg, "下一页 ›", self.next_page, small=True)
        self.btn_next.pack(side="right")
        self.btn_prev = T.button(pg, "‹ 上一页", self.prev_page, small=True)
        self.btn_prev.pack(side="right", padx=(0, 6))
        self.pagesize_var = tk.StringVar(value=str(STATE["pagesize"]))
        self.pagesize_combo = T.combo(pg, values=["20", "50", "100"], width=4, textvariable=self.pagesize_var)
        self.pagesize_combo.pack(side="right", padx=(0, 4))
        self.pagesize_combo.bind("<<ComboboxSelected>>", self._on_pagesize)
        tk.Label(pg, text="条/页", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="right", padx=(0, 8))
        self._update_actions()

    def _build_filter_controls(self):
        for w in self.filter_frame.winfo_children():
            w.destroy()
        self.filter_vars = {}
        panel2 = T.COLORS["panel2"]
        fields = self.tpl.get("fields") or []
        date_f = next((fd for fd in fields if fd["type"] == "date"), None)
        choice_fs = [fd for fd in fields if fd["type"] in ("select", "radio")][:8]
        cells = []
        if date_f:
            for suffix, cap in (("__from", "起"), ("__to", "止")):
                key = date_f["id"] + suffix
                var = tk.StringVar(value=STATE["filters"].get(key, ""))
                self.filter_vars[key] = var
                cell = tk.Frame(self.filter_frame, bg=panel2)
                tk.Label(cell, text="%s（%s）" % (date_f["label"], cap), bg=panel2, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(anchor="w")
                fr_d, e = T.date_input(cell, var, bg=panel2, entry_width=10)
                fr_d.pack(anchor="w", pady=(3, 0))
                cells.append(cell)
        for fd in choice_fs:
            key = fd["id"]
            cur = STATE["filters"].get(key, "") or "全部"
            var = tk.StringVar(value=cur)
            self.filter_vars[key] = var
            cell = tk.Frame(self.filter_frame, bg=panel2)
            tk.Label(cell, text=fd["label"], bg=panel2, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(anchor="w")
            cb = T.combo(cell, values=["全部"] + list(fd.get("options") or []), width=14, textvariable=var)
            cb.pack(anchor="w", pady=(3, 0))
            cells.append(cell)
        per_row = 4
        for i, cell in enumerate(cells):
            cell.grid(row=i // per_row, column=i % per_row, sticky="w", padx=(0, 16), pady=6)
        foot = tk.Frame(self.filter_frame, bg=panel2)
        foot.grid(row=(len(cells) + per_row - 1) // per_row if cells else 0, column=0, columnspan=per_row, sticky="w", padx=0, pady=(2, 8))
        if not cells:
            tk.Label(foot, text="该表单没有可用于筛选的日期 / 单选字段，可以使用上方的关键词搜索。", bg=panel2, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left")
        else:
            T.button(foot, "应用筛选", self.apply_filters, kind="primary", small=True).pack(side="left")
            T.button(foot, "重置筛选", self.reset_filters, small=True).pack(side="left", padx=(6, 0))
        # 让筛选网格有一点内边距：在 frame 配置列权重并给每个 cell 加左侧留白
        for i in range(per_row):
            self.filter_frame.columnconfigure(i, weight=1 if i < max(1, len(cells)) else 0)

    # ------------------------------------------------------------------ data
    def _read_filters(self):
        out = {}
        for key, var in self.filter_vars.items():
            v = (var.get() or "").strip()
            if key.endswith("__from") or key.endswith("__to"):
                v = T.normalize_date_text(v)
                if v:
                    out[key] = v
            else:
                if v and v != "全部":
                    out[key] = v
        return out

    def reload(self):
        if self.tpl is None or self.tree is None:
            return
        res = db.query_records(self.tpl["id"], q=STATE["q"], filters=STATE["filters"], page=STATE["page"],
                               page_size=STATE["pagesize"], sort=STATE["sort"], order=STATE["order"])
        STATE["page"] = res["page"]
        self.records = res["items"]
        self.records_by_id = {r["id"]: r for r in res["items"]}
        self.tree.delete(*self.tree.get_children())
        show_created = getattr(self, "show_created_col", True)
        for r in res["items"]:
            data = r.get("data") or {}
            vals = ["☐"] + [T.truncate(T.plain_value(fd, data.get(fd["id"])), 36) for fd in self.vis_fields]
            if show_created:
                vals.append(T.fmt_time(r.get("created_at")))
            self.tree.insert("", "end", iid=str(r["id"]), values=vals)
        for i, col in enumerate(self.tree["columns"]):
            if i == 0:
                self.tree.column(col, anchor="center")
                continue
            key = self.col_keys[i] if i < len(self.col_keys) else ""
            fd = next((f for f in self.vis_fields if f["id"] == key), None)
            is_num = fd is not None and fd["type"] == "number"
            self.tree.column(col, anchor="e" if is_num else "w")
        self._update_headings()
        cond = bool(STATE["q"].strip()) or any(str(v).strip() for v in STATE["filters"].values())
        if res["total"] == 0:
            self.hint_label.configure(text=("没有符合条件的记录" if cond else "该表单还没有记录"))
        else:
            self.hint_label.configure(text=("筛选出 %d 条记录" % res["total"]) if cond else ("共 %d 条记录" % res["total"]))
        nf = len([v for v in STATE["filters"].values() if str(v).strip()])
        self.btn_filter.configure(text=("筛选（%d）" % nf) if nf else "筛选")
        T.set_enabled(self.btn_clear, cond)
        self.pager_label.configure(text="共 %d 条记录 · 第 %d / %d 页" % (res["total"], res["page"], res["pages"]))
        T.set_enabled(self.btn_prev, res["page"] > 1)
        T.set_enabled(self.btn_next, res["page"] < res["pages"])
        self._update_actions()

    def _update_headings(self):
        if self.tree is None:
            return
        for i, col in enumerate(self.tree["columns"]):
            key = self.col_keys[i] if i < len(self.col_keys) else ""
            if key == "__check__":
                self.tree.heading(col, text="选")
                continue
            text = self.tree.heading(col, "text")
            base = text.replace(" ▲", "").replace(" ▼", "")
            if STATE["sort"] == key:
                base = base + (" ▲" if STATE["order"] == "asc" else " ▼")
            self.tree.heading(col, text=base)

    def _selected_ids(self):
        try:
            return [int(x) for x in self.tree.selection()]
        except Exception:
            return []

    def _on_tree_select(self, e=None):
        self._refresh_check_marks()
        self._update_actions()

    def _refresh_check_marks(self):
        if self.tree is None:
            return
        try:
            sel = set(self.tree.selection())
            for iid in self.tree.get_children():
                vals = list(self.tree.item(iid, "values"))
                if not vals:
                    continue
                mark = "☑" if iid in sel else "☐"
                if str(vals[0]) != mark:
                    vals[0] = mark
                    self.tree.item(iid, values=vals)
        except Exception:
            pass

    def _toggle_check(self, iid):
        if self.tree is None or not iid:
            return
        try:
            if iid in self.tree.selection():
                self.tree.selection_remove(iid)
            else:
                self.tree.selection_add(iid)
                self.tree.focus(iid)
        except Exception:
            pass
        self._refresh_check_marks()
        self._update_actions()

    def _toggle_select_all(self, event=None):
        if self.tree is None:
            return "break" if event is not None else None
        try:
            kids = list(self.tree.get_children())
            if not kids:
                self._update_actions()
                return "break" if event is not None else None
            sel = set(self.tree.selection())
            if all(k in sel for k in kids):
                self.tree.selection_remove(*kids)
            else:
                self.tree.selection_set(kids)
        except Exception:
            pass
        self._refresh_check_marks()
        self._update_actions()
        return "break" if event is not None else None

    def _clear_selection(self, event=None):
        if self.tree is not None:
            try:
                sel = self.tree.selection()
                if sel:
                    self.tree.selection_remove(*sel)
            except Exception:
                pass
        self._refresh_check_marks()
        self._update_actions()
        return "break" if event is not None else None

    def _column_default_keys(self):
        fields = self.tpl.get("fields") or []
        keys = [fd["id"] for fd in fields if fd.get("show_in_list")]
        if not keys and fields:
            keys = [fd["id"] for fd in fields[:min(4, len(fields))]]
        keys.append("created_at")
        return keys

    def _load_column_keys(self):
        fields = self.tpl.get("fields") or []
        valid = [fd["id"] for fd in fields] + ["created_at"]
        keys = None
        try:
            raw = db.get_meta("records_columns")
            if raw:
                pref = json.loads(raw)
                if isinstance(pref, dict):
                    val = pref.get(str(self.tpl["id"]))
                    if isinstance(val, list):
                        keys = [str(k) for k in val if str(k) in valid]
        except Exception:
            keys = None
        if not keys:
            keys = self._column_default_keys()
        ordered = []
        for fd in fields:
            if fd["id"] in keys and fd["id"] not in ordered:
                ordered.append(fd["id"])
        if "created_at" in keys:
            ordered.append("created_at")
        if not ordered:
            ordered = ["created_at"]
        return ordered

    def on_columns(self):
        """选择当前表单在记录列表中显示哪些列。"""
        self.column_dialog = ColumnDisplayDialog(
            self.app, self.tpl, [k for k in self.col_keys if k != "__check__"],
            on_apply=self._save_column_pref)
        return self.column_dialog

    def _save_column_pref(self, keys):
        pref = {}
        try:
            raw = db.get_meta("records_columns")
            if raw:
                pref = json.loads(raw)
        except Exception:
            pref = {}
        if not isinstance(pref, dict):
            pref = {}
        pref[str(self.tpl["id"])] = list(keys)
        try:
            db.set_meta("records_columns", json.dumps(pref, ensure_ascii=False))
        except Exception:
            pass
        self.app.show_page("records", template_id=self.tpl["id"], _force=True)

    def _update_actions(self):
        n = len(self._selected_ids()) if self.tree is not None else 0
        if n:
            self.sel_label.configure(text="已选 %d 条" % n, fg=T.COLORS["primary"])
        else:
            self.sel_label.configure(text="点击「选」列或按住 Ctrl / Shift 可多选", fg=T.COLORS["ink3"])
        T.set_enabled(self.btn_sel_clear, n >= 1)
        try:
            T.set_enabled(self.btn_sel_all, self.tree is not None and len(self.tree.get_children()) > 0)
        except Exception:
            pass
        T.set_enabled(self.btn_view, n == 1)
        T.set_enabled(self.btn_edit, n == 1)
        T.set_enabled(self.btn_dup, n == 1)
        T.set_enabled(self.btn_del, n >= 1)
        T.set_enabled(self.btn_sel_export, n >= 1)

    # ------------------------------------------------------------------ 搜索/筛选
    def _on_search_write(self, *args):
        if self._suppress_search:
            return
        if self._search_after is not None:
            try:
                self.frame.after_cancel(self._search_after)
            except Exception:
                pass
        self._search_after = self.frame.after(350, self.apply_search)

    def apply_search(self):
        self._search_after = None
        STATE["q"] = self.search_var.get().strip()
        STATE["filters"] = self._read_filters()
        STATE["page"] = 1
        self.reload()

    def apply_filters(self):
        self.apply_search()

    def reset_filters(self):
        for key, var in self.filter_vars.items():
            var.set("" if (key.endswith("__from") or key.endswith("__to")) else "全部")
        self.apply_filters()

    def clear_conditions(self):
        self._suppress_search = True
        self.search_var.set("")
        self._suppress_search = False
        for key, var in self.filter_vars.items():
            var.set("" if (key.endswith("__from") or key.endswith("__to")) else "全部")
        STATE["q"] = ""
        STATE["filters"] = {}
        STATE["page"] = 1
        self.reload()

    def toggle_filter(self):
        self.filter_visible = not self.filter_visible
        if self.filter_visible:
            self.filter_frame.pack(fill="x", padx=16, pady=(0, 4), before=self.tree_frame)
            try:
                self.filter_frame.pack_configure(padx=6)
            except Exception:
                pass
        else:
            self.filter_frame.pack_forget()

    # ------------------------------------------------------------------ 表格事件
    def _on_tree_click(self, e):
        try:
            region = self.tree.identify_region(e.x, e.y)
            col = self.tree.identify_column(e.x)
        except Exception:
            return
        if region == "cell" and col == "#1":
            iid = self.tree.identify_row(e.y)
            if iid:
                self._toggle_check(iid)
                return "break"
        if region != "heading":
            return
        try:
            idx = int(str(col).replace("#", "")) - 1
        except Exception:
            return
        if idx < 0 or idx >= len(self.col_keys):
            return
        key = self.col_keys[idx]
        if key == "__check__":
            self._toggle_select_all()
            return "break"
        self.sort_by(key)
        return "break"

    def sort_by(self, key):
        if key == "__check__":
            return
        if STATE["sort"] == key:
            STATE["order"] = "asc" if STATE["order"] == "desc" else "desc"
        else:
            STATE["sort"] = key
            order = "asc"
            if key in ("created_at", "updated_at"):
                order = "desc"
            else:
                fd = next((x for x in self.vis_fields if x["id"] == key), None)
                if fd and fd["type"] == "date":
                    order = "desc"
            STATE["order"] = order
        STATE["page"] = 1
        self.reload()

    def _on_tree_double(self, e):
        try:
            if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.identify_row(e.y):
                if self.tree.identify_column(e.x) == "#1":
                    return
                self.on_view()
        except Exception:
            pass

    def _on_tree_right(self, e):
        iid = self.tree.identify_row(e.y)
        if iid:
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self._update_actions()
        menu = tk.Menu(self.app.root, tearoff=0)
        menu.add_command(label="查看详情", command=self.on_view)
        menu.add_command(label="编辑", command=self.on_edit)
        menu.add_command(label="复制为新记录", command=self.on_duplicate)
        menu.add_separator()
        menu.add_command(label="删除（移入回收站）", command=self.on_delete)
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass

    def _select_all(self, event=None):
        self.tree.selection_set(self.tree.get_children())
        self._refresh_check_marks()
        self._update_actions()
        return "break"

    def _on_pagesize(self, e=None):
        try:
            STATE["pagesize"] = int(self.pagesize_var.get())
        except Exception:
            STATE["pagesize"] = 20
        STATE["page"] = 1
        self.reload()

    def prev_page(self):
        if STATE["page"] > 1:
            STATE["page"] -= 1
            self.reload()

    def next_page(self):
        STATE["page"] += 1
        self.reload()

    def _on_tpl_change(self, e=None):
        name = self.tpl_var.get()
        tpl = next((t for t in self.templates if t["name"] == name), None)
        if not tpl or tpl["id"] == self.tpl["id"]:
            return
        self.app.show_page("records", template_id=tpl["id"], _force=True)

    # ------------------------------------------------------------------ 操作
    def on_add(self):
        self.form_dialog = RecordFormDialog(self.app, self.tpl, mode="new", on_saved=lambda rec: self.reload())
        return self.form_dialog

    def on_view(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            return None
        return show_record_detail(self.app, ids[0], on_changed=self.reload)

    def on_edit(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            return None
        try:
            rec = db.get_record(ids[0])
        except ValueError as e:
            T.show_error(self.app.root, "无法编辑", str(e))
            return None
        self.form_dialog = RecordFormDialog(self.app, self.tpl, mode="edit", record=rec, on_saved=lambda saved: self.reload())
        return self.form_dialog

    def on_duplicate(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            return None
        try:
            rec = db.get_record(ids[0])
        except ValueError as e:
            T.show_error(self.app.root, "无法复制", str(e))
            return None
        self.form_dialog = RecordFormDialog(self.app, self.tpl, mode="new", source=rec, on_saved=lambda saved: self.reload())
        return self.form_dialog

    def on_delete(self):
        ids = self._selected_ids()
        if not ids:
            return False
        if len(ids) == 1:
            msg = "确定将这条记录移入回收站吗？\n移入后仍可在「回收站」中恢复。"
        else:
            msg = "确定将选中的 %d 条记录移入回收站吗？\n移入后仍可在「回收站」中恢复。" % len(ids)
        if not T.ask_confirm(self.app.root, "删除记录", msg, danger=True):
            return False
        n = db.soft_delete_records(ids)
        T.toast(self.app.root, "已将 %d 条记录移入回收站" % n, "success")
        self.app.refresh_badge()
        self.reload()
        return True

    def on_export_selected(self):
        ids = self._selected_ids()
        if not ids:
            return None
        return ops.export_template_records(self.app, self.tpl["id"], fmt="xlsx", scope="selected", ids=ids)

    def export_current(self, fmt="xlsx"):
        return ops.export_template_records(self.app, self.tpl["id"], fmt=fmt, scope="filtered", q=STATE["q"],
                                           filters=STATE["filters"], sort=STATE["sort"], order=STATE["order"])

    def export_all(self):
        return ops.export_template_records(self.app, self.tpl["id"], fmt="xlsx", scope="all")

    def export_all_templates(self):
        return ops.export_all_templates(self.app)

    def on_quota_stats(self):
        if self.tpl is None:
            return None
        self.quota_stats_window = quota_stats_ui.open_quota_stats_dialog(self.app, self.tpl["id"])
        return self.quota_stats_window

    def on_import(self):
        return self.app.show_page("io", template_id=self.tpl["id"], focus_import=True)

    def on_json_import(self):
        """直接粘贴/选择 JSON 数据，解析预览后提交导入。"""
        def _done(tpl, res):
            self.app.refresh_templates()
            self.app.show_page("records", template_id=tpl["id"], _force=True)
        self.json_import_dialog = json_import.JsonDataImportDialog(self.app, on_done=_done)
        return self.json_import_dialog

    def _show_export_menu(self):
        menu = tk.Menu(self.app.root, tearoff=0)
        menu.add_command(label="导出当前列表（Excel）", command=lambda: self.export_current("xlsx"))
        menu.add_command(label="导出当前列表（CSV）", command=lambda: self.export_current("csv"))
        menu.add_separator()
        menu.add_command(label="导出该表单全部记录（Excel）", command=self.export_all)
        menu.add_command(label="导出全部表单（Excel 多工作表）", command=self.export_all_templates)
        menu.add_separator()
        menu.add_command(label="配额统计表（按原顺序导出 Excel）", command=self.on_quota_stats)
        try:
            x = self.tpl_combo.winfo_rootx() if False else self.card.winfo_rootx() + self.card.winfo_width() - 140
            y = self.card.winfo_rooty() + 46
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
