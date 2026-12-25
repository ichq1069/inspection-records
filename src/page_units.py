# -*- coding: utf-8 -*-
"""单位库页面：维护常用单位，供表单下拉单选 / 下拉多选字段引用。"""
import json
import os
import time
import tkinter as tk

import db
import tkutil as T

UNIT_XLSX_HEADERS = ("编号(id)", "单位名称", "营业执照代码", "标签", "联系人", "联系电话", "地址", "备注")


def build_units_export_json(units=None):
    units = db.export_units() if units is None else units
    return {
        "format": "xf-units",
        "version": 1,
        "exported_at": db.now_str(),
        "count": len(units),
        "units": units,
    }


def write_units_export_file(path, units=None):
    """按扩展名导出单位名录（.json / .xlsx / .csv），携带数据库编号 id，便于批量编辑后导回。"""
    units = db.export_units() if units is None else units
    ext = os.path.splitext(path or "")[1].lower()
    if ext == ".json":
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(build_units_export_json(units), fh, ensure_ascii=False, indent=1)
    elif ext in (".xlsx", ".xlsm"):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        wb = Workbook()
        ws = wb.active
        ws.title = "单位名录"
        ws.append(list(UNIT_XLSX_HEADERS))
        for ci in range(1, len(UNIT_XLSX_HEADERS) + 1):
            cell = ws.cell(row=1, column=ci)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1A56DB")
            cell.alignment = Alignment(horizontal="center")
        for u in units:
            ws.append([u.get("id"), u.get("name") or "", u.get("license_code") or "", "、".join(u.get("tags") or []),
                       u.get("contact") or "", u.get("phone") or "", u.get("address") or "", u.get("note") or ""])
        for i, w in enumerate((10, 28, 22, 20, 12, 16, 32, 22), start=1):
            ws.column_dimensions[chr(64 + i)].width = w
        ws.freeze_panes = "A2"
        wb.save(path)
    elif ext == ".csv":
        import csv
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(list(UNIT_XLSX_HEADERS))
            for u in units:
                w.writerow([u.get("id"), u.get("name") or "", u.get("license_code") or "", "、".join(u.get("tags") or []),
                            u.get("contact") or "", u.get("phone") or "", u.get("address") or "", u.get("note") or ""])
    else:
        raise ValueError("仅支持导出 .json / .xlsx / .csv 文件")
    return {"ok": True, "path": path, "count": len(units)}


def parse_units_import_file(path):
    """解析单位名录导入文件（.json / .xlsx / .xlsm / .csv / .txt），返回字典列表。"""
    ext = os.path.splitext(path or "")[1].lower()
    if ext == ".json":
        with open(path, "rb") as fh:
            raw = fh.read()
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except Exception as e:
            raise ValueError("JSON 文件解析失败：%s" % str(e)[:80])
        if isinstance(data, dict):
            units = data.get("units")
            if units is None:
                units = data.get("单位名录")
            if units is None:
                raise ValueError("JSON 文件中未找到单位名录（应为 {\"units\": [...]} 或单位数组）")
        elif isinstance(data, list):
            units = data
        else:
            raise ValueError("JSON 文件内容不是有效的单位名录")
        if not isinstance(units, list):
            raise ValueError("单位名录格式不正确（应为数组）")
        return [u for u in units if isinstance(u, dict)]
    with open(path, "rb") as fh:
        content = fh.read()
    import excel_io
    table = excel_io.parse_table(path, content)
    headers = table.get("headers") or []
    rows = table.get("rows") or []

    def map_header(h):
        s = str(h or "").strip().lower().replace(" ", "").replace("（", "(").replace("）", ")")
        if s in ("id", "编号", "编号(id)", "unit_id", "单位id", "单位编号"):
            return "id"
        if s in ("name", "单位名称", "名称", "单位"):
            return "name"
        if s in ("license_code", "营业执照代码", "统一社会信用代码", "信用代码", "营业执照代码(统一社会信用代码)"):
            return "license_code"
        if s in ("tags", "标签", "单位标签", "tag"):
            return "tags"
        if s in ("contact", "联系人"):
            return "contact"
        if s in ("phone", "联系电话", "电话", "手机"):
            return "phone"
        if s in ("address", "地址"):
            return "address"
        if s in ("note", "备注"):
            return "note"
        return s

    keys = [map_header(h) for h in headers]
    if "name" not in keys and "id" not in keys:
        raise ValueError("未识别到「编号(id)」或「单位名称」列，请使用主程序导出的单位名录模板（表头：编号(id)、单位名称、营业执照代码、标签、联系人、联系电话、地址、备注）")
    out = []
    for r in rows:
        item = {}
        for i, k in enumerate(keys):
            if not k:
                continue
            item[k] = r[i] if i < len(r) else ""
        out.append(item)
    return out


