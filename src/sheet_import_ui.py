# -*- coding: utf-8 -*-
"""从表格表头导入表单模板：选择 .xlsx / .xls / .csv，解析单行 / 多行表头并创建字段。"""
import os
import tkinter as tk

import db
import field_types
import sheet_parse
import tkutil as T


class SheetHeaderTemplateDialog:
    """从表格表头生成表单字段：可新建模板，或追加到当前正在设计的模板（由外部回调处理）。"""

    def __init__(self, app, on_created=None, on_append=None, on_before_new=None, current_template_id=None):
        self.app = app
        self.on_created = on_created
        self.on_append = on_append
        self.on_before_new = on_before_new
        self.current_template_id = current_template_id
        self.closed = False
        self.result = None
        self.path = None
        self.workbook = None
        self.fields = []
        self.last_parse = None
        self.tpl = None
        self._loading = False

        win = T.make_dialog(app.root, "从表格表头导入表单模板", 860, 760)
        win.minsize(740, 640)
        win.resizable(True, True)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]

        # 页头
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=24, pady=10)
        tk.Label(hp, text="表单创建 · 从表格表头导入", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(hp, text="从表格表头导入表单模板", bg=panel, fg=T.COLORS["ink"], font=T.f(15, True), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(hp, text="支持 .xlsx / .xls（Excel 97-2003 及 HTML、XML 伪 Excel）/ .csv：读取表格列标题生成表单字段，支持单行表头与多行表头（含合并单元格）；可创建为新模板，或把字段追加到当前正在设计的模板。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=760).pack(fill="x", pady=(4, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        # 底部按钮栏
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=24, pady=12)
        tk.Label(fp, text="字段生成后可在「表单设计」中继续修改类型、必填、选项等", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")
        self.btn_create = T.button(fp, "创建表单模板", self.create, kind="primary")
        self.btn_create.pack(side="right")
        self.btn_cancel = T.button(fp, "取消", self.close)
        self.btn_cancel.pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")

        self.scroll = T.Scrollable(win, bg=bg)
        self.scroll.pack(fill="both", expand=True)
        body = tk.Frame(self.scroll.inner, bg=bg)
        body.pack(fill="both", expand=True, padx=20, pady=12)

        def card_head(parent, title, desc=""):
            inner = tk.Frame(parent, bg=panel)
            inner.pack(fill="both", expand=True, padx=18, pady=12)
            hr = tk.Frame(inner, bg=panel)
            hr.pack(fill="x")
            tk.Frame(hr, bg=T.COLORS["gold"], width=3, height=14).pack(side="left")
            tk.Label(hr, text=title, bg=panel, fg=T.COLORS["ink"], font=T.f(10, True)).pack(side="left", padx=(8, 0))
            if desc:
                tk.Label(inner, text=desc, bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left",
                         wraplength=740).pack(fill="x", pady=(5, 0))
            return inner

        # 1) 选择表格文件
        c1 = T.card(body)
        c1.pack(fill="x", pady=(0, 10))
        b1 = card_head(c1, "表格文件", "支持 .xlsx / .xls / .csv（.xlsm、.txt 也可）；自动识别标题行与合并单元格表头。")
        r1 = tk.Frame(b1, bg=panel)
        r1.pack(fill="x", pady=(8, 0))
        self.btn_open = T.button(r1, "选择表格文件…", self.browse_file, small=True)
        self.btn_open.pack(side="left")
        self.file_label = tk.Label(r1, text="未选择文件", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w")
        self.file_label.pack(side="left", padx=(10, 0))

        # 2) 模板信息与表头设置
        c2 = T.card(body)
        c2.pack(fill="x", pady=(0, 10))
        b2 = card_head(c2, "模板信息与表头设置", "默认自动检测表头行；检测不准时可手动修改工作表、表头模式和起始 / 结束行，预览会立即刷新。")
        row1 = tk.Frame(b2, bg=panel)
        row1.pack(fill="x", pady=(8, 0))
        tk.Label(row1, text="模板名称", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.name_var = tk.StringVar()
        T.entry(row1, textvariable=self.name_var, width=22).pack(side="left", padx=(8, 12), ipady=4)
        tk.Label(row1, text="模板说明", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.desc_var = tk.StringVar()
        T.entry(row1, textvariable=self.desc_var).pack(side="left", padx=(8, 0), fill="x", expand=True, ipady=4)

        row2 = tk.Frame(b2, bg=panel)
        row2.pack(fill="x", pady=(9, 0))
        tk.Label(row2, text="工作表", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.sheet_var = tk.StringVar()
        self.sheet_combo = T.combo(row2, values=[], width=16, textvariable=self.sheet_var)
        self.sheet_combo.pack(side="left", padx=(6, 14))
        self.sheet_combo.bind("<<ComboboxSelected>>", lambda e: self._on_sheet_change())
        tk.Label(row2, text="表头模式", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.mode_var = tk.StringVar(value="single")
        rb1 = tk.Radiobutton(row2, text="单行表头", value="single", variable=self.mode_var, command=self._on_mode_change,
                             bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), highlightthickness=0, bd=0, cursor="hand2")
        rb1.pack(side="left", padx=(6, 0))
        rb2 = tk.Radiobutton(row2, text="多行表头", value="multi", variable=self.mode_var, command=self._on_mode_change,
                             bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), highlightthickness=0, bd=0, cursor="hand2")
        rb2.pack(side="left", padx=(10, 12))
        tk.Label(row2, text="起始行", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.start_var = tk.StringVar(value="1")
        self.start_spin = tk.Spinbox(row2, from_=1, to=sheet_parse.MAX_ROWS, width=5, textvariable=self.start_var,
                                     font=T.f(10), justify="center", relief="flat", bd=0, highlightthickness=1,
                                     highlightbackground=T.COLORS["line2"], highlightcolor=T.COLORS["seal"],
                                     bg="#ffffff", fg=T.COLORS["ink"], buttonbackground=T.COLORS["panel2"],
                                     command=self._on_rows_edited)
        self.start_spin.pack(side="left", padx=(6, 10), ipady=2)
        self.start_spin.bind("<Return>", lambda e: self._on_rows_edited())
        self.start_spin.bind("<FocusOut>", lambda e: self._on_rows_edited())
        tk.Label(row2, text="结束行", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.end_var = tk.StringVar(value="1")
        self.end_spin = tk.Spinbox(row2, from_=1, to=sheet_parse.MAX_ROWS, width=5, textvariable=self.end_var,
                                   font=T.f(10), justify="center", relief="flat", bd=0, highlightthickness=1,
                                   highlightbackground=T.COLORS["line2"], highlightcolor=T.COLORS["seal"],
                                   bg="#ffffff", fg=T.COLORS["ink"], buttonbackground=T.COLORS["panel2"],
                                   command=self._on_rows_edited)
        self.end_spin.pack(side="left", padx=(6, 0), ipady=2)
        self.end_spin.bind("<Return>", lambda e: self._on_rows_edited())
        self.end_spin.bind("<FocusOut>", lambda e: self._on_rows_edited())

        row3 = tk.Frame(b2, bg=panel)
        row3.pack(fill="x", pady=(9, 0))
        tk.Label(row3, text="多行表头分隔符", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.sep_var = tk.StringVar(value=" / ")
        self.sep_combo = T.combo(row3, values=[" / ", " - ", "·", "_", " "], width=6, textvariable=self.sep_var)
        self.sep_combo.pack(side="left", padx=(6, 14))
        self.sep_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_preview())
        self.skip_serial_var = tk.BooleanVar(value=True)
        tk.Checkbutton(row3, text="跳过「序号」列", variable=self.skip_serial_var, command=self.refresh_preview,
                       bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), highlightthickness=0,
                       bd=0, cursor="hand2").pack(side="left")
        self.infer_var = tk.BooleanVar(value=True)
        tk.Checkbutton(row3, text="自动识别字段类型（日期 / 数字 / 多行文本）", variable=self.infer_var, command=self.refresh_preview,
                       bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), highlightthickness=0,
                       bd=0, cursor="hand2").pack(side="left", padx=(12, 0))
        self.btn_refresh = T.button(row3, "刷新预览", self.refresh_preview, kind="ghost", small=True)
        self.btn_refresh.pack(side="right")

        row4 = tk.Frame(b2, bg=panel)
        row4.pack(fill="x", pady=(9, 0))
        tk.Label(row4, text="导入方式", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.target_var = tk.StringVar(value="new")
        tk.Radiobutton(row4, text="新建表单模板", value="new", variable=self.target_var, command=self._on_target_change,
                       bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), highlightthickness=0,
                       bd=0, cursor="hand2").pack(side="left", padx=(6, 0))
        self.rb_append = None
        if self.on_append is not None:
            self.rb_append = tk.Radiobutton(row4, text="追加到当前模板的字段列表（不立即保存）", value="append", variable=self.target_var,
                                            command=self._on_target_change, bg=panel, activebackground=panel, selectcolor="#ffffff",
                                            font=T.f(9), highlightthickness=0, bd=0, cursor="hand2")
            self.rb_append.pack(side="left", padx=(10, 0))
        self.err = tk.Label(b2, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(9), anchor="w", justify="left", wraplength=740)
        self.err.pack(fill="x", pady=(6, 0))

        # 3) 解析预览
        c3 = T.card(body)
        c3.pack(fill="both", expand=True, pady=(0, 4))
        b3 = card_head(c3, "解析预览")
        pbox = tk.Frame(b3, bg=panel)
        pbox.pack(fill="both", expand=True, pady=(6, 0))
        self.summary_label = tk.Label(pbox, text="请选择表格文件（.xlsx / .xls / .csv）", bg=panel, fg=T.COLORS["ink3"],
                                      font=T.f(9), anchor="w", justify="left", wraplength=740)
        self.summary_label.pack(fill="x", pady=(0, 6))
        self.tree_frame, self.tree = T.make_tree(pbox, ("no", "label", "type", "col"),
                                                 ("序号", "字段名称", "类型", "来源列"),
                                                 widths=(50, 330, 100, 100), height=6, selectmode="browse")
        self.tree_frame.pack(fill="both", expand=True)
        self.warn_label = tk.Label(pbox, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w",
                                   justify="left", wraplength=740)
        self.warn_label.pack(fill="x", pady=(6, 0))

        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        try:
            T.ensure_wheel_binding(app.root)
        except Exception:
            pass
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self

    # ------------------------------------------------------------------ 辅助
    def _set_err(self, text, ok=False):
        try:
            self.err.configure(text=text or "", fg=(T.COLORS["success"] if ok else T.COLORS["danger"]))
        except Exception:
            pass

    def _current_sheet(self):
        if not self.workbook:
            return None
        name = self.sheet_var.get()
        sheets = self.workbook.get("sheets") or []
        for s in sheets:
            if s.get("name") == name:
                return s
        return sheets[0] if sheets else None

    def _existing_names(self):
        names = set()
        try:
            for t in (getattr(self.app, "templates", None) or []):
                if t.get("name"):
                    names.add(str(t["name"]))
        except Exception:
            pass
        return names

    def _default_name(self, path):
        stem = os.path.splitext(os.path.basename(path or ""))[0].strip() or "表格导入模板"
        base = stem[:34]
        names = self._existing_names()
        if base not in names:
            return base
        i = 2
        while True:
            cand = ("%s_%d" % (base, i))[:40]
            if cand not in names:
                return cand
            i += 1

    def _sync_spin_state(self):
        try:
            self.end_spin.configure(state=("disabled" if self.mode_var.get() == "single" else "normal"))
        except Exception:
            pass

    def _on_target_change(self):
        append = self.on_append is not None and self.target_var.get() == "append"
        try:
            self.btn_create.configure(text=("追加到当前模板" if append else "创建表单模板"))
        except Exception:
            pass

    def _on_mode_change(self):
        if self.mode_var.get() == "single":
            self.end_var.set(str(self.start_var.get() or "1").strip() or "1")
        else:
            try:
                s = int(str(self.start_var.get()).strip())
                e = int(str(self.end_var.get()).strip())
                if e <= s:
                    self.end_var.set(str(s + 1))
            except Exception:
                pass
        self._sync_spin_state()
        self.refresh_preview()

    def _on_rows_edited(self):
        try:
            if self.mode_var.get() == "single":
                self.end_var.set(str(self.start_var.get()).strip() or "1")
            else:
                s = int(str(self.start_var.get()).strip())
                e = int(str(self.end_var.get()).strip())
                if e < s:
                    self.end_var.set(str(s))
        except Exception:
            pass
        self.refresh_preview()

    def _on_sheet_change(self):
        if self._loading:
            return
        sheet = self._current_sheet()
        if sheet is None:
            return
        det = sheet_parse.detect_header_rows(sheet)
        self._loading = True
        try:
            self.start_var.set(str(det["start_row"] + 1))
            self.end_var.set(str(det["end_row"] + 1))
            self.mode_var.set(det["mode"])
        finally:
            self._loading = False
        self._sync_spin_state()
        self.refresh_preview()

    # ------------------------------------------------------------------ 文件与预览
    def browse_file(self):
        path = T.ask_open_path(self.app.root, "选择表格文件（.xlsx / .xls / .csv）", ["sheets"])
        if not path:
            return None
        return self.load_file(path)

    def load_file(self, path=None):
        if path is None:
            path = T.ask_open_path(self.app.root, "选择表格文件（.xlsx / .xls / .csv）", ["sheets"])
            if not path:
                return None
        try:
            wb = sheet_parse.read_sheets(path)
        except Exception as e:
            self._set_err("读取失败：%s" % e)
            if not T.SILENT:
                T.show_error(self.win, "无法读取表格", str(e))
            return None
        self.path = path
        self.workbook = wb
        try:
            self.file_label.configure(text="已选择：%s（共 %d 个工作表）" % (os.path.basename(path), len(wb["sheets"])),
                                      fg=T.COLORS["ink2"])
        except Exception:
            pass
        if not (self.name_var.get() or "").strip():
            self.name_var.set(self._default_name(path))
        if not (self.desc_var.get() or "").strip():
            self.desc_var.set("从表格表头导入：%s" % os.path.basename(path))
        names = [s.get("name") or "Sheet" for s in wb["sheets"]]
        idx = 0
        for i, s in enumerate(wb["sheets"]):
            if s.get("rows"):
                idx = i
                break
        self._loading = True
        try:
            self.sheet_combo["values"] = names
            self.sheet_var.set(names[idx] if names else "")
        finally:
            self._loading = False
        try:
            self.scroll.canvas.yview_moveto(0.0)
        except Exception:
            pass
        self._on_sheet_change()
        return wb

    def refresh_preview(self):
        if self.closed or not self.workbook:
            return None
        sheet = self._current_sheet()
        if sheet is None:
            return None
        try:
            start = int(str(self.start_var.get()).strip())
            end = int(str(self.end_var.get()).strip())
        except Exception:
            self._set_err("表头起始行 / 结束行请填写 1 ~ %d 的数字" % sheet_parse.MAX_ROWS)
            return None
        if self.mode_var.get() == "single":
            end = start
            if str(self.end_var.get()).strip() != str(start):
                self.end_var.set(str(start))
        if start < 1:
            start = 1
            self.start_var.set("1")
        if end < start:
            end = start
            self.end_var.set(str(end))
        n_rows = sheet.get("n_rows") or 0
        if start > n_rows:
            self.fields = []
            self.last_parse = None
            self._paint_empty("表头起始行超出工作表范围（当前工作表共 %d 行）" % n_rows)
            self._set_err("表头起始行超出工作表范围（当前工作表共 %d 行）" % n_rows)
            return None
        if end > n_rows:
            end = n_rows
            self.end_var.set(str(end))
        sep = self.sep_var.get()
        if sep is None:
            sep = " / "
        try:
            res = sheet_parse.extract_fields(sheet, start - 1, end - 1, sep=sep,
                                             skip_serial=bool(self.skip_serial_var.get()),
                                             infer_types=bool(self.infer_var.get()))
        except Exception as e:
            self.fields = []
            self.last_parse = None
            self._paint_empty("")
            self._set_err(str(e))
            return None
        self.last_parse = res
        self.fields = res["fields"]
        self.tree.delete(*self.tree.get_children())
        for i, f in enumerate(self.fields):
            col_letter = res["columns"][i].get("letter", "") if i < len(res["columns"]) else ""
            self.tree.insert("", "end", values=(i + 1, f["label"], field_types.TYPE_LABELS.get(f["type"], f["type"]),
                                                 ("%s 列" % col_letter) if col_letter else ""))
        skipped_n = len(res.get("skipped") or [])
        blank_n = len(res.get("blank_columns") or [])
        row_txt = ("第 %d 行" % start) if start == end else ("第 %d ~ %d 行" % (start, end))
        summary = "工作表「%s」· 表头 %s · 共 %d 列，识别出 %d 个字段" % (sheet.get("name") or "", row_txt, res.get("n_cols") or 0, len(self.fields))
        self.summary_label.configure(text=summary, fg=T.COLORS["ink2"])
        notes = []
        if skipped_n:
            notes.append("已跳过序号列 %d 列" % skipped_n)
        if blank_n:
            notes.append("忽略空白表头 %d 列" % blank_n)
        if start == end:
            notes.append("单行表头")
        else:
            notes.append("多行表头：同一列的多层标题用「%s」连接（合并单元格自动应用到对应列）" % sep.strip() if sep.strip() else "多行表头：同一列的多层标题直接连接")
        self.warn_label.configure(text="；".join(notes))
        self._set_err("", ok=True)
        return res

    def _paint_empty(self, summary_text=""):
        try:
            self.tree.delete(*self.tree.get_children())
            self.summary_label.configure(text=summary_text, fg=T.COLORS["ink3"])
            self.warn_label.configure(text="")
        except Exception:
            pass

    # ------------------------------------------------------------------ 创建 / 追加
    def create(self):
        if self.closed:
            return None
        if not self.workbook or not self.fields:
            msg = "请先选择表格文件并解析出表头字段"
            self._set_err(msg)
            if not T.SILENT:
                T.show_warning(self.win, "提示", msg)
            return None
        target = self.target_var.get() if self.on_append is not None else "new"
        if target == "append":
            try:
                added = self.on_append(list(self.fields)) or 0
            except Exception as e:
                self._set_err("追加失败：%s" % e)
                if not T.SILENT:
                    T.show_error(self.win, "追加失败", str(e))
                return None
            if not added:
                self._set_err("没有可追加的字段")
                return None
            self.result = {"appended": added, "fields": self.fields, "path": self.path}
            T.toast(self.app.root, "已追加 %d 个字段，请点击「保存模板」保存" % added, "success")
            self.close()
            return self.result
        if self.on_before_new is not None:
            try:
                if not self.on_before_new():
                    return None
            except Exception:
                return None
        name = (self.name_var.get() or "").strip()
        if not name:
            msg = "请填写模板名称"
            self._set_err(msg)
            if not T.SILENT:
                T.show_warning(self.win, "提示", msg)
            return None
        if len(name) > 40:
            msg = "模板名称不能超过 40 个字"
            self._set_err(msg)
            if not T.SILENT:
                T.show_warning(self.win, "提示", msg)
            return None
        desc = (self.desc_var.get() or "").strip()
        try:
            tpl = db.create_template(name, desc, self.fields)
        except ValueError as e:
            self._set_err(str(e))
            if not T.SILENT:
                T.show_warning(self.win, "无法创建模板", str(e))
            return None
        except Exception as e:
            self._set_err("创建模板失败：%s" % e)
            if not T.SILENT:
                T.show_error(self.win, "创建模板失败", str(e))
            return None
        self.tpl = tpl
        self.result = {"template": tpl, "fields": self.fields, "path": self.path,
                       "sheet": (self._current_sheet() or {}).get("name") or "",
                       "start_row": (self.last_parse or {}).get("start_row", 0) + 1,
                       "end_row": (self.last_parse or {}).get("end_row", 0) + 1}
        T.toast(self.app.root, "已创建表单模板「%s」（%d 个字段）" % (tpl["name"], len(self.fields)), "success")
        self.close()
        if self.on_created is not None:
            try:
                self.on_created(tpl)
            except Exception:
                pass
        return self.result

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
