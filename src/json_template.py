# -*- coding: utf-8 -*-
"""JSON 转 Excel 表单模板：解析 JSON 字段定义，生成为软件表单模板并导出 .xlsx 表单模板。"""
import json
import os
import re
import tkinter as tk

import db
import excel_io
import ops
import tkutil as T

_TYPE_ALIASES = {
    "text": "text", "string": "text", "str": "text", "input": "text",
    "单行文本": "text", "文本": "text", "单行": "text", "单行文本框": "text", "文本框": "text",
    "textarea": "textarea", "text_area": "textarea", "multiline": "textarea",
    "多行文本": "textarea", "长文本": "textarea", "多行": "textarea", "文本域": "textarea", "多行文本框": "textarea",
    "number": "number", "int": "number", "integer": "number", "float": "number", "数字": "number", "数值": "number",
    "date": "date", "日期": "date", "datepicker": "date", "日期选择": "date",
    "select": "select", "dropdown": "select", "下拉": "select", "下拉单选": "select", "下拉框": "select", "下拉选择": "select",
    "radio": "radio", "单选": "radio", "单选框": "radio",
    "checkbox": "checkbox", "多选": "checkbox", "复选框": "checkbox", "多选框": "checkbox",
    "multiselect": "multiselect", "multi_select": "multiselect", "multi-select": "multiselect",
    "下拉多选": "multiselect", "下拉多选（可搜索）": "multiselect", "下拉多选(可搜索)": "multiselect",
    "可搜索多选": "multiselect", "多选下拉": "multiselect", "可搜索下拉多选": "multiselect",
    "searchable_select": "multiselect", "searchable_multiselect": "multiselect",
    "unit": "unit", "unitinfo": "unit", "unit_info": "unit", "unit-info": "unit", "单位信息": "unit",
    "单位信息字段": "unit", "单位资料": "unit", "单位": "unit",
    "image": "image", "img": "image", "photo": "image", "picture": "image", "图片": "image", "照片": "image",
    "图片字段": "image", "图片上传": "image", "图像": "image",
    "file": "file", "files": "file", "attachment": "file", "attachments": "file",
    "附件": "file", "文件": "file", "附件字段": "file", "附件上传": "file",
}


def _norm_key(s):
    return str(s if s is not None else "").strip().lower().replace(" ", "").replace("_", "").replace("-", "")


_TYPE_MAP = {}
for _k, _v in _TYPE_ALIASES.items():
    _TYPE_MAP[_norm_key(_k)] = _v


def resolve_type(value, has_options=False):
    k = _norm_key(value)
    if not k:
        return "select" if has_options else "text"
    if k in _TYPE_MAP:
        return _TYPE_MAP[k]
    if k in ("unit", "unitinfo", "unit_info", "unit-info") or "单位信息" in k or "单位资料" in k:
        return "unit"
    if k in ("image", "img", "photo", "picture", "images", "photos") or any(x in k for x in ("图片", "照片", "图像")):
        return "image"
    if k in ("file", "files", "attachment", "attachments") or any(x in k for x in ("附件", "文件")):
        return "file"
    if ("多选" in k and ("下拉" in k or "搜索" in k)) or "multiselect" in k:
        return "multiselect"
    if "下拉" in k or "select" in k or "combo" in k:
        return "select"
    if "多选" in k or "复选" in k or "checkbox" in k:
        return "checkbox"
    if "单选" in k or "radio" in k:
        return "radio"
    if "日期" in k or "date" in k:
        return "date"
    if "数字" in k or "数值" in k or "number" in k:
        return "number"
    if "多行" in k or "长文本" in k or "textarea" in k:
        return "textarea"
    if has_options:
        return "select"
    return "text"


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


def _to_bool(v, default=False):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    s = str(v if v is not None else "").strip().lower()
    if s in ("true", "1", "yes", "y", "是", "必填", "需要", "on", "√"):
        return True
    if s in ("false", "0", "no", "n", "否", "选填", "不需要", "off"):
        return False
    return default


def _split_options(raw):
    if raw is None:
        return []
    if isinstance(raw, str):
        return [s.strip() for s in re.split(r"[,，、;；\n\r]+", raw) if s.strip()]
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return []