class UnitDialog:
    """新增 / 编辑单位。"""

    def __init__(self, app, unit=None, on_saved=None):
        self.app = app
        self.unit = unit
        self.on_saved = on_saved
        self.saved = None
        self.closed = False
        self.vars = {}
        title = "编辑单位" if unit else "新增单位"
        win = T.make_dialog(app.root, title, 580, 740)
        win.minsize(520, 660)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        line = T.COLORS["line"]
        # 顶部标题区
        header = tk.Frame(win, bg=panel)
        header.pack(fill="x")
        hp = tk.Frame(header, bg=panel)
        hp.pack(fill="x", padx=22, pady=13)
        tk.Label(hp, text="单位库", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True)).pack(anchor="w")
        tk.Label(hp, text=title, bg=panel, fg=T.COLORS["ink"], font=T.f(14, True)).pack(anchor="w", pady=(1, 0))
        tk.Label(hp, text=("修改单位信息后点击「保存修改」" if unit else "填写单位信息，带 * 为必填项"),
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(2, 0))
        tk.Frame(win, bg=line, height=1).pack(fill="x")
        # 底部按钮区先占位，避免窗口较小时按钮被挤出可视范围
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=line, height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=22, pady=12)
        tk.Label(fp, text="输入框内按 Enter 可快速保存", bg=panel, fg=T.COLORS["ink4"], font=T.f(8)).pack(side="left")
        self.btn_save = T.button(fp, "保存修改" if unit else "保存单位", self.save, kind="primary")
        self.btn_save.pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        # 表单主体
        wrap = tk.Frame(win, bg=bg)
        wrap.pack(fill="both", expand=True)
        card = T.card(wrap)
        card.pack(fill="both", expand=True, padx=18, pady=14)
        grid = tk.Frame(card, bg=panel)
        grid.pack(fill="both", expand=True, padx=18, pady=13)
        grid.columnconfigure(0, weight=1, uniform="uf")
        grid.columnconfigure(1, weight=1, uniform="uf")

        def add_entry(key, label, value="", required=False, row=0, col=0, span=2, padx=(0, 0)):
            cell = tk.Frame(grid, bg=panel)
            cell.grid(row=row, column=col, columnspan=span, sticky="ew", padx=padx, pady=(0, 12))
            cell.columnconfigure(0, weight=1)
            tk.Label(cell, text=label + ("  *" if required else ""), bg=panel, fg=T.COLORS["ink2"],
                     font=T.f(9, True), anchor="w").pack(fill="x")
            var = tk.StringVar(value=str(value or ""))
            e = T.entry(cell, textvariable=var)
            e.pack(fill="x", ipady=5, pady=(5, 0))
            e.bind("<Return>", lambda ev: self.save())
            self.vars[key] = var
            return e

        self.name_entry = add_entry("name", "单位名称", (unit or {}).get("name", ""), required=True, row=0, col=0, span=2)
        add_entry("license_code", "营业执照代码 / 统一社会信用代码", (unit or {}).get("license_code", ""), row=1, col=0, span=2)
        add_entry("contact", "联系人", (unit or {}).get("contact", ""), row=2, col=0, span=1, padx=(0, 5))
        add_entry("phone", "联系电话", (unit or {}).get("phone", ""), row=2, col=1, span=1, padx=(5, 0))
        add_entry("address", "地址", (unit or {}).get("address", ""), row=3, col=0, span=2)
        _old_tags = unit.get("tags") if isinstance(unit, dict) else []
        if isinstance(_old_tags, str):
            try:
                _old_tags = db.parse_unit_tags(_old_tags)
            except Exception:
                _old_tags = []
        self.tags = [str(x) for x in (_old_tags or []) if str(x).strip()]
        tag_cell = tk.Frame(grid, bg=panel)
        tag_cell.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        tag_cell.columnconfigure(0, weight=1)
        tk.Label(tag_cell, text="单位标签（输入一个标签后按回车添加，可连续添加多个）", bg=panel, fg=T.COLORS["ink2"],
                 font=T.f(9, True), anchor="w").pack(fill="x")
        trow = tk.Frame(tag_cell, bg=panel)
        trow.pack(fill="x", pady=(5, 0))
        _tag_var = tk.StringVar(value="")
        self.vars["tags"] = _tag_var
        self.tag_entry = T.entry(trow, textvariable=_tag_var)
        self.tag_entry.pack(side="left", fill="x", expand=True, ipady=5)
        self.tag_entry.bind("<Return>", self._on_tag_enter)
        self.tag_entry.bind("<KP_Enter>", self._on_tag_enter)
        T.button(trow, "添加标签", self._on_tag_enter, small=True).pack(side="left", padx=(6, 0))
        lrow = tk.Frame(tag_cell, bg=panel)
        lrow.pack(fill="x", pady=(5, 0))
        self.tag_list = tk.Listbox(lrow, height=3, activestyle="none", font=T.f(9), bg=T.COLORS["panel2"], fg=T.COLORS["ink"],
                                   selectbackground="#dbe7ff", selectforeground="#0f1e35", highlightthickness=1,
                                   highlightbackground=T.COLORS["line2"], bd=0, exportselection=False)
        self.tag_list.pack(side="left", fill="x", expand=True)
        T.button(lrow, "删除选中标签", self._on_tag_delete, small=True).pack(side="left", padx=(6, 0), anchor="n")
        self._refresh_tag_list()
        try:
            _all_tags = db.list_unit_tags()
        except Exception:
            _all_tags = []
        if _all_tags:
            _tag_hint = "已有标签：" + "、".join(t["tag"] for t in _all_tags[:16]) + ("…" if len(_all_tags) > 16 else "")
            _tag_hint += "（回车添加一个标签；每个最多 20 字，最多 30 个）"
        else:
            _tag_hint = "输入后按回车添加一个标签（每个最多 20 字，最多 30 个）；用于表单单位配额按标签筛选（如给宾馆加「宾馆」标签）"
        tk.Label(grid, text=_tag_hint, bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w",
                 justify="left", wraplength=460).grid(row=5, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        note_cell = tk.Frame(grid, bg=panel)
        note_cell.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        note_cell.columnconfigure(0, weight=1)
        tk.Label(note_cell, text="备注", bg=panel, fg=T.COLORS["ink2"], font=T.f(9, True), anchor="w").pack(fill="x")
        self.note_text = T.text_area(note_cell, height=2)
        self.note_text.insert("1.0", str((unit or {}).get("note", "") or ""))
        self.note_text.pack(fill="x", pady=(5, 0))
        self.err = tk.Label(grid, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(9), anchor="w",
                            justify="left", wraplength=420)
        self.err.grid(row=7, column=0, columnspan=2, sticky="ew")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if T.SILENT:
            try:
                win.withdraw()
            except Exception:
                pass
        else:
            try:
                win.grab_set()
                win.focus_set()
                win.after(70, lambda: self.name_entry.focus_set())
            except Exception:
                pass
        app.last_dialog = self

    def _refresh_tag_list(self):
        try:
            self.tag_list.delete(0, "end")
            for _t in self.tags:
                self.tag_list.insert("end", _t)
        except Exception:
            pass

    def _on_tag_enter(self, event=None):
        """在标签输入框按回车（或点「添加标签」）：把当前输入作为一个 / 多个标签加入列表。"""
        raw = (self.vars["tags"].get() or "").strip()
        if raw:
            try:
                tokens = db.normalize_unit_tags(raw, max_count=30)
            except ValueError as e:
                self.err.configure(text=str(e))
                if not T.SILENT:
                    T.show_warning(self.win, "标签格式不正确", str(e))
                return "break"
            for tok in tokens:
                if tok in self.tags:
                    continue
                if len(self.tags) >= 30:
                    self.err.configure(text="每个单位最多 30 个标签")
                    break
                self.tags.append(tok)
            self.vars["tags"].set("")
            self._refresh_tag_list()
            if len(self.tags) < 30:
                self.err.configure(text="")
        return "break"

    def _on_tag_delete(self, event=None):
        try:
            sel = list(self.tag_list.curselection())
        except Exception:
            sel = []
        for idx in sorted(sel, reverse=True):
            try:
                del self.tags[idx]
            except Exception:
                pass
        self._refresh_tag_list()
        return "break"

    def save(self):
        if self.closed:
            return None
        name = (self.vars["name"].get() or "").strip()
        license_code = (self.vars["license_code"].get() or "").strip()
        contact = (self.vars["contact"].get() or "").strip()
        phone = (self.vars["phone"].get() or "").strip()
        address = (self.vars["address"].get() or "").strip()
        note = self.note_text.get("1.0", "end-1c").strip()
        try:
            _pending_tags = db.normalize_unit_tags(self.vars["tags"].get() or "", max_count=30)
        except ValueError as e:
            self.err.configure(text=str(e))
            if not T.SILENT:
                T.show_warning(self.win, "无法保存", str(e))
            return None
        tags = list(self.tags)
        for _t in _pending_tags:
            if _t not in tags:
                tags.append(_t)
        if len(tags) > 30:
            msg = "每个单位最多 30 个标签"
            self.err.configure(text=msg)
            if not T.SILENT:
                T.show_warning(self.win, "无法保存", msg)
            return None
        try:
            if self.unit:
                saved = db.update_unit(self.unit["id"], name, contact, phone, address, note, tags=tags, license_code=license_code)
                msg = "已保存单位「%s」" % saved["name"]
            else:
                saved = db.create_unit(name, contact, phone, address, note, tags=tags, license_code=license_code)
                msg = "已添加单位「%s」" % saved["name"]
        except ValueError as e:
            self.err.configure(text=str(e))
            if not T.SILENT:
                T.show_warning(self.win, "无法保存", str(e))
            return None
        self.saved = saved
        T.toast(self.app.root, msg, "success")
        self.close()
        if self.on_saved:
            self.on_saved(saved)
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


class MergeUnitsDialog:
    """合并单位：选择一个主单位，其他选中单位合并到主单位，并同步更新记录中的单位引用。"""

    def __init__(self, app, units, on_done=None):
        self.app = app
        self.units = list(units or [])
        self.on_done = on_done
        self.result = None
        self.closed = False
        win = T.make_dialog(app.root, "合并单位", 580, 560)
        win.minsize(500, 480)
        self.win = win
        panel = T.COLORS["panel"]
        bg = T.COLORS["bg"]
        line = T.COLORS["line"]
        header = tk.Frame(win, bg=panel)
        header.pack(fill="x")
        hp = tk.Frame(header, bg=panel)
        hp.pack(fill="x", padx=22, pady=13)
        tk.Label(hp, text="单位库", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True)).pack(anchor="w")
        tk.Label(hp, text="合并单位", bg=panel, fg=T.COLORS["ink"], font=T.f(14, True)).pack(anchor="w", pady=(1, 0))
        tk.Label(hp, text="选择一个主单位，其他单位将合并到主单位；记录中引用被合并单位的地方会同步更新为主单位。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(2, 0))
        tk.Frame(win, bg=line, height=1).pack(fill="x")
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=line, height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=22, pady=12)
        tk.Label(fp, text="合并后不可撤销，请确认主单位", bg=panel, fg=T.COLORS["ink4"], font=T.f(8)).pack(side="left")
        self.btn_merge = T.button(fp, "确认合并", self.merge, kind="primary")
        self.btn_merge.pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        wrap = tk.Frame(win, bg=bg)
        wrap.pack(fill="both", expand=True)
        card = T.card(wrap)
        card.pack(fill="both", expand=True, padx=18, pady=14)
        tk.Label(card, text="已选择 %d 个单位，请选择要保留的主单位：" % len(self.units),
                 bg=panel, fg=T.COLORS["ink2"], font=T.f(9, True), anchor="w").pack(fill="x", padx=16, pady=(12, 4))
        self.err = tk.Label(card, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(9), anchor="w", justify="left")
        self.err.pack(fill="x", padx=16, pady=(0, 4))
        scroll = T.Scrollable(card, bg=panel)
        scroll.pack(fill="both", expand=True, padx=8, pady=(0, 10))

        def score(u):
            return sum(1 for k in ("contact", "phone", "address", "note") if str(u.get(k) or "").strip())

        default = max(self.units, key=score) if self.units else None
        self.target_var = tk.StringVar(value=str(default["id"]) if default else "")
        for u in self.units:
            row = tk.Frame(scroll.inner, bg=panel)
            row.pack(fill="x", padx=8, pady=5)
            rb = tk.Radiobutton(row, text=u.get("name") or "", value=str(u["id"]), variable=self.target_var,
                                bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(10, True),
                                anchor="w", highlightthickness=0, bd=0, cursor="hand2")
            rb.pack(anchor="w")
            parts = []
            if str(u.get("contact") or "").strip():
                parts.append("联系人：" + str(u.get("contact")).strip())
            if str(u.get("phone") or "").strip():
                parts.append("电话：" + str(u.get("phone")).strip())
            if str(u.get("address") or "").strip():
                parts.append("地址：" + str(u.get("address")).strip())
            detail = " · ".join(parts) if parts else "暂无联系人 / 电话 / 地址资料"
            tk.Label(row, text=T.truncate(detail, 58), bg=panel, fg=T.COLORS["ink3"], font=T.f(8),
                     anchor="w", justify="left").pack(anchor="w", padx=(24, 0), pady=(1, 0))
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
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

    def merge(self):
        if self.closed:
            return None
        try:
            target_id = int(self.target_var.get())
        except Exception:
            self.err.configure(text="请选择要保留的主单位")
            return None
        sources = [u["id"] for u in self.units if int(u["id"]) != target_id]
        if not sources:
            self.err.configure(text="请至少选择两个单位进行合并")
            return None
        try:
            res = db.merge_units(target_id, sources)
        except ValueError as e:
            self.err.configure(text=str(e))
            if not T.SILENT:
                T.show_warning(self.win, "无法合并", str(e))
            return None
        self.result = res
        T.toast(self.app.root, "已合并 %d 个单位，更新 %d 条记录" % (res.get("merged", 0), res.get("records_updated", 0)), "success")
        self.close()
        if self.on_done:
            self.on_done(res)
        return res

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


