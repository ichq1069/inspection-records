# -*- coding: utf-8 -*-
"""UOS / Linux 离线包冒烟测试：尽量在无 Windows 的环境中验证核心功能与 Tk 界面。"""
import io
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "src")
VENDOR = os.path.join(HERE, "vendor")
for _p in (VENDOR, SRC):
    if _p not in sys.path:
        sys.path.insert(0, _p)

TMP = tempfile.mkdtemp(prefix="inspection_uos_smoke_")
os.environ["INSPECTION_DATA_DIR"] = TMP


def main():
    print("python", sys.version.replace("\n", " "))
    import openpyxl
    print("openpyxl", openpyxl.__version__, openpyxl.__file__)
    assert os.path.abspath(openpyxl.__file__).startswith(os.path.abspath(VENDOR)), "vendor openpyxl not used"
    import db
    import tkutil as T
    import fill_store
    import quota_stats_io
    import excel_io
    import quota_import_ui
    import windnd
    assert windnd.clipboard_has_text() in (True, False)
    db.init_db()
    tpl = db.create_template("UOS冒烟模板", "uos", [
        {"id": "f_u", "label": "受检小区", "type": "unit", "required": True},
        {"id": "f_date", "label": "检查日期", "type": "date"},
        {"id": "f_x", "label": "具体隐患", "type": "textarea"},
        {"id": "f_w", "label": "发现一般隐患（处）", "type": "number", "auto_count_from": "f_x"},
        {"id": "f_h", "label": "隐藏项", "type": "text", "hidden": True, "required": True, "default": "隐藏默认"},
    ], unit_quota={"enabled": True, "per_unit": 1, "field_id": "f_u", "units": ["甲小区", "乙小区"], "tags": []})
    rec = db.create_record(tpl["id"], {"f_u": {"name": "甲小区"}, "f_date": "2027-01-01", "f_x": "1.甲\n2.乙", "f_h": "隐藏默认"})
    assert rec["data"]["f_w"] == 2, rec["data"]
    assert rec["data"]["f_h"] == "隐藏默认", rec["data"]
    tpl_full = db.get_template(tpl["id"])
    recs = db.records_for_export(tpl_full, scope="all")
    data = excel_io.export_template_xlsx(tpl_full, recs)
    assert data[:2] == b"PK" and len(data) > 1000
    fill_store.publish_form(tpl["id"])
    stats = fill_store.quota_stats(tpl["id"])
    assert [r["name"] for r in stats["rows"]] == ["甲小区", "乙小区"], stats["rows"]
    b = quota_stats_io.export_xlsx_bytes(stats)
    assert b[:2] == b"PK"
    wb = openpyxl.load_workbook(io.BytesIO(b))
    try:
        assert wb.sheetnames[:3] == ["配额统计表", "统计汇总", "记录明细"], wb.sheetnames
        ws = wb["配额统计表"]
        assert ws.max_row == 3, ws.max_row
        assert ws.cell(row=2, column=2).value == "甲小区" and ws.cell(row=3, column=2).value == "乙小区"
        assert ws.cell(row=2, column=1).value == rec["id"]
    finally:
        wb.close()
    cls = quota_import_ui.classify_items([{"name": "甲小区U"}, {"name": "新小区U"}])
    assert cls["total"] == 2 and cls["new"] == 2, cls
    fill_store.set_fill_sync_enabled(True)
    import lan_server
    srv = lan_server.LanServer(host="127.0.0.1", port=0)
    srv.start()
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:%d/fill/" % srv.port, timeout=8) as resp:
            body = resp.read()
            assert resp.status == 200 and len(body) > 500
    finally:
        srv.stop()
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    T.SILENT = True
    from main import App
    app = App(root)
    root.update()
    for pg, kw in (("home", {}), ("records", {"template_id": tpl["id"]}), ("design", {"template_id": tpl["id"]}),
                   ("fill", {}), ("settings", {}), ("units", {}), ("stats", {})):
        ok = app.show_page(pg, _force=True, **kw)
        root.update()
        assert ok, "show_page %s" % pg
    root.destroy()
    print("UOS_SMOKE_OK")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