def _field_from_obj(obj, idx):
    if isinstance(obj, str):
        return {"label": obj.strip(), "type": "text"}
    if not isinstance(obj, dict):
        raise ValueError("第 %d 个字段格式不正确" % (idx + 1))
    label = _pick(obj, "label", "title", "name", "字段名", "字段名称", "名称", "列名")
    if label is None or not str(label).strip():
        raise ValueError("第 %d 个字段缺少字段名称（label / 字段名）" % (idx + 1))
    raw_type = _pick(obj, "type", "字段类型", "类型", "field_type", "kind")
    options = _split_options(_pick(obj, "options", "choices", "选项", "可选值", "枚举"))
    ftype = resolve_type(raw_type, has_options=bool(options))
    f = {"label": str(label).strip(), "type": ftype, "options": options}
    req = _pick(obj, "required", "必填", "是否必填", "mandatory")
    if req is not None:
        f["required"] = _to_bool(req)
    src = _pick(obj, "source", "选项来源", "来源")
    if src is not None and (str(src).strip().lower() == "units" or "单位" in str(src)):
        if ftype in ("select", "multiselect"):
            f["source"] = "units"
    default = _pick(obj, "default", "默认值", "默认")
    if default is not None:
        if ftype in ("checkbox", "multiselect") and isinstance(default, str):
            f["default"] = _split_options(default)
        else:
            f["default"] = default
    ph = _pick(obj, "placeholder", "输入提示", "提示")
    if ph is not None:
        f["placeholder"] = str(ph)
    help_txt = _pick(obj, "help", "说明", "填写说明", "帮助", "description", "备注")
    if help_txt is not None:
        f["help"] = str(help_txt)
    show = _pick(obj, "show_in_list", "列表显示", "列表可见", "showInList")
    if show is not None:
        f["show_in_list"] = _to_bool(show)
    else:
        f["show_in_list"] = ftype in ("text", "number", "date", "select", "radio", "unit")
    remind = _pick(obj, "remind", "到期提醒", "提醒")
    if ftype == "date":
        f["remind"] = _to_bool(remind) if remind is not None else False
    else:
        f["remind"] = False
    raw_id = _pick(obj, "id", "key", "field_id", "字段ID", "字段id", "字段编号")
    if raw_id is not None and str(raw_id).strip():
        f["id"] = str(raw_id).strip()
    if ftype == "unit":
        um = _pick(obj, "unit_modes", "子项设置", "子项模式")
        if isinstance(um, dict):
            f["unit_modes"] = um
    return f


_RECORD_KEYS = ("records", "rows", "data", "记录", "记录列表", "数据", "多条记录")
_IGNORE_RECORD_KEYS = ("id", "recordid", "记录id", "序号")


def _field_key_lookup(fields):
    lookup = {}
    for f in fields:
        for k in (f.get("label"), f.get("id")):
            if k is not None and str(k).strip():
                lookup[str(k).strip().casefold()] = f["id"]
    return lookup


def _record_value_for_field(f, v):
    t = f["type"]
    label = f["label"]
    if t == "unit":
        if v is None:
            return {}
        if isinstance(v, dict):
            def _pick(*keys):
                for k in keys:
                    if k in v and v.get(k) is not None:
                        return str(v.get(k)).strip()
                return ""
            return {"name": _pick("name", "unit_name", "单位名称", "名称"),
                    "address": _pick("address", "单位地址", "地址"),
                    "contact": _pick("contact", "单位联系人", "联系人"),
                    "phone": _pick("phone", "单位联系电话", "联系电话", "电话")}
        if isinstance(v, list):
            return "、".join(str(x).strip() for x in v if str(x).strip())
        return str(v).strip()
    if t in ("image", "file"):
        return []
    if t in ("checkbox", "multiselect"):
        if v is None:
            return []
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        if isinstance(v, dict):
            raise ValueError("字段「%s」的值格式不正确，应为文本或数组" % label)
        return str(v).strip()
    if v is None:
        return ""
    if isinstance(v, dict):
        raise ValueError("字段「%s」的值格式不正确" % label)
    if t == "number":
        if isinstance(v, bool):
            return str(v)
        if isinstance(v, (int, float)):
            return v
        return str(v).replace(",", "").replace("，", "").strip()
    if isinstance(v, list):
        return "、".join(str(x).strip() for x in v if str(x).strip())
    if isinstance(v, bool):
        return "是" if v else "否"
    s = str(v).strip()
    if t == "date" and s:
        return T.normalize_date_text(s)
    return s