class BatchAddUnitsDialog:
    """批量添加单位：每行一个，列用逗号或 Tab 分隔。"""

    def __init__(self, app, on_done=None):
        self.app = app
        self.on_done = on_done
        self.stats = None
        self.closed = False
        win = T.make_dialog(app.root, "批量添加单位", 560, 480)
        win.minsize(480, 380)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=22, pady=(16, 8))
        tk.Label(body, text="批量添加单位", bg=bg, fg=T.COLORS["ink"], font=T.f(12, True), anchor="w").pack(fill="x")
        tk.Label(body, text="每行输入一个单位，可只填单位名称，也可用逗号分隔：单位名称,联系人,电话,地址,备注。重复名称会自动跳过。",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=500).pack(fill="x", pady=(5, 8))
        self.text = T.text_area(body, height=12)
        self.text.pack(fill="both", expand=True)
        self.text.insert("1.0", "示例：某某有限公司,张先生,13800000000,某某路 1 号,重点单位\n")
        self.err = tk.Label(body, text="", bg=bg, fg=T.COLORS["danger"], font=T.f(9), anchor="w", justify="left", wraplength=500)
        self.err.pack(fill="x", pady=(6, 0))
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=22, pady=12)
        self.btn_ok = T.button(fp, "开始添加", self.submit, kind="primary")
        self.btn_ok.pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if T.SILENT:
            try:
                win.withdraw()
            except Exception:
                pass
        else:
            try:
                win.grab_set()
                win.focus_set()
                win.after(70, lambda: self.text.focus_set())
            except Exception:
                pass
        app.last_dialog = self

    def submit(self):
        if self.closed:
            return None
        raw = self.text.get("1.0", "end-1c")
        lines = [ln for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("示例：")]
        if not lines:
            self.err.configure(text="请输入至少一行单位名称")
            return None
        stats = db.bulk_add_units(lines)
        self.stats = stats
        msg = "已添加 %d 个单位，跳过 %d 行" % (stats["added"], stats["skipped"])
        T.toast(self.app.root, msg, "success")
        if stats.get("errors") and not T.SILENT:
            T.ask_ok(self.win, "批量添加完成", msg + "\n\n" + "\n".join(stats["errors"][:15]))
        self.close()
        if self.on_done:
            self.on_done(stats)
        return stats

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


