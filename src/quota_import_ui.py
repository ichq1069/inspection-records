# -*- coding: utf-8 -*-
"""单位配额设置 · 导入配额名单：解析名单文件、与本地单位库匹配预览、未匹配按新增单位入库。"""
import csv
import io
import json
import os
import re
import tkinter as tk
import xml.etree.ElementTree as ET
import zipfile
from collections import OrderedDict

import db
import tkutil as T


def _col_idx(letters):
    n = 0
    for ch in str(letters or "").upper():
        if "A" <= ch <= "Z":
            n = n * 26 + (ord(ch) - 64)
    return max(0, n - 1)


def _col_letter(idx):
    n = int(idx) + 1
    out = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _read_xlsx_sheets(path):
    z = zipfile.ZipFile(path)
    ns_m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns_r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ns = {"m": ns_m}
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        try:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                shared.append("".join((t.text or "") for t in si.iter("{%s}t" % ns_m)))
        except Exception:
            shared = []
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {}
    try:
        for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
            rels[r.get("Id")] = r.get("Target") or ""
    except Exception:
        rels = {}
    out = []
    for sh in wb.find("m:sheets", ns):
        name = sh.get("name") or "Sheet"
        target = rels.get(sh.get("{%s}id" % ns_r), "")
        if target.startswith("/"):
            target = target.lstrip("/")
        elif target and not target.startswith("xl/"):
            target = "xl/" + target
        if not target or target not in z.namelist():
            continue
        try:
            root = ET.fromstring(z.read(target))
        except Exception:
            continue
        row_map = {}
        max_col = 0
        min_row = None
        max_row = 0
        for row in root.find("m:sheetData", ns).findall("m:row", ns):
            try:
                rn = int(row.get("r") or 0)
            except Exception:
                rn = 0
            if rn <= 0:
                continue
            cells = {}
            for c in row.findall("m:c", ns):
                ref = c.get("r") or ""
                letters = re.sub(r"[0-9]+", "", ref)
                ci = _col_idx(letters)
                t = c.get("t")
                v = c.find("m:v", ns)
                isel = c.find("m:is", ns)
                if t == "s" and v is not None:
                    try:
                        val = shared[int(v.text)]
                    except Exception:
                        val = ""
                elif t == "inlineStr" and isel is not None:
                    val = "".join((tt.text or "") for tt in isel.iter("{%s}t" % ns_m))
                else:
                    val = (v.text or "") if v is not None else ""
                val = str(val or "").replace("\r", " ").replace("\n", " ").strip()
                if val != "":
                    cells[ci] = val
                    if ci + 1 > max_col:
                        max_col = ci + 1
            if cells:
                row_map[rn] = cells
                if min_row is None or rn < min_row:
                    min_row = rn
                if rn > max_row:
                    max_row = rn
        if not row_map or min_row is None:
            out.append((name, []))
            continue
        dense = []
        for rn in range(min_row, max_row + 1):
            cells = row_map.get(rn) or {}
            dense.append([cells.get(i, "") for i in range(max_col)])
        out.append((name, dense))
    try:
        z.close()
    except Exception:
        pass
    return out