def _parse_records(fields, raw_records):
    """解析 JSON 中的 records 数组：返回 (通过校验的记录列表, 错误列表)。

    每条记录为「字段名/字段 id: 值」对象；未知字段、缺必填、日期/数字/选项不合法会被记录到错误列表并跳过。
    """
    if raw_records is None:
        return [], []
    if isinstance(raw_records, dict):
        raw_records = [raw_records]
    if not isinstance(raw_records, list):
        raise ValueError("记录列表（records）应为数组，每项为一条记录")
    lookup = _field_key_lookup(fields)
    by_id = {f["id"]: f for f in fields}
    pseudo = {"fields": fields}
    records, errors = [], []
    for idx, item in enumerate(raw_records):
        row_no = idx + 1
        if not isinstance(item, dict):
            errors.append({"index": row_no, "message": "记录格式不正确，应为「字段名: 值」对象"})
            continue
        mapped = {}
        unknown = []
        bad_value = None
        for k, v in item.items():
            key = str(k).strip().casefold()
            if not key:
                continue
            fid = lookup.get(key)
            if fid is None:
                if key in _IGNORE_RECORD_KEYS:
                    continue
                unknown.append(str(k).strip())
                continue
            try:
                mapped[fid] = _record_value_for_field(by_id[fid], v)
            except ValueError as e:
                bad_value = str(e)
                break
        if bad_value:
            errors.append({"index": row_no, "message": bad_value})
            continue
        if unknown:
            errors.append({"index": row_no, "message": "包含未知字段：%s" % "、".join(unknown[:5])})
            continue
        try:
            clean = db.clean_record_data(pseudo, mapped)
        except ValueError as e:
            errors.append({"index": row_no, "message": str(e)})
            continue
        records.append(clean)
    return records, errors


def parse_template_json(raw):
    """解析 JSON 文本或对象为模板定义 {"name", "description", "fields"（已规范化）}。"""
    if isinstance(raw, (dict, list)):
        data = raw
    else:
        text = str(raw if raw is not None else "")
        if text.startswith("\ufeff"):
            text = text[1:]
        text = text.strip()
        if not text:
            raise ValueError("请先粘贴或选择 JSON 内容")
        try:
            data = json.loads(text)
        except Exception as e:
            raise ValueError("JSON 解析失败：%s" % e)
    name = ""
    desc = ""
    raw_records = None
    if isinstance(data, list):
        raw_fields = data
    elif isinstance(data, dict):
        if isinstance(data.get("template"), dict) and not any(
                k in data for k in ("fields", "columns", "字段", "字段列表", "items")):
            outer = data
            inner = dict(data["template"])
            if not inner.get("name") and outer.get("name"):
                inner["name"] = outer.get("name")
            if not inner.get("description") and outer.get("description"):
                inner["description"] = outer.get("description")
            if _pick(inner, *_RECORD_KEYS) is None:
                outer_records = _pick(outer, *_RECORD_KEYS)
                if outer_records is not None:
                    inner["records"] = outer_records
            data = inner
        name = _pick(data, "name", "title", "模板名称", "模板名", "表单名称", "表单名", "form_name") or ""
        desc = _pick(data, "description", "desc", "模板说明", "说明", "备注") or ""
        raw_fields = _pick(data, "fields", "columns", "字段", "字段列表", "items", "field_list")
        if raw_fields is None:
            raise ValueError("JSON 中未找到字段列表（fields / 字段）")
        raw_records = _pick(data, *_RECORD_KEYS)
    else:
        raise ValueError("JSON 顶层应为对象或字段数组")
    if not isinstance(raw_fields, list):
        raise ValueError("字段列表（fields）应为数组")
    if not raw_fields:
        raise ValueError("字段列表不能为空")
    parsed_fields = [_field_from_obj(o, i) for i, o in enumerate(raw_fields)]
    fields = db.normalize_fields(parsed_fields)
    records, record_errors = _parse_records(fields, raw_records)
    if not str(name).strip():
        name = "JSON表单模板"
    name = str(name).strip()[:40]
    desc = str(desc or "").strip()[:300]
    return {"name": name, "description": desc, "fields": fields, "records": records, "record_errors": record_errors}


