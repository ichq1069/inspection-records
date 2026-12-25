# -*- coding: utf-8 -*-
"""JSON 数据导入：直接粘贴/选择 JSON 数据（支持原始记录数组、模板 JSON、.docx/.txt），
解析并预览后提交到新建或已有表单模板。"""
import io
import json
import os
import time
import tkinter as tk
import zipfile
import xml.etree.ElementTree as ET

import db
import json_template as jt
import tkutil as T

NEW_LABEL = "新建表单模板"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_FIELD_KEYS = ("fields", "columns", "字段", "字段列表", "items", "field_list")
_RECORD_KEYS = ("records", "rows", "data", "记录", "记录列表", "数据", "多条记录")
_META_KEYS = ("name", "title", "description", "desc", "模板名称", "模板名", "表单名称", "表单名", "模板说明", "说明")

# 常见平台（安全执法监督检查平台等）字段键名 → 中文标签, 是否在记录列表显示
_KEY_SPECS = {
    "archiving_theme": ("归档主题", False),
    "department_code": ("部门编码", False),
    "unit_type_code": ("场所类型编码", False),
    "type_name": ("检查类型", True),
    "archiving_unit_name": ("受检单位", True),
    "system_code": ("系统编码", False),
    "rectify_code": ("整改编码", False),
    "street_name": ("所属街道", False),
    "detail_type_code": ("明细类型编码", False),
    "checked_start_time": ("检查开始时间", False),
    "department_street_code": ("部门街道编码", False),
    "archiving_unit_address": ("地址", True),
    "region_name": ("所属区域", False),
    "department_level_code": ("部门级别编码", False),
    "department_region_name": ("部门所属区域", False),
    "id": ("来源记录ID", False),
    "organ_code": ("机构编码", False),
    "module_code": ("模块编码", False),
    "recorder": ("检查人", True),
    "_from": ("数据来源标识", False),
    "recorder_id": ("检查人ID", False),
    "department_region_code": ("部门区域编码", False),
    "system_name": ("来源系统", False),
    "department_name": ("所属应急格", True),
    "archiving_time": ("归档时间", True),
    "street_code": ("街道编码", False),
    "_storage_time": ("存储时间", False),
    "unit_type_name": ("场所类型", False),
    "unit_name": ("场所名称", False),
    "rectify_measure": ("检查结果", True),
    "organ_name": ("归档机构", False),
    "department_street_name": ("部门所属街道", False),
    "module_name": ("业务模块", False),
    "type_code": ("类型编码", False),
    "region_code": ("区域编码", False),
}


def _pick(obj, *keys):
    for k in keys:
        if k in obj:
            v = obj.get(k)
            if v is None:
                continue
            if isinstance(v, str) and v.strip() == "":
                continue
            return v
    return None


# ---------------------------------------------------------------------------
# 文件与文本解析
# ---------------------------------------------------------------------------

def read_data_file(path):
    """读取 .json / .txt / .docx 文件中的 JSON 文本。"""
    ext = os.path.splitext(path or "")[1].lower()
    try:
        with open(path, "rb") as fh:
            raw_bytes = fh.read()
    except Exception as e:
        raise ValueError("无法读取文件：%s" % e)
    if not raw_bytes:
        raise ValueError("文件内容为空")
    if ext == ".doc":
        raise ValueError("暂不支持旧版 .doc 文件，请另存为 .docx 或直接复制 JSON 文本粘贴")
    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as z:
                xml = z.read("word/document.xml")
            root = ET.fromstring(xml)
            paras = []
            for p in root.iter(_W + "p"):
                txt = "".join((t.text or "") for t in p.iter(_W + "t")).strip()
                if txt:
                    paras.append(txt)
            return "\n".join(paras)
        except Exception as e:
            raise ValueError("无法读取 Word 文档：%s" % e)
    try:
        return raw_bytes.decode("utf-8-sig")
    except Exception:
        pass
    try:
        return raw_bytes.decode("gb18030")
    except Exception:
        return raw_bytes.decode("utf-8", "replace")


