# -*- coding: utf-8 -*-
"""Excel / CSV 导入导出与解析。"""
import csv
import io
import json
import os
import re
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import db

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
import field_types

TYPE_LABELS = dict(field_types.TYPE_LABELS)

HEADER_FILL = PatternFill("solid", fgColor="2F5597")
HEADER_FONT = Font(name="微软雅黑", size=10.5, bold=True, color="FFFFFF")
BODY_FONT = Font(name="微软雅黑", size=10.5)
THIN = Side(style="thin", color="C5D0E0")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP_TOP = Alignment(vertical="top", wrap_text=True)
CENTER = Alignment(vertical="center", horizontal="center", wrap_text=True)


def _disp_len(s):
    return sum(2 if ord(ch) > 127 else 1 for ch in str(s))


def _put(ws, row, col, value):
    cell = ws.cell(row=row, column=col)
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"
    return cell


def _export_cell_value(f, v):
    if f["type"] == "unit":
        return db.format_unit_value(v, multiline=True, field=f)
    if f["type"] in ("image", "file"):
        return db.attachment_display(f, v, max_names=8, limit=500)
    if f["type"] in ("checkbox", "multiselect") or isinstance(v, list):
        return "、".join(str(x) for x in v) if isinstance(v, list) else ("" if v is None else str(v))
    if f["type"] == "number":
        if v is None or v == "":
            return ""
        try:
            return float(v)
        except Exception:
            return str(v)
    return "" if v is None else str(v)


def _style_header(ws, ncols, row=1):
    for ci in range(1, ncols + 1):
        cell = ws.cell(row=row, column=ci)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.border = BORDER
    ws.row_dimensions[row].height = 24


def _sheet_name(base, used):
    name = re.sub(r"[\[\]:*?/\\]", "_", str(base or "")).strip().strip("'")
    if not name:
        name = "记录"
    name = name[:31]
    cand = name
    i = 2
    while cand in used:
        suffix = "(%d)" % i
        cand = name[:31 - len(suffix)] + suffix
        i += 1
    used.add(cand)
    return cand


def _write_sheet(ws, template, records, include_meta=True, include_id=True):
    fields = template["fields"]
    headers = (["记录ID"] if include_id else []) + [f["label"] for f in fields] + (["创建时间", "更新时间"] if include_meta else [])
    ncols = len(headers)
    for ci, h in enumerate(headers, start=1):
        _put(ws, 1, ci, h)
    _style_header(ws, ncols)
    off = 1 if include_id else 0
    for ri, rec in enumerate(records, start=2):
        data = rec.get("data") or {}
        if include_id:
            cell = _put(ws, ri, 1, int(rec.get("id") or 0))
            cell.font = BODY_FONT
            cell.border = BORDER
            cell.alignment = WRAP_TOP
        for ci, f in enumerate(fields, start=1):
            val = _export_cell_value(f, data.get(f["id"]))
            cell = _put(ws, ri, ci + off, val)
            cell.font = BODY_FONT
            cell.border = BORDER
            cell.alignment = WRAP_TOP
        if include_meta:
            for k, key in enumerate(("created_at", "updated_at")):
                cell = _put(ws, ri, off + len(fields) + 1 + k, rec.get(key) or "")
                cell.font = BODY_FONT
                cell.border = BORDER
                cell.alignment = WRAP_TOP
    if include_id:
        ws.column_dimensions["A"].width = 9
    sample = records[:300]
    for ci, f in enumerate(fields, start=1):
        width = _disp_len(f["label"]) + 3
        for rec in sample:
            v = (rec.get("data") or {}).get(f["id"])
            if f["type"] in ("image", "file", "unit"):
                v = _export_cell_value(f, v)
            elif isinstance(v, list):
                v = "、".join(str(x) for x in v)
            if v is None:
                continue
            for line in str(v).splitlines() or [""]:
                width = max(width, _disp_len(line) + 3)
        if f["type"] in ("image", "file"):
            lo, hi = 18, 36
        elif f["type"] == "unit":
            lo, hi = 20, 38
        elif f["type"] == "textarea":
            lo, hi = 22, 44
        elif f["type"] == "text":
            lo, hi = 12, 36
        elif f["type"] == "date":
            lo, hi = 13, 16
        elif f["type"] == "number":
            lo, hi = 10, 18
        else:
            lo, hi = 10, 24
        ws.column_dimensions[get_column_letter(ci + off)].width = max(lo, min(int(width), hi))
    if include_meta:
        for k in (off + len(fields) + 1, off + len(fields) + 2):
            ws.column_dimensions[get_column_letter(k)].width = 20
    ws.freeze_panes = "B2" if include_id else "A2"
    if ncols > 0:
        ws.auto_filter.ref = "A1:%s%d" % (get_column_letter(ncols), max(ws.max_row, 1))


