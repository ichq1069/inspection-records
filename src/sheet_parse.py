# -*- coding: utf-8 -*-
"""表格表头解析：读取 .xlsx / .xls / .csv 等工作表（含合并单元格），提取单行 / 多行表头为表单字段。

.xls 兼容：Excel 97-2003 二进制（BIFF8 / BIFF5，纯标准库读取 OLE 容器）、
以及常见的 HTML 表格伪 .xls、XML Spreadsheet 2003 伪 .xls；加密文件会给出明确提示。
"""
import csv
import datetime
import io
import os
import re
import struct
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

import excel_io

MAX_ROWS = 200
MAX_COLS = 100
MAX_FILE_BYTES = 30 * 1024 * 1024
CFB_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
FREESECT = 0xFFFFFFFF
ENDOFCHAIN = 0xFFFFFFFE
FATSECT = 0xFFFFFFFD
DIFSECT = 0xFFFFFFFC


# ---------------------------------------------------------------------------
# 单元格文本与工作表结构
# ---------------------------------------------------------------------------

def _cell_text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, (datetime.datetime, datetime.date)):
        try:
            return excel_io._cell_str(v)
        except Exception:
            return str(v)
    if isinstance(v, float):
        if v != v:
            return ""
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return ("%.10f" % v).rstrip("0").rstrip(".")
    return str(v).strip()


def _fmt_number(v):
    try:
        f = float(v)
        if f != f:
            return ""
        if abs(f) < 1e15 and f.is_integer():
            return str(int(f))
        return ("%.10f" % f).rstrip("0").rstrip(".")
    except Exception:
        return str(v if v is not None else "").strip()


def _make_sheet(name, rows, merges):
    rows = [[_cell_text(c) for c in list(r or [])[:MAX_COLS]] for r in list(rows or [])[:MAX_ROWS]]
    while rows and not any(str(c).strip() for c in rows[-1]):
        rows.pop()
    max_c = 0
    for r in rows:
        for i in range(len(r) - 1, -1, -1):
            if str(r[i]).strip():
                if i + 1 > max_c:
                    max_c = i + 1
                break
    if max_c == 0:
        rows = []
    else:
        for i, r in enumerate(rows):
            if len(r) < max_c:
                r.extend([""] * (max_c - len(r)))
            elif len(r) > max_c:
                r = r[:max_c]
            rows[i] = r
    ml = []
    for m in merges or []:
        try:
            r1, c1, r2, c2 = [int(x) for x in m]
        except Exception:
            continue
        r1 = max(0, r1)
        c1 = max(0, c1)
        r2 = min(r2, MAX_ROWS - 1)
        c2 = min(c2, MAX_COLS - 1)
        if rows:
            r2 = min(r2, len(rows) - 1)
            if max_c:
                c2 = min(c2, max_c - 1)
        if r1 > r2 or c1 > c2:
            continue
        if r2 > r1 or c2 > c1:
            ml.append((r1, c1, r2, c2))
    return {"name": str(name or "Sheet1").strip() or "Sheet1", "rows": rows, "merges": ml,
            "n_rows": len(rows), "n_cols": max_c}


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------

def _parse_csv_rows(raw):
    text, _enc = excel_io.decode_csv_bytes(raw)
    delim = ","
    sample = "\n".join(text.splitlines()[:30])
    if sample.strip():
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except Exception:
            counts = {}
            for d in (",", ";", "\t", "|"):
                counts[d] = sample.count(d)
            best = max(counts, key=lambda k: counts[k])
            delim = best if counts[best] > 0 else ","
    rows = []
    for i, row in enumerate(csv.reader(io.StringIO(text), delimiter=delim)):
        if i >= MAX_ROWS:
            break
        rows.append([str(c).strip() for c in row[:MAX_COLS]])
    return rows


# ---------------------------------------------------------------------------
# XLSX（openpyxl）
# ---------------------------------------------------------------------------

def _read_xlsx(raw):
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(raw), data_only=True)
    except Exception as e:
        raise ValueError("无法读取 Excel 文件（可能已加密或损坏）：%s" % str(e)[:80])
    out = []
    try:
        for ws in wb.worksheets:
            try:
                max_r = min(int(ws.max_row or 0), MAX_ROWS)
                max_c = min(int(ws.max_column or 0), MAX_COLS)
                if max_r <= 0 or max_c <= 0:
                    out.append(_make_sheet(ws.title, [], []))
                    continue
                rows = []
                for row in ws.iter_rows(min_row=1, max_row=max_r, max_col=max_c, values_only=True):
                    rows.append([_cell_text(v) for v in row])
                merges = []
                try:
                    for rng in ws.merged_cells.ranges:
                        r1, c1, r2, c2 = rng.min_row - 1, rng.min_col - 1, rng.max_row - 1, rng.max_col - 1
                        if r1 >= MAX_ROWS or c1 >= MAX_COLS:
                            continue
                        r2 = min(r2, MAX_ROWS - 1)
                        c2 = min(c2, MAX_COLS - 1)
                        if r2 > r1 or c2 > c1:
                            merges.append((r1, c1, r2, c2))
                except Exception:
                    merges = []
                out.append(_make_sheet(ws.title, rows, merges))
            except Exception:
                continue
    finally:
        try:
            wb.close()
        except Exception:
            pass
    return out