class UnitsPage:
    def __init__(self, app):
        self.app = app
        self.host = app.page_host
        self.units = []
        self.units_by_id = {}
        self.tree = None
        self.unit_dialog = None
        self.merge_dialog = None
        self.batch_dialog = None
        self.search_var = tk.StringVar()
        self._build()
        self.reload()

    def _build(self):
        app = self.app
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        head = tk.Frame(self.frame, bg=bg)
        head.pack(fill="x", pady=(0, 14))
        left = tk.Frame(head, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="单位库", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="录入记录时自动收录「单位」相关字段的值，也可在此手动维护；支持单位标签，供表单下拉字段引用及单位配额按标签筛选",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        T.button(head, "＋ 新增单位", self.on_add, kind="primary").pack(side="right", anchor="n")
        T.button(head, "批量添加", self.on_batch).pack(side="right", anchor="n", padx=(0, 8))
        self.btn_sync = T.button(head, "从记录同步", self.on_sync_from_records)
        self.btn_sync.pack(side="right", anchor="n", padx=(0, 8))

        io_bar = tk.Frame(self.frame, bg=bg)
        io_bar.pack(fill="x", pady=(0, 10))
        tk.Label(io_bar, text="导入 / 导出单位名录：携带编号 id（Excel / JSON / CSV），按编号匹配更新，无编号按名称匹配新增",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left")
        self.btn_export = T.button(io_bar, "导出名录", self.on_export, small=True)
        self.btn_export.pack(side="right")
        self.btn_import = T.button(io_bar, "导入名录", self.on_import, small=True)
        self.btn_import.pack(side="right", padx=(0, 8))

        card = T.card(self.frame)
        card.pack(fill="both", expand=True)
        bar = tk.Frame(card, bg=panel)
        bar.pack(fill="x", padx=16, pady=(12, 8))
        self.search_entry = T.entry(bar, textvariable=self.search_var, width=30)
        self.search_entry.pack(side="left", ipady=5)
        tk.Label(bar, text="搜索名称 / 代码 / 标签 / 备注", bg=panel, fg=T.COLORS["ink4"], font=T.f(8)).pack(side="left", padx=(6, 0))
        self.search_var.trace_add("write", lambda *a: self.reload())
        T.button(bar, "清除", self.clear_search, kind="ghost", small=True).pack(side="left", padx=(6, 0))
        self.hint_label = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.hint_label.pack(side="right")
        self.btn_del = T.button(bar, "删除选中", self.on_delete, kind="danger_ghost", small=True)
        self.btn_del.pack(side="right", padx=(0, 8))
        self.btn_edit = T.button(bar, "编辑", self.on_edit, small=True)
        self.btn_edit.pack(side="right", padx=(0, 6))
        self.btn_merge = T.button(bar, "合并单位", self.on_merge, small=True)
        self.btn_merge.pack(side="right", padx=(0, 6))
        self.sel_label = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.sel_label.pack(side="right", padx=(0, 10))

        frame, tree = T.make_tree(card, ("name", "tags", "license", "contact", "phone", "address", "note", "updated"),
                                  ("单位名称", "标签", "营业执照代码", "联系人", "联系电话", "地址", "备注", "更新时间"),
                                  widths=(160, 110, 150, 75, 100, 145, 115, 105), height=14)
        frame.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self.tree_frame = frame
        self.tree = tree
        tree.bind("<Double-1>", lambda e: self.on_edit())
        tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions())
        self._update_actions()

    def clear_search(self):
        self.search_var.set("")

    def reload(self):
        q = self.search_var.get().strip()
        self.units = db.list_units(q)
        self.units_by_id = {u["id"]: u for u in self.units}
        if self.tree is None:
            return
        self.tree.delete(*self.tree.get_children())
        for u in self.units:
            _utags = "、".join(u.get("tags") or []) or "—"
            self.tree.insert("", "end", iid=str(u["id"]),
                             values=(u["name"], T.truncate(_utags, 18), u.get("license_code") or "—",
                                     u.get("contact") or "—", u.get("phone") or "—",
                                     T.truncate(u.get("address") or "—", 22), T.truncate(u.get("note") or "—", 18),
                                     T.fmt_time(u.get("updated_at"))))
        total = len(db.list_units(""))
        self.hint_label.configure(text=("筛选出 %d 个 / 共 %d 个单位" % (len(self.units), total)) if q else ("共 %d 个单位" % total))
        self._update_actions()

    def _selected_ids(self):
        try:
            return [int(x) for x in self.tree.selection()]
        except Exception:
            return []

    def _update_actions(self):
        if self.tree is None:
            return
        ids = self._selected_ids()
        n = len(ids)
        self.sel_label.configure(text=("已选 %d 个" % n) if n else "")
        T.set_enabled(self.btn_edit, n == 1)
        T.set_enabled(self.btn_del, n >= 1)
        if getattr(self, "btn_merge", None) is not None:
            T.set_enabled(self.btn_merge, n >= 2)

    def on_add(self):
        self.unit_dialog = UnitDialog(self.app, unit=None, on_saved=lambda u: self.reload())
        return self.unit_dialog

    def on_edit(self):
        ids = self._selected_ids()
        if len(ids) != 1:
            return None
        unit = self.units_by_id.get(ids[0])
        if not unit:
            return None
        self.unit_dialog = UnitDialog(self.app, unit=unit, on_saved=lambda u: self.reload())
        return self.unit_dialog

    def on_merge(self):
        ids = self._selected_ids()
        if len(ids) < 2:
            T.show_warning(self.app.root, "合并单位", "请先在列表中按住 Ctrl 或 Shift 选择至少两个需要合并的单位。")
            return None
        units = [self.units_by_id[i] for i in ids if i in self.units_by_id]
        if len(units) < 2:
            return None
        self.merge_dialog = MergeUnitsDialog(self.app, units, on_done=lambda res: self.reload())
        return self.merge_dialog

    def on_batch(self):
        self.batch_dialog = BatchAddUnitsDialog(self.app, on_done=lambda st: self.reload())
        return self.batch_dialog

    def on_sync_from_records(self):
        """扫描现有正式记录，把其中的单位名称补录进单位库。"""
        try:
            res = db.sync_units_from_records()
        except Exception as e:
            T.show_error(self.app.root, "同步失败", "读取记录时发生错误：%s" % e)
            return None
        n = int(res.get("added") or 0)
        if n:
            T.toast(self.app.root, "已从记录同步 %d 个新单位" % n, "success")
        else:
            T.toast(self.app.root, "记录中的单位都已在单位库中", "info")
        self.reload()
        return res

    def on_export(self):
        units = db.export_units()
        if not units:
            T.show_warning(self.app.root, "导出单位名录", "单位库为空，暂无可导出的单位。")
            return None
        path = T.ask_save_path(self.app.root, "导出单位名录（携带编号 id）",
                               "单位名录_%s.xlsx" % time.strftime("%Y%m%d"), "xlsx")
        if not path:
            return None
        try:
            res = write_units_export_file(path, units)
        except Exception as e:
            T.show_error(self.app.root, "导出失败", "导出单位名录时发生错误：%s" % e)
            return None
        T.toast(self.app.root, "已导出 %d 个单位到：%s" % (len(units), path), "success")
        return res

    def on_import(self):
        path = T.ask_open_path(self.app.root, "导入单位名录（Excel / JSON / CSV）", ["xlsx", "json"])
        if not path:
            return None
        try:
            items = parse_units_import_file(path)
        except Exception as e:
            T.show_error(self.app.root, "导入失败", "读取单位名录文件失败：%s" % e)
            return None
        if not items:
            T.toast(self.app.root, "文件中没有可导入的单位", "info")
            return {"total": 0, "added": 0, "updated": 0, "skipped": 0, "errors": []}
        try:
            res = db.import_units(items)
        except Exception as e:
            T.show_error(self.app.root, "导入失败", "导入单位名录时发生错误：%s" % e)
            return None
        msg = "导入完成：新增 %d 个，更新 %d 个" % (res.get("added", 0), res.get("updated", 0))
        if res.get("skipped"):
            msg += "，跳过 %d 个" % res.get("skipped")
        if res.get("errors"):
            lines = []
            for e in (res.get("errors") or [])[:12]:
                lines.append("第 %s 行%s：%s" % (e.get("row"), ("（%s）" % e.get("name")) if e.get("name") else "", e.get("message")))
            if res.get("skipped", 0) > len(res.get("errors") or []):
                lines.append("…其余错误已省略")
            T.show_warning(self.app.root, "部分单位未导入", msg + "\n\n" + "\n".join(lines))
        else:
            T.toast(self.app.root, msg, "success")
        self.reload()
        return res

    def on_delete(self):
        ids = self._selected_ids()
        if not ids:
            return False
        if len(ids) == 1:
            u = self.units_by_id.get(ids[0], {})
            msg = "确定从单位库中删除「%s」吗？\n已引用该单位的记录不受影响。" % u.get("name", "")
        else:
            msg = "确定从单位库中删除选中的 %d 个单位吗？\n已引用这些单位的记录不受影响。" % len(ids)
        if not T.ask_confirm(self.app.root, "删除单位", msg, danger=True):
            return False
        n = db.delete_units(ids)
        T.toast(self.app.root, "已删除 %d 个单位" % n, "success")
        self.reload()
        return True