def export_template_xlsx(template, records, include_meta=True):
    wb = Workbook()
    ws = wb.active
    ws.title = _sheet_name(template["name"], set())
    _write_sheet(ws, template, records, include_meta)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def export_all_xlsx():
    templates = db.list_templates()
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "模板目录"
    heads = ["模板名称", "字段数", "记录数", "模板说明", "更新时间"]
    for ci, h in enumerate(heads, start=1):
        _put(ws0, 1, ci, h)
    _style_header(ws0, len(heads))
    for ri, t in enumerate(templates, start=2):
        vals = [t["name"], len(t["fields"]), t["record_count"], t["description"], t["updated_at"]]
        for ci, v in enumerate(vals, start=1):
            cell = _put(ws0, ri, ci, v)
            cell.font = BODY_FONT
            cell.border = BORDER
            cell.alignment = WRAP_TOP
    for ci, w in enumerate([26, 8, 8, 50, 20], start=1):
        ws0.column_dimensions[get_column_letter(ci)].width = w
    ws0.freeze_panes = "A2"
    used = {"模板目录"}
    for t in templates:
        records = db.records_for_export(t, scope="all")
        ws = wb.create_sheet(_sheet_name(t["name"], used))
        _write_sheet(ws, t, records, True)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def export_template_csv(template, records, include_meta=True, include_id=True):
    fields = template["fields"]
    sio = io.StringIO(newline="")
    w = csv.writer(sio)
    w.writerow((["记录ID"] if include_id else []) + [f["label"] for f in fields] + (["创建时间", "更新时间"] if include_meta else []))
    for r in records:
        data = r.get("data") or {}
        row = [str(r.get("id") or "")] if include_id else []
        for f in fields:
            v = data.get(f["id"])
            if isinstance(v, list):
                v = "、".join(str(x) for x in v)
            row.append("" if v is None else str(v))
        if include_meta:
            row += [r.get("created_at") or "", r.get("updated_at") or ""]
        w.writerow(row)
    return ("\ufeff" + sio.getvalue()).encode("utf-8")