def _decode_bytes(raw):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def load_quota_file(path):
    """读取配额名单文件，返回 [(sheet_name, rows), ...]，rows 为字符串二维表。"""
    ext = os.path.splitext(path or "")[1].lower()
    if ext in (".xlsx", ".xlsm"):
        return _read_xlsx_sheets(path)
    if ext == ".json":
        with open(path, "rb") as fh:
            data = json.loads(_decode_bytes(fh.read()))
        if isinstance(data, dict):
            for k in ("units", "单位名录", "配额名单", "names", "小区名单"):
                if k in data:
                    data = data.get(k)
                    break
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            raise ValueError("JSON 文件内容应为名单数组或 {\"units\": [...]}")
        rows = [["单位名称", "地址", "联系人", "联系电话", "备注"]]
        for it in data:
            if isinstance(it, str):
                if it.strip():
                    rows.append([it.strip(), "", "", "", ""])
            elif isinstance(it, dict):
                nm = ""
                for k in ("name", "单位名称", "小区名称", "受检小区", "受检单位", "名称", "单位", "小区"):
                    if it.get(k) not in (None, "") and str(it.get(k)).strip():
                        nm = str(it.get(k)).strip()
                        break
                if nm:
                    rows.append([nm, str(it.get("address") or it.get("地址") or ""),
                                 str(it.get("contact") or it.get("联系人") or ""),
                                 str(it.get("phone") or it.get("联系电话") or it.get("电话") or ""),
                                 str(it.get("note") or it.get("备注") or "")])
        return [("JSON", rows)]
    with open(path, "rb") as fh:
        text = _decode_bytes(fh.read())
    if ext == ".csv":
        _first = text.splitlines()[0] if text.splitlines() else ""
        delim = "\t" if ("\t" in _first and "," not in _first) else ","
        rows = [[str(c).strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delim)]
        return [("CSV", rows)]
    # .txt 及其他纯文本：每行一个名称（若含制表符按列拆分）
    rows = []
    for ln in text.splitlines():
        s = str(ln or "").strip()
        if not s:
            continue
        if "\t" in s:
            rows.append([x.strip() for x in s.split("\t")])
        else:
            rows.append([s])
    return [("文本", rows)]


_NAME_KEYS = {"受检小区", "小区名称", "单位名称", "受检单位", "检查单位", "物业小区", "住宅小区",
              "小区", "单位", "名称", "项目名称", "物业项目", "物业项目名称", "小区名", "单位名", "name"}


def _norm_header(s):
    return re.sub(r"[\s\u3000（）()：:、/\\·\-]+", "", str(s or "")).strip().lower()


def _is_name_header(s):
    n = _norm_header(s)
    if not n:
        return False
    if n in _NAME_KEYS or n.lower() in _NAME_KEYS:
        return True
    if ("小区" in n or "单位" in n) and ("名称" in n or n.endswith("名")):
        return True
    if n in ("小区名称", "受检小区名称", "住宅小区", "检查对象", "检查对象名称"):
        return True
    return False


def _looks_like_name(s):
    t = str(s or "").replace("\u3000", " ").strip()
    if not t or len(t) > 60:
        return False
    n = _norm_header(t)
    if not n:
        return False
    if n in _NAME_KEYS or _is_name_header(t):
        return False
    if re.match(r"^\d+(\.\d+)?$", t):
        return False
    if re.match(r"^\d{4}[-/.年]\d{1,2}", t):
        return False
    if t in ("无", "/", "—", "-", "合计", "小计", "总计", "范例", "说明", "备注", "序号", "街道", "区域", "社区",
             "XX", "XXX", "XXXX", "样例", "示例"):
        return False
    if re.fullmatch(r"[XxＸｘ]+", t):
        return False
    if any(t.startswith(x) for x in ("合计", "小计", "总计", "范例")):
        return False
    return True


def detect_sheet_info(rows):
    """识别一张表：表头行、名称列与可选字段列（地址 / 联系人 / 电话 / 备注 / 标签）。"""
    rows = [list(r or []) for r in (rows or [])]
    max_col = max([len(r) for r in rows] or [0])
    headers = []
    header_row = None
    name_col = None
    for r in range(min(len(rows), 14)):
        cells = rows[r] + [""] * (max_col - len(rows[r]))
        found = None
        for c, val in enumerate(cells):
            if _is_name_header(val):
                found = c
                break
        if found is not None:
            header_row = r
            name_col = found
            headers = [str(x or "").strip() for x in cells]
            break
    if header_row is None:
        # 无表头：选非空文本最多的一列作为名称列
        best_col, best_n = 0, -1
        for c in range(max_col):
            n = 0
            for r in rows:
                v = r[c] if c < len(r) else ""
                if _looks_like_name(v):
                    n += 1
            if n > best_n:
                best_col, best_n = c, n
        name_col = best_col
        headers = [""] * max_col
        data_start = 0
    else:
        data_start = header_row + 1
    field_cols = {}
    if header_row is not None:
        for c, h in enumerate(headers):
            hn = _norm_header(h)
            if not hn:
                continue
            if c == name_col:
                continue
            if "地址" in h:
                field_cols.setdefault("address", c)
            elif "联系人" in h or "负责人" in h:
                field_cols.setdefault("contact", c)
            elif "电话" in h or "手机" in h:
                field_cols.setdefault("phone", c)
            elif "备注" in h:
                field_cols.setdefault("note", c)
            elif "标签" in h:
                field_cols.setdefault("tags", c)
            elif "营业执照" in h or "信用代码" in h:
                field_cols.setdefault("license_code", c)
    col_labels = []
    for c in range(max_col):
        h = headers[c] if c < len(headers) else ""
        col_labels.append("%s列%s" % (_col_letter(c), (" " + h) if h else ""))
    return {"rows": rows, "header_row": header_row, "data_start": data_start, "name_col": name_col,
            "headers": headers, "field_cols": field_cols, "col_labels": col_labels, "col_count": max_col}


