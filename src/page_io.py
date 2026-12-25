# -*- coding: utf-8 -*-
"""导入导出页：导出记录、批量导入、整库备份与恢复。"""
import json
import os
import tkinter as tk

import db
import excel_io
import json_import
import ops
import tkutil as T

ALL_LABEL = "全部模板（Excel 多工作表）"
FMT_XLSX = "Excel (.xlsx)"
FMT_CSV = "CSV (.csv)"
ID_DISP = "记录ID（核对后覆盖已有记录）"
ID_HEADERS = ("记录id", "记录编号", "recordid", "id")

# 覆盖确认决策钩子：供自动化测试注入；函数签名 (app, tpl, updates, res) -> "overwrite" | "new_only" | None
_overwrite_decider = None


class OverwriteConfirmDialog:
    """导入核对：记录ID已存在且内容有变化时，展示差异并确认是否覆盖。"""

    def __init__(self, app, tpl, updates, unchanged=0):
        self.app = app
        self.tpl = tpl
        self.updates = list(updates or [])
        self.unchanged = int(unchanged or 0)
        self.choice = None
        self.closed = False
        self.tree = None
        win = T.make_dialog(app.root, "核对并确认是否覆盖已有记录", 780, 580)
        win.minsize(660, 460)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=20, pady=(12, 10))
        tk.Label(hp, text="导入核对：%d 条已有记录内容有变化" % len(self.updates), bg=panel, fg=T.COLORS["ink"], font=T.f(13, True)).pack(anchor="w")
        sub = "文件中的「记录ID」与现有记录匹配：%d 条内容不同，%d 条内容一致（无需更新）。请核对下方变更内容，确认是否用文件内容覆盖现有记录。" % (
            len(self.updates), self.unchanged)
        tk.Label(hp, text=sub, bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=700).pack(anchor="w", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        tk.Label(fp, text="覆盖会写入新的改动日志，可通过「改动日志」恢复。", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")
        self.btn_overwrite = T.button(fp, "确认覆盖并导入", self.choose_overwrite, kind="primary")
        self.btn_overwrite.pack(side="right")
        self.btn_new_only = T.button(fp, "跳过已有记录（仅新增）", self.choose_new_only)
        self.btn_new_only.pack(side="right", padx=(0, 8))
        self.btn_cancel = T.button(fp, "取消导入", self.cancel, kind="ghost")
        self.btn_cancel.pack(side="right", padx=(0, 8))

        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=18, pady=12)
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        tk.Label(body, text="即将覆盖的记录（最多显示前 60 条）", bg=bg, fg=T.COLORS["ink"], font=T.f(9, True), anchor="w").pack(fill="x", pady=(0, 4))
        frame, tree = T.make_tree(body, ("rid", "row", "detail"), ("记录ID", "文件行号", "变更内容（现有 → 文件）"),
                                  widths=(80, 84, 560), height=14)
        frame.pack(fill="both", expand=True)
        self.tree = tree
        fields = tpl.get("fields") or []
        for up in self.updates[:60]:
            rid = up.get("id")
            old = None
            try:
                old = up.get("old")
            except Exception:
                old = None
            try:
                detail = db._diff_detail(fields, old or {}, up.get("data") or {})
            except Exception:
                detail = "内容有变化"
            tree.insert("", "end", values=("#%s" % rid, "第 %s 行" % up.get("row"), detail))
        if len(self.updates) > 60:
            tree.insert("", "end", values=("…", "", "其余 %d 条已省略显示，仍会按您的选择处理" % (len(self.updates) - 60)))
        win.protocol("WM_DELETE_WINDOW", self.cancel)
        win.bind("<Escape>", lambda e: self.cancel())
        if T.SILENT:
            try:
                win.withdraw()
            except Exception:
                pass
        else:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self

    def _finish(self, choice):
        if self.closed:
            return
        self.choice = choice
        self.closed = True
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass

    def choose_overwrite(self):
        self._finish("overwrite")

    def choose_new_only(self):
        self._finish("new_only")

    def cancel(self):
        self._finish(None)


def decide_overwrite(app, tpl, updates, res):
    """询问用户如何处理内容有变化的已有记录。

    返回 "overwrite"（覆盖更新）、"new_only"（跳过已有记录仅导入新增）或 None（取消导入）。
    """
    if _overwrite_decider is not None:
        return _overwrite_decider(app, tpl, updates, res)
    if T.SILENT:
        return None
    dlg = OverwriteConfirmDialog(app, tpl, updates, unchanged=res.get("unchanged", 0))
    try:
        dlg.win.wait_window()
    except Exception:
        pass
    return dlg.choice


class ImportDialog:
    """分步导入：预览 -> 列对应 -> 结果。"""

    def __init__(self, app, tpl, filename, content=None, on_done=None, on_view_records=None):
        self.app = app
        self.tpl = tpl
        self.filename = os.path.basename(filename or "导入文件")
        if content is None:
            with open(filename, "rb") as fh:
                content = fh.read()
        self.content = content
        self.on_done = on_done
        self.on_view_records = on_view_records
        self.parsed = None
        self.sheet = None
        self.col_vars = {}
        self.col_combos = {}
        self.col_map = {}
        self.disp2id = {}
        self.id2disp = {}
        self.result = None
        self.imported = 0
        self.closed = False
        self._parse(None)
        self._build()
        self._render_preview()
        self.auto_map()
        app.last_dialog = self

    def _parse(self, sheet):
        parsed = excel_io.parse_table(self.filename, self.content, sheet=sheet)
        parsed["total_rows"] = len(parsed["rows"])
        parsed["preview"] = parsed["rows"][:8]
        self.parsed = parsed
        self.sheet = parsed["sheet"]

    def _build(self):
        app = self.app
        win = T.make_dialog(app.root, "导入记录 · %s" % self.tpl["name"], 920, 690)
        win.minsize(820, 580)
        self.win = win
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=20, pady=(12, 10))
        tk.Label(hp, text="导入记录到「%s」" % self.tpl["name"], bg=panel, fg=T.COLORS["ink"], font=T.f(13, True)).pack(anchor="w")
        tk.Label(hp, text="文件：%s" % self.filename, bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        self.foot_note = tk.Label(fp, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w")
        self.foot_note.pack(side="left")
        self.foot_btns = tk.Frame(fp, bg=panel)
        self.foot_btns.pack(side="right")

        self.body = tk.Frame(win, bg=bg)
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        self.body.pack(side="top", fill="both", expand=True, padx=18, pady=10)
        self._sheet_bar = tk.Frame(self.body, bg=bg)

    def _set_buttons(self, items):
        for w in self.foot_btns.winfo_children():
            w.destroy()
        for text, cmd, kind in items:
            T.button(self.foot_btns, text, cmd, kind=kind).pack(side="left", padx=(8, 0))

    # ------------------------------------------------------------ preview
    def _field_by_id(self, fid):
        return next((x for x in (self.tpl.get("fields") or []) if x["id"] == fid), None)

    def _field_label(self, fid):
        if fid == "__id__":
            return "记录ID"
        fd = self._field_by_id(fid)
        return fd["label"] if fd else fid

    def auto_map(self):
        fields = self.tpl.get("fields") or []
        used = set()
        for i, h in enumerate(self.parsed["headers"]):
            norm = str(h).strip().lower().replace(" ", "")
            if norm in ID_HEADERS and "__id__" not in used:
                used.add("__id__")
                self._set_col_var(i, "__id__")
                continue
            match = None
            for fd in fields:
                if fd["id"] in used:
                    continue
                if str(fd["label"]).strip().lower().replace(" ", "") == norm:
                    match = fd
                    break
            if match:
                used.add(match["id"])
                self._set_col_var(i, match["id"])
            else:
                self._set_col_var(i, "")
        self._refresh_map_ui()

    def _set_col_var(self, i, fid):
        self.col_map[i] = fid or ""
        var = self.col_vars.get(i)
        if var is not None:
            var.set(self.id2disp.get(fid, "— 不导入此列 —"))

    def set_mapping(self, col, fid):
        """编程方式设置某列对应的字段 id（空字符串表示不导入）。"""
        if col in self.col_vars:
            self._set_col_var(col, fid)
            self._refresh_map_ui()

    def _refresh_map_ui(self):
        cnt = len([1 for v in self.col_map.values() if v])
        title = getattr(self, "map_title", None)
        if title is not None:
            try:
                title.configure(text="一、列对应关系（%d 列已对应）" % cnt)
            except Exception:
                pass
        btn = getattr(self, "btn_run", None)
        if btn is not None:
            try:
                T.set_enabled(btn, cnt > 0)
                btn.configure(text="开始导入（%d 行）" % self.parsed["total_rows"] if cnt > 0 else "开始导入")
            except Exception:
                pass

    def _on_map_change(self, i):
        disp = self.col_vars[i].get()
        fid = self.disp2id.get(disp, "")
        if fid:
            conflict = None
            for c, f in self.col_map.items():
                if c != i and f == fid:
                    conflict = c
                    break
            if conflict is not None:
                T.show_warning(self.win, "不能重复对应",
                               "字段「%s」已经对应到第 %d 列「%s」。\n请先将那一列改为其他字段或「不导入此列」。" % (
                                   self._field_label(fid), conflict + 1, self.parsed["headers"][conflict]))
                self.col_vars[i].set(self.id2disp.get(self.col_map.get(i) or "", "— 不导入此列 —"))
                return
        self.col_map[i] = fid
        self._refresh_map_ui()

    def _render_preview(self):
        for w in self.body.winfo_children():
            w.destroy()
        self.map_title = None
        self.btn_run = None
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        pv = self.parsed
        fields = self.tpl.get("fields") or []
        # 概况 + 工作表选择
        info = tk.Frame(self.body, bg=bg)
        info.pack(fill="x", pady=(0, 6))
        tk.Label(info, text="共读取 %d 行数据、%d 列。请确认每一列对应的表单字段，不需要导入的列选择「不导入此列」。" % (pv["total_rows"], len(pv["headers"])),
                 bg=bg, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        if len(pv["sheets"]) > 1:
            sw = tk.Frame(info, bg=bg)
            sw.pack(side="right")
            tk.Label(sw, text="工作表", bg=bg, fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left", padx=(0, 5))
            self.sheet_var = tk.StringVar(value=self.sheet)
            scb = T.combo(sw, values=pv["sheets"], width=14, textvariable=self.sheet_var)
            scb.pack(side="left")
            scb.bind("<<ComboboxSelected>>", self._on_sheet_change)
        # 一、列对应
        self.map_title = tk.Label(self.body, text="一、列对应关系", bg=bg, fg=T.COLORS["ink"], font=T.f(9, True), anchor="w")
        self.map_title.pack(fill="x", pady=(4, 4))
        holder = tk.Frame(self.body, bg=panel, highlightbackground=T.COLORS["line"], highlightthickness=1, height=176)
        holder.pack(fill="x")
        holder.pack_propagate(False)
        sc = T.Scrollable(holder, bg=panel)
        sc.pack(fill="both", expand=True, padx=2, pady=2)
        self.map_scroll = sc
        rowf = tk.Frame(sc.inner, bg=panel)
        rowf.pack(fill="x", padx=8, pady=6)
        displays = ["— 不导入此列 —"]
        self.disp2id = {"— 不导入此列 —": ""}
        self.id2disp = {}
        displays.append(ID_DISP)
        self.disp2id[ID_DISP] = "__id__"
        self.id2disp["__id__"] = ID_DISP
        for fd in fields:
            disp = "%s%s（%s）" % (fd["label"], " *" if fd.get("required") else "", T.type_label(fd["type"]))
            displays.append(disp)
            self.disp2id[disp] = fd["id"]
            self.id2disp[fd["id"]] = disp
        self.col_vars = {}
        self.col_combos = {}
        self.col_map = {}
        for i, h in enumerate(pv["headers"]):
            sample = ""
            for r in pv["preview"]:
                v = r[i] if i < len(r) else ""
                if str(v).strip() != "":
                    sample = str(v)
                    break
            rf = tk.Frame(rowf, bg=panel)
            rf.pack(fill="x", pady=3)
            tk.Label(rf, text=T.truncate(str(h), 14), bg=panel, fg=T.COLORS["ink"], font=T.f(9, True), width=16, anchor="w").pack(side="left")
            tk.Label(rf, text=("示例：" + T.truncate(sample, 14)) if sample else "（空）", bg=panel, fg=T.COLORS["ink3"], font=T.f(9), width=24, anchor="w").pack(side="left")
            var = tk.StringVar(value="— 不导入此列 —")
            cb = T.combo(rf, values=displays, width=34, textvariable=var)
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", lambda e, idx=i: self._on_map_change(idx))
            self.col_vars[i] = var
            self.col_combos[i] = cb
            self.col_map[i] = ""
        # 二、预览
        tk.Label(self.body, text="二、数据预览（前 %d 行）" % min(5, len(pv["preview"])), bg=bg, fg=T.COLORS["ink"], font=T.f(9, True), anchor="w").pack(fill="x", pady=(12, 4))
        cols = ["c%d" % i for i in range(len(pv["headers"]))]
        widths = []
        for i, h in enumerate(pv["headers"]):
            widths.append(max(90, min(200, 15 * len(str(h)) + 24)))
        frame, tree = T.make_tree(self.body, cols, pv["headers"], widths=widths, height=5)
        frame.pack(fill="x")
        self.preview_tree = tree
        for r in pv["preview"][:5]:
            vals = []
            for i in range(len(pv["headers"])):
                v = r[i] if i < len(r) else ""
                vals.append(T.truncate(str(v), 22))
            tree.insert("", "end", values=vals)
        tk.Label(self.body, text="提示：日期会自动识别 2026-01-31、2026/1/31、2026年1月31日 等写法；下拉 / 单选 / 多选字段的值需与模板选项一致（引用单位库的字段不校验选项）；必填字段不能为空。\n图片 / 附件字段不支持从 Excel 导入文件内容，新增记录时请到录入表单或手机端上传；覆盖更新时会保留原记录中的图片和附件。\n若把某列对应到「记录ID」，导入前会先与现有记录核对内容，并由您确认是否覆盖更新。",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=850).pack(fill="x", pady=(8, 0))
        self.foot_note.configure(text="")
        self.btn_run = T.button(self.foot_btns, "开始导入", self.run_import, kind="primary")
        self._set_buttons([("取消", self.close, "default"), ("开始导入", self.run_import, "primary")])
        # 重新取真正的运行按钮引用（_set_buttons 重建了按钮）
        btns = self.foot_btns.winfo_children()
        if len(btns) >= 2:
            self.btn_run = btns[-1]
            self.btn_run.configure(command=self.run_import)

    def _on_sheet_change(self, e=None):
        try:
            self._parse(self.sheet_var.get())
        except ValueError as err:
            T.show_error(self.win, "无法读取工作表", str(err))
            return
        self._render_preview()
        self.auto_map()

    # ------------------------------------------------------------ import
    def run_import(self):
        mapping = {}
        for i, fid in self.col_map.items():
            if fid:
                mapping[str(i)] = fid
        if not mapping:
            T.show_warning(self.win, "提示", "请至少将一列数据对应到表单字段。")
            return None
        try:
            parsed = excel_io.parse_table(self.filename, self.content, sheet=self.sheet)
            res = excel_io.import_rows(self.tpl, parsed, mapping)
        except ValueError as e:
            T.show_error(self.win, "无法导入", str(e))
            return None
        updates = res.get("updates") or []
        mode = "overwrite"
        if updates:
            mode = decide_overwrite(self.app, self.tpl, updates, res)
            if not mode:
                return None
        updated_n = 0
        skipped_updates = 0
        if updates and mode == "overwrite":
            try:
                updated_n = db.bulk_update_records(self.tpl["id"], updates)
            except Exception as e:
                T.show_error(self.win, "导入失败", "覆盖更新已有记录时发生错误：%s" % e)
                return None
            skipped_updates = len(updates) - updated_n
        elif updates:
            skipped_updates = len(updates)
        try:
            n = db.bulk_create_records(self.tpl["id"], res["records"]) if res["records"] else 0
        except Exception as e:
            T.show_error(self.win, "导入失败", "写入数据时发生错误：%s" % e)
            return None
        self.imported += n
        self.result = {"imported": n, "updated": updated_n,
                       "unchanged": res.get("unchanged", 0),
                       "skipped": res.get("skipped", 0) + skipped_updates,
                       "skipped_updates": skipped_updates,
                       "updates_total": len(updates), "mode": mode,
                       "empty_rows": res["empty_rows"], "total": res["total"],
                       "errors": res["errors"], "template_id": self.tpl["id"]}
        self._render_result()
        if self.on_done:
            self.on_done(self.result)
        return self.result

    def _render_result(self):
        for w in self.body.winfo_children():
            w.destroy()
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        res = self.result
        tk.Label(self.body, text="导入完成", bg=bg, fg=T.COLORS["ink"], font=T.f(12, True), anchor="w").pack(fill="x", pady=(4, 8))
        stats = tk.Frame(self.body, bg=bg)
        stats.pack(fill="x")
        defs = [("成功导入（条）", res["imported"], T.COLORS["success"]),
                ("覆盖更新（条）", res.get("updated", 0), T.COLORS["primary"]),
                ("无需更新（条）", res.get("unchanged", 0), T.COLORS["ink"]),
                ("因错误跳过（条）", res["skipped"], T.COLORS["warn"] if res["skipped"] else T.COLORS["ink"]),
                ("空白行忽略（行）", res["empty_rows"], T.COLORS["ink"]),
                ("文件总数据行", res["total"], T.COLORS["ink"])]
        for idx, (lab, num, color) in enumerate(defs):
            row_i, col_i = divmod(idx, 3)
            stats.columnconfigure(col_i, weight=1, uniform="rs")
            c = T.card(stats)
            c.grid(row=row_i, column=col_i, sticky="ew",
                   padx=(0 if col_i == 0 else 6, 0 if col_i == 2 else 6), pady=(0, 0 if row_i == 0 else 6))
            tk.Label(c, text=str(num), bg=panel, fg=color, font=T.f(15, True)).pack(anchor="w", padx=14, pady=(10, 0))
            tk.Label(c, text=lab, bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(anchor="w", padx=14, pady=(1, 10))
        note_parts = []
        if res.get("updates_total"):
            if res.get("updated", 0):
                note_parts.append("已按确认覆盖更新 %d 条已有记录。" % res.get("updated", 0))
            if res.get("skipped_updates"):
                note_parts.append("有 %d 条已存在记录未覆盖（已跳过）。" % res.get("skipped_updates"))
        if note_parts:
            tk.Label(self.body, text=" ".join(note_parts), bg=bg, fg=T.COLORS["ink3"], font=T.f(8), anchor="w").pack(fill="x", pady=(8, 0))
        errs = res.get("errors") or []
        if errs:
            tk.Label(self.body, text="未导入的行（共 %d 行%s）" % (res.get("error_total", len(errs)), "，仅显示前 %d 行" % len(errs) if res.get("error_total", len(errs)) > len(errs) else ""),
                     bg=bg, fg=T.COLORS["ink"], font=T.f(9, True), anchor="w").pack(fill="x", pady=(14, 4))
            frame, tree = T.make_tree(self.body, ("row", "msg"), ("行号", "原因"), widths=(80, 700), height=8)
            frame.pack(fill="both", expand=True)
            self.error_tree = tree
            for er in errs[:100]:
                tree.insert("", "end", values=("第 %s 行" % er.get("row"), er.get("message", "")))
            tk.Label(self.body, text="修正这些行后，可只整理未导入的行重新导入（已成功导入的行不要重复导入）。", bg=bg, fg=T.COLORS["ink3"], font=T.f(8), anchor="w").pack(fill="x", pady=(6, 0))
        self.foot_note.configure(text="")
        self._set_buttons([("继续导入其他文件", self.close, "default"),
                           ("查看导入的记录", lambda: self._view_records(), "primary"),
                           ("关闭", self.close, "ghost")])

    def _view_records(self):
        tid = self.result["template_id"] if self.result else self.tpl["id"]
        self.close()
        if self.on_view_records:
            self.on_view_records(tid)
        else:
            self.app.show_page("records", template_id=tid)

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


class RestoreDialog:
    """备份恢复 / 数据包导入确认对话框（kind="backup" 或 "transfer"）。"""

    def __init__(self, app, payload, filename, on_done=None, kind="backup"):
        self.app = app
        self.payload = payload
        self.filename = filename
        self.on_done = on_done
        self.kind = kind
        self.stats = None
        is_tr = (kind == "transfer")
        d_title = "导入数据包" if is_tr else "从备份恢复"
        heading = "选择导入方式" if is_tr else "选择恢复方式"
        file_label = "数据包文件" if is_tr else "备份文件"
        time_label = "导出时间" if is_tr else "备份时间"
        merge_desc = ("同名模板合并字段并追加记录，其他模板保留不变；备份中的归档模板会追加到当前归档；保留当前软件名称和启动密码。" if is_tr
                      else "同名模板合并字段并追加记录，其他模板保留不变；备份中的归档模板会追加到当前归档。")
        replace_desc = ("清空当前所有模板、记录和归档后，按数据包完整还原，并恢复数据包中的软件名称（启动密码保持不变）。" if is_tr
                        else "清空当前所有模板、记录和归档后，按备份完整还原（不可撤销）。")
        warn_text = ("导入数据包前建议先导出一次当前数据包作为备份。" if is_tr else "覆盖恢复前建议先导出一次当前数据的完整备份。")
        ok_text = "开始导入" if is_tr else "开始恢复"
        self.ok_text = ok_text
        win = T.make_dialog(app.root, d_title, 560, 460)
        win.minsize(480, 380)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        tk.Label(win, text=heading, bg=bg, fg=T.COLORS["ink"], font=T.f(12, True), anchor="w").pack(fill="x", padx=22, pady=(16, 4))
        tpls = payload.get("templates") or []
        nrec = sum(len(t.get("records") or []) for t in tpls if isinstance(t, dict))
        extra = ""
        if is_tr:
            st = payload.get("settings") or {}
            if isinstance(st, dict) and st.get("app_title"):
                extra = "\n软件名称：%s" % st.get("app_title")
        tk.Label(win, text="%s：%s\n包含 %d 个模板、%d 条记录（%s：%s）%s" % (
            file_label, os.path.basename(filename), len(tpls), nrec, time_label, payload.get("exported_at") or "未知", extra),
            bg=bg, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left").pack(fill="x", padx=22, pady=(0, 10))
        self.mode_var = tk.StringVar(value="merge")
        box = tk.Frame(win, bg=panel, highlightbackground=T.COLORS["line"], highlightthickness=1)
        box.pack(fill="x", padx=22)
        tk.Radiobutton(box, text="合并到现有数据", value="merge", variable=self.mode_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(10, True), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=12, pady=(9, 0))
        tk.Label(box, text=merge_desc, bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=470).pack(anchor="w", padx=32, pady=(0, 6))
        tk.Radiobutton(box, text="覆盖现有全部数据", value="replace", variable=self.mode_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(10, True), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=12, pady=(4, 0))
        tk.Label(box, text=replace_desc, bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=470).pack(anchor="w", padx=32, pady=(0, 10))
        tk.Label(win, text=warn_text, bg=bg, fg=T.COLORS["warn"], font=T.f(8), anchor="w").pack(fill="x", padx=22, pady=(8, 0))
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=22, pady=12)
        T.button(fp, ok_text, self.start, kind="primary").pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self

    def close(self):
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass

    def start(self):
        mode = self.mode_var.get()
        is_tr = (self.kind == "transfer")
        if mode == "replace":
            if is_tr:
                c_title = "覆盖导入数据包"
                c_msg = "将清空当前全部表单模板、记录和归档，然后按数据包完整还原（同时恢复软件名称，启动密码保持不变）。\n此操作不可撤销，建议先导出一次当前数据包作为备份。\n\n确定继续吗？"
            else:
                c_title = "覆盖恢复备份"
                c_msg = "将清空当前全部表单模板、记录和归档，然后按备份文件完整还原。\n此操作不可撤销，建议先导出一次当前数据的完整备份。\n\n确定继续吗？"
            if not T.ask_confirm(self.win, c_title, c_msg, danger=True):
                return None
        try:
            stats = db.import_transfer(self.payload, mode) if is_tr else db.import_backup(self.payload, mode)
        except ValueError as e:
            T.show_error(self.win, "导入失败" if is_tr else "恢复失败", str(e))
            return None
        self.stats = stats
        self.close()
        msg = "新增模板 %d 个，合并模板 %d 个，导入记录 %d 条" % (stats["templates_added"], stats["templates_merged"], stats["records_imported"])
        if stats.get("archives_imported"):
            msg += "，归档模板 %d 个（归档记录 %d 条）" % (stats["archives_imported"], stats.get("archive_records_imported", 0))
        if stats.get("attachments_imported"):
            msg += "，图片 / 附件 %d 个" % stats["attachments_imported"]
        if stats.get("records_skipped"):
            msg += "，跳过无效记录 %d 条" % stats["records_skipped"]
        msg += "。"
        T.ask_ok(self.app.root, "数据包导入完成" if is_tr else "恢复完成", msg)
        if self.on_done:
            self.on_done(stats)
        return stats


class IoPage:
    def __init__(self, app, template_id=None, focus_import=False):
        self.app = app
        self.host = app.page_host
        app.refresh_templates()
        self.templates = app.templates
        self.import_dialog = None
        self.restore_dialog = None
        self.last_export_path = None
        self._build(template_id)
        if focus_import:
            try:
                self.frame.after(80, lambda: self._scroll_to(self.import_card))
            except Exception:
                pass

    def _tpl_by_name(self, name):
        return next((t for t in self.templates if t["name"] == name), None)

    def _build(self, template_id):
        app = self.app
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        pat = T.COLORS
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        self.scroll = T.Scrollable(self.frame, bg=bg)
        self.scroll.pack(fill="both", expand=True)
        wrap = tk.Frame(self.scroll.inner, bg=bg)
        wrap.pack(fill="both", expand=True, padx=2, pady=2)
        hdr = tk.Frame(wrap, bg=bg)
        hdr.pack(fill="x", pady=(0, 14))
        tk.Label(hdr, text="导入导出", bg=bg, fg=pat["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(hdr, text="Excel 导出、批量导入与整库备份，数据全部保存在本机", bg=bg, fg=pat["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))

        names = [t["name"] for t in self.templates]
        has_tpl = bool(self.templates)
        preset = next((t for t in self.templates if t["id"] == template_id), None) or (self.templates[0] if has_tpl else None)
        if not has_tpl:
            warn = tk.Frame(wrap, bg=pat["warn_soft"], highlightbackground="#f0dcbc", highlightthickness=1)
            warn.pack(fill="x", pady=(0, 12))
            tk.Label(warn, text="当前还没有表单模板，请先到「表单设计」创建模板，再使用导入 / 导出功能。", bg=pat["warn_soft"], fg="#8a5a10", font=T.f(9), padx=12, pady=8, anchor="w").pack(fill="x")

        # ---------------- 导出记录 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "导", "导出记录", "将检查记录导出为 Excel (.xlsx) 或 CSV 文件，可直接用 Excel / WPS 打开、打印或继续加工。",
                        pat["primary_soft"], pat["primary"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        tk.Label(row, text="导出范围", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left")
        exp_vals = [ALL_LABEL] + names
        default_exp = preset["name"] if preset is not None else ALL_LABEL
        self.export_tpl_var = tk.StringVar(value=default_exp)
        self.export_combo = T.combo(row, values=exp_vals, width=26, textvariable=self.export_tpl_var)
        self.export_combo.pack(side="left", padx=(8, 14))
        self.export_combo.bind("<<ComboboxSelected>>", lambda e: self._update_export_hint())
        tk.Label(row, text="文件格式", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left")
        self.export_fmt_var = tk.StringVar(value=FMT_XLSX)
        self.export_fmt_combo = T.combo(row, values=[FMT_XLSX, FMT_CSV], width=14, textvariable=self.export_fmt_var)
        self.export_fmt_combo.pack(side="left", padx=(8, 14))
        self.export_fmt_combo.bind("<<ComboboxSelected>>", lambda e: self._update_export_hint())
        T.button(row, "导出文件", self.on_export, kind="primary").pack(side="left")
        self.export_hint = tk.Label(body, text="", bg=pat["panel2"], fg=pat["ink3"], font=T.f(8), anchor="w", justify="left",
                                    wraplength=820, padx=10, pady=7)
        self.export_hint.pack(fill="x", pady=(12, 0))
        self._update_export_hint()

        # ---------------- 导入记录 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        self.import_card = card
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "入", "导入记录", "从 Excel (.xlsx) 或 CSV 批量导入记录。第一行需为列标题，导入时可以逐列对应到表单字段；若对应「记录ID」列，导入前会与现有记录核对并确认是否覆盖。",
                        pat["success_soft"], pat["success"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        tk.Label(row, text="导入到", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left")
        self.import_tpl_var = tk.StringVar(value=preset["name"] if preset is not None else "")
        self.import_combo = T.combo(row, values=names, width=26, textvariable=self.import_tpl_var, state=("readonly" if has_tpl else "disabled"))
        self.import_combo.pack(side="left", padx=(8, 14))
        self.btn_dl_tpl = T.button(row, "下载空白导入模板 (.xlsx)", self.on_download_template, small=False)
        self.btn_dl_tpl.pack(side="left")
        T.set_enabled(self.btn_dl_tpl, has_tpl)
        row2 = tk.Frame(body, bg=panel)
        row2.pack(fill="x", pady=(10, 0))
        self.btn_pick_import = T.button(row2, "选择 Excel / CSV 文件并导入…", self.choose_import_file, kind="primary")
        self.btn_pick_import.pack(side="left")
        T.set_enabled(self.btn_pick_import, has_tpl)
        tk.Label(row2, text="支持 .xlsx、.csv；旧版 .xls 请先另存为 .xlsx 或 .csv；导入前可预览、调整列对应关系，带「记录ID」时可核对并覆盖已有记录。",
                 bg=panel, fg=pat["ink3"], font=T.f(8)).pack(side="left", padx=(10, 0))
        row3 = tk.Frame(body, bg=panel)
        row3.pack(fill="x", pady=(10, 0))
        self.btn_json_import = T.button(row3, "JSON 数据导入（粘贴 / 文件，预览后提交）…", self.on_json_import)
        self.btn_json_import.pack(side="left")
        tk.Label(row3, text="支持原始记录数组（[{...}, {...}]）、模板 JSON，以及 .json / .txt / .docx 文件；解析后可先预览再提交。",
                 bg=panel, fg=pat["ink3"], font=T.f(8)).pack(side="left", padx=(10, 0))

        # ---------------- 备份与恢复 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "备", "数据备份与恢复", "备份文件包含全部表单模板、记录、归档模板与归档记录及图片 / 附件（.json），可用于换电脑迁移或定期留档。",
                        pat["warn_soft"], pat["warn"])
        cols = tk.Frame(body, bg=panel)
        cols.pack(fill="x", pady=(12, 0))
        cols.columnconfigure(0, weight=1, uniform="bk")
        cols.columnconfigure(1, weight=1, uniform="bk")
        c1 = tk.Frame(cols, bg=pat["panel2"], highlightbackground=pat["line2"], highlightthickness=1)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        tk.Label(c1, text="导出完整备份", bg=pat["panel2"], fg=pat["ink2"], font=T.f(10, True), anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        tk.Label(c1, text="把当前所有模板、记录、归档和图片 / 附件打包成一个 .json 备份文件，保存到您选择的位置。", bg=pat["panel2"], fg=pat["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=360).pack(fill="x", padx=14)
        bwrap = tk.Frame(c1, bg=pat["panel2"])
        bwrap.pack(fill="x", padx=14, pady=(10, 12))
        T.button(bwrap, "导出完整备份", self.on_backup_export, kind="primary").pack(anchor="w")
        c2 = tk.Frame(cols, bg=pat["panel2"], highlightbackground=pat["line2"], highlightthickness=1)
        c2.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        tk.Label(c2, text="从备份恢复", bg=pat["panel2"], fg=pat["ink2"], font=T.f(10, True), anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        tk.Label(c2, text="选择之前导出的备份文件（.json），再选择「合并」或「覆盖」恢复。", bg=pat["panel2"], fg=pat["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=360).pack(fill="x", padx=14)
        bwrap2 = tk.Frame(c2, bg=pat["panel2"])
        bwrap2.pack(fill="x", padx=14, pady=(10, 12))
        T.button(bwrap2, "从备份恢复…", self.on_restore_pick).pack(anchor="w")

        # ---------------- 数据包迁移（换电脑） ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "迁", "数据包迁移（换电脑）",
                        "把全部表单模板、检查记录、归档记录、图片 / 附件和软件名称打包成一个数据包；在新电脑导入即可继续使用。数据包不含启动密码，也不含回收站中的记录。",
                        pat["success_soft"], pat["success"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        T.button(row, "导出数据包", self.on_export_transfer, kind="primary").pack(side="left")
        T.button(row, "导入数据包…", self.on_import_transfer).pack(side="left", padx=(8, 0))
        tk.Label(row, text="适用于换电脑迁移；也可在「设置」页中使用。", bg=panel, fg=pat["ink3"], font=T.f(8)).pack(side="left", padx=(12, 0))

        # ---------------- 数据目录 ----------------
        card = T.card(wrap)
        card.pack(fill="x")
        drow = tk.Frame(card, bg=panel)
        drow.pack(fill="x", padx=20, pady=12)
        tk.Label(drow, text="数据目录：%s    所有数据仅保存在本机，不会上传到网络。" % db.DATA_DIR, bg=panel, fg=pat["ink3"],
                 font=T.f(8), anchor="w", justify="left").pack(side="left", fill="x", expand=True)
        T.button(drow, "打开数据目录", app.open_data_dir, small=True).pack(side="right")

    def _card_head(self, parent, ch, title, desc, soft, accent):
        panel = T.COLORS["panel"]
        head = tk.Frame(parent, bg=panel)
        head.pack(fill="x")
        tk.Label(head, text=ch, bg=soft, fg=accent, font=T.f(11, True), width=3, pady=6).pack(side="left", anchor="n")
        col = tk.Frame(head, bg=panel)
        col.pack(side="left", padx=(11, 0), fill="x", expand=True)
        tk.Label(col, text=title, bg=panel, fg=T.COLORS["ink"], font=T.f(11, True), anchor="w").pack(fill="x")
        tk.Label(col, text=desc, bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=780).pack(fill="x", pady=(2, 0))

    def _scroll_to(self, widget):
        try:
            self.frame.update_idletasks()
            total = max(1, self.scroll.inner.winfo_height())
            y = widget.winfo_rooty() - self.scroll.inner.winfo_rooty() - 8
            self.scroll.canvas.yview_moveto(max(0.0, min(1.0, float(y) / total)))
        except Exception:
            pass

    # ------------------------------------------------------------------ 导出
    def _update_export_hint(self):
        is_all = self.export_tpl_var.get() == ALL_LABEL
        if is_all and self.export_fmt_var.get() == FMT_CSV:
            self.export_fmt_var.set(FMT_XLSX)
        if is_all:
            txt = "导出全部模板时仅支持 Excel 格式：每个模板生成一个独立工作表（首列为「记录ID」），并附带「模板目录」总览。"
        else:
            txt = "导出结果首列为「记录ID」，其后每个字段一列，并附带「创建时间 / 更新时间」；不含回收站中的记录。修改后重新导入时可按记录ID核对并覆盖已有记录。"
        try:
            self.export_hint.configure(text=txt)
        except Exception:
            pass

    def on_export(self):
        val = self.export_tpl_var.get()
        fmt = "csv" if self.export_fmt_var.get() == FMT_CSV else "xlsx"
        if val == ALL_LABEL:
            if fmt == "csv":
                T.show_warning(self.app.root, "提示", "导出全部模板时仅支持 Excel (.xlsx) 格式。")
                return None
            self.last_export_path = ops.export_all_templates(self.app)
            return self.last_export_path
        tpl = self._tpl_by_name(val)
        if not tpl:
            T.show_warning(self.app.root, "提示", "请选择要导出的表单模板。")
            return None
        self.last_export_path = ops.export_template_records(self.app, tpl["id"], fmt=fmt, scope="all")
        return self.last_export_path

    # ------------------------------------------------------------------ 导入
    def _import_tpl(self):
        return self._tpl_by_name(self.import_tpl_var.get()) or (self.templates[0] if self.templates else None)

    def on_download_template(self):
        tpl = self._import_tpl()
        if not tpl:
            T.show_warning(self.app.root, "提示", "请先创建表单模板。")
            return None
        return ops.download_import_template(self.app, tpl["id"], "xlsx")

    def choose_import_file(self):
        if not self._import_tpl():
            T.show_warning(self.app.root, "提示", "请先选择要导入到的表单模板。")
            return None
        path = T.ask_open_path(self.app.root, "选择要导入的 Excel 或 CSV 文件", ["xlsx"])
        if not path:
            return None
        return self.open_import_file(path)

    def open_import_file(self, path):
        tpl = self._import_tpl()
        if not tpl:
            T.show_warning(self.app.root, "提示", "请先选择要导入到的表单模板。")
            return None
        ext = os.path.splitext(path)[1].lower()
        if ext == ".xls":
            T.show_warning(self.app.root, "暂不支持旧版 .xls", "请在 Excel / WPS 中另存为 .xlsx 或 .csv 后再导入。")
            return None
        if ext not in (".xlsx", ".xlsm", ".csv", ".txt"):
            T.show_warning(self.app.root, "文件格式不支持", "仅支持 .xlsx 或 .csv 文件。")
            return None
        try:
            with open(path, "rb") as fh:
                content = fh.read()
            if not content:
                raise ValueError("文件内容为空")
        except Exception as e:
            T.show_error(self.app.root, "无法读取文件", str(e))
            return None
        try:
            dlg = ImportDialog(self.app, tpl, path, content=content, on_done=self._on_import_done, on_view_records=self._view_imported)
        except ValueError as e:
            T.show_error(self.app.root, "无法读取文件", str(e))
            return None
        self.import_dialog = dlg
        return dlg

    def _on_import_done(self, res):
        self.app.refresh_badge()

    def _view_imported(self, tid):
        self.app.show_page("records", template_id=tid)

    def on_json_import(self):
        """JSON 数据导入：粘贴/选择数据 → 预览 → 提交。"""
        self.json_import_dialog = json_import.JsonDataImportDialog(
            self.app, on_done=lambda tpl, res: self._view_imported(tpl["id"]))
        return self.json_import_dialog

    # ------------------------------------------------------------------ 备份
    def on_backup_export(self):
        return ops.export_backup(self.app)

    def on_restore_pick(self):
        path = T.ask_open_path(self.app.root, "选择备份文件（.json）", ["json"])
        if not path:
            return None
        return self.open_restore_file(path)

    def open_restore_file(self, path):
        try:
            with open(path, "rb") as fh:
                content = fh.read()
            payload = json.loads(content.decode("utf-8-sig"))
        except Exception:
            T.show_error(self.app.root, "无法读取备份文件", "无法解析备份文件，请确认是本程序导出的 .json 备份。")
            return None
        if not isinstance(payload, dict) or payload.get("format") != "inspection-backup":
            T.show_error(self.app.root, "无法读取备份文件", "不是有效的备份文件（请选择由本程序导出的备份 .json 文件）。")
            return None
        self.restore_dialog = RestoreDialog(self.app, payload, path, on_done=self._on_restore_done)
        return self.restore_dialog

    def _on_restore_done(self, stats):
        self.app.apply_app_title(db.get_app_title())
        self.app.refresh_templates()
        self.app.refresh_badge()
        self.app.show_page("io", _force=True)

    # ------------------------------------------------------------------ 数据包迁移
    def on_export_transfer(self):
        return ops.export_transfer_package(self.app)

    def on_import_transfer(self):
        path = T.ask_open_path(self.app.root, "选择数据包文件（.json）", ["json"])
        if not path:
            return None
        return self.import_transfer_file(path)

    def import_transfer_file(self, path):
        try:
            with open(path, "rb") as fh:
                content = fh.read()
            payload = json.loads(content.decode("utf-8-sig"))
        except Exception:
            T.show_error(self.app.root, "无法读取数据包", "无法解析数据包文件，请确认是本程序导出的数据包 .json 文件。")
            return None
        if not isinstance(payload, dict) or payload.get("format") != "inspection-transfer":
            T.show_error(self.app.root, "无法读取数据包", "不是有效的数据包文件（请选择在「设置 → 导出数据包」导出的 .json 文件）。")
            return None
        self.restore_dialog = RestoreDialog(self.app, payload, path, on_done=self._on_restore_done, kind="transfer")
        return self.restore_dialog