# ---------------------------------------------------------------------------
# HTML 伪 .xls（<table> 导出）
# ---------------------------------------------------------------------------

def _int_attr(v, default=1):
    try:
        n = int(str(v).strip())
        return n if n > 0 else default
    except Exception:
        return default


class _TableHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self._table = None
        self._row = None
        self._cell = None
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "table":
            if self._table is None:
                self._table = {"rows": [], "merges": []}
            else:
                self._depth += 1
            return
        if self._table is None or self._depth > 0:
            return
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            if self._row is None:
                self._row = []
            ad = {}
            for k, v in attrs:
                ad[str(k).lower()] = v
            self._cell = {"text": [], "colspan": min(_int_attr(ad.get("colspan"), 1), 50),
                          "rowspan": min(_int_attr(ad.get("rowspan"), 1), 40)}
        elif tag == "br" and self._cell is not None:
            self._cell["text"].append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "table" and self._table is not None:
            if self._depth > 0:
                self._depth -= 1
            else:
                self.tables.append(self._table)
                self._table = None
            return
        if self._table is None or self._depth > 0:
            return
        if tag in ("td", "th") and self._cell is not None:
            txt = re.sub(r"\s+", " ", "".join(self._cell["text"])).strip()
            if self._row is None:
                self._row = []
            self._row.append({"text": txt, "colspan": self._cell["colspan"], "rowspan": self._cell["rowspan"]})
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self._table["rows"].append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None and self._depth == 0:
            self._cell["text"].append(data)


def _expand_html_table(trows):
    rows = []
    merges = []
    occupied = {}
    max_r = min(len(trows), MAX_ROWS)
    for r in range(max_r):
        cells = trows[r]
        vals = []
        c = 0
        ci = 0
        while ci < len(cells) and c < MAX_COLS:
            while occupied.get((r, c)) and c < MAX_COLS:
                if len(vals) == c:
                    vals.append("")
                c += 1
            if ci >= len(cells) or c >= MAX_COLS:
                break
            cell = cells[ci]
            ci += 1
            cs = max(1, min(int(cell.get("colspan") or 1), MAX_COLS - c))
            rs = max(1, min(int(cell.get("rowspan") or 1), MAX_ROWS - r))
            r2 = r + rs - 1
            c2 = min(c + cs - 1, MAX_COLS - 1)
            while len(vals) < c:
                vals.append("")
            if len(vals) == c:
                vals.append(cell.get("text") or "")
            else:
                vals[c] = cell.get("text") or ""
            if r2 > r or c2 > c:
                merges.append((r, c, r2, c2))
            for rr in range(r, r2 + 1):
                for cc in range(c, c2 + 1):
                    if rr == r and cc == c:
                        continue
                    occupied[(rr, cc)] = True
            c += cs
        while occupied.get((r, c)) and len(vals) < MAX_COLS:
            if len(vals) == c:
                vals.append("")
            c += 1
        rows.append(vals)
    return rows, merges


def _read_html_tables(raw, stem):
    text = _decode_text(raw)
    p = _TableHTMLParser()
    try:
        p.feed(text)
        p.close()
    except Exception:
        return []
    out = []
    for idx, t in enumerate(p.tables or []):
        trows = t.get("rows") or []
        if not trows:
            continue
        rows, merges = _expand_html_table(trows)
        nm = (stem or "Sheet1") if len(p.tables) == 1 else ("Sheet%d" % (idx + 1))
        out.append(_make_sheet(nm, rows, merges))
    return out


# ---------------------------------------------------------------------------
# XML Spreadsheet 2003 伪 .xls（Workbook/Worksheet/Table）
# ---------------------------------------------------------------------------

def _local(tag):
    s = str(tag or "")
    return s.split("}", 1)[-1] if "}" in s else s


def _xml_attr(elem, name):
    for k, v in elem.attrib.items():
        if _local(k) == name:
            return v
    return None


