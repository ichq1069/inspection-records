# -*- coding: utf-8 -*-
"""配额统计表导出：主表按配额名单原顺序输出全部单位，列与原检查表字段顺序一致。

主表列：A 记录ID、B 受检小区、C 起为表单全部记录字段（不含受检小区单位字段）——
2027 季度表为 19 字段，导出主表共 20 列（A–T），C–T 可直接粘贴到原表 S 列起的检查字段。
未填写的单位仍保留一行：B 列显示配额单位名称，记录ID 与其余字段留空。
"""
import datetime
import io
import os

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

import excel_io as X


def _disp(f, v):
    if v is None:
        return None
    if isinstance(v, str) and v.strip() == "":
        return None
    ftype = f.get("type")
    if ftype == "number":
        try:
            fv = float(v)
            return int(fv) if fv.is_integer() else fv
        except Exception:
            return str(v)
    try:
        val = X._export_cell_value(f, v)
    except Exception:
        val = v
    if val is None:
        return None
    if isinstance(val, str):
        val = val.strip()
        return val if val != "" else None
    return val


def _fmt_time(s):
    t = str(s or "").strip()
    if not t:
        return None
    return t.replace("T", " ")[:19]


def _join_vals(vals, sep="\n"):
    out = []
    for v in vals:
        if v is None:
            continue
        if isinstance(v, str):
            v = v.strip()
            if v == "":
                continue
        out.append(v)
    if not out:
        return None
    if len(out) == 1:
        return out[0]
    return sep.join(str(x) for x in out)


def _field_join(entries, f):
    vals = []
    for e in entries:
        d = e.get("data") or {}
        v = _disp(f, d.get(f["id"]))
        if v is not None:
            vals.append(v)
    return _join_vals(vals, "\n")


def _style_body(cell, center=False):
    cell.font = X.BODY_FONT
    cell.border = X.BORDER
    cell.alignment = X.CENTER if center else X.WRAP_TOP


def _auto_widths(ws, headers, rows, min_w=8, max_w=42, big_cols=()):
    for ci, h in enumerate(headers, start=1):
        w = X._disp_len(h) + 4
        for row in rows[:200]:
            if ci - 1 < len(row):
                v = row[ci - 1]
                if v is not None:
                    s = str(v)
                    if "\n" in s:
                        ln = max(X._disp_len(x) for x in s.split("\n"))
                    else:
                        ln = X._disp_len(s)
                    w = max(w, min(ln + 4, max_w))
        if (ci - 1) in big_cols:
            w = max(w, 20)
        ws.column_dimensions[get_column_letter(ci)].width = max(min_w, min(w, max_w))