def loads_json_text(text):
    raw = str(text if text is not None else "")
    if raw.startswith("﻿"):
        raw = raw[1:]
    raw = raw.strip()
    if not raw:
        raise ValueError("请先粘贴 JSON 数据，或点击「选择文件…」")
    try:
        return json.loads(raw)
    except Exception as e:
        first_err = e
    for sc, ec in (("[", "]"), ("{", "}")):
        s = raw.find(sc)
        epos = raw.rfind(ec)
        if s >= 0 and epos > s:
            try:
                return json.loads(raw[s:epos + 1])
            except Exception:
                pass
    raise ValueError("JSON 解析失败：%s" % first_err)


def _suggest_name_from_records(raw_records):
    for key in ("archiving_theme", "type_name"):
        vals = []
        total = 0
        for rec in raw_records:
            if isinstance(rec, dict):
                total += 1
                v = str(rec.get(key) or "").strip()
                if v:
                    vals.append(v)
        if vals and total and len(vals) == total and len(set(vals)) == 1:
            base = vals[0]
            if not base.endswith("记录"):
                base = base + "检查记录"
            return base[:40]
    return "JSON导入记录_%s" % time.strftime("%Y%m%d_%H%M")


def _infer_fields_and_records(raw_records):
    keys = []
    seen = set()
    for rec in raw_records:
        if not isinstance(rec, dict):
            continue
        for k in rec.keys():
            s = str(k).strip()
            if s and s not in seen:
                seen.add(s)
                keys.append(s)
    if not keys:
        raise ValueError("JSON 数组应为记录对象列表（每个对象一条记录）")
    fields = []
    used = set()
    key_to_label = {}
    for k in keys:
        spec = _KEY_SPECS.get(k)
        base = str((spec[0] if spec else k) or k).strip() or k
        label = base[:40]
        if label in used:
            suffix = "（%s）" % k
            label = (base[:max(1, 40 - len(suffix))] + suffix) if len(suffix) < 38 else ("字段%d" % (len(fields) + 1))
            n = 2
            while label in used:
                suffix = "_%d" % n
                label = base[:max(1, 40 - len(suffix))] + suffix
                n += 1
        used.add(label)
        key_to_label[k] = label
        show = spec[1] if spec else True
        fields.append({"label": label, "type": "text", "show_in_list": bool(show)})
    new_records = []
    for rec in raw_records:
        if not isinstance(rec, dict):
            new_records.append(rec)
            continue
        nr = {}
        for k, v in rec.items():
            s = str(k).strip()
            nr[key_to_label.get(s, s)] = v
        new_records.append(nr)
    return fields, new_records