def sample_template_json():
    payload = {
        "name": "日常检查记录",
        "description": "由 JSON 转换生成的示例表单模板",
        "fields": [
            {"label": "检查日期", "type": "date", "required": True, "default": "@today"},
            {"label": "受检单位", "type": "text", "required": True},
            {"label": "责任单位", "type": "select", "source": "units"},
            {"label": "涉及单位", "type": "multiselect", "source": "units"},
            {"label": "检查类别", "type": "select", "options": ["日常检查", "专项检查", "综合检查"], "default": "日常检查"},
            {"label": "隐患类别", "type": "multiselect", "options": ["消防", "用电", "设备", "环境"]},
            {"label": "检查结果", "type": "radio", "options": ["合格", "基本合格", "不合格"], "required": True},
            {"label": "整改期限", "type": "date", "remind": True},
            {"label": "备注", "type": "textarea"}
        ],
        "records": [
            {
                "检查日期": "2026-12-24",
                "受检单位": "示例单位甲",
                "责任单位": "示例单位甲",
                "涉及单位": ["示例单位甲", "示例单位乙"],
                "检查类别": "日常检查",
                "隐患类别": ["消防", "用电"],
                "检查结果": "合格",
                "整改期限": "2027-01-10",
                "备注": "示例记录一：现场检查情况正常"
            },
            {
                "检查日期": "2026-12-25",
                "受检单位": "示例单位乙",
                "责任单位": "示例单位乙",
                "涉及单位": "示例单位乙、示例单位甲",
                "检查类别": "专项检查",
                "隐患类别": ["设备"],
                "检查结果": "不合格",
                "整改期限": "2027-01-05",
                "备注": "示例记录二：已下达整改通知"
            }
        ]
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


class JsonToExcelTemplateDialog:
    """JSON 转 Excel 表单模板对话框。"""

    def __init__(self, app, on_created=None):
        self.app = app
        self.on_created = on_created
        self.closed = False
        self.result = None
        self.json_path = None
        win = T.make_dialog(app.root, "JSON 转 Excel 表单模板", 790, 730)
        win.minsize(690, 610)
        win.resizable(True, True)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]

        # 页头
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=24, pady=15)
        tk.Label(hp, text="表单创建 · JSON 转 Excel 模板", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(hp, text="JSON 转 Excel 表单模板", bg=panel, fg=T.COLORS["ink"], font=T.f(15, True), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(hp, text="粘贴或选择 JSON 定义，一键生成 Excel 表单模板（含表单结构、填写记录与填写说明），并可同时创建为软件中的表单模板；JSON 中可附带 records 多条记录，会预填到「填写记录」并在创建模板时一并导入软件。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=680).pack(fill="x", pady=(4, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        # 底部按钮栏
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=24, pady=12)
        tk.Label(fp, text="Excel 包含：Sheet1 表单模板结构 · Sheet2 填写记录（可预填 records） · Sheet3 填写说明", bg=panel,
                 fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")
        self.btn_convert = T.button(fp, "转换 JSON → Excel", self.convert, kind="primary")
        self.btn_convert.pack(side="right")
        self.btn_cancel = T.button(fp, "取消", self.close)
        self.btn_cancel.pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")

        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=22, pady=14)

        def card_head(parent, title, desc=""):
            inner = tk.Frame(parent, bg=panel)
            inner.pack(fill="both", expand=True, padx=18, pady=12)
            hr = tk.Frame(inner, bg=panel)
            hr.pack(fill="x")
            tk.Frame(hr, bg=T.COLORS["gold"], width=3, height=14).pack(side="left")
            tk.Label(hr, text=title, bg=panel, fg=T.COLORS["ink"], font=T.f(10, True)).pack(side="left", padx=(8, 0))
            if desc:
                tk.Label(inner, text=desc, bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left",
                         wraplength=680).pack(fill="x", pady=(5, 0))
            return inner

        # 1) 模板信息
        c1 = T.card(body)
        c1.pack(fill="x", pady=(0, 10))
        b1 = card_head(c1, "模板信息", "留空则使用 JSON 中的 name / description；名称与说明会写入生成的 Excel 与软件表单模板。")
        r1 = tk.Frame(b1, bg=panel)
        r1.pack(fill="x", pady=(9, 0))
        tk.Label(r1, text="模板名称", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.name_var = tk.StringVar()
        T.entry(r1, textvariable=self.name_var, width=24).pack(side="left", padx=(8, 12), ipady=4)
        tk.Label(r1, text="模板说明", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(side="left")
        self.desc_var = tk.StringVar()
        T.entry(r1, textvariable=self.desc_var).pack(side="left", padx=(8, 0), fill="x", expand=True, ipady=4)

        # 2) JSON 内容（可扩展）
        c2 = T.card(body)
        c2.pack(fill="both", expand=True, pady=(0, 10))
        b2 = card_head(c2, "JSON 内容", '支持 {"name": "模板名称", "fields": [...], "records": [{...}, {...}]} 或直接传入字段数组；records 可选，每条记录按「字段名: 值」填写（字段名也可用字段 id）；字段名可用 label/title/name/字段名，类型可用英文或中文（单行文本、多行文本、数字、日期、下拉单选、单选、多选、下拉多选）。')
        bar2 = tk.Frame(b2, bg=panel)
        bar2.pack(fill="x", pady=(8, 6))
        self.btn_load = T.button(bar2, "选择 JSON 文件…", self.browse_json, small=True)
        self.btn_load.pack(side="left")
        self.btn_sample = T.button(bar2, "填入示例", self.fill_sample, kind="ghost", small=True)
        self.btn_sample.pack(side="left", padx=(6, 0))
        self.btn_clear = T.button(bar2, "清空", self.clear_text, kind="ghost", small=True)
        self.btn_clear.pack(side="left", padx=(4, 0))
        self.file_label = tk.Label(bar2, text="未选择文件", bg=panel, fg=T.COLORS["ink3"], font=T.f(8))
        self.file_label.pack(side="left", padx=(10, 0))
        self.text = T.text_area(b2, height=11)
        self.text.pack(fill="both", expand=True)

        # 3) 选项
        c3 = T.card(body)
        c3.pack(fill="x", pady=(0, 4))
        b3 = tk.Frame(c3, bg=panel)
        b3.pack(fill="x", padx=18, pady=10)
        self.create_var = tk.BooleanVar(value=True)
        tk.Checkbutton(b3, text="同时在软件中创建表单模板（JSON 带 records 时一并导入；关闭则只生成 Excel）", variable=self.create_var,
                       bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), anchor="w",
                       highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w")
        self.err = tk.Label(b3, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(9), anchor="w", justify="left", wraplength=690)
        self.err.pack(fill="x", pady=(4, 0))
        # 选项卡片固定在底部，JSON 文本框占满剩余空间（避免小屏时选项被裁剪）
        c3.pack_forget()
        c3.pack(side="bottom", fill="x", pady=(0, 4))
        c2.pack_forget()
        c2.pack(fill="both", expand=True, pady=(0, 10))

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
            self.err.configure(text=text, fg=(T.COLORS["success"] if ok else T.COLORS["danger"]))
        except Exception:
            pass

    def _peek_meta(self, raw):
        try:
            parsed = parse_template_json(raw)
        except Exception:
            return None
        try:
            if not (self.name_var.get() or "").strip():
                self.name_var.set(parsed["name"])
            if not (self.desc_var.get() or "").strip():
                self.desc_var.set(parsed["description"])
        except Exception:
            pass
        return parsed

    def load_file(self, path=None):
        if path is None:
            path = T.ask_open_path(self.app.root, "选择 JSON 文件", ["json"])
            if not path:
                return None
        try:
            with open(path, "rb") as fh:
                raw_bytes = fh.read()
        except Exception as e:
            self._set_err("无法读取文件：%s" % e)
            T.show_error(self.win, "无法读取 JSON 文件", "无法读取文件：\n%s\n%s" % (path, e))
            return None
        try:
            raw = raw_bytes.decode("utf-8-sig")
        except Exception:
            try:
                raw = raw_bytes.decode("gb18030")
            except Exception:
                raw = raw_bytes.decode("utf-8", "replace")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", raw)
        self.json_path = path
        try:
            self.file_label.configure(text="已选择：%s" % os.path.basename(path))
        except Exception:
            pass
        self._set_err("")
        self.name_var.set("")
        self.desc_var.set("")
        self._peek_meta(raw)
        return path

    def browse_json(self):
        return self.load_file(None)

    def fill_sample(self):
        sample = sample_template_json()
        self.text.delete("1.0", "end")
        self.text.insert("1.0", sample)
        self.name_var.set("")
        self.desc_var.set("")
        self._peek_meta(sample)
        self._set_err("已填入示例 JSON，可直接点击「转换 JSON → Excel」测试。", ok=True)
        return sample

    def clear_text(self):
        self.text.delete("1.0", "end")
        self.name_var.set("")
        self.desc_var.set("")
        self.json_path = None
        try:
            self.file_label.configure(text="未选择文件")
        except Exception:
            pass
        self._set_err("")

    # ------------------------------------------------------------------ 转换
    def convert(self, save_path=None, create_template=None, ask_path=True):
        if self.closed:
            return None
        raw = self.text.get("1.0", "end-1c")
        try:
            parsed = parse_template_json(raw)
        except ValueError as e:
            self._set_err(str(e))
            if not T.SILENT:
                T.show_warning(self.win, "JSON 内容有误", str(e))
            return None
        name = (self.name_var.get() or "").strip() or parsed["name"]
        desc = (self.desc_var.get() or "").strip() or parsed["description"]
        do_create = self.create_var.get() if create_template is None else bool(create_template)
        records = parsed.get("records") or []
        record_errors = parsed.get("record_errors") or []
        pseudo = {"name": name, "description": desc, "fields": parsed["fields"]}
        try:
            xls = excel_io.build_form_template_xlsx(pseudo, records=records)
        except Exception as e:
            self._set_err("生成 Excel 失败：%s" % e)
            return None
        path = save_path
        if ask_path and not path:
            fname = "%s_表单模板.xlsx" % ops.safe_name(name)
            path = T.ask_save_path(self.app.root, "保存 Excel 表单模板", fname, "xlsx")
            if not path:
                return None
        if path:
            try:
                ops.write_bytes(path, xls)
            except Exception as e:
                self._set_err("保存 Excel 失败：%s" % e)
                if not T.SILENT:
                    T.show_error(self.win, "保存失败", "无法写入文件：\n%s\n%s" % (path, e))
                return None
        tpl = None
        imported = 0
        if do_create:
            try:
                tpl = db.create_template(name, desc, parsed["fields"])
            except ValueError as e:
                self._set_err(str(e))
                if not T.SILENT:
                    T.show_warning(self.win, "无法创建模板", str(e))
                if path:
                    try:
                        os.remove(path)
                    except Exception:
                        pass
                return None
            except Exception as e:
                self._set_err("创建模板失败：%s" % e)
                if path:
                    try:
                        os.remove(path)
                    except Exception:
                        pass
                return None
            if records and tpl is not None:
                try:
                    imported = db.bulk_create_records(tpl["id"], records, note="通过 JSON 导入新增")
                except Exception as e:
                    try:
                        db.delete_template(tpl["id"])
                    except Exception:
                        pass
                    tpl = None
                    if path:
                        try:
                            os.remove(path)
                        except Exception:
                            pass
                    self._set_err("导入 JSON 记录失败：%s" % e)
                    if not T.SILENT:
                        T.show_error(self.win, "导入记录失败", "创建模板后导入 JSON 记录时发生错误：\n%s" % e)
                    return None
        self.result = {"template": tpl, "path": path, "excel": xls, "name": name,
                       "field_count": len(parsed["fields"]), "record_count": len(records),
                       "records_imported": imported, "record_errors": record_errors}
        tip_bits = ["已生成 Excel 表单模板"]
        if tpl:
            tip_bits.append("并创建表单模板「%s」" % tpl["name"])
        if records:
            tip_bits.append("预填 %d 条记录" % len(records))
        if imported:
            tip_bits.append("导入软件 %d 条记录" % imported)
        if record_errors:
            tip_bits.append("跳过 %d 条有误记录" % len(record_errors))
        tip = "，".join(tip_bits)
        self._set_err(tip, ok=not record_errors)
        if record_errors and not T.SILENT:
            err_lines = []
            for e in record_errors[:8]:
                err_lines.append("第 %s 条：%s" % (e.get("index"), e.get("message")))
            if len(record_errors) > 8:
                err_lines.append("……共 %d 条有误记录，其余略。" % len(record_errors))
            T.show_warning(self.win, "部分记录未导入", "以下记录未通过校验，已被跳过：\n" + "\n".join(err_lines))
        if imported:
            toast_msg = "已转换并导入 %d 条记录" % imported
        elif tpl:
            toast_msg = "已转换并生成表单模板"
        else:
            toast_msg = "已生成 Excel 表单模板"
        T.toast(self.app.root, toast_msg, "success")
        self.close()
        if tpl is not None and self.on_created is not None:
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