def _read_spreadsheetml(raw, stem):
    text = _decode_text(raw)
    root = ET.fromstring(text)
    out = []
    for ws in root.iter():
        if _local(ws.tag) != "Worksheet":
            continue
        name = _xml_attr(ws, "Name") or ("Sheet%d" % (len(out) + 1))
        table = None
        for el in ws.iter():
            if _local(el.tag) == "Table":
                table = el
                break
        if table is None:
            out.append(_make_sheet(name, [], []))
            continue
        rows_map = {}
        merges = []
        r_auto = -1
        for row_el in list(table):
            if _local(row_el.tag) != "Row":
                continue
            ridx = _xml_attr(row_el, "Index")
            if ridx is not None and str(ridx).strip().isdigit():
                r_idx = int(str(ridx).strip()) - 1
            else:
                r_idx = r_auto + 1
            r_auto = r_idx
            if r_idx < 0 or r_idx >= MAX_ROWS:
                continue
            vals = []
            c_auto = -1
            for cell in list(row_el):
                if _local(cell.tag) != "Cell":
                    continue
                cidx = _xml_attr(cell, "Index")
                if cidx is not None and str(cidx).strip().isdigit():
                    c_idx = int(str(cidx).strip()) - 1
                else:
                    c_idx = c_auto + 1
                c_auto = c_idx
                if c_idx < 0 or c_idx >= MAX_COLS:
                    continue
                txt = ""
                for ch in list(cell):
                    if _local(ch.tag) == "Data":
                        txt = "".join(ch.itertext()).strip()
                        break
                while len(vals) < c_idx:
                    vals.append("")
                if len(vals) == c_idx:
                    vals.append(txt)
                else:
                    vals[c_idx] = txt
                try:
                    ma = int(str(_xml_attr(cell, "MergeAcross") or 0).strip() or 0)
                    md = int(str(_xml_attr(cell, "MergeDown") or 0).strip() or 0)
                except Exception:
                    ma = md = 0
                ma = max(0, min(ma, MAX_COLS - 1 - c_idx))
                md = max(0, min(md, MAX_ROWS - 1 - r_idx))
                if ma or md:
                    merges.append((r_idx, c_idx, r_idx + md, c_idx + ma))
                c_auto = c_idx + ma
            rows_map[r_idx] = vals
        if rows_map:
            max_r = min(max(rows_map.keys()), MAX_ROWS - 1)
            rows = [rows_map.get(i, []) for i in range(max_r + 1)]
        else:
            rows = []
        out.append(_make_sheet(name, rows, merges))
    return out