def parse_import_payload(raw):
    """解析 JSON 输入文本或对象。

    支持：
    - 原始记录数组 [{...}, {...}]（自动按 JSON 键名生成表单字段）；
    - 对象带 records / rows / 记录 / 数据 数组（可同时带 name / description）；
    - 标准模板 JSON {name, fields, records}；
    - 顶层为字段数组（无记录时会提示）。
    返回 {name, description, fields, records, record_errors, inferred, raw_count}。
    """
    if isinstance(raw, (dict, list)):
        data = raw
    else:
        data = loads_json_text(raw)
    if isinstance(data, dict) and any(k in data for k in _FIELD_KEYS):
        has_rec = _pick(data, *_RECORD_KEYS) is not None
        parsed = jt.parse_template_json(data)
        if not has_rec and not parsed["records"]:
            raise ValueError("JSON 中没有可导入的记录数据（如需创建空表单模板，请使用「JSON→Excel」）")
        if not parsed["records"] and not parsed["record_errors"]:
            raise ValueError("JSON 中没有可导入的记录数据")
        return {
            "name": parsed["name"], "description": parsed["description"], "fields": parsed["fields"],
            "records": parsed["records"], "record_errors": parsed["record_errors"], "inferred": False,
            "raw_count": len(parsed["records"]) + len(parsed["record_errors"]),
        }
    if isinstance(data, dict):
        if not data:
            raise ValueError("JSON 内容为空")
        recs = _pick(data, *_RECORD_KEYS)
        name_hint = _pick(data, "name", "title", "模板名称", "模板名", "表单名称", "表单名") or ""
        desc_hint = _pick(data, "description", "desc", "模板说明", "说明") or ""
        if recs is None:
            if all(str(k).strip() in _META_KEYS for k in data.keys()):
                raise ValueError("JSON 中没有可导入的记录数据")
            raw_records = [data]
        elif isinstance(recs, dict):
            raw_records = [recs]
        elif isinstance(recs, list):
            raw_records = recs
        else:
            raise ValueError("记录列表（records / 数据）应为数组，每项为一条记录")
    elif isinstance(data, list):
        if not data:
            raise ValueError("JSON 数组为空，没有可导入的记录")
        if all(isinstance(x, dict) for x in data) and any(
                ("label" in x or "字段名" in x or "字段名称" in x or "title" in x) and
                ("type" in x or "字段类型" in x or "类型" in x or "options" in x or "选项" in x)
                for x in data[:3]):
            parsed = jt.parse_template_json(data)
            raise ValueError("JSON 中没有可导入的记录数据（检测到的是字段定义；如需创建空表单模板，请使用「JSON→Excel」）")
        raw_records = data
        name_hint = ""
        desc_hint = ""
    else:
        raise ValueError("JSON 顶层应为记录数组（[{...}, {...}]）或对象")
    if not raw_records:
        raise ValueError("JSON 中没有可导入的记录数据")
    if not any(isinstance(x, dict) for x in raw_records):
        raise ValueError("JSON 数组应为记录对象列表（每个对象一条记录）")
    fields, labeled_records = _infer_fields_and_records(raw_records)
    name = str(name_hint).strip()[:40] if str(name_hint).strip() else _suggest_name_from_records(raw_records)
    desc = str(desc_hint).strip()[:300] if str(desc_hint).strip() else ("由 JSON 数据直接导入（%d 条记录）" % len(raw_records))
    parsed = jt.parse_template_json({"name": name, "description": desc, "fields": fields, "records": labeled_records})
    return {
        "name": parsed["name"], "description": parsed["description"], "fields": parsed["fields"],
        "records": parsed["records"], "record_errors": parsed["record_errors"], "inferred": True,
        "raw_count": len(raw_records),
    }


def prepare_preview(parsed, target_tpl=None):
    """按目标模板生成预览数据：target_tpl=None 表示新建模板，否则按字段名称/ID 对应到已有模板。"""
    errors = list(parsed.get("record_errors") or [])
    if target_tpl is None:
        return {"fields": list(parsed["fields"]), "records": list(parsed["records"]), "errors": errors,
                "unmatched": [], "missing": [], "mode": "new"}
    tf = target_tpl.get("fields") or []
    if not tf:
        raise ValueError("目标模板「%s」没有字段，无法导入" % target_tpl.get("name"))
    tgt_by_label = {}
    tgt_by_id = {}
    for f in tf:
        lbl = str(f.get("label") or "").strip().casefold()
        if lbl:
            tgt_by_label[lbl] = f
        if f.get("id"):
            tgt_by_id[f.get("id")] = f
    fmap = {}
    matched_t = set()
    unmatched = []
    for pf in parsed["fields"]:
        lbl = str(pf.get("label") or "").strip().casefold()
        tfld = tgt_by_label.get(lbl) or tgt_by_id.get(pf.get("id"))
        if tfld is not None:
            fmap[pf["id"]] = tfld["id"]
            matched_t.add(tfld["id"])
        else:
            unmatched.append(str(pf.get("label") or pf.get("id") or ""))
    if not fmap:
        raise ValueError("JSON 中的字段与目标模板「%s」的字段名称都不匹配，无法导入。请选择「新建表单模板」，或检查模板字段名。" % target_tpl.get("name"))
    records = []
    map_errors = []
    for idx, rec in enumerate(parsed["records"]):
        data = {}
        for pfid, tfid in fmap.items():
            data[tfid] = rec.get(pfid)
        try:
            clean = db.clean_record_data(target_tpl, data)
        except ValueError as e:
            map_errors.append({"index": idx + 1, "message": str(e)})
            continue
        records.append(clean)
    errors.extend(map_errors)
    missing = [str(f.get("label") or f.get("id") or "") for f in tf if f.get("id") not in matched_t]
    return {"fields": list(tf), "records": records, "errors": errors, "unmatched": unmatched,
            "missing": missing, "mode": "existing"}


