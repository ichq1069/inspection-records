# -*- coding: utf-8 -*-
"""记录表单对话框（新增 / 编辑 / 复制）与记录详情对话框。"""
import copy
import datetime
import re
import tkinter as tk

import db
import tkutil as T
import windnd
from attachments_ui import AttachmentPicker, open_attachment_preview
from unit_field import UnitInfoControl


def _defaults(fields):
    out = {}
    for fd in fields:
        t = fd.get("type")
        if t in ("image", "file"):
            out[fd["id"]] = []
        elif t == "unit":
            out[fd["id"]] = {"name": "", "address": "", "contact": "", "phone": ""}
        elif t in ("checkbox", "multiselect"):
            d = fd.get("default")
            out[fd["id"]] = list(d) if isinstance(d, list) else []
        elif t == "date":
            out[fd["id"]] = db.today_str() if fd.get("default") == "@today" else (fd.get("default") or "")
        else:
            d = fd.get("default")
            out[fd["id"]] = "" if d is None else str(d)
    return out


class RecordFormDialog:
    """新增 / 编辑记录的表单窗口。"""

    def __init__(self, app, template, mode="new", record=None, source=None, on_saved=None, guest=False,
                 on_closed=None, quick=False):
        self.app = app
        self.tpl = template
        self.mode = mode
        self.record = record
        self.source = source
        self.on_saved = on_saved
        self.guest = bool(guest)
        self.on_closed = on_closed
        self.quick = bool(quick)
        self.fields = template.get("fields") or []
        self.vars = {}
        self.widgets = {}
        self._auto_pairs = []
        self.hidden_values = {}
        self.field_frames = {}
        self.err_labels = {}
        self.quota_hint_label = None
        self.quota_tpl = dict(template or {})
        try:
            _fresh_tpl = db.get_template(int(self.quota_tpl.get("id")))
            if isinstance(_fresh_tpl.get("unit_quota"), dict):
                self.quota_tpl["unit_quota"] = _fresh_tpl.get("unit_quota")
            if _fresh_tpl.get("fields"):
                self.quota_tpl["fields"] = _fresh_tpl.get("fields")
        except Exception:
            pass
        self.quota_info = self._build_quota_info()
        self.closed = False
        self.saved_count = 0
        self._initial = None
        self._att_pickers = []
        self._active_att_picker = None
        self._drop_token = None
        self._build()
        self.app.last_dialog = self

    # ------------------------------------------------------------------ 单位配额（主程序录入同样生效）
    def _build_quota_info(self):
        try:
            tpl = self.quota_tpl or {}
            uq = tpl.get("unit_quota")
            if not isinstance(uq, dict) or not uq.get("enabled"):
                return None
            fld = db.unit_quota_field(tpl)
            if not fld:
                return None
            allowed, dynamic = db.unit_quota_resolve_units(uq)
            return {"uq": uq, "field": fld, "fid": str(fld.get("id") or ""), "allowed": list(allowed),
                    "dynamic": bool(dynamic), "per_unit": max(1, int(uq.get("per_unit") or 1))}
        except Exception:
            return None

    def _quota_options_for_field(self, fid, current=None):
        qi = self.quota_info
        if not qi or qi["fid"] != str(fid):
            return None
        try:
            used = db.unit_quota_usage_map(self.tpl.get("id"), qi["fid"])
        except Exception:
            used = {}
        if self.mode == "edit":
            opts = list(qi["allowed"])
            cur = str(current or "").strip()
            if cur and cur not in opts:
                opts.append(cur)
            return opts
        return [nm for nm in qi["allowed"] if int(used.get(nm, 0) or 0) < qi["per_unit"]]

    def _paint_quota_hint(self):
        if self.quota_hint_label is None or not self.quota_info:
            return
        qi = self.quota_info
        try:
            used = db.unit_quota_usage_map(self.tpl.get("id"), qi["fid"])
        except Exception:
            used = {}
        allowed = list(qi["allowed"])
        full = [nm for nm in allowed if int(used.get(nm, 0) or 0) >= qi["per_unit"]]
        if not allowed:
            txt = "单位配额：每单位限填 %d 份 · 配额名单为空（请检查单位名单 / 单位标签设置）" % qi["per_unit"]
        elif self.mode == "edit":
            txt = "单位配额：每单位限填 %d 份 · 名单内 %d 家单位（已满 %d 家）；不更换受检单位时不受名额限制" % (
                qi["per_unit"], len(allowed), len(full))
        else:
            avail = len(allowed) - len(full)
            txt = "单位配额：每单位限填 %d 份 · 名单内 %d 家单位 · 当前可选 %d 家（已满 %d 家已隐藏）" % (
                qi["per_unit"], len(allowed), max(0, avail), len(full))
            if avail <= 0:
                txt += "；所有单位均已填满，无法新增"
        try:
            self.quota_hint_label.configure(text=txt)
        except Exception:
            pass

    def _refresh_quota_after_reset(self):
        qi = self.quota_info
        if not qi:
            return
        try:
            w = self.widgets.get(qi["fid"])
            if w is not None and hasattr(w, "update_options"):
                w.update_options(self._quota_options_for_field(qi["fid"], None))
        except Exception:
            pass
        self._paint_quota_hint()

    # ------------------------------------------------------------------ build
    def _build(self):
        app = self.app
        has_req = any(fd.get("required") for fd in self.fields)
        eyebrow = "录入表单"
        if self.mode == "edit":
            title = "编辑记录 #%d · %s" % (self.record["id"], self.tpl["name"])
            sub = "带 * 的为必填项；修改后点击「保存修改」"
            eyebrow = "编辑记录"
        elif self.guest:
            title = "游客录入 · %s" % self.tpl["name"]
            sub = "填写后提交，记录需等待管理员确认后入库" + ("；带 * 的为必填项" if has_req else "")
            eyebrow = "游客提交"
        elif self.quick:
            title = "快速录入 · %s" % self.tpl["name"]
            sub = "直接录入并保存到该表单" + ("；带 * 的为必填项" if has_req else "")
            eyebrow = "快速录入"
        else:
            title = "新增记录 · %s" % self.tpl["name"]
            sub = ("带 * 的为必填项" if has_req else "请填写以下内容")
        win = T.make_dialog(app.root, title, 820, 730)
        win.minsize(700, 520)
        try:
            T.ensure_wheel_binding(app.root)
        except Exception:
            pass
        self.win = win
        win.protocol("WM_DELETE_WINDOW", self.cancel)
        win.bind("<Escape>", lambda e: self.cancel())
        win.bind("<Control-s>", lambda e: (self.save(False), "break")[1])
        win.bind("<Control-S>", lambda e: (self.save(False), "break")[1])

        # 顶部说明
        head = tk.Frame(win, bg=T.COLORS["panel"])
        head.pack(fill="x")
        hpad = tk.Frame(head, bg=T.COLORS["panel"])
        hpad.pack(fill="x", padx=22, pady=14)
        tk.Label(hpad, text=eyebrow, bg=T.COLORS["panel"], fg=T.COLORS["seal"], font=T.f(8, True)).pack(anchor="w")
        tk.Label(hpad, text=title, bg=T.COLORS["panel"], fg=T.COLORS["ink"], font=T.f(15, True)).pack(anchor="w", pady=(1, 0))
        tk.Label(hpad, text=sub, bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(2, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        # 底部按钮栏
        foot = tk.Frame(win, bg=T.COLORS["panel"])
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fpad = tk.Frame(foot, bg=T.COLORS["panel"])
        fpad.pack(fill="x", padx=20, pady=12)
        self.err_summary = tk.Label(fpad, text="", bg=T.COLORS["panel"], fg=T.COLORS["danger"], font=T.f(9), anchor="w", justify="left", wraplength=330)
        self.err_summary.pack(side="left")
        self.btn_save = T.button(fpad, "保存修改" if self.mode == "edit" else "保存记录", lambda: self.save(False), kind="primary")
        self.btn_save.pack(side="right")
        self.btn_next = None
        if self.mode != "edit":
            self.btn_next = T.button(fpad, "保存并继续录入", lambda: self.save(True))
            self.btn_next.pack(side="right", padx=(0, 8))
        T.button(fpad, "取消", self.cancel).pack(side="right", padx=(0, 8))

        # 内容区
        wrap = T.Scrollable(win, bg=T.COLORS["bg"])
        inner = wrap.inner
        if self.source:
            note = tk.Frame(inner, bg="#eef6ff", highlightbackground="#cfe1fa", highlightthickness=1)
            note.pack(fill="x", padx=16, pady=(12, 0))
            tk.Label(note, text="i  已复制记录 #%d 的内容，保存后将生成一条新记录。" % self.source["id"],
                     bg="#eef6ff", fg="#2c528f", font=T.f(9), padx=10, pady=7, anchor="w").pack(fill="x")
            self.note_frame = note
        form_card = T.card(inner)
        form_card.pack(fill="both", expand=True, padx=16, pady=12)
        grid = tk.Frame(form_card, bg=T.COLORS["panel"])
        grid.pack(fill="both", expand=True, padx=20, pady=16)
        grid.columnconfigure(0, weight=1, uniform="fc")
        grid.columnconfigure(1, weight=1, uniform="fc")
        self.grid = grid

        values = _defaults(self.fields)
        if self.source and isinstance(self.source.get("data"), dict):
            values.update(self.source["data"])
        if self.mode == "edit" and self.record and isinstance(self.record.get("data"), dict):
            values.update(self.record["data"])
        self.hidden_values = {}
        for fd in self.fields:
            if fd.get("hidden"):
                self.hidden_values[fd["id"]] = copy.deepcopy(values.get(fd["id"]))

        row = 0
        col = 0
        for fd in self.fields:
            if fd.get("hidden"):
                continue
            t = fd["type"]
            wide = t in ("textarea", "checkbox", "unit", "image", "file")
            if wide and col == 1:
                row += 1
                col = 0
            span = 2 if wide else 1
            ff = tk.Frame(grid, bg=T.COLORS["panel"])
            padx = (0, 12) if (span == 1 and col == 0) else ((12, 0) if (span == 1 and col == 1) else (0, 0))
            ff.grid(row=row, column=col, columnspan=span, sticky="new", padx=padx, pady=(0, 13))
            ff.columnconfigure(0, weight=1)
            self.field_frames[fd["id"]] = ff
            lab = tk.Label(ff, text=fd["label"] + ("  *" if fd.get("required") else ""), bg=T.COLORS["panel"],
                           fg=T.COLORS["ink2"], font=T.f(9, True), anchor="w")
            lab.pack(fill="x")
            if fd.get("required"):
                lab.configure(fg=T.COLORS["ink2"])
            val = values.get(fd["id"])
            self._build_control(ff, fd, val)
            if fd.get("help"):
                wl = 600 if wide else 270
                tk.Label(ff, text=fd["help"], bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(8),
                         anchor="w", justify="left", wraplength=wl).pack(fill="x", pady=(3, 0))
            err = tk.Label(ff, text="", bg=T.COLORS["panel"], fg=T.COLORS["danger"], font=T.f(8), anchor="w", justify="left")
            err.pack(fill="x", pady=(2, 0))
            self.err_labels[fd["id"]] = err
            if wide:
                row += 1
                col = 0
            else:
                col += 1
                if col == 2:
                    col = 0
                    row += 1

        # pack 顺序：底部先占位
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        wrap.pack(side="top", fill="both", expand=True)

        self.scroll = wrap
        self._setup_auto_counts()
        self._initial = self._collect()
        try:
            win.grab_set()
            win.focus_set()
        except Exception:
            pass
        win.after(60, self._focus_first)
        win.bind("<Control-v>", self._on_paste)
        win.bind("<Control-V>", self._on_paste)
        if self._att_pickers:
            try:
                self._drop_token = windnd.register_drop_target(win, self._on_files_dropped)
            except Exception:
                self._drop_token = None

    def _setup_auto_counts(self):
        by_id = {x.get("id"): x for x in self.fields}
        self._auto_pairs = []
        for fd in self.fields:
            if fd.get("type") != "number" or not fd.get("auto_count_from"):
                continue
            src = by_id.get(str(fd.get("auto_count_from")))
            if not src or src.get("type") not in ("text", "textarea"):
                continue
            if fd.get("id") not in self.vars or src.get("id") not in self.vars:
                continue
            self._auto_pairs.append((fd, src))
            if src.get("type") == "textarea":
                txt = self.vars[src["id"]]
                txt.bind("<KeyRelease>", lambda e: self._recalc_auto_counts(), add="+")
                txt.bind("<FocusOut>", lambda e: self._recalc_auto_counts(), add="+")
            else:
                self.vars[src["id"]].trace_add("write", lambda *a: self._recalc_auto_counts())
        self._recalc_auto_counts()

    def _recalc_auto_counts(self):
        pairs = getattr(self, "_auto_pairs", None)
        if not pairs:
            return
        for fd, src in pairs:
            try:
                if src.get("type") == "textarea":
                    txt = self.vars[src["id"]]
                    raw = txt.get("1.0", "end-1c")
                else:
                    raw = self.vars[src["id"]].get()
                s = str(db.count_items_from_text(raw))
                nv = self.vars.get(fd["id"])
                if nv is not None and nv.get() != s:
                    nv.set(s)
            except Exception:
                pass

    def _focus_first(self):
        try:
            if self.closed:
                return
            if self.fields:
                fd = self.fields[0]
                w = self.widgets.get(fd["id"])
                if isinstance(w, T.DateMaskInput):
                    w.focus_set()
                elif isinstance(w, tk.Text) or hasattr(w, "focus_set"):
                    if not isinstance(w, tk.Frame):
                        w.focus_set()
        except Exception:
            pass

    def _options_for(self, fd, current=None):
        """字段可选项：手动选项或来自「单位库」；编辑历史记录时保留已不在库中的旧值。"""
        opts = list(fd.get("options") or [])
        if fd.get("source") == "units":
            try:
                opts = list(db.list_unit_names())
            except Exception:
                opts = []
        if current is not None:
            cur_vals = current if isinstance(current, list) else ([current] if current else [])
            for c in cur_vals:
                s = str(c).strip()
                if s and s not in opts:
                    opts.append(s)
        return opts

    def _is_unit_text(self, fd):
        if fd.get("type") != "text":
            return False
        label = str(fd.get("label") or "")
        return any(k in label for k in db.UNIT_LABEL_KEYWORDS)

    def _unit_options(self, fd, current=None):
        """单位相关字段的候选：单位库名称 + 模板手动选项 + 当前值（兼容旧值）。"""
        try:
            opts = list(db.list_unit_names())
        except Exception:
            opts = []
        for o in (fd.get("options") or []):
            s = str(o).strip()
            if s and s not in opts:
                opts.append(s)
        if current is not None:
            cur_vals = current if isinstance(current, list) else ([current] if current else [])
            for c in cur_vals:
                s = str(c).strip()
                if s and s not in opts:
                    opts.append(s)
        return opts

    def _build_control(self, ff, fd, val):
        t = fd["type"]
        fid = fd["id"]
        panel = T.COLORS["panel"]
        if t == "text":
            var = tk.StringVar(value="" if val is None else str(val))
            if self._is_unit_text(fd):
                cb = T.SearchableCombo(ff, options=self._unit_options(fd, val), textvariable=var)
                cb.pack(fill="x", pady=(4, 0))
                self.vars[fid] = var
                self.widgets[fid] = cb
            else:
                e = T.entry(ff, textvariable=var)
                e.pack(fill="x", ipady=5, pady=(4, 0))
                self.vars[fid] = var
                self.widgets[fid] = e
        elif t == "number":
            var = tk.StringVar(value="" if val is None else str(val))
            e = T.entry(ff, textvariable=var)
            e.pack(fill="x", ipady=5, pady=(4, 0))
            if fd.get("auto_count_from"):
                try:
                    e.configure(state="readonly", readonlybackground=T.COLORS["panel2"], takefocus=0)
                except Exception:
                    pass
                _src_fd = next((x for x in self.fields if x.get("id") == fd.get("auto_count_from")), None)
                _src_lab = (_src_fd or {}).get("label") or "具体内容"
                tk.Label(ff, text="自动按「%s」的条数计算（每条一行、分号分隔，或按 1. 2. 3. 编号；空或“无”=0），不能手动填写" % _src_lab,
                         bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=740).pack(fill="x", pady=(3, 0))
            self.vars[fid] = var
            self.widgets[fid] = e
        elif t == "textarea":
            txt = T.text_area(ff, height=3)
            txt.insert("1.0", "" if val is None else str(val))
            txt.pack(fill="x", pady=(4, 0))
            self.vars[fid] = txt
            self.widgets[fid] = txt
        elif t == "date":
            var = tk.StringVar(value="" if val is None else str(val))
            fr, e = T.date_input(ff, var, bg=panel, entry_width=14)
            fr.pack(anchor="w", pady=(4, 0))
            self.vars[fid] = var
            self.widgets[fid] = e
        elif t == "select":
            opts = self._options_for(fd, val)
            cur = "" if val is None else str(val)
            if fd.get("source") == "units":
                var = tk.StringVar(value=cur)
                cb = T.SearchableCombo(ff, options=opts, textvariable=var)
                cb.pack(fill="x", pady=(4, 0))
                self.vars[fid] = var
                self.widgets[fid] = cb
            else:
                optional = not fd.get("required")
                displays = (["（不选）"] if optional else []) + opts
                disp = cur if cur in opts else ("（不选）" if optional else "")
                var = tk.StringVar(value=disp)
                cb = T.combo(ff, values=displays, textvariable=var)
                cb.pack(fill="x", pady=(4, 0))
                self.vars[fid] = var
                self.widgets[fid] = cb
        elif t == "multiselect":
            cur = val if isinstance(val, list) else ([val] if val else [])
            opts = self._options_for(fd, cur)
            w = T.SearchableMultiSelect(ff, opts, selected=cur, bg=panel, width=28)
            w.pack(fill="x", pady=(4, 0))
            self.vars[fid] = w
            self.widgets[fid] = w
        elif t == "radio":
            opts = list(fd.get("options") or [])
            var = tk.StringVar(value="" if val is None else str(val))
            rf = tk.Frame(ff, bg=panel)
            rf.pack(fill="x", pady=(4, 0))
            choices = opts + ([""] if not fd.get("required") else [])
            for i, o in enumerate(choices):
                text = o if o != "" else "不选"
                rb = tk.Radiobutton(rf, text=text, value=o, variable=var, bg=panel, activebackground=panel,
                                    selectcolor="#ffffff", font=T.f(10), anchor="w", highlightthickness=0, bd=0,
                                    cursor="hand2")
                rb.grid(row=i // 3, column=i % 3, sticky="w", padx=(0, 16), pady=2)
            self.vars[fid] = var
            self.widgets[fid] = rf
        elif t == "checkbox":
            cur = val if isinstance(val, list) else []
            cf = tk.Frame(ff, bg=panel)
            cf.pack(fill="x", pady=(4, 0))
            pairs = []
            for i, o in enumerate(fd.get("options") or []):
                bv = tk.BooleanVar(value=(o in cur))
                cb = tk.Checkbutton(cf, text=o, variable=bv, bg=panel, activebackground=panel,
                                    selectcolor="#ffffff", font=T.f(10), anchor="w", highlightthickness=0, bd=0,
                                    cursor="hand2")
                cb.grid(row=i // 3, column=i % 3, sticky="w", padx=(0, 16), pady=2)
                pairs.append((o, bv))
            self.vars[fid] = pairs
            self.widgets[fid] = cf
        elif t == "unit":
            _qcur = (val.get("name") if isinstance(val, dict) else val) if val is not None else None
            _qopts = self._quota_options_for_field(fid, _qcur)
            w = UnitInfoControl(ff, field=fd, value=val, bg=panel, options=_qopts)
            w.pack(fill="x", pady=(4, 0))
            self.widgets[fid] = w
            if _qopts is not None:
                self.quota_hint_label = tk.Label(ff, text="", bg=panel, fg="#1a4392", font=T.f(8), anchor="w", justify="left", wraplength=740)
                self.quota_hint_label.pack(fill="x", pady=(3, 0))
                self._paint_quota_hint()
        elif t in ("image", "file"):
            w = AttachmentPicker(ff, fd, values=val, bg=panel, on_activate=self._on_picker_activate,
                                 context_provider=lambda fd=fd: self._attachment_context(fd))
            w.pack(fill="x", pady=(4, 0))
            self.widgets[fid] = w
            self._att_pickers.append(w)
            if self._active_att_picker is None:
                self._active_att_picker = w

    # ------------------------------------------------------------- values IO
    def set_value(self, fid, value):
        fd = next(x for x in self.fields if x["id"] == fid)
        if fd.get("hidden"):
            self.hidden_values[fid] = copy.deepcopy(value)
            return
        t = fd["type"]
        if t in ("image", "file"):
            w = self.widgets.get(fid)
            if w is not None:
                w.set_values(value)
        elif t == "unit":
            w = self.widgets.get(fid)
            if w is not None:
                w.set_value(value)
        elif t == "checkbox":
            vs = value if isinstance(value, list) else ([value] if value else [])
            for o, bv in self.vars[fid]:
                bv.set(o in vs)
        elif t == "multiselect":
            w = self.vars[fid]
            vs = value if isinstance(value, list) else ([value] if value else [])
            for v in vs:
                s = str(v)
                if s and s not in w.all_options:
                    w.all_options.append(s)
            w.set([str(v) for v in vs if str(v)])
            w._refresh_text()
        elif t == "textarea":
            txt = self.vars[fid]
            txt.delete("1.0", "end")
            txt.insert("1.0", "" if value is None else str(value))
        elif t == "select":
            w = self.widgets.get(fid)
            opts = self._options_for(fd, value)
            s = "" if value is None else str(value)
            if isinstance(w, T.SearchableCombo):
                w.refresh_options(opts)
                self.vars[fid].set(s)
            elif s in opts:
                self.vars[fid].set(s)
            elif fd.get("required"):
                self.vars[fid].set("")
            else:
                self.vars[fid].set("（不选）")
        else:
            w = self.widgets.get(fid)
            if isinstance(w, T.SearchableCombo):
                w.refresh_options(self._unit_options(fd, value))
            self.vars[fid].set("" if value is None else str(value))
        self._recalc_auto_counts()

    def _collect(self):
        data = {}
        for fd in self.fields:
            if fd.get("hidden"):
                continue
            fid = fd["id"]
            t = fd["type"]
            if t in ("image", "file"):
                data[fid] = self.widgets[fid].get()
            elif t == "unit":
                data[fid] = self.widgets[fid].get()
            elif t == "checkbox":
                data[fid] = [o for o, bv in self.vars[fid] if bv.get()]
            elif t == "multiselect":
                data[fid] = list(self.vars[fid].get())
            elif t == "textarea":
                data[fid] = self.vars[fid].get("1.0", "end-1c").strip()
            elif t == "select":
                v = self.vars[fid].get()
                data[fid] = "" if v == "（不选）" else v
            elif t == "date":
                w = self.widgets.get(fid)
                if hasattr(w, "commit"):
                    try:
                        w.commit()
                    except Exception:
                        pass
                data[fid] = T.normalize_date_text(self.vars[fid].get())
            else:
                data[fid] = self.vars[fid].get()
        for fd in self.fields:
            if not fd.get("hidden"):
                continue
            fid = fd["id"]
            if fd.get("type") == "number" and fd.get("auto_count_from") and str(fd.get("auto_count_from")) in data:
                data[fid] = db.count_items_from_text(data.get(str(fd.get("auto_count_from")), ""))
            else:
                data[fid] = copy.deepcopy(self.hidden_values.get(fid))
        return data

    def _validate(self, data):
        errs = {}
        for fd in self.fields:
            if fd.get("hidden"):
                continue
            fid, t, name = fd["id"], fd["type"], fd["label"]
            v = data.get(fid)
            msg = ""
            if t in ("checkbox", "multiselect"):
                if fd.get("required") and not v:
                    msg = "请至少选择一项「%s」" % name
            elif t in ("image", "file"):
                if fd.get("required") and not v:
                    msg = "请至少上传一%s「%s」" % ("张图片" if t == "image" else "个附件", name)
            elif t == "unit":
                u = v if isinstance(v, dict) else {}
                uname = str(u.get("name") or "").strip()
                if fd.get("required") and not uname:
                    msg = "请填写「%s」的单位名称" % name
                elif len(uname) > 60:
                    msg = "「%s」的单位名称不能超过 60 个字" % name
                elif len(str(u.get("address") or "").strip()) > 120:
                    msg = "「%s」的单位地址不能超过 120 个字" % name
                elif len(str(u.get("contact") or "").strip()) > 40:
                    msg = "「%s」的单位联系人不能超过 40 个字" % name
                elif len(str(u.get("phone") or "").strip()) > 40:
                    msg = "「%s」的单位联系电话不能超过 40 个字" % name
            else:
                s = str(v if v is not None else "").strip()
                if fd.get("required") and s == "":
                    msg = ("请选择「%s」" if t in ("select", "radio", "date", "multiselect") else "请填写「%s」") % name
                elif s != "" and t == "number":
                    try:
                        float(s.replace(",", ""))
                    except Exception:
                        msg = "「%s」必须是数字" % name
                elif s != "" and t == "date":
                    if not re.match(r"^\d{4}-\d{2}-\d{2}$", s):
                        msg = "「%s」请填写完整的年月日（年4位-月2位-日2位）" % name
                    else:
                        try:
                            datetime.datetime.strptime(s, "%Y-%m-%d")
                        except Exception:
                            msg = "「%s」不是有效日期" % name
            if msg:
                errs[fid] = msg
        try:
            _qerr, _qfid = db.unit_quota_validate(
                self.quota_tpl or self.tpl, data,
                exclude_record_id=(self.record["id"] if self.mode == "edit" and self.record else None),
                original_data=(self.record.get("data") if self.mode == "edit" and self.record else None))
            if _qerr and _qfid and _qfid not in errs:
                errs[_qfid] = _qerr
        except Exception:
            pass
        return errs

    def _scroll_to(self, widget):
        try:
            self.win.update_idletasks()
            total = max(1, self.scroll.inner.winfo_height())
            y = widget.winfo_rooty() - self.scroll.inner.winfo_rooty() - 14
            self.scroll.canvas.yview_moveto(max(0.0, min(1.0, float(y) / total)))
        except Exception:
            pass

    def _on_picker_activate(self, picker):
        self._active_att_picker = picker

    def _attachment_context(self, fd):
        """附件目录命名上下文：表单名称取当前模板名，单位名称取表单当前填写内容，字段名称取字段名。"""
        try:
            data = self._collect()
        except Exception:
            data = {}
        return {"template_name": str(self.tpl.get("name") or ""),
                "unit_name": db.primary_unit_name(self.fields, data),
                "field_label": str(fd.get("label") or "")}

    def _picker_at(self, sx, sy):
        for w in self._att_pickers:
            try:
                if not w.winfo_exists():
                    continue
                x0, y0 = w.winfo_rootx(), w.winfo_rooty()
                x1, y1 = x0 + w.winfo_width(), y0 + w.winfo_height()
                if x0 <= sx <= x1 and y0 <= sy <= y1:
                    return w
            except Exception:
                continue
        return None

    def _on_files_dropped(self, paths, sx, sy):
        if self.closed or not paths:
            return
        picker = self._picker_at(sx, sy)
        if picker is None:
            picker = self._active_att_picker
        if picker is None and self._att_pickers:
            picker = self._att_pickers[0]
        if picker is None:
            return
        self._on_picker_activate(picker)
        errors = picker.add_files(paths)
        if errors:
            T.show_warning(self.win, "部分文件未能添加", "\n".join(errors[:8]))

    def _focus_is_text_input(self):
        try:
            w = self.win.focus_get()
        except Exception:
            w = None
        if w is None:
            return False
        try:
            cls = str(w.winfo_class())
        except Exception:
            cls = ""
        return cls in ("Entry", "TEntry", "TCombobox", "Text", "Spinbox", "TSpinbox")

    def _on_paste(self, event=None):
        picker = self._active_att_picker
        if picker is None or self.closed:
            return None
        # 正在文本框中输入且剪贴板含文本时，保留系统默认的文本粘贴，不把富文本 / 图片误加为附件
        if self._focus_is_text_input() and windnd.clipboard_has_text():
            return None
        try:
            handled = picker.paste_clipboard()
        except Exception as e:
            T.show_warning(self.win, "粘贴失败", str(e)[:120])
            return "break"
        return "break" if handled else None

    def _show_errors(self, errs):
        first = None
        for fd in self.fields:
            fid = fd["id"]
            lab = self.err_labels.get(fid)
            if lab is not None:
                lab.configure(text=("！ " + errs[fid]) if fid in errs else "")
            if fid in errs and first is None:
                first = fid
        self.err_summary.configure(text=("请检查 %d 处内容" % len(errs)) if errs else "")
        if first is not None:
            self._scroll_to(self.field_frames[first])

    def _reset(self):
        values = _defaults(self.fields)
        for fd in self.fields:
            if fd.get("hidden"):
                self.hidden_values[fd["id"]] = copy.deepcopy(values.get(fd["id"]))
        for fd in self.fields:
            self.set_value(fd["id"], values.get(fd["id"]))
        for lab in self.err_labels.values():
            lab.configure(text="")
        self.err_summary.configure(text="")
        try:
            self.scroll.canvas.yview_moveto(0.0)
        except Exception:
            pass
        self._refresh_quota_after_reset()
        self._recalc_auto_counts()
        self._initial = self._collect()
        self._focus_first()

    # ------------------------------------------------------------------ save
    def save(self, continue_after=False):
        if self.closed:
            return False
        data = self._collect()
        errs = self._validate(data)
        self._show_errors(errs)
        if errs:
            return False
        try:
            if self.mode == "edit":
                saved = db.update_record(self.record["id"], data)
            else:
                saved = db.create_record(self.tpl["id"], data, pending=(1 if self.guest else 0))
        except ValueError as e:
            self.err_summary.configure(text=str(e)[:40])
            T.show_error(self.win, "保存失败", str(e))
            return False
        except Exception as e:
            self.err_summary.configure(text="保存失败")
            T.show_error(self.win, "保存失败", "保存记录时发生错误：%s" % e)
            return False
        self.saved_count += 1
        if self.mode == "edit":
            T.toast(self.app.root, "已保存修改", "success")
            self._close()
            if self.on_saved:
                self.on_saved(saved)
        elif continue_after:
            if self.guest:
                T.toast(self.app.root, "已提交记录 #%d，等待管理员确认入库" % saved["id"], "success")
            else:
                T.toast(self.app.root, "已保存记录 #%d，可继续录入下一条" % saved["id"], "success")
            self._cleanup_attachment_touched()
            self._reset()
            if self.on_saved:
                self.on_saved(saved)
        else:
            if self.guest:
                T.toast(self.app.root, "已提交记录 #%d，等待管理员确认入库" % saved["id"], "success")
            else:
                T.toast(self.app.root, "已保存记录 #%d" % saved["id"], "success")
            self._close()
            if self.on_saved:
                self.on_saved(saved)
        return True

    def cancel(self):
        if self.closed:
            return
        try:
            cur = self._collect()
        except Exception:
            cur = None
        if cur is not None and self._initial is not None and cur != self._initial:
            if not T.ask_confirm(self.win, "放弃已填写的内容？", "当前表单有尚未保存的内容，关闭后将会丢失。", danger=True):
                return
        self._close()

    def _cleanup_attachment_touched(self):
        """清理本次表单中新增但未保存、或已被移除且无其他记录引用的图片 / 附件。"""
        touched = set()
        for w in self.widgets.values():
            if hasattr(w, "touched_uids"):
                try:
                    touched |= w.touched_uids()
                except Exception:
                    pass
        if touched:
            try:
                db.delete_attachments_if_unreferenced(touched)
            except Exception:
                pass

    def _close(self):
        if self.closed:
            return
        self.closed = True
        self._cleanup_attachment_touched()
        if self._drop_token:
            try:
                windnd.unregister_drop_target(self._drop_token)
            except Exception:
                pass
            self._drop_token = None
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass
        cb = getattr(self, "on_closed", None)
        if cb is not None:
            try:
                cb(self)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 记录详情对话框（正常记录 / 回收站记录通用）
# ---------------------------------------------------------------------------

def show_record_detail(app, rid, on_changed=None):
    try:
        rec = db.get_record(rid)
        tpl = db.get_template(rec["template_id"])
    except ValueError as e:
        T.show_error(app.root, "无法打开记录", str(e))
        return None
    fields = tpl.get("fields") or []
    is_trash = bool(rec.get("deleted_at"))
    is_pending = bool(rec.get("pending")) and not is_trash
    win = T.make_dialog(app.root, "记录详情", 600, 660)
    win.minsize(500, 420)

    def close():
        try:
            win.grab_release()
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass

    def refresh_parent():
        if on_changed:
            on_changed()

    head = tk.Frame(win, bg=T.COLORS["panel"])
    head.pack(fill="x")
    hp = tk.Frame(head, bg=T.COLORS["panel"])
    hp.pack(fill="x", padx=20, pady=12)
    tk.Label(hp, text=tpl["name"], bg=T.COLORS["panel"], fg=T.COLORS["ink"], font=T.f(13, True)).pack(anchor="w")
    meta_parts = []
    if is_trash:
        meta_parts.append("已在回收站")
    elif is_pending:
        meta_parts.append("待确认入库（游客提交）")
    meta_parts.append("记录 #%d" % rec["id"])
    if rec.get("owner_name"):
        meta_parts.append("录入人：%s" % rec.get("owner_name"))
    meta_parts.append("录入于 " + T.fmt_time(rec.get("created_at")))
    if is_trash:
        meta_parts.append("删除于 " + T.fmt_time(rec.get("deleted_at")))
    elif rec.get("updated_at") and rec.get("updated_at") != rec.get("created_at"):
        meta_parts.append("更新于 " + T.fmt_time(rec.get("updated_at")))
    tk.Label(hp, text="  ·  ".join(meta_parts), bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
    tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

    foot = tk.Frame(win, bg=T.COLORS["panel"])
    fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
    fp = tk.Frame(foot, bg=T.COLORS["panel"])
    fp.pack(fill="x", padx=20, pady=12)

    scroll = T.Scrollable(win, bg=T.COLORS["bg"])
    inner = scroll.inner
    body = T.card(inner)
    body.pack(fill="both", expand=True, padx=16, pady=12)
    grid = tk.Frame(body, bg=T.COLORS["panel"])
    grid.pack(fill="both", expand=True, padx=18, pady=14)
    grid.columnconfigure(0, minsize=118)
    grid.columnconfigure(1, weight=1)
    r = 0
    att_widgets = []
    for i, fd in enumerate(fields):
        raw = (rec.get("data") or {}).get(fd["id"])
        tk.Label(grid, text=fd["label"], bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9),
                 anchor="nw", justify="left", wraplength=100).grid(row=r, column=0, sticky="nw", pady=8, padx=(0, 10))
        if fd.get("type") in db.ATTACHMENT_TYPES:
            cell = tk.Frame(grid, bg=T.COLORS["panel"])
            cell.grid(row=r, column=1, sticky="nw", pady=4)
            if db.attachment_metas(raw, kind=fd.get("type")):
                w = AttachmentPicker(cell, fd, values=raw, bg=T.COLORS["panel"], readonly=True)
                w.pack(fill="x")
                att_widgets.append(w)
            else:
                tk.Label(cell, text="—", bg=T.COLORS["panel"], fg=T.COLORS["ink4"], font=T.f(10),
                         anchor="nw", justify="left").pack(anchor="w", pady=4)
        else:
            val = T.plain_value(fd, raw)
            tk.Label(grid, text=(val if val != "" else "—"), bg=T.COLORS["panel"],
                     fg=(T.COLORS["ink"] if val != "" else T.COLORS["ink4"]), font=T.f(10),
                     anchor="nw", justify="left", wraplength=380).grid(row=r, column=1, sticky="nw", pady=8)
        if i < len(fields) - 1:
            tk.Frame(grid, bg=T.COLORS["line2"], height=1).grid(row=r + 1, column=0, columnspan=2, sticky="ew")
            r += 2
        else:
            r += 1
    if not fields:
        tk.Label(grid, text="该模板暂无字段", bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9)).grid(row=0, column=0, columnspan=2, pady=20)

    # 改动记录（每条记录保留最近 LOG_KEEP 次）
    try:
        raw_logs = db.list_logs(q=str(rid), page=1, page_size=60).get("items") or []
        rec_logs = [x for x in raw_logs if int(x.get("record_id") or 0) == int(rid)][:db.LOG_KEEP]
    except Exception:
        rec_logs = []
    logs_card = None
    if rec_logs:
        logs_card = T.card(inner)
        logs_card.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        lg_body = tk.Frame(logs_card, bg=T.COLORS["panel"])
        lg_body.pack(fill="x", padx=18, pady=12)
        lg_head = tk.Frame(lg_body, bg=T.COLORS["panel"])
        lg_head.pack(fill="x", pady=(0, 6))
        tk.Label(lg_head, text="改动记录（最近 %d 次）" % len(rec_logs), bg=T.COLORS["panel"], fg=T.COLORS["ink"],
                 font=T.f(10, True)).pack(side="left")
        btn_logs = T.button(lg_head, "查看全部日志", lambda: (close(), app.show_page("logs", q=str(rid), _force=True)),
                            kind="ghost", small=True)
        btn_logs.pack(side="right")
        for it in rec_logs:
            rowf = tk.Frame(lg_body, bg=T.COLORS["panel"])
            rowf.pack(fill="x", pady=(0, 7))
            topf = tk.Frame(rowf, bg=T.COLORS["panel"])
            topf.pack(fill="x")
            tk.Label(topf, text=T.fmt_time(it.get("created_at")), bg=T.COLORS["panel"], fg=T.COLORS["ink3"],
                     font=T.f(8)).pack(side="left")
            tk.Label(topf, text="  %s" % (it.get("action_label") or it.get("action")), bg=T.COLORS["panel"],
                     fg=T.COLORS["primary"], font=T.f(8, True)).pack(side="left")
            tk.Label(rowf, text=T.truncate(it.get("detail") or it.get("summary") or "—", 90), bg=T.COLORS["panel"],
                     fg=T.COLORS["ink2"], font=T.f(9), anchor="w", justify="left", wraplength=440).pack(fill="x", pady=(1, 0))
        if len(raw_logs) > len(rec_logs):
            tk.Label(lg_body, text="仅保留每条记录最近 %d 次改动，更早的记录已自动清理。" % db.LOG_KEEP,
                     bg=T.COLORS["panel"], fg=T.COLORS["ink4"], font=T.f(8), anchor="w").pack(fill="x")

    dlg = {"win": win, "closed": False, "logs": rec_logs, "record": rec, "att_widgets": att_widgets}

    def action_delete():
        if not T.ask_confirm(win, "删除记录", "确定将这条记录移入回收站吗？\n移入后仍可在「回收站」中恢复。", danger=True):
            return
        db.soft_delete_records([rid])
        T.toast(app.root, "已移入回收站", "success")
        close()
        app.refresh_badge()
        refresh_parent()

    def open_edit():
        close()
        dlg["form"] = RecordFormDialog(app, tpl, mode="edit", record=rec, on_saved=lambda saved: refresh_parent())

    def open_dup():
        close()
        dlg["form"] = RecordFormDialog(app, tpl, mode="new", source=rec, on_saved=lambda saved: refresh_parent())

    def action_restore():
        db.restore_records([rid])
        T.toast(app.root, "已恢复记录", "success")
        close()
        app.refresh_badge()
        refresh_parent()

    def action_confirm():
        if not T.ask_confirm(win, "确认入库", "确定将记录 #%d 确认入库吗？\n确认后该记录将计入正式记录，可参与查询、统计和导出。" % rid):
            return
        db.confirm_pending([rid])
        T.toast(app.root, "已确认入库记录 #%d" % rid, "success")
        close()
        app.refresh_badge()
        refresh_parent()

    def action_reject():
        if not T.ask_confirm(win, "拒绝游客提交", "确定拒绝这条游客提交并移入回收站吗？\n移入后仍可在「回收站」中查看或恢复。", danger=True):
            return
        db.soft_delete_records([rid])
        T.toast(app.root, "已拒绝并移入回收站", "success")
        close()
        app.refresh_badge()
        refresh_parent()

    def action_purge():
        if not T.ask_confirm(win, "彻底删除", "彻底删除后无法恢复，确定删除这条记录吗？", danger=True):
            return
        db.purge_records([rid])
        T.toast(app.root, "已彻底删除", "success")
        close()
        app.refresh_badge()
        refresh_parent()

    if is_trash:
        T.button(fp, "彻底删除", action_purge, kind="danger_ghost").pack(side="left")
        T.button(fp, "恢复记录", action_restore, kind="primary").pack(side="right")
        T.button(fp, "关闭", close).pack(side="right", padx=(0, 8))
    elif is_pending:
        T.button(fp, "拒绝（移入回收站）", action_reject, kind="danger_ghost").pack(side="left")
        T.button(fp, "确认入库", action_confirm, kind="primary").pack(side="right")
        T.button(fp, "关闭", close).pack(side="right", padx=(0, 8))
    else:
        T.button(fp, "删除", action_delete, kind="danger_ghost").pack(side="left")
        T.button(fp, "编辑", open_edit, kind="primary").pack(side="right")
        T.button(fp, "复制为新记录", open_dup).pack(side="right", padx=(0, 8))
        T.button(fp, "关闭", close).pack(side="right", padx=(0, 8))

    foot.pack(side="bottom", fill="x")
    fsep.pack(side="bottom", fill="x")
    scroll.pack(side="top", fill="both", expand=True)
    dlg["scroll"] = scroll
    dlg["meta"] = meta_parts[-1]
    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda e: close())
    try:
        win.grab_set()
        win.focus_set()
    except Exception:
        pass
    app.last_dialog = dlg
    return dlg