def _decode_text(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except Exception:
            pass
    encs = []
    m = re.search(rb'charset\s*=\s*["\']?\s*([A-Za-z0-9_\-]+)', raw[:4096])
    if m:
        enc = m.group(1).decode("ascii", "ignore").lower()
        if enc in ("gb2312", "gbk", "gb18030"):
            encs.append("gb18030")
        elif enc:
            encs.append(enc)
    for e in encs + ["utf-8-sig", "gb18030", "utf-16"]:
        try:
            return raw.decode(e)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# 旧版 .xls：OLE 复合文档 + BIFF8 / BIFF5（纯标准库）
# ---------------------------------------------------------------------------

def _cfb_extract(raw):
    if len(raw) < 512 or raw[:8] != CFB_MAGIC:
        raise ValueError("不是有效的 Excel 97-2003 (.xls) 文件")
    major = struct.unpack_from("<H", raw, 0x1A)[0]
    sec_shift = struct.unpack_from("<H", raw, 0x1E)[0]
    mini_shift = struct.unpack_from("<H", raw, 0x20)[0]
    if sec_shift < 7 or sec_shift > 16 or mini_shift < 3 or mini_shift > sec_shift:
        raise ValueError("不支持的 .xls 文件格式")
    sec_size = 1 << sec_shift
    mini_size = 1 << mini_shift
    num_fat = struct.unpack_from("<I", raw, 0x2C)[0]
    first_dir = struct.unpack_from("<I", raw, 0x30)[0]
    mini_cutoff = struct.unpack_from("<I", raw, 0x38)[0] or 4096
    first_minifat = struct.unpack_from("<I", raw, 0x3C)[0]
    num_minifat = struct.unpack_from("<I", raw, 0x40)[0]
    first_difat = struct.unpack_from("<I", raw, 0x44)[0]
    num_difat = struct.unpack_from("<I", raw, 0x48)[0]

    def read_sec(sid):
        off = (sid + 1) * sec_size
        if sid < 0 or off < 0 or off >= len(raw):
            return b""
        return raw[off:off + sec_size]

    per_sec = sec_size // 4
    difat = list(struct.unpack_from("<109I", raw, 0x4C))
    sid = first_difat
    seen = set()
    count = 0
    while sid not in (ENDOFCHAIN, FREESECT) and sid not in seen and count < min(max(num_difat, 0) + 8, 4096):
        seen.add(sid)
        count += 1
        buf = read_sec(sid)
        if len(buf) < sec_size:
            break
        vals = list(struct.unpack_from("<%dI" % per_sec, buf, 0))
        difat.extend(vals[:-1])
        sid = vals[-1]
    fat_sids = [x for x in difat if x not in (FREESECT, ENDOFCHAIN, FATSECT, DIFSECT)]
    if num_fat > 0:
        fat_sids = fat_sids[:num_fat]
    fat = []
    for fsid in fat_sids:
        buf = read_sec(fsid)
        if len(buf) < 4:
            break
        n = len(buf) // 4
        fat.extend(struct.unpack_from("<%dI" % n, buf, 0))
    if not fat:
        raise ValueError("读取 .xls 文件分配表失败，文件可能已损坏")

    def chain_sids(start, table, limit=200000):
        out = []
        cur = start
        seen_c = set()
        while cur not in (ENDOFCHAIN, FREESECT) and cur < len(table) and cur not in seen_c and len(out) < limit:
            seen_c.add(cur)
            out.append(cur)
            cur = table[cur]
        return out

    def read_chain(start, size=None, table=None, mini_stream=b"", use_mini=False):
        sids = chain_sids(start, fat if table is None else table)
        buf = bytearray()
        for s in sids:
            if use_mini:
                off = s * mini_size
                if off >= len(mini_stream):
                    break
                buf.extend(mini_stream[off:off + mini_size])
            else:
                b = read_sec(s)
                if not b:
                    break
                buf.extend(b)
        if size is not None:
            return bytes(buf[:size])
        return bytes(buf)

    dir_data = read_chain(first_dir)
    if not dir_data:
        raise ValueError("读取 .xls 目录失败，文件可能已损坏")
    entries = []
    for off in range(0, len(dir_data) - 127, 128):
        e = dir_data[off:off + 128]
        etype = e[0x42]
        if etype == 0:
            continue
        nlen = struct.unpack_from("<H", e, 0x40)[0]
        try:
            nm = e[:max(0, min(nlen, 64) - 2)].decode("utf-16le", "ignore")
        except Exception:
            nm = ""
        start_sid = struct.unpack_from("<I", e, 0x74)[0]
        if major >= 4:
            size = struct.unpack_from("<Q", e, 0x78)[0]
        else:
            size = struct.unpack_from("<I", e, 0x78)[0]
        entries.append({"name": nm, "type": etype, "start": start_sid, "size": size})
    root = next((x for x in entries if x["type"] == 5), None)
    wb_entry = None
    for x in entries:
        if x["type"] == 2 and x["name"].strip().lower() in ("workbook", "book"):
            wb_entry = x
            if x["name"].strip().lower() == "workbook":
                break
    if wb_entry is None:
        if b"EncryptedPackage" in raw or "EncryptedPackage".encode("utf-16le") in raw:
            raise ValueError("该 Excel 文件已加密（设置了打开密码），请先在 Excel / WPS 中取消密码，或另存为 .xlsx / .csv 后再导入")
        raise ValueError("该 .xls 文件中未找到工作簿数据，可能不是有效的 Excel 97-2003 文件或已损坏")
    if wb_entry["size"] < mini_cutoff and root is not None and root["size"] > 0:
        mini_stream = read_chain(root["start"], root["size"])
        minifat_data = b""
        if first_minifat not in (ENDOFCHAIN, FREESECT) and num_minifat > 0:
            minifat_data = read_chain(first_minifat, num_minifat * sec_size)
        minifat = []
        if len(minifat_data) >= 4:
            minifat = list(struct.unpack_from("<%dI" % (len(minifat_data) // 4), minifat_data, 0))
        data = read_chain(wb_entry["start"], wb_entry["size"], table=minifat, mini_stream=mini_stream, use_mini=True)
    else:
        data = read_chain(wb_entry["start"], wb_entry["size"])
    if not data:
        raise ValueError("读取 .xls 工作簿数据失败")
    return data


def _iter_records(data, start=0):
    n = len(data)
    pos = start
    while pos + 4 <= n:
        rid, rlen = struct.unpack_from("<HH", data, pos)
        if rid == 0 and rlen == 0:
            break
        if pos + 4 + rlen > n:
            yield pos, rid, data[pos + 4:n]
            break
        yield pos, rid, data[pos + 4:pos + 4 + rlen]
        pos += 4 + rlen


def _decode_legacy(raw):
    if not raw:
        return ""
    try:
        return raw.decode("gb18030")
    except Exception:
        pass
    try:
        return raw.decode("utf-8")
    except Exception:
        return raw.decode("latin1", "ignore")


def _unpack_rk(rk):
    rk &= 0xFFFFFFFF
    if rk & 0x02:
        val = rk >> 2
        if rk & 0x80000000:
            val -= 0x40000000
        val = float(val)
    else:
        val = struct.unpack("<d", struct.pack("<II", 0, rk & 0xFFFFFFFC))[0]
    if rk & 0x01:
        val /= 100.0
    return val


def _legacy_text(payload, start, cch):
    """BIFF5 及更早版本字符串：cch 为字符数；中文（GBK 等双字节）按 2 字节/字尝试。"""
    try:
        cch = int(cch)
    except Exception:
        return ""
    if cch <= 0:
        return ""
    raw2 = payload[start:start + cch * 2]
    if len(raw2) >= cch * 2:
        try:
            s2 = raw2.decode("gb18030")
            if len(s2) == cch:
                return s2.strip()
        except Exception:
            pass
    raw1 = payload[start:start + cch]
    return _decode_legacy(raw1).strip()


def _xls_string(payload, off, biff8):
    if biff8:
        if off + 3 > len(payload):
            return ""
        cch = struct.unpack_from("<H", payload, off)[0]
        flags = payload[off + 2]
        p = off + 3
        if flags & 0x01:
            return payload[p:p + cch * 2].decode("utf-16le", "ignore").strip()
        return payload[p:p + cch].decode("latin1", "ignore").strip()
    if off + 2 > len(payload):
        return ""
    cch = struct.unpack_from("<H", payload, off)[0]
    return _legacy_text(payload, off + 2, cch)


def parse_sst_chunks(chunks):
    """解析 BIFF8 SST 及后续 CONTINUE 记录，返回共享字符串列表。"""
    state = {"ci": 0, "off": 0}
    chunks = [bytes(c or b"") for c in (chunks or [])]

    def norm():
        while state["ci"] < len(chunks) and state["off"] >= len(chunks[state["ci"]]):
            state["ci"] += 1
            state["off"] = 0

    def left():
        norm()
        if state["ci"] >= len(chunks):
            return 0
        return len(chunks[state["ci"]]) - state["off"]

    def at_end():
        return left() <= 0

    def read_bytes(n):
        out = bytearray()
        while n > 0:
            if left() <= 0:
                break
            take = min(n, left())
            ch = chunks[state["ci"]]
            out.extend(ch[state["off"]:state["off"] + take])
            state["off"] += take
            n -= take
        return bytes(out)

    def read_u8():
        b = read_bytes(1)
        return b[0] if b else 0

    def read_u16():
        b = read_bytes(2)
        return struct.unpack("<H", b)[0] if len(b) == 2 else 0

    def read_u32():
        b = read_bytes(4)
        return struct.unpack("<I", b)[0] if len(b) == 4 else 0

    header = read_bytes(8)
    if len(header) < 8:
        return []
    _total, unique = struct.unpack("<II", header)
    out = []
    for _i in range(min(unique, 60000)):
        if at_end():
            break
        cch = read_u16()
        flags = read_u8()
        unicode_flag = bool(flags & 0x01)
        rich = (flags & 0x08) != 0
        ext = (flags & 0x04) != 0
        chars = []
        remaining = cch
        while remaining > 0:
            if left() <= 0:
                break
            bpc = 2 if unicode_flag else 1
            avail = left()
            nchars = min(remaining, avail // bpc)
            if nchars <= 0:
                # 当前 CONTINUE 块剩余字节不足一个字符：下一块首字节是新的选项标志
                state["ci"] += 1
                state["off"] = 0
                norm()
                if state["ci"] >= len(chunks):
                    break
                g = chunks[state["ci"]][0] if chunks[state["ci"]] else 0
                state["off"] = 1
                unicode_flag = bool(g & 0x01)
                continue
            take = nchars * bpc
            ch = chunks[state["ci"]]
            raw_ch = ch[state["off"]:state["off"] + take]
            state["off"] += take
            remaining -= nchars
            try:
                chars.append(raw_ch.decode("utf-16le" if unicode_flag else "latin1"))
            except Exception:
                chars.append(raw_ch.decode("utf-16le" if unicode_flag else "latin1", "ignore"))
            if remaining > 0:
                norm()
                if state["ci"] < len(chunks) and state["off"] == 0:
                    # 进入下一 CONTINUE 记录且本字符串仍要继续：首字节是选项标志
                    g = chunks[state["ci"]][0] if chunks[state["ci"]] else 0
                    state["off"] = 1
                    unicode_flag = bool(g & 0x01)
        if rich:
            runs = read_u16()
            read_bytes(runs * 4)
        if ext:
            ext_len = read_u32()
            read_bytes(ext_len)
        out.append("".join(chars))
    return out


def _parse_biff_workbook(data):
    records = list(_iter_records(data))
    if not records or records[0][1] != 0x0809:
        raise ValueError("不是有效的 Excel 工作簿数据")
    bof = records[0][2]
    vers = struct.unpack_from("<H", bof, 0)[0] if len(bof) >= 2 else 0x0600
    biff8 = vers >= 0x0600
    sheets_meta = []
    sst = []
    encrypted = False
    i = 1
    n = len(records)
    while i < n:
        _off, rid, payload = records[i]
        if rid == 0x000A:
            break
        if rid == 0x002F:
            encrypted = True
        elif rid == 0x0085 and len(payload) >= 8:
            lb = struct.unpack_from("<I", payload, 0)[0]
            cch = payload[6]
            flags = payload[7]
            if biff8 and (flags & 0x01):
                nm = payload[8:8 + cch * 2].decode("utf-16le", "ignore")
            else:
                nm = _legacy_text(payload, 8, cch)
            sheets_meta.append({"offset": lb, "name": nm.strip() or ("Sheet%d" % (len(sheets_meta) + 1))})
        elif rid == 0x00FC and biff8:
            chunks = [payload]
            j = i + 1
            while j < n and records[j][1] == 0x003C:
                chunks.append(records[j][2])
                j += 1
            try:
                sst = parse_sst_chunks(chunks)
            except Exception:
                sst = []
            i = j
            continue
        i += 1
    if encrypted:
        raise ValueError("该 .xls 文件已加密（设置了打开密码），请先在 Excel / WPS 中取消密码，或另存为 .xlsx / .csv 后再导入")
    by_off = {}
    for idx, (off, _rid, _payload) in enumerate(records):
        by_off[off] = idx
    out = []
    offsets_sorted = [off for (off, _rid, _payload) in records]
    for meta in sheets_meta:
        start_idx = by_off.get(meta["offset"])
        if start_idx is None:
            for idx, off in enumerate(offsets_sorted):
                if off >= meta["offset"]:
                    start_idx = idx
                    break
        if start_idx is None:
            continue
        res = _parse_biff_sheet(records, start_idx, sst, biff8)
        if res is None:
            continue
        rows, merges = res
        out.append(_make_sheet(meta["name"], rows, merges))
    return out


def _parse_biff_sheet(records, start_idx, sst, biff8):
    if start_idx >= len(records) or records[start_idx][1] != 0x0809:
        return None
    bof = records[start_idx][2]
    dt = struct.unpack_from("<H", bof, 2)[0] if len(bof) >= 4 else 0x0010
    if dt != 0x0010:
        return None
    cells = {}
    merges = []
    pending_formula = None
    for idx in range(start_idx + 1, len(records)):
        _off, rid, payload = records[idx]
        if rid == 0x000A:
            break
        if rid == 0x0006 and len(payload) >= 14:
            r, c, _xf = struct.unpack_from("<HHH", payload, 0)
            res = payload[6:14]
            if res[6:8] == b"\xff\xff":
                typ = res[0]
                if typ == 0:
                    pending_formula = (r, c)
                elif typ == 1 and len(res) >= 3:
                    cells[(r, c)] = "TRUE" if res[2] else "FALSE"
            else:
                try:
                    cells[(r, c)] = _fmt_number(struct.unpack("<d", res)[0])
                except Exception:
                    pass
        elif rid == 0x0207 and pending_formula is not None:
            try:
                cells[pending_formula] = _xls_string(payload, 0, biff8)
            except Exception:
                pass
            pending_formula = None
        elif rid == 0x00FD and len(payload) >= 10:
            r, c, _xf, isst = struct.unpack_from("<HHHI", payload, 0)
            if 0 <= isst < len(sst):
                cells[(r, c)] = sst[isst]
        elif rid == 0x0204 and len(payload) >= 8:
            r, c, _xf = struct.unpack_from("<HHH", payload, 0)
            try:
                cells[(r, c)] = _xls_string(payload, 6, biff8)
            except Exception:
                pass
        elif rid == 0x0203 and len(payload) >= 14:
            r, c, _xf = struct.unpack_from("<HHH", payload, 0)
            try:
                cells[(r, c)] = _fmt_number(struct.unpack_from("<d", payload, 6)[0])
            except Exception:
                pass
        elif rid == 0x027E and len(payload) >= 10:
            r, c, _xf = struct.unpack_from("<HHH", payload, 0)
            try:
                cells[(r, c)] = _fmt_number(_unpack_rk(struct.unpack_from("<I", payload, 6)[0]))
            except Exception:
                pass
        elif rid == 0x00BD and len(payload) >= 12:
            r, c_first = struct.unpack_from("<HH", payload, 0)
            n_items = (len(payload) - 6) // 6
            for k in range(n_items):
                try:
                    rk = struct.unpack_from("<I", payload, 4 + k * 6 + 2)[0]
                    cells[(r, c_first + k)] = _fmt_number(_unpack_rk(rk))
                except Exception:
                    continue
        elif rid == 0x0205 and len(payload) >= 8:
            r, c, _xf, val, is_err = struct.unpack_from("<HHHBB", payload, 0)
            if not is_err:
                cells[(r, c)] = "TRUE" if val else "FALSE"
        elif rid == 0x00E5 and len(payload) >= 2:
            cnt = struct.unpack_from("<H", payload, 0)[0]
            for k in range(min(cnt, (len(payload) - 2) // 8)):
                r1, r2, c1, c2 = struct.unpack_from("<HHHH", payload, 2 + k * 8)
                if r2 > r1 or c2 > c1:
                    merges.append((r1, c1, r2, c2))
    if not cells and not merges:
        return [], []
    max_r = 0
    max_c = 0
    for (r, c) in cells.keys():
        if r > max_r:
            max_r = r
        if c > max_c:
            max_c = c
    for (r1, c1, r2, c2) in merges:
        if r2 > max_r:
            max_r = r2
        if c2 > max_c:
            max_c = c2
    max_r = min(max_r, MAX_ROWS - 1)
    max_c = min(max_c, MAX_COLS - 1)
    rows = [["" for _ in range(max_c + 1)] for _ in range(max_r + 1)]
    for (r, c), v in cells.items():
        if 0 <= r <= max_r and 0 <= c <= max_c and v is not None:
            rows[r][c] = _cell_text(v)
    ml = []
    for (r1, c1, r2, c2) in merges:
        r1 = max(0, min(r1, MAX_ROWS - 1))
        c1 = max(0, min(c1, MAX_COLS - 1))
        r2 = max(0, min(r2, MAX_ROWS - 1))
        c2 = max(0, min(c2, MAX_COLS - 1))
        ml.append((r1, c1, r2, c2))
    return rows, ml


# ---------------------------------------------------------------------------
# 入口：读取表格文件
# ---------------------------------------------------------------------------

def _read_fallback(raw, stem):
    if raw[:2] == b"PK":
        try:
            sheets = _read_xlsx(raw)
            if sheets:
                return sheets
        except Exception:
            pass
    if raw[:8] == CFB_MAGIC:
        return _parse_biff_workbook(_cfb_extract(raw))
    head = raw[:65536].lower()
    if (b"<html" in head or b"<table" in head or b"<tr" in head) and (b"<td" in head or b"<th" in head):
        try:
            sheets = _read_html_tables(raw, stem)
            if sheets:
                return sheets
        except Exception:
            pass
    stripped = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped[:1] == b"<":
        try:
            sheets = _read_spreadsheetml(raw, stem)
            if sheets:
                return sheets
        except Exception:
            pass
    if b"\x00" not in raw[:4096]:
        try:
            rows = _parse_csv_rows(raw)
            if rows and any(any(str(c).strip() for c in r) for r in rows):
                return [_make_sheet(stem or "Sheet1", rows, [])]
        except Exception:
            pass
    raise ValueError("无法识别的表格文件。请确认是有效的 Excel（.xlsx / .xls）或 CSV 表格；"
                     "若 .xls 已加密或为特殊格式，请在 Excel / WPS 中另存为 .xlsx 或 .csv 后再导入")


def read_sheets(path):
    """读取表格文件，返回 {"path","filename","kind","sheets":[{"name","rows","merges","n_rows","n_cols"}]}。"""
    path = str(path or "")
    if not path:
        raise ValueError("请选择表格文件")
    if not os.path.isfile(path):
        raise ValueError("文件不存在：%s" % path)
    try:
        size = os.path.getsize(path)
    except Exception:
        size = 0
    if size > MAX_FILE_BYTES:
        raise ValueError("文件过大（超过 %d MB），请精简工作表后再导入" % (MAX_FILE_BYTES // 1048576))
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except Exception as e:
        raise ValueError("无法读取文件：%s" % e)
    if not raw.strip():
        raise ValueError("文件内容为空")
    ext = os.path.splitext(path)[1].lower()
    fname = os.path.basename(path)
    stem = os.path.splitext(fname)[0]
    sheets = []
    if ext in (".xlsx", ".xlsm"):
        if raw[:8] == CFB_MAGIC:
            # 加密的 xlsx 是 OLE 容器；也可能是改名的旧版 .xls
            if b"EncryptedPackage" in raw or "EncryptedPackage".encode("utf-16le") in raw:
                raise ValueError("该 Excel 文件已加密（设置了打开密码），请先在 Excel / WPS 中取消密码后再导入")
            sheets = _read_fallback(raw, stem)
        elif raw[:2] != b"PK":
            # 改名的 HTML 表格 / XML Spreadsheet / CSV 等
            sheets = _read_fallback(raw, stem)
        else:
            try:
                sheets = _read_xlsx(raw)
            except ValueError as e_xlsx:
                try:
                    sheets = _read_fallback(raw, stem)
                except Exception:
                    raise e_xlsx
            except Exception:
                sheets = []
            if not sheets:
                sheets = _read_fallback(raw, stem)
    elif ext == ".xls":
        sheets = _read_fallback(raw, stem)
    elif ext in (".csv", ".txt"):
        rows = _parse_csv_rows(raw)
        sheets = [_make_sheet(stem or "CSV", rows, [])] if rows else []
    else:
        sheets = _read_fallback(raw, stem)
    sheets = [s for s in (sheets or []) if s.get("rows") or s.get("merges")]
    if not sheets:
        raise ValueError("表格中没有可读取的数据")
    return {"path": path, "filename": fname, "kind": ext.lstrip(".") or "table", "sheets": sheets}


# ---------------------------------------------------------------------------
# 表头检测与字段提取
# ---------------------------------------------------------------------------

def _clean(s):
    return re.sub(r"\s+", " ", str(s if s is not None else "").replace("\u3000", " ")).strip()


def _merge_map(merges, max_cells=8000):
    mp = {}
    for (r1, c1, r2, c2) in merges or []:
        if (r2 - r1 + 1) * (c2 - c1 + 1) > max_cells:
            continue
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                if r == r1 and c == c1:
                    continue
                mp[(r, c)] = (r1, c1)
    return mp


def _cell_getter(sheet):
    rows = sheet.get("rows") or []
    mp = _merge_map(sheet.get("merges") or [])
    ncols = sheet.get("n_cols") or max([len(r) for r in rows] or [0])

    def get(r, c):
        if r < 0 or c < 0 or c >= ncols:
            return ""
        src = mp.get((r, c))
        if src is not None:
            r, c = src
        if r >= len(rows) or c >= len(rows[r]):
            return ""
        return str(rows[r][c] if rows[r][c] is not None else "")

    return get, ncols


def _col_letter(c):
    n = int(c) + 1
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _row_info(get, ncols, r, merges):
    vals = [_clean(get(r, c)) for c in range(ncols)]
    non = [v for v in vals if v]
    distinct = len(set(non))
    hmerge = any(r1 <= r <= r2 and c2 > c1 for (r1, c1, r2, c2) in merges)
    return non, distinct, hmerge


def detect_header_rows(sheet):
    """猜测表头起止行（0 基，含）。支持跳过标题行、识别合并单元格的多行表头。"""
    rows = sheet.get("rows") or []
    merges = sheet.get("merges") or []
    get, ncols = _cell_getter(sheet)
    if not rows or ncols <= 0:
        return {"start_row": 0, "end_row": 0, "mode": "single"}
    nrows = len(rows)
    r = 0
    while r < nrows:
        non, _d, _m = _row_info(get, ncols, r, merges)
        if non:
            break
        r += 1
    if r >= nrows:
        return {"start_row": 0, "end_row": 0, "mode": "single"}
    # 跳过标题行：整行只有 1 个不同文本，下一行有多个列名
    guard = 0
    while r + 1 < nrows and guard < 5:
        guard += 1
        non, distinct, _hm = _row_info(get, ncols, r, merges)
        nnon, ndistinct, _nhm = _row_info(get, ncols, r + 1, merges)
        if not nnon:
            r += 1
            continue
        if distinct <= 1 and ndistinct >= 2:
            r += 1
        else:
            break
    start = r
    end = start
    _non, distinct, hm = _row_info(get, ncols, start, merges)
    if start + 1 < nrows:
        nnon, ndistinct, _nhm = _row_info(get, ncols, start + 1, merges)
        group_by_blank = (distinct < ndistinct and distinct >= 1 and distinct <= max(1, ncols // 2) and not hm)
        if nnon and ndistinct >= 2 and (hm or group_by_blank):
            end = start + 1
            if end + 1 < nrows:
                _n2, d2, hm2 = _row_info(get, ncols, end, merges)
                n3, d3, _hm3 = _row_info(get, ncols, end + 1, merges)
                if hm2 and n3 and d3 >= max(2, d2):
                    end = end + 1
    return {"start_row": start, "end_row": end, "mode": "single" if end == start else "multi"}


_SERIAL_LABELS = ("序号", "序", "no", "no.", "no:", "编号序", "#")
_DATE_KEYS = ("日期", "期限")
_NUM_KEYS = ("数量", "人数", "个数", "次数", "金额", "面积", "份数", "项数", "件数")
_TEXTAREA_KEYS = ("备注", "说明", "情况", "内容", "问题", "整改", "措施", "意见", "描述", "详情", "经过", "原因", "建议", "隐患")


def _infer_type(label):
    s = str(label or "")
    if any(k in s for k in _DATE_KEYS):
        return "date"
    if any(k in s for k in _NUM_KEYS):
        return "number"
    if s.endswith("数") and not any(k in s for k in ("数据", "分数", "系数", "指数", "参数")):
        return "number"
    if any(k in s for k in _TEXTAREA_KEYS):
        return "textarea"
    return "text"


def _unique_label(label, used, max_len=40):
    base = str(label or "").strip()[:max_len]
    if base not in used:
        return base
    n = 2
    while n < 1000:
        suffix = "（%d）" % n
        cand = base[:max_len - len(suffix)] + suffix
        if cand not in used:
            return cand
        n += 1
    return base


def extract_fields(sheet, start_row, end_row, sep=" / ", skip_serial=True, infer_types=True):
    """把指定表头行（0 基，含起止）按列提取为字段定义。合并单元格取左上角文本。"""
    rows = sheet.get("rows") or []
    get, ncols = _cell_getter(sheet)
    try:
        start_row = int(start_row)
        end_row = int(end_row)
    except Exception:
        raise ValueError("表头行号需为整数")
    if start_row < 0:
        start_row = 0
    if end_row < start_row:
        end_row = start_row
    if not rows or ncols <= 0 or start_row >= len(rows):
        raise ValueError("表头行超出表格范围（当前工作表共 %d 行）" % len(rows))
    if end_row >= len(rows):
        end_row = len(rows) - 1
    sep = str(sep if sep is not None else " / ")
    fields = []
    columns = []
    skipped = []
    blank_cols = []
    used = set()
    for c in range(ncols):
        parts = []
        for r in range(start_row, end_row + 1):
            t = _clean(get(r, c))
            if t and (not parts or parts[-1] != t):
                parts.append(t)
        label = _clean(sep.join(parts)) if parts else ""
        letter = _col_letter(c)
        if not label:
            blank_cols.append({"col": c, "letter": letter})
            continue
        norm = label.lower().replace(" ", "")
        if skip_serial and norm in _SERIAL_LABELS:
            skipped.append({"col": c, "letter": letter, "label": label, "reason": "序号列"})
            continue
        clipped = label[:40]
        if clipped in used:
            clipped = _unique_label(clipped, used)
        used.add(clipped)
        ftype = _infer_type(label) if infer_types else "text"
        field = {"label": clipped, "type": ftype, "required": False, "options": [],
                 "default": "", "show_in_list": ftype in ("text", "number", "date"),
                 "placeholder": "", "help": "", "remind": False, "source": "options"}
        fields.append(field)
        columns.append({"col": c, "letter": letter, "label": clipped, "parts": parts, "type": ftype})
    if not fields:
        raise ValueError("所选表头行没有识别到任何列标题，请调整「表头起始行 / 结束行」后重新预览")
    return {"fields": fields, "columns": columns, "skipped": skipped, "blank_columns": blank_cols,
            "n_cols": ncols, "start_row": start_row, "end_row": end_row, "separator": sep}