# ---------------------------------------------------------------------------
# 对话框
# ---------------------------------------------------------------------------

class JsonDataImportDialog:
    """JSON 数据导入对话框：粘贴/选择 JSON → 解析预览 → 提交导入。"""

    def __init__(self, app, on_done=None):
        self.app = app
        self.on_done = on_done
        self.closed = False
        self.result = None
        self.parsed = None
        self.preview = None
        self.preview_fields = []
        self.preview_records = []
        self.preview_errors = []
        self.tree = None
        self._preview_raw = None
        self.ready = False
        self._last_suggested_name = ""
        self.json_path = None
        self._refresh_templates()

        try:
            _sw, _sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        except Exception:
            _sw, _sh = 1280, 800
        _dw = min(1100, max(920, _sw - 80))
        _dh = min(860, max(640, _sh - 120))
        win = T.make_dialog(app.root, "JSON 数据导入", _dw, _dh)
        win.minsize(900, 620)
        win.resizable(True, True)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]

        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=22, pady=13)
        tk.Label(hp, text="数据导入 · JSON 数据", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(hp, text="JSON 数据导入", bg=panel, fg=T.COLORS["ink"], font=T.f(15, True), anchor="w").pack(fill="x", pady=(1, 0))
        tk.Label(hp, text="直接粘贴 JSON 数据，或选择 .json / .txt / .docx 文件，点击「解析并预览」确认无误后提交导入。支持原始记录数组（[{...},{...}]）、带 records 的对象和标准模板 JSON。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=1000).pack(fill="x", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        tk.Label(fp, text="先解析预览，确认记录与字段无误后再点击「提交导入」", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")
        self.btn_submit = T.button(fp, "提交导入", self.submit, kind="primary")
        self.btn_submit.pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        T.set_enabled(self.btn_submit, False)
        fsep.pack(side="bottom", fill="x")
        foot.pack(side="bottom", fill="x")

        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=20, pady=(12, 6))

        # 导入目标
        opt_card = T.card(body)
        opt_card.pack(fill="x", pady=(0, 10))
        ob = tk.Frame(opt_card, bg=panel)
        ob.pack(fill="x", padx=16, pady=10)
        r1 = tk.Frame(ob, bg=panel)
        r1.pack(fill="x")
        tk.Label(r1, text="导入到", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        target_vals = [NEW_LABEL] + [t["name"] for t in self._templates]
        self.target_var = tk.StringVar(value=NEW_LABEL)
        self.target_combo = T.combo(r1, values=target_vals, width=26, textvariable=self.target_var)
        self.target_combo.pack(side="left", padx=(8, 12))
        self.target_combo.bind("<<ComboboxSelected>>", self._on_target_change)
        tk.Label(r1, text="选择「新建表单模板」会新建表单；选择已有模板则按字段名称对应后追加记录", bg=panel,
                 fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")
        r2 = tk.Frame(ob, bg=panel)
        r2.pack(fill="x", pady=(8, 0))
        tk.Label(r2, text="新模板名称", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.name_var = tk.StringVar()
        self.name_entry = T.entry(r2, textvariable=self.name_var, width=32)
        self.name_entry.pack(side="left", padx=(8, 12), ipady=4)
        tk.Label(r2, text="仅新建模板时使用，可在预览后修改", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")

        # 输入区
        in_card = T.card(body)
        in_card.pack(fill="x", pady=(0, 10))
        ib = tk.Frame(in_card, bg=panel)
        ib.pack(fill="x", padx=16, pady=10)
        bar = tk.Frame(ib, bg=panel)
        bar.pack(fill="x")
        T.button(bar, "选择文件…（.json / .txt / .docx）", self.browse_file, small=True).pack(side="left")
        T.button(bar, "清空", self.clear_text, kind="ghost", small=True).pack(side="left", padx=(6, 0))
        self.file_label = tk.Label(bar, text="未选择文件（可直接把 JSON 文本粘贴到下方）", bg=panel, fg=T.COLORS["ink3"], font=T.f(8))
        self.file_label.pack(side="left", padx=(10, 0))
        self.text = T.text_area(ib, height=5)
        self.text.pack(fill="x", pady=(8, 6))
        act = tk.Frame(ib, bg=panel)
        act.pack(fill="x")
        self.btn_preview = T.button(act, "解析并预览", self.on_preview, kind="primary")
        self.btn_preview.pack(side="left")
        self.err = tk.Label(act, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(9), anchor="w", justify="left", wraplength=780)
        self.err.pack(side="left", padx=(10, 0), fill="x", expand=True)

        # 预览区
        prev_card = T.card(body)
        prev_card.pack(fill="both", expand=True)
        pb = tk.Frame(prev_card, bg=panel)
        pb.pack(fill="both", expand=True, padx=16, pady=10)
        self.summary_label = tk.Label(pb, text="预览", bg=panel, fg=T.COLORS["ink"], font=T.f(10, True), anchor="w")
        self.summary_label.pack(fill="x")
        self.detail_label = tk.Label(pb, text="粘贴或选择 JSON 后，点击「解析并预览」查看解析结果。", bg=panel,
                                     fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=960)
        self.detail_label.pack(fill="x", pady=(2, 6))
        self.tree_holder = tk.Frame(pb, bg=panel)
        self.tree_holder.pack(fill="both", expand=True)
        self._set_placeholder("等待解析预览…")

        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        win.bind("<Control-Return>", lambda e: (self.submit(), "break")[1])
        try:
            T.ensure_wheel_binding(app.root)
        except Exception:
            pass
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
                win.after(60, lambda: self.text.focus_set())
            except Exception:
                pass
        app.last_dialog = self

    # ------------------------------------------------------------------ 辅助
    def _refresh_templates(self):
        self._templates = db.list_templates()
        self._tpl_by_name = {t["name"]: t for t in self._templates}

    def _set_err(self, text, ok=False):
        try:
            self.err.configure(text=text, fg=(T.COLORS["success"] if ok else T.COLORS["danger"]))
        except Exception:
            pass

    def _set_placeholder(self, text):
        for ch in self.tree_holder.winfo_children():
            ch.destroy()
        self.tree = None
        tk.Label(self.tree_holder, text=text, bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9)).pack(pady=26)

    def _clear_preview(self, placeholder="粘贴或选择 JSON 后，点击「解析并预览」查看解析结果。"):
        self.parsed = None
        self.preview = None
        self.preview_fields = []
        self.preview_records = []
        self.preview_errors = []
        self._preview_raw = None
        self.ready = False
        T.set_enabled(self.btn_submit, False)
        self.summary_label.configure(text="预览")
        self.detail_label.configure(text=placeholder, fg=T.COLORS["ink3"])
        self._set_placeholder(placeholder if placeholder else "等待解析预览…")

    def _unique_name(self, base):
        base = str(base or "JSON导入记录").strip()[:40] or "JSON导入记录"
        names = {t["name"] for t in db.list_templates()}
        if base not in names:
            return base
        i = 2
        while True:
            suffix = "（%d）" % i
            cand = base[:max(1, 40 - len(suffix))] + suffix
            if cand not in names:
                return cand
            i += 1

    def _on_target_change(self, event=None):
        target = self.target_var.get()
        if target == NEW_LABEL:
            try:
                self.name_entry.configure(state="normal")
            except Exception:
                pass
        else:
            try:
                self.name_entry.configure(state="disabled")
            except Exception:
                pass
        raw = ""
        try:
            raw = self.text.get("1.0", "end-1c").strip()
        except Exception:
            pass
        if raw:
            self.on_preview()
        else:
            self._clear_preview()

    # ------------------------------------------------------------------ 文件/文本
    def browse_file(self):
        return self.load_file(None)

    def load_file(self, path=None):
        if self.closed:
            return None
        if path is None:
            path = T.ask_open_path(self.win, "选择 JSON / 文本 / Word 文件", ["json_data"])
            if not path:
                return None
        try:
            raw = read_data_file(path)
        except ValueError as e:
            self._set_err("无法读取文件：%s" % e)
            if not T.SILENT:
                T.show_error(self.win, "无法读取文件", str(e))
            return None
        self.text.delete("1.0", "end")
        self.text.insert("1.0", raw)
        self.json_path = path
        try:
            self.file_label.configure(text="已选择：%s" % os.path.basename(path))
        except Exception:
            pass
        self.name_var.set("")
        self._last_suggested_name = ""
        self._set_err("")
        self.on_preview()
        return raw

    def clear_text(self):
        try:
            self.text.delete("1.0", "end")
        except Exception:
            pass
        self.name_var.set("")
        self._last_suggested_name = ""
        self.json_path = None
        try:
            self.file_label.configure(text="未选择文件（可直接把 JSON 文本粘贴到下方）")
        except Exception:
            pass
        self._set_err("")
        self._clear_preview()

    # ------------------------------------------------------------------ 预览
    def on_preview(self):
        if self.closed:
            return None
        raw = self.text.get("1.0", "end-1c")
        try:
            parsed = parse_import_payload(raw)
        except ValueError as e:
            self._set_err(str(e))
            self._clear_preview("解析失败，请修改 JSON 内容后重新解析。")
            return None
        target_name = self.target_var.get()
        target_tpl = None
        if target_name != NEW_LABEL:
            self._refresh_templates()
            target_tpl = self._tpl_by_name.get(target_name)
            if target_tpl is None:
                self._set_err("找不到目标模板「%s」，请重新选择" % target_name)
                self._clear_preview("目标模板不存在，请重新选择导入目标。")
                return None
        try:
            preview = prepare_preview(parsed, target_tpl)
        except ValueError as e:
            self._set_err(str(e))
            self._clear_preview("无法对应目标模板，请检查或选择其他导入目标。")
            return None
        fields = preview["fields"]
        records = preview["records"]
        errors = preview["errors"]
        if target_tpl is None:
            cur = (self.name_var.get() or "").strip()
            if not cur or cur == self._last_suggested_name:
                sug = self._unique_name(parsed.get("name") or "JSON导入记录")
                self.name_var.set(sug)
                self._last_suggested_name = sug
        n_rec = len(records)
        n_err = len(errors)
        total = int(parsed.get("raw_count") or (n_rec + n_err))
        self.summary_label.configure(text="预览：共 %d 条记录，可导入 %d 条%s，字段 %d 个" % (
            total, n_rec, ("，跳过 %d 条" % n_err) if n_err else "", len(fields)))
        parts = []
        if target_tpl is None:
            parts.append("导入方式：新建表单模板「%s」" % ((self.name_var.get() or "").strip() or "未命名"))
            if parsed.get("inferred"):
                parts.append("已根据 JSON 中的键名自动生成 %d 个字段（可提交后在「表单设计」中修改字段名）" % len(parsed["fields"]))
            else:
                parts.append("按 JSON 中定义的 %d 个字段" % len(parsed["fields"]))
        else:
            parts.append("导入方式：追加到已有模板「%s」" % target_tpl["name"])
            unmatched = preview.get("unmatched") or []
            if unmatched:
                ex = "、".join(unmatched[:4]) + ("…" if len(unmatched) > 4 else "")
                parts.append("忽略 %d 个未匹配字段（%s）" % (len(unmatched), ex))
            missing = preview.get("missing") or []
            if missing:
                ex = "、".join(missing[:3]) + ("…" if len(missing) > 3 else "")
                parts.append("目标模板有 %d 个字段未提供（%s），将留空" % (len(missing), ex))
        detail = "；".join(parts) + "。"
        if errors:
            err_txt = "；".join("第 %s 条：%s" % (e.get("index"), e.get("message")) for e in errors[:3])
            if len(errors) > 3:
                err_txt += "；……共 %d 条" % len(errors)
            detail += "  跳过原因：" + err_txt
        self.detail_label.configure(text=detail, fg=(T.COLORS["danger"] if errors else T.COLORS["ink3"]))
        self.parsed = parsed
        self.preview = preview
        self._preview_raw = raw
        self.preview_fields = fields
        self.preview_records = records
        self.preview_errors = errors
        self._rebuild_tree(fields, records)
        self.ready = n_rec > 0
        T.set_enabled(self.btn_submit, self.ready)
        if n_rec <= 0:
            self._set_err("没有可导入的有效记录，请查看上面的跳过原因")
        else:
            self._set_err("")
        return preview

    def _calc_width(self, field, records):
        def _w(s):
            return sum(2 if ord(ch) > 127 else 1 for ch in str(s))
        best = _w(field.get("label") or "") + 6
        for rec in records[:25]:
            v = T.plain_value(field, rec.get(field.get("id")))
            if v:
                first = str(v).splitlines()[0] if str(v).splitlines() else str(v)
                best = max(best, _w(first) + 3)
        return max(80, min(230, int(best * 7 + 12)))

    def _rebuild_tree(self, fields, records):
        for ch in self.tree_holder.winfo_children():
            ch.destroy()
        self.tree = None
        if not fields:
            self._set_placeholder("没有可预览的字段")
            return
        cols = ["c_idx"] + ["c_%d" % i for i in range(len(fields))]
        heads = ["#"] + [str(f.get("label") or "") for f in fields]
        widths = [46] + [self._calc_width(f, records) for f in fields]
        anchors = ["center"] + ["w"] * len(fields)
        frame, tree = T.make_tree(self.tree_holder, cols, heads, widths=widths, anchors=anchors,
                                  height=12, selectmode="browse", stretch=False)
        frame.pack(fill="both", expand=True)
        self.tree = tree
        for ri, rec in enumerate(records[:300]):
            vals = [str(ri + 1)]
            for f in fields:
                v = T.plain_value(f, rec.get(f.get("id")))
                txt = str(v).replace("\r", " ").replace("\n", " ")
                vals.append(T.truncate(txt, 120))
            tree.insert("", "end", values=vals)

    # ------------------------------------------------------------------ 提交
    def submit(self):
        if self.closed:
            return None
        if not getattr(self, "ready", False) or self.parsed is None or self.preview is None:
            self._set_err("请先点击「解析并预览」，确认有可导入的记录后再提交")
            return None
        try:
            raw_now = self.text.get("1.0", "end-1c")
        except Exception:
            raw_now = ""
        if self._preview_raw is None or raw_now.strip() != str(self._preview_raw).strip():
            self._set_err("JSON 内容已修改，请重新点击「解析并预览」")
            return None
        records = self.preview.get("records") or []
        errors = self.preview.get("errors") or []
        if not records:
            self._set_err("没有可导入的有效记录")
            return None
        target = self.target_var.get()
        tpl = None
        imported = 0
        if target == NEW_LABEL:
            name = (self.name_var.get() or "").strip()
            if not name:
                self._set_err("请填写新模板名称")
                return None
            if len(name) > 40:
                self._set_err("新模板名称不能超过 40 个字")
                return None
            try:
                tpl = db.create_template(name, self.parsed.get("description") or "", self.parsed["fields"])
            except ValueError as e:
                self._set_err("无法创建模板：%s" % e)
                return None
            except Exception as e:
                self._set_err("创建模板失败：%s" % e)
                return None
            try:
                imported = db.bulk_create_records(tpl["id"], records, note="通过 JSON 数据导入新增")
            except Exception as e:
                try:
                    db.delete_template(tpl["id"])
                except Exception:
                    pass
                self._set_err("导入记录失败：%s" % e)
                return None
        else:
            self._refresh_templates()
            tpl = self._tpl_by_name.get(target)
            if tpl is None:
                self._set_err("目标模板「%s」不存在，请重新选择" % target)
                return None
            try:
                imported = db.bulk_create_records(tpl["id"], records, note="通过 JSON 数据导入新增")
            except Exception as e:
                self._set_err("导入记录失败：%s" % e)
                return None
        try:
            tpl = db.get_template(tpl["id"])
        except Exception:
            pass
        self.result = {"template": tpl, "imported": imported, "skipped": len(errors),
                       "errors": errors, "skipped_errors": errors}
        msg = "已导入 %d 条记录到「%s」" % (imported, tpl["name"])
        if errors:
            msg += "（跳过 %d 条）" % len(errors)
        T.toast(self.app.root, msg, "success")
        self.close()
        if self.on_done is not None:
            try:
                self.on_done(tpl, self.result)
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