def build_workbook(stats):
    wb = Workbook()
    fields = [f for f in (stats.get("fields") or []) if isinstance(f, dict)]
    unit_fid = str(stats.get("unit_field_id") or "")
    unit_field = next((f for f in fields if str(f.get("id") or "") == unit_fid), None)
    detail_fields = [f for f in fields if str(f.get("id") or "") != unit_fid]
    rows = stats.get("rows") or []
    summary = stats.get("summary") or {}
    uq = stats.get("unit_quota") or {}

    # 1) 主表：一行一个配额单位，顺序与配额名单一致；无记录的单位除名称外全部留空
    ws = wb.active
    ws.title = "配额统计表"
    headers = ["记录ID", "受检小区"] + [str(f.get("label") or "") for f in detail_fields]
    for ci, h in enumerate(headers, start=1):
        X._put(ws, 1, ci, h)
    X._style_header(ws, len(headers))
    out_rows = []
    for ri, r in enumerate(rows, start=2):
        entries = r.get("entries") or []
        record_ids = []
        for e in entries:
            rid = e.get("record_id")
            if rid not in (None, "", 0):
                record_ids.append(rid)
        if len(record_ids) == 1:
            rid_val = record_ids[0]
        elif record_ids:
            rid_val = "、".join(str(x) for x in record_ids)
        else:
            rid_val = None
        if entries:
            unit_names = []
            if unit_field is not None:
                for e in entries:
                    d = e.get("data") or {}
                    uv = _disp(unit_field, d.get(unit_fid))
                    if uv is not None:
                        unit_names.append(uv)
            unit_val = _join_vals(unit_names, "\n") or (r.get("name") or None)
            vals = [rid_val, unit_val]
            for f in detail_fields:
                vals.append(_field_join(entries, f))
        else:
            vals = [None, (r.get("name") or None)] + [None] * len(detail_fields)
        out_rows.append(vals)
        for ci, v in enumerate(vals, start=1):
            cell = ws.cell(row=ri, column=ci)
            cell.value = v
            if isinstance(v, str):
                cell.data_type = "s"
            _style_body(cell, center=(ci == 1))
    _auto_widths(ws, headers, out_rows, big_cols=tuple(2 + i for i, f in enumerate(detail_fields)
                                                       if f.get("type") in ("textarea", "text")))
    if len(headers) >= 2:
        ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 8, 10)
        ws.column_dimensions["B"].width = max(ws.column_dimensions["B"].width or 8, 26)
    ws.freeze_panes = "A2"
    if len(headers) > 0:
        ws.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(headers)), max(ws.max_row, 1))

    # 2) 汇总表
    ws2 = wb.create_sheet("统计汇总")
    X._put(ws2, 1, 1, "统计项")
    X._put(ws2, 1, 2, "数值")
    X._style_header(ws2, 2)
    ver = "v%s%s" % (stats.get("version") or 1, "" if stats.get("published") else "（已撤回）")
    sum_rows = [
        ["表单名称", stats.get("form_name") or ""],
        ["表单版本", ver],
        ["统计时间", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
        ["单位配额", "每单位限填 %d 份" % int(uq.get("per_unit") or summary.get("per_unit") or 1)],
        ["配额单位总数", int(summary.get("total_units") or 0)],
        ["已完成单位数", int(summary.get("completed_units") or 0)],
        ["未完成单位数", int(summary.get("unfinished_units") or 0)],
        ["已完成数（已入库记录）", int(summary.get("completed_count") or 0)],
        ["未完成数（尚缺份数）", int(summary.get("unfinished_count") or 0)],
        ["记录总数", int(summary.get("total_entries") or 0)],
        ["名单外已填单位数", int(summary.get("extra_units") or 0)],
        ["说明", "主表按配额单位名单原顺序列出全部单位，列顺序为记录ID、受检小区、表单字段；没有记录的单位仅保留受检小区名称，其余明细列留空；名单外已填单位排在名单之后。"],
    ]
    for ri, vals in enumerate(sum_rows, start=2):
        for ci, v in enumerate(vals, start=1):
            cell = ws2.cell(row=ri, column=ci)
            cell.value = v
            if isinstance(v, str):
                cell.data_type = "s"
            _style_body(cell, center=False)
    ws2.column_dimensions["A"].width = 28
    ws2.column_dimensions["B"].width = 86
    ws2.freeze_panes = "A2"

    # 3) 记录明细表：每条已入库记录一行（含受检小区字段）
    ws3 = wb.create_sheet("记录明细")
    dheaders = ["序号", "单位名称", "完成状态", "填报人", "记录ID", "填报时间"] + [str(f.get("label") or "") for f in fields]
    for ci, h in enumerate(dheaders, start=1):
        X._put(ws3, 1, ci, h)
    X._style_header(ws3, len(dheaders))
    d_rows = []
    seq = 0
    for r in rows:
        for e in (r.get("entries") or []):
            seq += 1
            data = e.get("data") or {}
            vals = [seq, r.get("name") or "", r.get("status") or "", e.get("member_name") or "",
                    e.get("record_id") if e.get("record_id") not in (None, "") else None,
                    _fmt_time(e.get("filled_at") or e.get("created_at"))]
            for f in fields:
                vals.append(_disp(f, data.get(f.get("id"))))
            d_rows.append(vals)
            for ci, v in enumerate(vals, start=1):
                cell = ws3.cell(row=seq + 1, column=ci)
                cell.value = v
                if isinstance(v, str):
                    cell.data_type = "s"
                _style_body(cell, center=(ci in (1, 5)))
    _auto_widths(ws3, dheaders, d_rows, big_cols=tuple(6 + i for i, f in enumerate(fields)
                                                       if f.get("type") in ("textarea", "text")))
    ws3.freeze_panes = "A2"
    if len(dheaders) > 0:
        ws3.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(dheaders)), max(ws3.max_row, 1))
    return wb


def export_xlsx_bytes(stats):
    wb = build_workbook(stats)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def export_xlsx(path, stats):
    wb = build_workbook(stats)
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    wb.save(path)
    return path