def extract_quota_items(info, col=None):
    """按指定名称列提取名单（去重、保持顺序），附带同行可选字段。"""
    rows = info.get("rows") or []
    col = info.get("name_col", 0) if col is None else col
    start = info.get("data_start", 0)
    header_row = info.get("header_row")
    header_val = ""
    if header_row is not None and header_row < len(rows) and col < len(rows[header_row]):
        header_val = str(rows[header_row][col] or "").strip()
    fcols = info.get("field_cols") or {}
    out = []
    seen = set()
    for r in rows[start:]:
        v = r[col] if col < len(r) else ""
        nm = str(v or "").replace("\r", " ").replace("\n", " ").replace("\u3000", " ").strip()
        if not nm or nm == header_val or not _looks_like_name(nm):
            continue
        nm = nm[:60]
        if nm in seen:
            continue
        seen.add(nm)
        item = {"name": nm}
        for key in ("address", "contact", "phone", "note", "license_code"):
            c = fcols.get(key)
            if c is not None and c < len(r):
                val = str(r[c] or "").strip()
                if val:
                    item[key] = val
        ctag = fcols.get("tags")
        if ctag is not None and ctag < len(r) and str(r[ctag] or "").strip():
            item["tags"] = db.normalize_unit_tags(str(r[ctag] or ""))
        out.append(item)
    return out


def classify_items(items, local_units=None):
    """与本地单位库匹配：名称完全一致（去首尾空白）视为匹配已有；否则为新增。"""
    if local_units is None:
        try:
            local_units = db.list_units()
        except Exception:
            local_units = []
    local_map = {}
    for u in local_units:
        nm = str(u.get("name") or "").strip()
        if nm and nm not in local_map:
            local_map[nm] = u
    rows = []
    for it in (items or []):
        nm = str(it.get("name") or "").strip()
        if not nm:
            continue
        u = local_map.get(nm)
        if u:
            info = " / ".join([x for x in [str(u.get("address") or "").strip(), str(u.get("contact") or "").strip(),
                                           str(u.get("phone") or "").strip()] if x])
            rows.append({"name": nm, "matched": True, "unit": u, "info": info or "已有单位", "item": it})
        else:
            rows.append({"name": nm, "matched": False, "unit": None, "info": "新增（确认后加入单位库）", "item": it})
    matched = sum(1 for r in rows if r["matched"])
    return {"rows": rows, "total": len(rows), "matched": matched, "new": len(rows) - matched}


def compose_final_order(existing_names, imported_names, replace=True):
    existing = [str(x).strip() for x in (existing_names or []) if str(x).strip()]
    imported = [str(x).strip() for x in (imported_names or []) if str(x).strip()]
    out = []
    seen = set()
    base = [] if replace else existing
    for nm in base + imported:
        if nm and nm not in seen:
            seen.add(nm)
            out.append(nm)
    return out


def add_unmatched_units(classified):
    """把预览中未匹配的单位新增进单位库；已匹配的不改动本地数据。返回 (added, errors)."""
    added = 0
    errors = []
    for r in classified.get("rows") or []:
        if r.get("matched"):
            continue
        it = r.get("item") or {}
        nm = str(r.get("name") or "").strip()
        if not nm:
            continue
        try:
            db.create_unit(nm, it.get("contact") or "", it.get("phone") or "", it.get("address") or "",
                           it.get("note") or "", tags=it.get("tags") or None, license_code=it.get("license_code") or "")
            added += 1
        except Exception as e:
            errors.append("%s：%s" % (nm, str(e)[:60]))
    return added, errors