def build_import_template_xlsx(template):
    fields = template["fields"]
    wb = Workbook()
    ws = wb.active
    ws.title = "导入数据"
    for ci, f in enumerate(fields, start=1):
        _put(ws, 1, ci, f["label"])
    _style_header(ws, max(len(fields), 1))
    for ci, f in enumerate(fields, start=1):
        w = _disp_len(f["label"]) + 6
        if f["type"] in ("textarea", "text"):
            w = max(w, 20)
        ws.column_dimensions[get_column_letter(ci)].width = min(max(w, 12), 40)
    ws.freeze_panes = "A2"
    ws2 = wb.create_sheet("填写说明")
    heads = ["字段名称", "类型", "是否必填", "可选值 / 填写说明"]
    for ci, h in enumerate(heads, start=1):
        _put(ws2, 1, ci, h)
    _style_header(ws2, len(heads))
    for ri, f in enumerate(fields, start=2):
        if f["type"] in ("select", "radio", "checkbox", "multiselect"):
            if f["options"]:
                note = "可选值：" + "、".join(f["options"])
            elif f.get("source") == "units":
                note = "来自「单位库」，可多选（用顿号分隔）" if f["type"] == "multiselect" else "来自「单位库」"
            else:
                note = ""
        elif f["type"] == "date":
            note = "日期格式：YYYY-MM-DD（如 2026-01-31）"
        elif f["type"] == "number":
            note = "只能填写数字"
        elif f["type"] == "unit":
            note = "单位信息：填写单位名称即可；单位库中已有该单位时会自动带出地址 / 联系人 / 联系电话，也可在软件中直接修改四项内容"
        elif f["type"] == "image":
            note = "图片请在软件录入 / 编辑记录时上传（支持手机拍照或从相册选择）；Excel 导入不直接导入图片"
        elif f["type"] == "file":
            note = "附件请在软件录入 / 编辑记录时上传；Excel 导入不直接导入附件"
        elif f["type"] == "checkbox":
            note = "多个值用顿号或逗号分隔"
        else:
            note = "文本"
        vals = [f["label"], TYPE_LABELS.get(f["type"], f["type"]), "是" if f.get("required") else "否", note]
        for ci, v in enumerate(vals, start=1):
            cell = _put(ws2, ri, ci, v)
            cell.font = BODY_FONT
            cell.border = BORDER
            cell.alignment = WRAP_TOP
    for ci, w in enumerate([24, 12, 10, 56], start=1):
        ws2.column_dimensions[get_column_letter(ci)].width = w
    ws2.freeze_panes = "A2"
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def build_form_template_xlsx(template, records=None):
    """把表单模板转换为 Excel 表单模板（Sheet1 表单模板结构 + Sheet2 填写记录 + Sheet3 填写说明）。

    records 可选：若传入记录列表（按字段 id 的字典），会从第 2 行起依次写入「填写记录」工作表。
    """
    fields = template.get("fields") or []
    base_bytes = build_import_template_xlsx(template)
    wb = load_workbook(io.BytesIO(base_bytes))
    if "导入数据" in wb.sheetnames:
        wb["导入数据"].title = "填写记录"
    ws_rec = wb["填写记录"] if "填写记录" in wb.sheetnames else None
    if ws_rec is not None and records:
        for ri, rec in enumerate(records, start=2):
            data = rec if isinstance(rec, dict) else {}
            for ci, f in enumerate(fields, start=1):
                val = _export_cell_value(f, data.get(f.get("id")))
                cell = _put(ws_rec, ri, ci, val)
                cell.font = BODY_FONT
                cell.border = BORDER
                cell.alignment = WRAP_TOP
        if fields:
            ws_rec.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(fields)), max(ws_rec.max_row, 1))
    ws = wb.create_sheet("表单模板", 0)
    try:
        ws.sheet_view.showGridLines = False
    except Exception:
        pass
    ws["A1"] = "检查记录表单模板"
    ws["A1"].font = Font(name="微软雅黑", size=14, bold=True, color="16233A")
    ws.merge_cells("A1:H1")
    ws.row_dimensions[1].height = 28
    ws["A2"] = "模板名称"
    ws["B2"] = template.get("name") or ""
    ws.merge_cells("B2:H2")
    ws["A3"] = "模板说明"
    ws["B3"] = template.get("description") or ""
    ws.merge_cells("B3:H3")
    for rr in (2, 3):
        ws.cell(row=rr, column=1).font = Font(name="微软雅黑", size=10, bold=True, color="68788F")
        ws.cell(row=rr, column=2).font = BODY_FONT
        ws.cell(row=rr, column=2).alignment = WRAP_TOP
    heads = ["序号", "字段名称", "字段类型", "是否必填", "选项 / 来源", "默认值", "填写说明", "列表显示"]
    for ci, h in enumerate(heads, start=1):
        _put(ws, 5, ci, h)
    _style_header(ws, len(heads), row=5)
    for idx, f in enumerate(fields, start=1):
        ri = 5 + idx
        typ = f.get("type") or "text"
        if f.get("source") == "units" and typ in ("select", "multiselect"):
            opt_text = "来自「单位库」"
        elif f.get("options"):
            opt_text = "、".join(str(x) for x in f.get("options"))
        else:
            opt_text = ""
        d = f.get("default")
        if typ == "date" and d == "@today":
            dtext = "当天"
        elif isinstance(d, list):
            dtext = "、".join(str(x) for x in d)
        elif d not in (None, ""):
            dtext = str(d)
        else:
            dtext = ""
        vals = [idx, f.get("label") or "", TYPE_LABELS.get(typ, typ),
                "是" if f.get("required") else "否", opt_text, dtext,
                f.get("help") or "", "是" if f.get("show_in_list") else "否"]
        for ci, v in enumerate(vals, start=1):
            cell = _put(ws, ri, ci, v)
            cell.font = BODY_FONT
            cell.border = BORDER
            cell.alignment = WRAP_TOP if ci in (5, 7) else CENTER
    for ci, w in enumerate([6, 22, 16, 9, 34, 16, 36, 9], start=1):
        ws.column_dimensions[get_column_letter(ci)].width = w
    ws.freeze_panes = "A6"
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def build_import_template_csv(template):
    sio = io.StringIO(newline="")
    csv.writer(sio).writerow([f["label"] for f in template["fields"]])
    return ("\ufeff" + sio.getvalue()).encode("utf-8")


