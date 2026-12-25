# -*- coding: utf-8 -*-
"""归档页：删除表单模板时自动保留的原始模板与记录，可查看、搜索、导出或彻底删除。"""
import csv
import io
import os
import tkinter as tk

import db
import excel_io
import ops
import tkutil as T
from attachments_ui import AttachmentPicker


class ArchivePage:
    def __init__(self, app):
        self.app = app
        self.host = app.page_host
        self.arcs = []
        self.arc_var = tk.StringVar()
        self.combo = None
        self.tree = None
        self.items = []
        self.current_arc = None
        self.search_var = None
        self.detail_dialog = None
        self._build()

    def _build(self):
        app = self.app
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        head = tk.Frame(self.frame, bg=bg)
        head.pack(fill="x", pady=(0, 14))
        tk.Label(head, text="归档", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(head, text="删除表单模板时，该模板下的原始记录会自动移入这里保存，避免直接永久删除", bg=bg,
                 fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        self.arcs = db.list_archive_templates()
        if not self.arcs:
            card = T.card(self.frame)
            card.pack(fill="x")
            box = tk.Frame(card, bg=panel)
            box.pack(pady=34)
            tk.Label(box, text="暂无归档", bg=panel, fg=T.COLORS["ink2"], font=T.f(11, True)).pack()
            tk.Label(box, text="当你在「表单设计」删除含有记录的表单模板时，这些记录会自动归档到这里。", bg=panel,
                     fg=T.COLORS["ink3"], font=T.f(9)).pack(pady=(4, 0))
            return
        card = T.card(self.frame)
        card.pack(fill="both", expand=True)
        top = tk.Frame(card, bg=panel)
        top.pack(fill="x", padx=16, pady=(12, 6))
        tk.Label(top, text="归档模板", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left")
        self._display = []
        for a in self.arcs:
            self._display.append("%s（%d 条 · %s）" % (a["name"], a["record_count"], T.fmt_time(a.get("archived_at"))))
        self.combo = T.combo(top, values=self._display, width=44, textvariable=self.arc_var)
        self.combo.pack(side="left", padx=(8, 10))
        self.combo.bind("<<ComboboxSelected>>", self._on_select)
        T.button(top, "彻底删除此归档", self.on_delete, kind="danger_ghost", small=True).pack(side="right")
        T.button(top, "导出归档（Excel）", self.on_export, kind="primary", small=True).pack(side="right", padx=(0, 8))

        bar = tk.Frame(card, bg=panel)
        bar.pack(fill="x", padx=16, pady=(2, 4))
        tk.Label(bar, text="搜索归档记录", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left")
        self.search_var = tk.StringVar()
        self.search_entry = T.entry(bar, textvariable=self.search_var, width=28)
        self.search_entry.pack(side="left", padx=(8, 6), ipady=4)
        self.search_entry.bind("<Return>", lambda e: self.apply_search())
        T.button(bar, "搜索", self.apply_search, small=True).pack(side="left")
        T.button(bar, "清除", self.clear_search, kind="ghost", small=True).pack(side="left", padx=(6, 0))
        self.info_label = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.info_label.pack(side="right")

        self.tree_host = tk.Frame(card, bg=panel)
        self.tree_host.pack(fill="both", expand=True, padx=16, pady=(2, 6))
        foot = tk.Frame(card, bg=panel)
        foot.pack(fill="x", padx=16, pady=(0, 10))
        tk.Label(foot, text="双击记录可查看完整内容；归档记录为只读保存，不会出现在「记录管理」和统计中。", bg=panel,
                 fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")
        self.arc_var.set(self._display[0])
        self._load_arc(self.arcs[0]["id"])

    def _on_select(self, e=None):
        idx = 0
        try:
            idx = self._display.index(self.arc_var.get())
        except Exception:
            idx = 0
        if 0 <= idx < len(self.arcs):
            self._load_arc(self.arcs[idx]["id"])

    def _load_arc(self, aid):
        try:
            arc = db.get_archive_template(aid)
        except ValueError:
            self.app.show_page("archive", _force=True)
            return
        self.current_arc = arc
        self._rebuild_tree(arc)

    def _display_fields(self, fields):
        vis = [f for f in fields if f.get("show_in_list")]
        if not vis and fields:
            vis = fields[:min(4, len(fields))]
        return vis[:8]

    def _rebuild_tree(self, arc):
        for ch in self.tree_host.winfo_children():
            ch.destroy()
        fields = arc.get("fields") or []
        vis = self._display_fields(fields)
        self._vis_fields = vis
        cols = ["c_%s" % f["id"] for f in vis] + ["orig_id", "c_status", "c_created", "c_archived"]
        heads = [f["label"] for f in vis] + ["原记录ID", "状态", "录入时间", "归档时间"]
        widths = []
        for f in vis:
            t = f.get("type")
            w = {"date": 104, "number": 84, "select": 104, "radio": 100, "checkbox": 150, "textarea": 180, "image": 160, "file": 160}.get(t, 140)
            widths.append(max(w, min(200, 14 * len(f.get("label") or "") + 44)))
        widths += [90, 74, 128, 128]
        self.tree_host, self.tree = T.make_tree(self.tree_host, cols, heads, widths=widths, height=13)
        self.tree_host.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", self._on_double)
        q = self.search_var.get().strip() if self.search_var is not None else ""
        try:
            self.items = db.list_archive_records(arc["id"], q)
        except Exception:
            self.items = []
        self.tree.delete(*self.tree.get_children())
        for rec in self.items:
            data = rec.get("data") or {}
            vals = [T.truncate(T.plain_value(f, data.get(f["id"])), 36) for f in vis]
            status = "待确认" if int(rec.get("pending") or 0) else ("回收站" if rec.get("deleted_at") else "正式")
            vals += ["#%s" % (rec.get("original_record_id") or rec.get("id") or ""), status,
                     T.fmt_time(rec.get("created_at")), T.fmt_time(rec.get("archived_at"))]
            self.tree.insert("", "end", iid=str(rec["id"]), values=vals)
        extra = []
        if arc.get("description"):
            extra.append("原说明：%s" % T.truncate(arc["description"], 30))
        self.info_label.configure(text="原模板归档于 %s · 当前显示 %d 条 · 原模板ID %s" % (
            T.fmt_time(arc.get("archived_at")), len(self.items), arc.get("original_template_id") or "-"))

    def apply_search(self):
        if self.current_arc is not None:
            self._rebuild_tree(self.current_arc)

    def clear_search(self):
        try:
            self.search_var.set("")
        except Exception:
            pass
        self.apply_search()

    def _on_double(self, e):
        try:
            if self.tree.identify_region(e.x, e.y) != "cell":
                return
            iid = self.tree.identify_row(e.y)
            if not iid:
                return
            rec = next((r for r in self.items if str(r["id"]) == str(iid)), None)
            if rec is not None:
                self.show_detail(rec)
        except Exception:
            pass

    def show_detail(self, rec):
        arc = self.current_arc or {}
        fields = arc.get("fields") or []
        data = rec.get("data") or {}
        win = T.make_dialog(self.app.root, "归档记录详情", 620, 620)
        win.minsize(500, 420)
        panel = T.COLORS["panel"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=20, pady=12)
        tk.Label(hp, text="归档 · %s" % (arc.get("name") or ""), bg=panel, fg=T.COLORS["ink"], font=T.f(13, True)).pack(anchor="w")
        status = "待确认入库" if int(rec.get("pending") or 0) else ("回收站中" if rec.get("deleted_at") else "正式记录")
        meta = "原记录ID #%s · 状态：%s · 录入于 %s · 归档于 %s" % (
            rec.get("original_record_id") or "-", status, T.fmt_time(rec.get("created_at")), T.fmt_time(rec.get("archived_at")))
        tk.Label(hp, text=meta, bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        T.button(fp, "关闭", lambda: self._close_detail(win), kind="primary").pack(side="right")
        fsep.pack(side="bottom", fill="x")
        foot.pack(side="bottom", fill="x")
        scroll = T.Scrollable(win, bg=T.COLORS["bg"])
        scroll.pack(fill="both", expand=True)
        card = T.card(scroll.inner)
        card.pack(fill="both", expand=True, padx=16, pady=12)
        grid = tk.Frame(card, bg=panel)
        grid.pack(fill="both", expand=True, padx=18, pady=14)
        grid.columnconfigure(0, minsize=120)
        grid.columnconfigure(1, weight=1)
        r = 0
        att_widgets = []
        for i, fd in enumerate(fields):
            raw = data.get(fd.get("id"))
            tk.Label(grid, text=fd.get("label") or "", bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="nw",
                     justify="left", wraplength=110).grid(row=r, column=0, sticky="nw", pady=8, padx=(0, 10))
            if fd.get("type") in db.ATTACHMENT_TYPES:
                cell = tk.Frame(grid, bg=panel)
                cell.grid(row=r, column=1, sticky="nw", pady=4)
                if db.attachment_metas(raw, kind=fd.get("type")):
                    w = AttachmentPicker(cell, fd, values=raw, bg=panel, readonly=True)
                    w.pack(fill="x")
                    att_widgets.append(w)
                else:
                    tk.Label(cell, text="—", bg=panel, fg=T.COLORS["ink4"], font=T.f(10), anchor="nw",
                             justify="left").pack(anchor="w", pady=4)
            else:
                val = T.plain_value(fd, raw)
                tk.Label(grid, text=(val if val != "" else "—"), bg=panel,
                         fg=(T.COLORS["ink"] if val != "" else T.COLORS["ink4"]), font=T.f(10), anchor="nw",
                         justify="left", wraplength=380).grid(row=r, column=1, sticky="nw", pady=8)
            if i < len(fields) - 1:
                tk.Frame(grid, bg=T.COLORS["line2"], height=1).grid(row=r + 1, column=0, columnspan=2, sticky="ew")
                r += 2
            else:
                r += 1
        if not fields:
            tk.Label(grid, text="该归档模板没有字段信息", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).grid(row=0, column=0, columnspan=2, pady=20)
        win.protocol("WM_DELETE_WINDOW", lambda: self._close_detail(win))
        win.bind("<Escape>", lambda e: self._close_detail(win))
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        self.detail_dialog = {"win": win, "record": rec, "archive": arc, "att_widgets": att_widgets}
        self.app.last_dialog = self.detail_dialog
        return self.detail_dialog

    def _close_detail(self, win):
        try:
            win.grab_release()
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass

    def export_excel(self, path):
        arc = self.current_arc
        if not arc:
            return None
        fields = arc.get("fields") or []
        tpl = {"name": arc.get("name") or "归档", "fields": fields}
        recs = []
        for rec in self.items:
            recs.append({"id": rec.get("original_record_id") or rec.get("id"), "data": rec.get("data") or {},
                         "created_at": rec.get("created_at") or "", "updated_at": rec.get("updated_at") or ""})
        data = excel_io.export_template_xlsx(tpl, recs, include_meta=True)
        ops.write_bytes(path, data)
        return path

    def on_export(self):
        arc = self.current_arc
        if not arc:
            return None
        fname = "%s_归档.xlsx" % ops.safe_name(arc.get("name") or "归档")
        path = T.ask_save_path(self.app.root, "导出归档记录", fname, "xlsx")
        if not path:
            return None
        try:
            self.export_excel(path)
        except Exception as e:
            T.show_error(self.app.root, "导出失败", str(e))
            return None
        T.toast(self.app.root, "已导出归档记录", "success")
        return path

    def on_delete(self):
        arc = self.current_arc
        if not arc:
            return False
        msg = "确定彻底删除归档「%s」吗？\n该归档下的 %d 条原始记录将永久删除，无法恢复。" % (
            arc.get("name") or "", arc.get("record_count", 0))
        if not T.ask_confirm(self.app.root, "彻底删除归档", msg, danger=True):
            return False
        try:
            db.delete_archive_template(arc["id"])
        except Exception as e:
            T.show_error(self.app.root, "删除失败", str(e))
            return False
        T.toast(self.app.root, "已彻底删除归档", "success")
        self.app.show_page("archive", _force=True)
        return True