def open_quota_import_dialog(app, parent, current_names, on_apply):
    """打开配额名单导入：选择文件 -> 预览工作表/名称列与本地匹配 -> 确认导入（新增未匹配单位）。"""
    path = T.ask_open_path(app.root, "选择配额名单文件（Excel / CSV / TXT / JSON）", ["sheets", "json"])
    if not path:
        return None
    try:
        sheets = load_quota_file(path)
    except Exception as e:
        T.show_warning(app.root, "导入配额名单失败", "无法解析文件：%s" % str(e)[:160])
        return None
    sheets = [(nm, rows) for nm, rows in (sheets or []) if rows]
    if not sheets:
        T.show_warning(app.root, "导入配额名单", "文件中没有可读取的数据。")
        return None
    infos = OrderedDict()
    for nm, rows in sheets:
        infos[nm] = detect_sheet_info(rows)
    # 默认工作表：优先含识别到名称表头的表，其次名单数量多的表
    best_name = None
    best_score = -1
    for nm, info in infos.items():
        cnt = len(extract_quota_items(info))
        score = cnt + (10000 if info.get("header_row") is not None else 0)
        if score > best_score:
            best_score = score
            best_name = nm
    panel = T.COLORS["panel"]
    top = tk.Toplevel(app.root)
    top.title("导入配额名单 · 预览与本地匹配 — %s" % os.path.basename(path))
    top.configure(bg=panel)
    try:
        top.transient(parent or app.root)
    except Exception:
        pass
    top.geometry("820x620")
    top.minsize(720, 500)
    wrap = tk.Frame(top, bg=panel)
    wrap.pack(padx=16, pady=12, fill="both", expand=True)
    tk.Label(wrap, text="文件：%s" % os.path.basename(path), bg=panel, fg=T.COLORS["ink"],
             font=T.f(10, True), anchor="w").pack(anchor="w")
    tk.Label(wrap, text="匹配上的直接沿用本地单位库中的已有单位（不重复新增、不改动原信息）；未匹配上的确认导入后作为新单位加入本地单位库，并加入配额名单。",
             bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=780).pack(anchor="w", pady=(2, 8))
    ctl = tk.Frame(wrap, bg=panel)
    ctl.pack(fill="x", pady=(0, 6))
    tk.Label(ctl, text="工作表", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(side="left")
    sheet_names = list(infos.keys())
    svar = tk.StringVar(value=best_name)
    scombo = T.combo(ctl, values=sheet_names, textvariable=svar, width=22)
    scombo.pack(side="left", padx=(6, 12))
    tk.Label(ctl, text="名称列", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(side="left")
    cvar = tk.StringVar()
    ccombo = T.combo(ctl, values=[], textvariable=cvar, width=26)
    ccombo.pack(side="left", padx=(6, 0))
    summary_lbl = tk.Label(wrap, text="", bg=panel, fg=T.COLORS["ink"], font=T.f(9, True), anchor="w")
    summary_lbl.pack(anchor="w", pady=(2, 4))
    tf, tree = T.make_tree(wrap, ("seq", "name", "status", "local"),
                           ("序号", "导入名单名称", "匹配结果", "本地单位信息"),
                           widths=(54, 280, 100, 330), anchors=("center", "w", "w", "w"), height=13, selectmode="browse")
    tf.pack(fill="both", expand=True, pady=(0, 6))
    try:
        tree.tag_configure("match", foreground="#1a7f37")
        tree.tag_configure("new", foreground="#b45309")
    except Exception:
        pass
    opt = tk.Frame(wrap, bg=panel)
    opt.pack(fill="x", pady=(2, 2))
    mode_var = tk.StringVar(value="replace")
    tk.Radiobutton(opt, text="替换当前已选配额名单（按导入顺序）", value="replace", variable=mode_var, bg=panel,
                   activebackground=panel, selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0).pack(side="left")
    tk.Radiobutton(opt, text="追加到当前名单末尾", value="append", variable=mode_var, bg=panel,
                   activebackground=panel, selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0).pack(side="left", padx=(14, 0))
    tk.Label(wrap, text="当前配额名单已选 %d 家；导入确认后名单顺序按预览顺序（替换）或原顺序 + 导入顺序（追加）。" % len(current_names or []),
             bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=780).pack(anchor="w", pady=(2, 6))
    btns = tk.Frame(wrap, bg=panel)
    btns.pack(fill="x", pady=(4, 0))
    state = {"info": None, "col": 0, "classified": None}
    btn_ok = T.button(btns, "确认导入", None, kind="primary", small=True)
    btn_ok.pack(side="right")
    T.button(btns, "取消", top.destroy, small=True).pack(side="right", padx=(0, 6))

    def _fill_col_combo():
        nm = svar.get()
        info = infos.get(nm)
        if not info:
            return
        labels = list(info.get("col_labels") or [])
        if not labels:
            labels = ["A列"]
        ccombo.configure(values=labels)
        cur = info.get("name_col", 0)
        try:
            cur = int(cur)
        except Exception:
            cur = 0
        if cur < 0 or cur >= len(labels):
            cur = 0
        cvar.set(labels[cur])
        state["info"] = info
        state["col"] = cur

    def _picked_col():
        info = state["info"]
        if not info:
            return 0
        labels = list(info.get("col_labels") or [])
        try:
            idx = labels.index(cvar.get())
        except Exception:
            idx = int(state.get("col") or 0)
        return max(0, idx)

    def refresh_preview(*a):
        info = state["info"]
        if not info:
            return
        col = _picked_col()
        state["col"] = col
        items = extract_quota_items(info, col)
        classified = classify_items(items)
        state["classified"] = classified
        try:
            tree.delete(*tree.get_children())
        except Exception:
            pass
        for i, r in enumerate(classified["rows"], start=1):
            tree.insert("", "end", values=(i, r["name"], "已匹配" if r["matched"] else "新增", r["info"]),
                        tags=(("match",) if r["matched"] else ("new",)))
        summary_lbl.configure(text="共读取 %d 条名单：已匹配本地单位 %d 家，未匹配将新增 %d 家" % (
            classified["total"], classified["matched"], classified["new"]))
        T.set_enabled(btn_ok, classified["total"] > 0)

    def on_sheet_change(*a):
        _fill_col_combo()
        refresh_preview()

    def on_col_change(*a):
        refresh_preview()

    def do_confirm():
        classified = state.get("classified") or {}
        if not classified.get("rows"):
            T.show_warning(top, "提示", "当前选择的列没有可导入的单位名称。")
            return
        added, errors = add_unmatched_units(classified)
        if errors:
            T.show_warning(top, "部分单位新增失败", "\n".join(errors[:10]) + ("\n…" if len(errors) > 10 else ""))
            refresh_preview()
            return
        imported_names = [r["name"] for r in classified["rows"]]
        final_order = compose_final_order(current_names, imported_names, replace=(mode_var.get() == "replace"))
        try:
            if callable(on_apply):
                on_apply(final_order)
        except Exception as e:
            T.show_warning(top, "应用名单失败", str(e)[:160])
            return
        T.toast(app.root, "已导入配额名单 %d 家：匹配 %d 家，新增单位 %d 家" % (
            classified["total"], classified["matched"], added), "success", 3200)
        top.destroy()

    btn_ok.configure(command=do_confirm)
    scombo.bind("<<ComboboxSelected>>", on_sheet_change)
    ccombo.bind("<<ComboboxSelected>>", on_col_change)
    _fill_col_combo()
    refresh_preview()
    top.bind("<Escape>", lambda e: top.destroy())

    def _closed(e=None):
        try:
            if parent is not None and parent.winfo_exists():
                parent.grab_set()
        except Exception:
            pass
    top.bind("<Destroy>", _closed)
    top.update_idletasks()
    try:
        x = app.root.winfo_rootx() + (app.root.winfo_width() - top.winfo_width()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - top.winfo_height()) // 3
        top.geometry("+%d+%d" % (max(0, x), max(0, y)))
    except Exception:
        pass
    try:
        top.grab_set()
    except Exception:
        pass
    return top