# ---------------------------------------------------------------------------
# 解析上传文件
# ---------------------------------------------------------------------------

def decode_csv_bytes(content):
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return content.decode("utf-16"), "utf-16"
        except Exception:
            pass
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return content.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace"), "utf-8"


def _cell_str(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        if v.hour == 0 and v.minute == 0 and v.second == 0:
            return v.strftime("%Y-%m-%d")
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return ("%.10f" % v).rstrip("0").rstrip(".")
    if isinstance(v, bool):
        return "是" if v else "否"
    return str(v).strip()


def parse_table(filename, content, sheet=None):
    ext = os.path.splitext(filename or "")[1].lower()
    if ext == "":
        ext = ".xlsx" if content[:2] == b"PK" else ".csv"
    if ext == ".xls":
        raise ValueError("暂不支持旧版 .xls 文件，请在 Excel / WPS 中另存为 .xlsx 或 .csv 后再导入")
    if ext in (".csv", ".txt"):
        text, enc = decode_csv_bytes(content)
        delim = ","
        sample = "\n".join(text.splitlines()[:30])
        if sample.strip():
            try:
                delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
            except Exception:
                counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
                best = max(counts, key=counts.get)
                delim = best if counts[best] > 0 else ","
        rows = [[str(c).strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delim)]
        sheets = ["CSV"]
        used_sheet = "CSV"
    elif ext in (".xlsx", ".xlsm"):
        try:
            wb = load_workbook(io.BytesIO(content), data_only=True)
        except Exception as e:
            raise ValueError("无法读取 Excel 文件，请确认文件未损坏或未加密（%s）" % str(e)[:60])
        sheets = list(wb.sheetnames)
        if not sheets:
            raise ValueError("Excel 文件中没有工作表")
        use = sheet if sheet in sheets else sheets[0]
        ws = wb[use]
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append([_cell_str(v) for v in row])
        used_sheet = use
    else:
        raise ValueError("仅支持 .xlsx 或 .csv 文件")
    while rows and all(c == "" for c in rows[-1]):
        rows.pop()
    maxc = 0
    for r in rows:
        for i in range(len(r) - 1, -1, -1):
            if r[i] != "":
                if i + 1 > maxc:
                    maxc = i + 1
                break
    if not rows or maxc == 0:
        raise ValueError("文件中没有可读取的数据（第一行应为列标题）")
    norm_rows = []
    for r in rows:
        r = list(r[:maxc])
        if len(r) < maxc:
            r.extend([""] * (maxc - len(r)))
        norm_rows.append(r)
    header_idx = 0
    while header_idx < len(norm_rows) and all(c == "" for c in norm_rows[header_idx]):
        header_idx += 1
    if header_idx >= len(norm_rows):
        raise ValueError("文件中没有可读取的数据（第一行应为列标题）")
    headers = []
    for i, h in enumerate(norm_rows[header_idx]):
        h = (h or "").strip() or ("列%d" % (i + 1))
        base = h
        n = 2
        while h in headers:
            h = "%s_%d" % (base, n)
            n += 1
        headers.append(h)
    data_rows = norm_rows[header_idx + 1:]
    return {"kind": "csv" if ext in (".csv", ".txt") else "xlsx", "sheets": sheets, "sheet": used_sheet,
            "headers": headers, "rows": data_rows, "header_row": header_idx + 1,
            "first_data_row": header_idx + 2}


# ---------------------------------------------------------------------------
# 导入
# ---------------------------------------------------------------------------

_SPLIT_RE = re.compile(r"[,，、;；\n]+")


def _parse_date_flex(s):
    s = s.strip()
    if not s:
        return ""
    m = re.match(r"^(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?(?:[ T].*)?$", s)
    if not m:
        m = re.match(r"^(\d{4})(\d{2})(\d{2})$", s)
    if not m:
        return s
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        datetime(y, mo, d)
        return "%04d-%02d-%02d" % (y, mo, d)
    except Exception:
        return s


def _row_id_value(raw):
    s = str(raw if raw is not None else "").strip()
    if s == "":
        return None
    if s.endswith(".0"):
        s = s[:-2]
    if not s.isdigit():
        raise ValueError("记录ID无效：%s" % s[:20])
    v = int(s)
    if v <= 0:
        raise ValueError("记录ID无效：%s" % s[:20])
    return v


def _same_field_value(f, a, b):
    def norm(v):
        if isinstance(v, list):
            return [str(x) for x in v]
        if isinstance(v, dict):
            return tuple((k, str(v.get(k) or "").strip()) for k in sorted(v.keys()))
        if v is None:
            return ""
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            fv = float(v)
            return str(int(fv)) if fv.is_integer() else str(round(fv, 6))
        return str(v).strip()
    return norm(a) == norm(b)


def import_rows(template, parsed, mapping):
    """把解析后的表格行转换为新增记录与覆盖更新列表。

    mapping 的值可以是字段 id，也可以是特殊值 "__id__"（该列是「记录ID」，用于更新已有记录）。
    返回 {"records": [...新增...], "updates": [{"id", "row", "data", "old"}], "unchanged": n, ...}
    """
    fields = template["fields"]
    by_id = {f["id"]: f for f in fields}
    col_map = {}
    id_col = None
    used_fields = set()
    for k, v in (mapping or {}).items():
        try:
            ci = int(k)
        except Exception:
            continue
        if not (0 <= ci < len(parsed["headers"])):
            continue
        if v == "__id__":
            if id_col is None:
                id_col = ci
            continue
        f = by_id.get(v)
        if not f or f["id"] in used_fields:
            continue
        used_fields.add(f["id"])
        col_map[ci] = f
    if not col_map:
        raise ValueError("请至少将一列数据映射到模板字段")
    existing = {}
    if id_col is not None:
        with db.connect() as c:
            for r in c.execute("SELECT id, data FROM records WHERE template_id=? AND deleted_at IS NULL AND pending=0", (template["id"],)).fetchall():
                try:
                    existing[int(r["id"])] = json.loads(r["data"] or "{}")
                except Exception:
                    existing[int(r["id"])] = {}
    records, updates, errors, empty_rows, unchanged = [], [], [], 0, 0
    start_row = parsed.get("first_data_row", 2)
    ncols = len(parsed["headers"])
    for ri, row in enumerate(parsed["rows"]):
        excel_row = start_row + ri
        cells = list(row[:ncols])
        if len(cells) < ncols:
            cells.extend([""] * (ncols - len(cells)))
        mapped_cols = list(col_map.keys()) + ([id_col] if id_col is not None else [])
        if all(str(cells[ci]).strip() == "" for ci in mapped_cols):
            empty_rows += 1
            continue
        rid = None
        if id_col is not None:
            try:
                rid = _row_id_value(cells[id_col])
            except ValueError as e:
                errors.append({"row": excel_row, "message": str(e)})
                continue
        old_for_rid = existing.get(rid) if rid is not None else None
        data = {}
        for f in fields:
            if f["type"] in ("image", "file"):
                data[f["id"]] = list(old_for_rid.get(f["id"]) or []) if isinstance(old_for_rid, dict) else []
            elif f["type"] == "unit":
                old_u = old_for_rid.get(f["id"]) if isinstance(old_for_rid, dict) else None
                data[f["id"]] = dict(old_u) if isinstance(old_u, dict) else (old_u or {})
        for ci, f in col_map.items():
            raw = str(cells[ci]).strip()
            t = f["type"]
            if t in ("image", "file"):
                continue
            if t == "unit":
                data[f["id"]] = db.unit_value_from_import(raw) if raw else {}
                continue
            if t in ("checkbox", "multiselect"):
                data[f["id"]] = [x.strip() for x in _SPLIT_RE.split(raw) if x.strip()] if raw else []
            elif t == "number":
                data[f["id"]] = raw.replace(",", "").replace("，", "") if raw else ""
            elif t == "date":
                data[f["id"]] = _parse_date_flex(raw) if raw else ""
            else:
                data[f["id"]] = raw
        try:
            clean = db.clean_record_data(template, data)
        except ValueError as e:
            errors.append({"row": excel_row, "message": str(e)})
            continue
        if rid is not None and rid in existing:
            old = existing[rid]
            changed = False
            for f in fields:
                fid = f["id"]
                if not _same_field_value(f, old.get(fid), clean.get(fid)):
                    changed = True
                    break
            if not changed:
                unchanged += 1
                continue
            updates.append({"id": rid, "row": excel_row, "data": clean, "old": old})
        else:
            records.append(clean)
    return {"records": records, "updates": updates, "unchanged": unchanged, "errors": errors,
            "skipped": len(errors), "empty_rows": empty_rows, "total": len(parsed["rows"])}
