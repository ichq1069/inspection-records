# -*- coding: utf-8 -*-
"""配额统计表导出：按配额名单原顺序输出全部单位，未完成单位的明细留空。"""
import datetime
import os

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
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
    detail_fields = [f for f in fields if str(f.get("id") or "") != unit_fid]
    rows = stats.get("rows") or []
    summary = stats.get("summary") or {}
    uq = stats.get("unit_quota") or {}

    # 1) 主表：一行一个单位，顺序与配额名单一致；无记录的明细列留空
    ws = wb.active
    ws.title = "配额统计表"
    headers = (["序号", "受检小区/单位名称", "完成状态", "已完成数", "未完成数", "填报人", "记录ID", "填报时间"]
               + [str(f.get("label") or "") for f in detail_fields])
    for ci, h in enumerate(headers, start=1):
        X._put(ws, 1, ci, h)
    X._style_header(ws, len(headers))
    out_rows = []
    for ri, r in enumerate(rows, start=2):
        entries = r.get("entries") or []
        members = [str(e.get("member_name") or "").strip() for e in entries]
        members = [m for m in members if m]
        rids = []
        for e in entries:
            rid = e.get("record_id")
            if rid not in (None, "", 0):
                rids.append(str(rid))
        times = [_fmt_time(e.get("filled_at") or e.get("created_at")) for e in entries]
        times = [t for t in times if t]
        vals = [ri - 1, r.get("name") or "", r.get("status") or "", int(r.get("used") or 0),
                int(r.get("unfinished_count") or 0),
                ("、".join(members) if members else None),
                ("、".join(rids) if rids else None),
                ("\n".join(times) if times else None)]
        if entries:
            for f in detail_fields:
                vals.append(_field_join(entries, f))
        else:
            vals.extend([None] * len(detail_fields))
        out_rows.append(vals)
        for ci, v in enumerate(vals, start=1):
            cell = ws.cell(row=ri, column=ci)
            cell.value = v
            if isinstance(v, str):
                cell.data_type = "s"
            _style_body(cell, center=(ci in (1, 3, 4, 5, 7)))
    _auto_widths(ws, headers, out_rows, big_cols=tuple(8 + i for i, f in enumerate(detail_fields)
                                                       if (f.get("type") in ("textarea", "text"))))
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
        ["说明", "主表按配额单位名单原顺序列出全部单位；没有记录的单位明细列留空；名单外已填单位排在名单之后。"],
    ]
    for ri, vals in enumerate(sum_rows, start=2):
        for ci, v in enumerate(vals, start=1):
            cell = ws2.cell(row=ri, column=ci)
            cell.value = v
            if isinstance(v, str):
                cell.data_type = "s"
            _style_body(cell, center=False)
    ws2.column_dimensions["A"].width = 28
    ws2.column_dimensions["B"].width = 76
    ws2.freeze_panes = "A2"

    # 3) 记录明细表：每条记录一行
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


def export_xlsx(path, stats):
    wb = build_workbook(stats)
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    wb.save(path)
    return path
