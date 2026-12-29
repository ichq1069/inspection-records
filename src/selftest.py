# -*- coding: utf-8 -*-
"""程序自检：覆盖数据库、GUI、导入导出、局域网、附件、单位信息等回归测试。"""
import os
import sys
import traceback
import tkinter as tk

import db
import tkutil as T
import page_io
import page_design
import page_logs
import login_dialog
import guest_entry
import quick_access
import quick_hub


def run_selftest(outfile, app_cls=None):
    if app_cls is None:
        from main import App as app_cls
    import io
    import json as _json
    import shutil
    import excel_io
    from openpyxl import load_workbook

    import time
    result = {"ok": False, "checks": []}
    root = None
    created_ids = []
    cleanup_template_ids = []
    cleanup_dirs = []
    cleanup_files = []
    unit_ids_cleanup = []
    lan_user_ids_cleanup = []
    att_uids_cleanup = []
    archive_ids_cleanup = []
    orig_pw = None
    orig_title = None
    orig_remind_enabled = True
    orig_remind_days = 3
    orig_bg = True
    orig_hk = True
    orig_quick_hk = None
    orig_att_tpl = None
    try:
        db.init_db()
        orig_pw = db.get_meta("app_password")
        orig_title = db.get_meta("app_title")
        orig_remind_enabled = db.get_remind_enabled()
        orig_remind_days = db.get_remind_days()
        orig_bg = db.get_background_enabled()
        orig_hk = db.get_hotkeys_enabled()
        orig_quick_hk = db.get_meta("quick_hotkeys")
        orig_att_tpl = db.get_meta("attachment_name_template")
        result["checks"].append("db_init")
        ts = db.list_templates()
        assert ts, "no seed template"
        tid = ts[0]["id"]
        fields = ts[0]["fields"]
        fid = {f["label"]: f["id"] for f in fields}
        result["checks"].append("seed_template")
        tpl_obj = db.get_template(tid)
        rec = db.create_record(tid, {fid["检查日期"]: "2026-12-22", fid["检查地点/单位"]: "自检地点", fid["检查人"]: "自检", fid["检查结果"]: "合格"})
        created_ids.append(rec["id"])
        rec2 = db.create_record(tid, {fid["检查日期"]: "2026-12-23", fid["检查地点/单位"]: "二号地点", fid["检查人"]: "自检二", fid["检查结果"]: "不合格"})
        created_ids.append(rec2["id"])
        r = db.query_records(tid, q="自检", filters={fid["检查结果"]: "合格"})
        assert r["total"] == 1, "query"
        r = db.query_records(tid, filters={fid["检查日期"] + "__from": "2026-12-23"})
        assert r["total"] == 1 and r["items"][0]["id"] == rec2["id"], "date filter"
        r = db.query_records(tid, sort=fid["检查日期"], order="asc")
        assert r["items"][0]["id"] == rec["id"], "sort"
        result["checks"].append("record_crud_query")
        xls = excel_io.export_template_xlsx(tpl_obj, db.records_for_export(tpl_obj, scope="all"))
        assert xls[:2] == b"PK"
        wb = load_workbook(io.BytesIO(xls))
        assert wb.active.max_row == 3, "export rows"
        result["checks"].append("export_xlsx")
        csv_bytes = "检查日期,检查地点/单位,检查人,检查结果\n2026-12-24,导入点,导入人,合格\n".encode("utf-8-sig")
        parsed = excel_io.parse_table("t.csv", csv_bytes)
        mapping = {str(i): fid[h] for i, h in enumerate(parsed["headers"]) if h in fid}
        res = excel_io.import_rows(tpl_obj, parsed, mapping)
        assert len(res["records"]) == 1, "import"
        result["checks"].append("import_csv")
        bk = db.export_backup()
        assert bk["format"] == "inspection-backup"
        result["checks"].append("backup")

        # 软件名称（欢迎页名称）
        db.set_app_title("自检名称")
        assert db.get_app_title() == "自检名称"
        db.set_app_title("")
        assert db.get_app_title() == db.DEFAULT_APP_TITLE
        result["checks"].append("app_title")
        # 启动密码
        db.set_password("abcd1234")
        assert db.has_password() and db.verify_password("abcd1234") and not db.verify_password("wrong")
        db.set_password("xyz98765")
        assert db.verify_password("xyz98765") and not db.verify_password("abcd1234")
        result["checks"].append("password")
        # 表单模板包（含记录；同名自动重命名）
        pkg = db.export_template_package(tid, include_records=True)
        pstats = db.import_template_package(pkg)
        assert pstats["renamed"] and pstats["field_count"] == len(fields) and pstats["records_imported"] == 2, "template pkg"
        cleanup_template_ids.append(pstats["template_id"])
        result["checks"].append("template_package")
        # 数据包（换电脑迁移）
        tr = db.export_transfer()
        assert tr["format"] == "inspection-transfer" and tr["settings"]["app_title"] == db.DEFAULT_APP_TITLE
        tr_tmp_name = "自检转移模板_%d" % int(time.time() * 1000)
        st_tr = db.import_transfer({"format": "inspection-transfer", "version": 1, "settings": {}, "templates": [
            {"name": tr_tmp_name, "description": "", "fields": [{"id": "f_a", "label": "名称", "type": "text"}],
             "records": [{"data": {"f_a": "x"}, "created_at": db.now_str(), "updated_at": db.now_str()}]}]}, "merge")
        assert st_tr["templates_added"] == 1 and st_tr["records_imported"] == 1, "transfer import"
        for t_x in db.list_templates():
            if t_x["name"] == tr_tmp_name:
                cleanup_template_ids.append(t_x["id"])
        result["checks"].append("transfer")

        root = tk.Tk()
        root.withdraw()
        T.SILENT = True
        app = app_cls(root)
        root.update()
        result["checks"].append("gui_main")
        for pg in ("records", "design", "io", "trash", "settings", "home", "units", "pending", "stats", "logs"):
            assert app.show_page(pg, _force=True), "switch " + pg
            root.update()
        result["checks"].append("gui_pages")
        app.show_page("records", template_id=tid, _force=True)
        root.update()
        page = app.current_obj
        dlg = page.on_add() if page is not None and hasattr(page, "on_add") else None
        if dlg is not None:
            try:
                dlg.win.withdraw()
            except Exception:
                pass
            root.update()
            for f in fields:
                if f.get("required"):
                    if f["type"] == "date":
                        dlg.set_value(f["id"], "2026-12-25")
                    elif f["type"] in ("radio", "select"):
                        dlg.set_value(f["id"], f["options"][0])
                    elif f["type"] == "checkbox":
                        dlg.set_value(f["id"], [f["options"][0]])
                    else:
                        dlg.set_value(f["id"], "界面自检")
            ok = dlg.save(False)
            assert ok, "dialog save"
            root.update()
            rr = db.query_records(tid, q="界面自检")
            for it in rr["items"]:
                created_ids.append(it["id"])
        result["checks"].append("gui_record_dialog")
        app.show_page("settings", _force=True)
        root.update()
        sp = app.current_obj
        sp.title_var.set("自检欢迎页")
        sp.save_title()
        assert db.get_app_title() == "自检欢迎页" and app.app_title == "自检欢迎页" and root.title() == "自检欢迎页", "title apply"
        sp.title_var.set("")
        sp.save_title()
        assert db.get_app_title() == db.DEFAULT_APP_TITLE and app.app_title == db.DEFAULT_APP_TITLE, "title reset"
        result["checks"].append("gui_settings")

        # ================= v1.3.0 新功能自检 =================
        import guest_entry as _guest
        from record_dialogs import RecordFormDialog, show_record_detail
        from page_logs import LogDetailDialog

        # 1) 单位库页面：新增 / 批量添加
        app.show_page("units", _force=True)
        root.update()
        up_page = app.current_obj
        assert up_page is not None and up_page.tree is not None, "units page"
        udlg = up_page.on_add()
        root.update()
        udlg.vars["name"].set("自检测试单位")
        udlg.vars["contact"].set("张三")
        udlg.vars["phone"].set("13800000000")
        udlg.vars["tags"].set("宾馆")
        assert udlg._on_tag_enter() == "break" and udlg.tags == ["宾馆"] and udlg.tag_list.size() == 1, "unit tag enter add"
        udlg.vars["tags"].set("重点")
        udlg._on_tag_enter()
        assert udlg.tags == ["宾馆", "重点"] and udlg.tag_list.size() == 2, "unit tag enter add 2"
        assert (udlg.vars["tags"].get() or "") == "", "unit tag input cleared after enter"
        u1 = udlg.save()
        assert u1 and u1["name"] == "自检测试单位", "unit add"
        assert u1.get("tags") == ["宾馆", "重点"], "unit dialog tags save: %s" % (u1 or {})
        unit_ids_cleanup.append(u1["id"])
        udlg2 = up_page.on_add()
        udlg2.vars["name"].set("自检二号单位")
        u2 = udlg2.save()
        assert u2, "unit add 2"
        unit_ids_cleanup.append(u2["id"])
        bdlg = up_page.on_batch()
        bdlg.text.delete("1.0", "end")
        bdlg.text.insert("1.0", "批量单位甲\n批量单位乙,李四,13900000000")
        bst = bdlg.submit()
        assert bst and bst["added"] == 2, "unit batch"
        for un in db.list_units("批量单位"):
            unit_ids_cleanup.append(un["id"])
        up_page.reload()
        root.update()
        assert len(up_page.units) >= 4, "units reload"
        assert "自检测试单位" in db.list_unit_names(), "unit names"
        result["checks"].append("gui_units")

        # 回收站多选（Ctrl/Shift 多选、全选本页、批量恢复）
        db.soft_delete_records([rec["id"], rec2["id"]])
        app.show_page("trash", _force=True)
        root.update()
        tp = app.current_obj
        tp.state["q"] = ""
        tp.state["page"] = 1
        tp.reload()
        root.update()
        _tr_children = tp.tree.get_children()
        assert len(_tr_children) == 2 and db.get_record(rec["id"])["deleted_at"] and db.get_record(rec2["id"])["deleted_at"], "trash setup"
        assert str(tp.tree.cget("selectmode")) == "extended", "trash tree extended selectmode"
        tp.tree.selection_set(_tr_children)
        tp._update_actions()
        assert len(tp._selected_ids()) == 2 and "已选 2 条" in str(tp.sel_label.cget("text")), "trash multi select"
        assert hasattr(tp, "btn_all"), "trash select all button"
        _tr_n = tp.on_restore()
        assert _tr_n == 2 and not db.get_record(rec["id"])["deleted_at"] and not db.get_record(rec2["id"])["deleted_at"], "trash restore selected 2"
        result["checks"].append("trash_multi_select")

        # 2) 表单设计：下拉多选（可搜索）+ 单位库来源 + 到期提醒字段
        ms_name = "自检多选模板_%d" % int(time.time() * 1000)
        ms_fields = [
            {"id": "f_title", "label": "标题", "type": "text", "required": True},
            {"id": "f_due", "label": "到期日", "type": "date", "remind": True},
            {"id": "f_multi", "label": "涉及单位", "type": "multiselect", "source": "units", "required": True},
            {"id": "f_sel", "label": "负责单位", "type": "select", "source": "units"},
            {"id": "f_m2", "label": "标签", "type": "multiselect", "options": ["甲", "乙", "丙"]},
        ]
        tpl_ms = db.create_template(ms_name, "", ms_fields)
        cleanup_template_ids.append(tpl_ms["id"])
        ms_tid = tpl_ms["id"]
        app.show_page("design", template_id=ms_tid, _force=True)
        root.update()
        dp = app.current_obj
        dp.select_field("f_m2")
        root.update()
        assert "default_multi" in dp.form, "multiselect inspector default control"
        dp.form["default_multi"].set(["甲", "丙"])
        dp._on_insp_default_multi()
        dp.on_add_field()
        root.update()
        dp.form["name_var"].set("自检新增多选")
        dp.form["type_var"].set(T.type_label("multiselect"))
        dp._on_insp_type()
        root.update()
        ot = dp.form.get("opt_text")
        assert ot is not None, "multiselect options editor"
        ot.delete("1.0", "end")
        ot.insert("1.0", "选项A\n选项B")
        dp._on_options_changed()
        root.update()
        mdef = dp.form.get("default_multi")
        assert mdef is not None, "new multiselect default"
        mdef.set(["选项A"])
        dp._on_insp_default_multi()
        assert dp.save_template(), "design save multiselect"
        tpl_ms_obj = db.get_template(ms_tid)
        by_label = {f["label"]: f for f in tpl_ms_obj["fields"]}
        assert by_label["涉及单位"]["type"] == "multiselect" and by_label["涉及单位"]["source"] == "units", "units source saved"
        assert by_label["到期日"]["remind"] is True, "remind saved"
        assert by_label["标签"]["default"] == ["甲", "丙"], "multiselect default saved"
        assert by_label["自检新增多选"]["type"] == "multiselect" and by_label["自检新增多选"]["default"] == ["选项A"], "new multiselect saved"
        new_fid = by_label["自检新增多选"]["id"]
        result["checks"].append("design_multiselect")

        # 3) 记录表单：下拉多选可搜索 + 日期手输自动规范 + 默认值
        app.show_page("records", template_id=ms_tid, _force=True)
        root.update()
        rec_page = app.current_obj
        fdlg = rec_page.on_add()
        root.update()
        assert isinstance(fdlg.vars["f_multi"], T.SearchableMultiSelect), "multiselect widget"
        fdlg.set_value("f_title", "自检多选记录")
        fdlg.set_value("f_due", "2026/1/5")
        fdlg.set_value("f_multi", ["自检测试单位", "自检二号单位"])
        fdlg.set_value("f_sel", "自检测试单位")
        fdlg.set_value("f_m2", ["甲", "丙"])
        col = fdlg._collect()
        assert col["f_due"] == "2026-01-05", "date normalized"
        assert col[new_fid] == ["选项A"], "multiselect default applied"
        assert col["f_multi"] == ["自检测试单位", "自检二号单位"], "multiselect collect"
        msw = fdlg.vars["f_multi"]
        msw.open_popup()
        pop = msw.popup
        assert pop is not None, "multiselect popup"
        try:
            pop.withdraw()
        except Exception:
            pass
        pop.search_var.set("自检")
        assert len(pop.vars) >= 2, "multiselect popup filter"
        pop._clear_all()
        pop._done()
        assert msw.popup is None and msw.get() == [], "multiselect popup clear"
        fdlg.set_value("f_multi", ["自检测试单位", "自检二号单位"])
        result["checks"].append("multiselect_popup")
        assert fdlg.save(False), "record multiselect save"
        root.update()
        rr = db.query_records(ms_tid, q="自检多选记录")
        assert rr["total"] == 1, "record saved"
        rid = rr["items"][0]["id"]
        created_ids.append(rid)
        rdata = db.get_record(rid)["data"]
        assert rdata["f_due"] == "2026-01-05" and rdata["f_multi"] == ["自检测试单位", "自检二号单位"] and rdata[new_fid] == ["选项A"], "record data normalized"
        result["checks"].append("gui_multiselect_record")

        # 4) 编辑记录并生成改动日志；日志详情可恢复旧版本
        edlg = RecordFormDialog(app, tpl_ms_obj, mode="edit", record=db.get_record(rid))
        edlg.set_value("f_title", "自检多选记录改")
        assert edlg.save(False), "record edit save"
        root.update()
        assert db.get_record(rid)["data"]["f_title"] == "自检多选记录改"
        rec_logs = [x for x in db.list_logs(q=str(rid), page=1, page_size=30)["items"] if x["record_id"] == rid]
        assert any(x["action"] == "update" for x in rec_logs), "update log"
        app.show_page("logs", q=str(rid), _force=True)
        root.update()
        lp = app.current_obj
        assert lp.tree is not None and len(lp.items) >= 2, "logs page"
        assert any(it["record_id"] == rid for it in lp.items), "logs q filter"
        create_log = next(x for x in lp.items if x["action"] == "create" and x["record_id"] == rid)
        ld = LogDetailDialog(app, create_log["id"])
        assert ld.log and ld.log["record_id"] == rid and ld.tree is not None, "log detail"
        orig_confirm = T.ask_confirm
        T.ask_confirm = lambda *a, **k: True
        try:
            overwritten = ld.overwrite()
        finally:
            T.ask_confirm = orig_confirm
        assert overwritten and overwritten["data"]["f_title"] == "自检多选记录", "log overwrite restore"
        assert db.get_record(rid)["data"]["f_title"] == "自检多选记录"
        for i in range(6):
            db.update_record(rid, dict(db.get_record(rid)["data"], f_title="限次标题%d" % i))
        logs5 = [x for x in db.list_logs(q=str(rid), page=1, page_size=60)["items"] if x["record_id"] == rid]
        assert len(logs5) == db.LOG_KEEP, "log keep 5"
        det = show_record_detail(app, rid)
        assert det and len(det["logs"]) == db.LOG_KEEP, "detail logs"
        try:
            det["win"].grab_release()
            det["win"].destroy()
        except Exception:
            pass
        lp.reload()
        root.update()
        result["checks"].append("gui_logs")

        # 5) 游客免密码录入 -> 待确认入库 -> 管理员批量确认 / 拒绝
        guest_saved = []
        gdlg = RecordFormDialog(app, tpl_ms_obj, guest=True, on_saved=lambda rec: guest_saved.append(rec))
        root.update()
        gdlg.set_value("f_title", "游客提交标题")
        gdlg.set_value("f_due", "2027-1-2")
        gdlg.set_value("f_multi", ["自检测试单位"])
        assert gdlg.save(False), "guest save"
        root.update()
        assert len(guest_saved) == 1, "guest callback"
        rid_p = guest_saved[0]["id"]
        created_ids.append(rid_p)
        assert db.get_record(rid_p)["pending"] == 1, "guest pending"
        assert db.query_records(ms_tid, q="游客提交标题")["total"] == 0, "pending excluded"
        assert db.pending_count() >= 1
        app.refresh_badge()
        pend_item = app._nav.get("pending")
        assert pend_item is not None and pend_item["badge"] is not None
        app.show_page("pending", _force=True)
        root.update()
        pp = app.current_obj
        assert pp.tree is not None and pp.tree.exists(str(rid_p)), "pending page row"
        pp.tree.selection_set(str(rid_p))
        pp._update_actions()
        orig_confirm = T.ask_confirm
        T.ask_confirm = lambda *a, **k: True
        try:
            n_conf = pp.on_confirm()
        finally:
            T.ask_confirm = orig_confirm
        assert n_conf == 1 and db.get_record(rid_p)["pending"] == 0, "pending confirm"
        assert db.query_records(ms_tid, q="游客提交标题")["total"] == 1, "confirmed visible"
        g2 = RecordFormDialog(app, tpl_ms_obj, guest=True)
        root.update()
        g2.set_value("f_title", "游客拒绝测试")
        g2.set_value("f_multi", ["自检测试单位"])
        assert g2.save(False), "guest save 2"
        pend_list = db.list_pending("游客拒绝测试")["items"]
        assert len(pend_list) == 1, "pending reject target"
        rid_rej = pend_list[0]["id"]
        created_ids.append(rid_rej)
        pp.reload()
        pp.tree.selection_set(str(rid_rej))
        pp._update_actions()
        orig_confirm = T.ask_confirm
        T.ask_confirm = lambda *a, **k: True
        try:
            n_rej = pp.on_reject()
        finally:
            T.ask_confirm = orig_confirm
        assert n_rej == 1 and db.get_record(rid_rej)["deleted_at"], "pending reject"
        db.restore_records([rid_rej])
        assert db.get_record(rid_rej)["pending"] == 1 and not db.get_record(rid_rej)["deleted_at"], "rejected restore to pending"
        pp.reload()
        gtop = tk.Toplevel(root)
        gtop.withdraw()
        gapp, gpage = _guest.create_guest(gtop, "自检游客窗口")
        root.update()
        assert gpage.tpl_buttons, "guest window templates"
        gform = gpage.open_form(gapp.templates[0])
        assert gform is not None and gform.guest, "guest form"
        try:
            gform._close()
        except Exception:
            pass
        try:
            gtop.destroy()
        except Exception:
            pass
        result["checks"].append("guest_pending")

        # 6) 到期提醒与设置开关
        app.show_page("home", _force=True)
        root.update()
        hp = app.current_obj
        assert any(x["id"] == rid for x in hp.reminders), "home reminders"
        assert hp.pending_n >= 1, "home pending banner"
        rdlg_home = hp.open_reminders()
        root.update()
        assert rdlg_home.tree is not None and len(rdlg_home.items) >= 1, "reminder dialog"
        rdlg_home.close()
        app.show_page("settings", _force=True)
        root.update()
        sp2 = app.current_obj
        sp2.remind_days_var.set("5")
        sp2.remind_var.set(False)
        rset = sp2.save_remind()
        assert rset == {"enabled": False, "days": 5}, "remind save off"
        sp2.remind_var.set(True)
        sp2.remind_days_var.set("3")
        rset2 = sp2.save_remind()
        assert rset2 == {"enabled": True, "days": 3}, "remind save on"
        sp2.background_var.set(True)
        sp2.hotkeys_var.set(True)
        bset = sp2.save_behavior()
        assert bset["background"] is True and bset["hotkeys"] is True, "behavior save"
        result["checks"].append("remind_settings")

        # 7) 数据统计六种周期
        app.show_page("stats", _force=True)
        root.update()
        stp = app.current_obj
        for per in ("day", "week", "month", "quarter", "half", "year"):
            assert stp.set_period(per), "stats period " + per
            root.update()
            assert stp.summary["period"] == per and len(stp.summary["buckets"]) >= 2, "stats buckets " + per
        assert stp.summary["total"] >= 2, "stats total"
        assert len(stp.tree.get_children()) >= 1, "stats templates"
        result["checks"].append("gui_stats")

        # 8) 导出携带记录ID；导入按记录ID核对并确认覆盖
        xls_b = excel_io.export_template_xlsx(tpl_ms_obj, db.records_for_export(tpl_ms_obj, scope="all"))
        wb = load_workbook(io.BytesIO(xls_b))
        ws = wb.active
        hdrs = [str(c.value or "") for c in ws[1]]
        assert hdrs[0] == "记录ID", "export first col id"
        ci_rid = hdrs.index("记录ID") + 1
        ci_title = hdrs.index("标题") + 1
        target_row = None
        for rr_i in range(2, ws.max_row + 1):
            if str(ws.cell(row=rr_i, column=ci_rid).value) == str(rid):
                target_row = rr_i
                break
        assert target_row is not None, "export contains record id"
        ws.cell(row=target_row, column=ci_title).value = "导入覆盖后的标题"
        obuf = io.BytesIO()
        wb.save(obuf)
        mod_bytes = obuf.getvalue()
        idlg = page_io.ImportDialog(app, tpl_ms_obj, "导出修改.xlsx", content=mod_bytes)
        root.update()
        assert any(v == "__id__" for v in idlg.col_map.values()), "auto map record id"
        orig_decider = page_io._overwrite_decider
        try:
            page_io._overwrite_decider = lambda a_, t_, ups, res_: None
            assert idlg.run_import() is None, "overwrite cancel"
            page_io._overwrite_decider = lambda a_, t_, ups, res_: "new_only"
            res1 = idlg.run_import()
            assert res1 and res1["updated"] == 0 and res1["skipped_updates"] == 1, "new only skips updates"
            assert db.get_record(rid)["data"]["f_title"] != "导入覆盖后的标题"
            page_io._overwrite_decider = lambda a_, t_, ups, res_: "overwrite"
            res2 = idlg.run_import()
            assert res2 and res2["updated"] == 1 and res2["imported"] == 0, "overwrite update"
            assert db.get_record(rid)["data"]["f_title"] == "导入覆盖后的标题", "overwrite applied"
            res3 = idlg.run_import()
            assert res3 and res3["updates_total"] == 0 and res3["unchanged"] >= 2, "unchanged rows"
        finally:
            page_io._overwrite_decider = orig_decider
        try:
            idlg.close()
        except Exception:
            pass
        result["checks"].append("import_overwrite")

        # 9) v1.4.0：表单专属快捷键、快捷方式、直接打开录入与单实例消息中转
        import quick_access as _qa
        import quick_hub as _qh
        assert _qa.canonical_hotkey("ctrl+alt+7") == "Ctrl+Alt+7", "hotkey canon"
        assert _qa.parse_hotkey("Ctrl+Alt+7") == (3, ord("7")), "hotkey parse"
        assert _qa.canonical_hotkey("bad") == "", "hotkey invalid"
        db.set_quick_hotkey(tid, "Ctrl+Alt+7")
        qmap = db.get_quick_hotkeys()
        assert qmap.get(tid) == "Ctrl+Alt+7", "quick hotkey save"
        specs = _qa.hotkey_to_tray_specs(qmap)
        assert any(x[0] == tid and x[1] == 3 and x[2] == ord("7") for x in specs), "hotkey tray spec"
        qad = _qa.QuickAccessDialog(app, template_id=tid)
        root.update()
        assert qad.selected_template() is not None and qad.selected_template()["id"] == tid, "quick dialog"
        assert qad.save_hotkey() == "Ctrl+Alt+7", "quick dialog save"
        lnk_dir = os.path.join(db.DATA_DIR, "_selftest_lnk")
        cleanup_dirs.append(lnk_dir)
        sp_lnk = qad.create_shortcut(location="custom", directory=lnk_dir, filename="自检快捷方式.lnk", overwrite=True)
        assert sp_lnk and os.path.exists(sp_lnk) and open(sp_lnk, "rb").read(4) == b"L\x00\x00\x00", "shortcut create"
        assert qad.clear_hotkey() and tid not in db.get_quick_hotkeys(), "quick hotkey clear"
        qad.close()
        tmp_tpl = db.create_template("自检热键清理_%d" % int(time.time() * 1000), "", [{"id": "f_a", "label": "名称", "type": "text"}])
        db.set_quick_hotkey(tmp_tpl["id"], "Ctrl+Alt+9")
        assert tmp_tpl["id"] in db.get_quick_hotkeys(), "tmp hotkey"
        db.delete_template(tmp_tpl["id"])
        assert tmp_tpl["id"] not in db.get_quick_hotkeys(), "delete template clears hotkey"
        result["checks"].append("quick_access")
        qform = app.open_quick_form(tid)
        root.update()
        assert qform is not None and qform.quick is True, "quick form open"
        qform._close()
        root.update()
        assert qform not in app._quick_dlgs, "quick form closed"
        result["checks"].append("quick_form")
        hub_got = []
        hub_test = _qh.QuickHub(root, on_command=lambda t: hub_got.append(t))
        for _i in range(40):
            root.update()
            time.sleep(0.02)
        assert hub_test.hwnd, "hub window"
        hub_sent = False
        for _try in range(3):
            if _qh.send_quick(321, hwnd=hub_test.hwnd):
                hub_sent = True
                break
            root.update()
            time.sleep(0.05)
        assert hub_sent, "hub send"
        for _i in range(90):
            root.update()
            if hub_got:
                break
            time.sleep(0.02)
        assert hub_got == [321], "hub receive"
        hub_test.stop()
        result["checks"].append("quick_hub")

        # 10) v1.4.1：单位自动收录、旧记录补录、单位库同步按钮
        tpl_u = db.create_template("自检单位模板_%d" % int(time.time() * 1000), "", [
            {"id": "f_u", "label": "受检单位", "type": "text", "required": True},
            {"id": "f_sel", "label": "责任单位", "type": "select", "source": "units"},
            {"id": "f_note_u", "label": "说明", "type": "text"},
        ])
        cleanup_template_ids.append(tpl_u["id"])
        ur = db.create_record(tpl_u["id"], {"f_u": "自检自动收录单位", "f_sel": "自检下拉收录单位", "f_note_u": "12345"})
        created_ids.append(ur["id"])
        unames = db.list_unit_names()
        assert "自检自动收录单位" in unames and "自检下拉收录单位" in unames, "auto collect units"
        assert "12345" not in unames, "numeric skipped"
        db.update_record(ur["id"], {"f_u": "自检编辑后单位", "f_sel": "", "f_note_u": ""})
        assert "自检编辑后单位" in db.list_unit_names(), "update collect unit"
        gr_u = db.create_record(tpl_u["id"], {"f_u": "自检游客单位"}, pending=1)
        created_ids.append(gr_u["id"])
        assert "自检游客单位" not in db.list_unit_names(), "pending not collected"
        db.confirm_pending([gr_u["id"]])
        assert "自检游客单位" in db.list_unit_names(), "confirm collects unit"
        with db.connect() as c_u:
            c_u.execute("INSERT INTO records(template_id, data, created_at, updated_at) VALUES (?,?,?,?)",
                        (tpl_u["id"], db.json.dumps({"f_u": "自检历史补录单位"}, ensure_ascii=False), db.now_str(), db.now_str()))
            c_u.execute("DELETE FROM meta WHERE key='units_backfill_v1'")
        db.init_db()
        assert "自检历史补录单位" in db.list_unit_names(), "backfill existing records"
        for u_del in db.list_units("自检历史补录单位"):
            unit_ids_cleanup.append(u_del["id"])
        db.delete_units([u["id"] for u in db.list_units("自检历史补录单位")])
        db.init_db()
        assert "自检历史补录单位" not in db.list_unit_names(), "backfill runs only once"
        result["checks"].append("unit_auto_collect")
        app.show_page("units", _force=True)
        root.update()
        up3 = app.current_obj
        assert getattr(up3, "btn_sync", None) is not None, "units sync button"
        with db.connect() as c_u:
            c_u.execute("INSERT INTO records(template_id, data, created_at, updated_at) VALUES (?,?,?,?)",
                        (tpl_u["id"], db.json.dumps({"f_u": "自检手动同步单位"}, ensure_ascii=False), db.now_str(), db.now_str()))
        sr_u = up3.on_sync_from_records()
        assert sr_u and sr_u["added"] >= 1 and "自检手动同步单位" in sr_u["names"], "manual sync units"
        assert "自检手动同步单位" in db.list_unit_names()
        for u_del in db.list_units("自检手动同步单位"):
            unit_ids_cleanup.append(u_del["id"])
        result["checks"].append("units_sync_button")

        # 11.1) v2.2.12：单位名录导入 / 导出（携带编号 id，Excel / JSON / CSV）
        import page_units as _pu
        _uio_suf = str(int(time.time() * 1000))[-7:]
        import tempfile as _tempfile_uio
        _uio_a = db.create_unit("自检名录单位甲_%s" % _uio_suf, "张三", "13800000001", "自检路1号", "备注甲", tags=["宾馆", "重点"])
        _uio_b = db.create_unit("自检名录单位乙_%s" % _uio_suf, "李四", "13800000002", "自检路2号", "", tags=["餐饮"])
        unit_ids_cleanup.extend([_uio_a["id"], _uio_b["id"]])
        _uio_exp = db.export_units()
        _uio_ea = next(u for u in _uio_exp if u["id"] == _uio_a["id"])
        assert _uio_ea["name"] == _uio_a["name"] and _uio_ea["tags"] == ["宾馆", "重点"] and _uio_ea["phone"] == "13800000001", "units export fields"
        _uio_jpath = os.path.join(_tempfile_uio.gettempdir(), "selftest_units_%s.json" % _uio_suf)
        _uio_xpath = os.path.join(_tempfile_uio.gettempdir(), "selftest_units_%s.xlsx" % _uio_suf)
        _uio_cpath = os.path.join(_tempfile_uio.gettempdir(), "selftest_units_%s.csv" % _uio_suf)
        cleanup_files.extend([_uio_jpath, _uio_xpath, _uio_cpath])
        _pu.write_units_export_file(_uio_jpath, [_uio_ea, next(u for u in _uio_exp if u["id"] == _uio_b["id"])])
        _uio_jitems = _pu.parse_units_import_file(_uio_jpath)
        assert len(_uio_jitems) == 2 and _uio_jitems[0]["id"] == _uio_a["id"], "units json export/parse"
        _uio_items = [
            {"id": _uio_a["id"], "name": _uio_a["name"], "contact": "张三改", "phone": "13900000001", "address": "自检路1号改", "note": "备注甲改", "tags": ["宾馆", "复查"]},
            {"name": "自检名录新增_%s" % _uio_suf, "contact": "王五", "phone": "13800000003", "address": "自检路3号", "tags": "餐饮、宾馆"},
            {"id": _uio_b["id"], "name": _uio_a["name"], "contact": "冲突"},
            {"name": _uio_b["name"], "phone": "13900000002"},
            {"id": 99999999, "name": "自检名录不存在编号_%s" % _uio_suf, "contact": "赵六"},
        ]
        _uio_res = db.import_units(_uio_items)
        assert _uio_res["updated"] == 2 and _uio_res["added"] == 2 and _uio_res["skipped"] == 1, "units import stats: %s" % _uio_res
        assert _uio_res["errors"] and "同名单位" in _uio_res["errors"][0]["message"], "units import conflict error"
        _uio_a2 = db.get_unit(_uio_a["id"])
        assert _uio_a2["contact"] == "张三改" and _uio_a2["tags"] == ["宾馆", "复查"] and _uio_a2["phone"] == "13900000001", "units import update by id: %s" % _uio_a2
        _uio_b2 = db.get_unit(_uio_b["id"])
        assert _uio_b2["phone"] == "13900000002" and _uio_b2["contact"] == "李四", "units import update by name keeps other fields: %s" % _uio_b2
        for _uio_nm in ("自检名录新增_%s" % _uio_suf, "自检名录不存在编号_%s" % _uio_suf):
            _uio_hits = db.list_units(_uio_nm)
            assert len(_uio_hits) == 1, "units import added by name: %s" % _uio_nm
            unit_ids_cleanup.append(_uio_hits[0]["id"])
        _pu.write_units_export_file(_uio_xpath, db.export_units())
        _uio_xitems = _pu.parse_units_import_file(_uio_xpath)
        _uio_xa = next(it for it in _uio_xitems if str(it.get("id")) == str(_uio_a["id"]))
        assert _uio_xa["name"] == _uio_a["name"] and "宾馆" in _uio_xa["tags"], "units xlsx parse: %s" % _uio_xa
        _pu.write_units_export_file(_uio_cpath, db.export_units())
        _uio_citems = _pu.parse_units_import_file(_uio_cpath)
        assert any(str(it.get("id")) == str(_uio_a["id"]) for it in _uio_citems), "units csv parse"
        _uio_xres = db.import_units([{"id": _uio_xa["id"], "name": _uio_xa["name"], "tags": _uio_xa["tags"], "contact": _uio_xa["contact"], "phone": _uio_xa["phone"], "address": _uio_xa["address"], "note": _uio_xa["note"]}])
        assert _uio_xres["updated"] == 1 and _uio_xres["added"] == 0, "units xlsx reimport update only"
        assert getattr(up3, "btn_import", None) is not None and getattr(up3, "btn_export", None) is not None, "units page io buttons"
        result["checks"].append("units_io_id")

        # 11) v1.4.1：登录框版本号与连续点击 10 次进入还原密码页面（输入 root 去除密码）
        import login_dialog as _ldlg
        db.set_password("1234")
        ldlg = _ldlg.LoginDialog(root, "检查记录管理 · 请输入启动密码")
        assert ldlg.version_label.cget("text") == "v%s" % db.APP_VERSION, "login version label"
        for _i in range(9):
            assert ldlg._on_version_click() is False, "version click early"
        assert ldlg.recovery_dialog is None, "recovery not opened before 10 clicks"
        assert ldlg._on_version_click() is True, "10th version click opens recovery"
        rdlg = ldlg.recovery_dialog
        assert rdlg is not None and not rdlg.closed, "recovery dialog"
        rdlg.code_var.set("wrong")
        assert rdlg.submit() is False and db.has_password(), "wrong code keeps password"
        rdlg.code_var.set("root")
        assert rdlg.submit() is True, "root clears password"
        assert not db.has_password(), "password cleared"
        assert ldlg.ok and ldlg.role == "admin" and ldlg.closed, "login enters admin after recovery"
        result["checks"].append("login_recovery")

        # 12) v1.5.0 / v1.5.2：JSON 转 Excel 表单模板 + JSON records 多条记录导入
        import json_template as _jt
        _parsed = _jt.parse_template_json(_jt.sample_template_json())
        assert _parsed["name"] == "日常检查记录" and len(_parsed["fields"]) == 9, "json parse sample"
        assert len(_parsed["records"]) == 2 and not _parsed["record_errors"], "json parse sample records"
        _cn = _jt.parse_template_json({"模板名称": "自检JSON模板", "字段": [
            {"字段名": "受检单位", "类型": "文本", "必填": "是"},
            {"字段名": "问题类别", "类型": "下拉多选", "选项": "消防,用电"},
            {"字段名": "处理结果", "类型": "单选", "选项": ["合格", "不合格"], "默认值": "合格"},
        ], "记录": [
            {"受检单位": "自检JSON单位甲", "问题类别": "消防、用电", "处理结果": "合格"},
            {"受检单位": "自检JSON单位乙", "问题类别": ["用电"], "处理结果": "不合格"},
            {"问题类别": "消防", "处理结果": "合格"},
        ]})
        assert _cn["name"] == "自检JSON模板" and len(_cn["fields"]) == 3, "json parse cn"
        assert _cn["fields"][1]["type"] == "multiselect" and _cn["fields"][1]["options"] == ["消防", "用电"], "json multiselect"
        assert _cn["fields"][2]["type"] == "radio" and _cn["fields"][2]["default"] == "合格", "json radio"
        _cn_ids = {f["label"]: f["id"] for f in _cn["fields"]}
        assert len(_cn["records"]) == 2 and len(_cn["record_errors"]) == 1, "json cn records parse"
        assert _cn["records"][0][_cn_ids["问题类别"]] == ["消防", "用电"], "json cn record multiselect"
        assert _cn["records"][1][_cn_ids["受检单位"]] == "自检JSON单位乙", "json cn record text"
        assert "必填" in _cn["record_errors"][0]["message"], "json cn record error"
        jdlg = _jt.JsonToExcelTemplateDialog(app)
        root.update()
        jdlg.fill_sample()
        units_before_json = set(db.list_unit_names())
        jxls = os.path.join(db.DATA_DIR, "自检_表单模板.xlsx")
        cleanup_files.append(jxls)
        jres = jdlg.convert(save_path=jxls, create_template=True, ask_path=False)
        assert jres and jres["template"] and os.path.exists(jxls), "json convert"
        cleanup_template_ids.append(jres["template"]["id"])
        for _un in set(db.list_unit_names()) - units_before_json:
            for _uu in db.list_units(_un):
                if _uu["name"] == _un and _uu["id"] not in unit_ids_cleanup:
                    unit_ids_cleanup.append(_uu["id"])
        assert jres["record_count"] == 2 and jres["records_imported"] == 2 and not jres["record_errors"], "json records imported result"
        _jrecs = db.query_records(jres["template"]["id"])
        assert _jrecs["total"] == 2, "json records db count"
        wb_j = load_workbook(jxls)
        assert wb_j.sheetnames == ["表单模板", "填写记录", "填写说明"], wb_j.sheetnames
        assert wb_j["表单模板"]["B2"].value == "日常检查记录", "excel template meta"
        ws_jrec = wb_j["填写记录"]
        _jheads = [c.value for c in ws_jrec[1]]
        assert _jheads[:2] == ["检查日期", "受检单位"], "excel headers"
        assert ws_jrec.max_row == 3, "excel records rows"
        assert ws_jrec.cell(row=2, column=_jheads.index("检查日期") + 1).value == "2026-12-24", "excel record date"
        assert ws_jrec.cell(row=2, column=_jheads.index("受检单位") + 1).value == "示例单位甲", "excel record unit"
        assert ws_jrec.cell(row=2, column=_jheads.index("涉及单位") + 1).value == "示例单位甲、示例单位乙", "excel record multiselect"
        assert ws_jrec.cell(row=3, column=_jheads.index("检查结果") + 1).value == "不合格", "excel record radio"
        result["checks"].append("json_records")
        app.show_page("design", template_id=tid, _force=True)
        root.update()
        _dpj = app.current_obj
        assert getattr(_dpj, "btn_json", None) is not None, "design json button"
        _jd2 = _jt.JsonToExcelTemplateDialog(app)
        root.update()
        _jd2.close()
        result["checks"].append("json_template")

        # 12a1) v2.2.13：表格表头解析（xlsx / xls / csv，单行与多行表头、合并单元格）
        import struct
        import sheet_parse as _sp
        import tempfile as _tempfile_sh
        _sh_suf = str(int(time.time() * 1000))[-7:]
        _sh_tmp = _tempfile_sh.mkdtemp(prefix="selftest_sheets_")
        cleanup_dirs.append(_sh_tmp)
        from openpyxl import Workbook as _WB
        _sh_wb0 = _WB()
        _sh_ws = _sh_wb0.active
        _sh_ws.title = "单行"
        _sh_ws["A1"] = "消防检查记录表"
        _sh_ws.merge_cells("A1:D1")
        _sh_ws["A2"] = "序号"; _sh_ws["B2"] = "检查日期"; _sh_ws["C2"] = "受检单位"; _sh_ws["D2"] = "检查人数"
        _sh_ws["A3"] = 1; _sh_ws["B3"] = "2026-01-05"; _sh_ws["C3"] = "自检单位"; _sh_ws["D3"] = 2
        _sh_ws2 = _sh_wb0.create_sheet("多行")
        _sh_ws2["A1"] = "序号"; _sh_ws2.merge_cells("A1:A2")
        _sh_ws2["B1"] = "基本信息"; _sh_ws2.merge_cells("B1:C1")
        _sh_ws2["D1"] = "检查情况"; _sh_ws2.merge_cells("D1:E1")
        _sh_ws2["B2"] = "检查日期"; _sh_ws2["C2"] = "受检单位"; _sh_ws2["D2"] = "存在问题"; _sh_ws2["E2"] = "整改措施"
        _sh_ws2["B3"] = "2026-01-06"; _sh_ws2["C3"] = "自检单位2"; _sh_ws2["D3"] = "无"; _sh_ws2["E3"] = "无"
        _sh_ws3 = _sh_wb0.create_sheet("边界")
        _sh_long = "超长字段名称" * 10
        _sh_ws3["A1"] = "备注"; _sh_ws3["B1"] = "备注"; _sh_ws3["D1"] = _sh_long
        _sh_xlsx = os.path.join(_sh_tmp, "表头样例.xlsx")
        _sh_wb0.save(_sh_xlsx)
        _sh_wb = _sp.read_sheets(_sh_xlsx)
        assert [s["name"] for s in _sh_wb["sheets"]] == ["单行", "多行", "边界"], "sheet names"
        _sh_s1 = _sh_wb["sheets"][0]
        _sh_d1 = _sp.detect_header_rows(_sh_s1)
        assert _sh_d1 == {"start_row": 1, "end_row": 1, "mode": "single"}, "detect single: %s" % _sh_d1
        _sh_r1 = _sp.extract_fields(_sh_s1, _sh_d1["start_row"], _sh_d1["end_row"])
        assert [f["label"] for f in _sh_r1["fields"]] == ["检查日期", "受检单位", "检查人数"], "single fields: %s" % _sh_r1["fields"]
        assert [f["type"] for f in _sh_r1["fields"]] == ["date", "text", "number"], "single types"
        assert _sh_r1["skipped"] and _sh_r1["skipped"][0]["label"] == "序号", "skip serial column"
        _sh_s2 = _sh_wb["sheets"][1]
        _sh_d2 = _sp.detect_header_rows(_sh_s2)
        assert _sh_d2["start_row"] == 0 and _sh_d2["end_row"] == 1 and _sh_d2["mode"] == "multi", "detect multi: %s" % _sh_d2
        _sh_r2 = _sp.extract_fields(_sh_s2, 0, 1)
        assert [f["label"] for f in _sh_r2["fields"]] == ["基本信息 / 检查日期", "基本信息 / 受检单位", "检查情况 / 存在问题", "检查情况 / 整改措施"], "multi fields: %s" % _sh_r2["fields"]
        _sh_r2b = _sp.extract_fields(_sh_s2, 0, 1, sep="-", skip_serial=False, infer_types=False)
        assert [f["label"] for f in _sh_r2b["fields"]] == ["序号", "基本信息-检查日期", "基本信息-受检单位", "检查情况-存在问题", "检查情况-整改措施"], "multi sep: %s" % [f["label"] for f in _sh_r2b["fields"]]
        assert all(f["type"] == "text" for f in _sh_r2b["fields"]), "infer disabled"
        _sh_r3 = _sp.extract_fields(_sh_wb["sheets"][2], 0, 0)
        assert [f["label"] for f in _sh_r3["fields"]] == ["备注", "备注（2）", _sh_long[:40]], "dedupe & clip: %s" % [f["label"] for f in _sh_r3["fields"]]
        assert len(_sh_r3["blank_columns"]) == 1 and all(len(f["label"]) <= 40 for f in _sh_r3["fields"]), "label limits"
        # CSV（GB18030）
        _sh_csv = os.path.join(_sh_tmp, "样例.csv")
        with open(_sh_csv, "wb") as _fh_csv:
            _fh_csv.write("序号,单位名称,检查日期,备注\n1,自检单位,2026-01-01,正常\n".encode("gb18030"))
        _sh_cwb = _sp.read_sheets(_sh_csv)
        _sh_cr = _sp.extract_fields(_sh_cwb["sheets"][0], 0, 0)
        assert [f["label"] for f in _sh_cr["fields"]] == ["单位名称", "检查日期", "备注"] and _sh_cr["fields"][1]["type"] == "date", "csv fields: %s" % _sh_cr["fields"]
        # HTML 伪 xls
        _sh_html = os.path.join(_sh_tmp, "样例_html.xls")
        with open(_sh_html, "wb") as _fh_html:
            _fh_html.write('<html><body><table><tr><td colspan="2">检查情况</td><td rowspan="2">备注</td></tr><tr><td>存在问题</td><td>整改措施</td></tr><tr><td>无</td><td>无</td><td>好</td></tr></table></body></html>'.encode("utf-8"))
        _sh_hwb = _sp.read_sheets(_sh_html)
        _sh_hs = _sh_hwb["sheets"][0]
        assert _sh_hs["merges"] == [(0, 0, 0, 1), (0, 2, 1, 2)], "html merges: %s" % _sh_hs["merges"]
        _sh_hd = _sp.detect_header_rows(_sh_hs)
        assert _sh_hd["mode"] == "multi" and _sh_hd["end_row"] == 1, "html multi detect: %s" % _sh_hd
        _sh_hr = _sp.extract_fields(_sh_hs, 0, 1)
        assert [f["label"] for f in _sh_hr["fields"]] == ["检查情况 / 存在问题", "检查情况 / 整改措施", "备注"], "html fields: %s" % [f["label"] for f in _sh_hr["fields"]]
        # XML Spreadsheet 2003 伪 xls
        _sh_xml = os.path.join(_sh_tmp, "样例_xml.xls")
        with open(_sh_xml, "w", encoding="utf-8") as _fh_xml:
            _fh_xml.write('<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Worksheet ss:Name="表头"><Table><Row><Cell ss:MergeAcross="1"><Data ss:Type="String">基本信息</Data></Cell><Cell ss:MergeAcross="1"><Data ss:Type="String">检查情况</Data></Cell></Row><Row><Cell><Data ss:Type="String">检查日期</Data></Cell><Cell><Data ss:Type="String">受检单位</Data></Cell><Cell><Data ss:Type="String">问题</Data></Cell><Cell><Data ss:Type="String">整改</Data></Cell></Row></Table></Worksheet></Workbook>')
        _sh_xwb = _sp.read_sheets(_sh_xml)
        _sh_xr = _sp.extract_fields(_sh_xwb["sheets"][0], 0, 1)
        assert [f["label"] for f in _sh_xr["fields"]] == ["基本信息 / 检查日期", "基本信息 / 受检单位", "检查情况 / 问题", "检查情况 / 整改"], "xml fields: %s" % [f["label"] for f in _sh_xr["fields"]]
        # 合成 BIFF8 .xls（OLE 容器 + SST + LABELSST + LABEL + MERGEDCELLS）
        _sh_rec = lambda rid, payload=b"": struct.pack("<HH", rid, len(payload)) + payload
        def _sh_bof(dt):
            return _sh_rec(0x0809, struct.pack("<HHHHII", 0x0600, dt, 0x0DBB, 0x07CC, 0, 0))
        def _sh_xstr(t):
            return struct.pack("<HB", len(t), 1) + t.encode("utf-16le")
        _sh_strings = ["基本信息", "检查情况", "检查日期", "受检单位", "存在问题", "整改措施"]
        _sh_sname = "表头"
        def _sh_globals(pos):
            b = _sh_bof(0x0005)
            b += _sh_rec(0x0085, struct.pack("<IHBB", pos, 0, len(_sh_sname), 1) + _sh_sname.encode("utf-16le"))
            b += _sh_rec(0x00FC, struct.pack("<II", len(_sh_strings), len(_sh_strings)) + b"".join(_sh_xstr(x) for x in _sh_strings))
            b += _sh_rec(0x000A)
            return b
        _sh_sheet = _sh_bof(0x0010)
        for _r, _c, _idx in ((0, 0, 0), (0, 2, 1), (1, 0, 2), (1, 1, 3), (1, 2, 4)):
            _sh_sheet += _sh_rec(0x00FD, struct.pack("<HHHI", _r, _c, 0, _idx))
        _sh_sheet += _sh_rec(0x0204, struct.pack("<HHH", 1, 3, 0) + _sh_xstr("整改措施"))
        _sh_sheet += _sh_rec(0x00E5, struct.pack("<H", 2) + struct.pack("<HHHH", 0, 0, 0, 1) + struct.pack("<HHHH", 0, 0, 2, 3))
        _sh_sheet += _sh_rec(0x000A)
        _sh_stream = _sh_globals(0)
        _sh_stream = _sh_globals(len(_sh_stream)) + _sh_sheet
        if len(_sh_stream) < 4096:
            _sh_stream += b"\x00" * (4096 - len(_sh_stream))
        _sh_nsec = (len(_sh_stream) + 511) // 512
        _sh_fat = [0xFFFFFFFF] * 128
        _sh_fat[0] = 0xFFFFFFFD; _sh_fat[1] = 0xFFFFFFFE
        for _i in range(_sh_nsec):
            _sh_fat[2 + _i] = (3 + _i) if _i < _sh_nsec - 1 else 0xFFFFFFFE
        _sh_hdr = bytearray(512)
        _sh_hdr[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        struct.pack_into("<HHHHH", _sh_hdr, 0x18, 0x003E, 0x0003, 0xFFFE, 0x0009, 0x0006)
        struct.pack_into("<I", _sh_hdr, 0x2C, 1)
        struct.pack_into("<I", _sh_hdr, 0x30, 1)
        struct.pack_into("<I", _sh_hdr, 0x38, 4096)
        struct.pack_into("<I", _sh_hdr, 0x3C, 0xFFFFFFFE)
        struct.pack_into("<I", _sh_hdr, 0x40, 0)
        struct.pack_into("<I", _sh_hdr, 0x44, 0xFFFFFFFE)
        struct.pack_into("<I", _sh_hdr, 0x48, 0)
        struct.pack_into("<109I", _sh_hdr, 0x4C, *([0] + [0xFFFFFFFF] * 108))
        def _sh_dirent(nm, etype, start, size):
            e = bytearray(128)
            nb = (nm + "\x00").encode("utf-16le")
            e[:len(nb)] = nb
            struct.pack_into("<H", e, 0x40, len(nb))
            e[0x42] = etype; e[0x43] = 1
            struct.pack_into("<III", e, 0x44, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)
            struct.pack_into("<I", e, 0x74, start)
            struct.pack_into("<Q", e, 0x78, size)
            return bytes(e)
        _sh_root = bytearray(_sh_dirent("Root Entry", 5, 0xFFFFFFFE, 0))
        struct.pack_into("<I", _sh_root, 0x44, 1)
        _sh_dsec = bytearray(512)
        _sh_dsec[0:128] = bytes(_sh_root)
        _sh_dsec[128:256] = _sh_dirent("Workbook", 2, 2, len(_sh_stream))
        _sh_cfb = bytes(_sh_hdr) + struct.pack("<128I", *_sh_fat) + bytes(_sh_dsec) + _sh_stream + b"\x00" * (_sh_nsec * 512 - len(_sh_stream))
        _sh_bf = os.path.join(_sh_tmp, "biff8.xls")
        with open(_sh_bf, "wb") as _fh_bf:
            _fh_bf.write(_sh_cfb)
        _sh_bwb = _sp.read_sheets(_sh_bf)
        _sh_bs = _sh_bwb["sheets"][0]
        assert _sh_bs["name"] == "表头" and _sh_bs["merges"] == [(0, 0, 0, 1), (0, 2, 0, 3)], "biff8 sheet: %s" % _sh_bs["merges"]
        _sh_br = _sp.extract_fields(_sh_bs, 0, 1)
        assert [f["label"] for f in _sh_br["fields"]] == ["基本信息 / 检查日期", "基本信息 / 受检单位", "检查情况 / 存在问题", "检查情况 / 整改措施"], "biff8 fields: %s" % [f["label"] for f in _sh_br["fields"]]
        # 改名的 HTML 表格（.xlsx 扩展）自动回退解析
        _sh_mis = os.path.join(_sh_tmp, "改名的网页表格.xlsx")
        with open(_sh_mis, "wb") as _fh_mis:
            _fh_mis.write('<html><body><table><tr><td>单位名称</td><td>检查日期</td></tr><tr><td>A</td><td>2026-01-01</td></tr></table></body></html>'.encode("utf-8"))
        _sh_mwb = _sp.read_sheets(_sh_mis)
        assert [f["label"] for f in _sp.extract_fields(_sh_mwb["sheets"][0], 0, 0)["fields"]] == ["单位名称", "检查日期"], "html misnamed xlsx"
        # 合成 BIFF5 .xls（Excel 5/95：GBK LABEL 字符串，无 SST）
        def _sh_bof5(dt):
            return _sh_rec(0x0809, struct.pack("<HHHHII", 0x0500, dt, 0x0DBB, 0x07CC, 0, 0))
        def _sh_l5(r, c, text):
            return _sh_rec(0x0204, struct.pack("<HHH", r, c, 0) + struct.pack("<H", len(text)) + text.encode("gb18030"))
        _sh_s5 = "旧版表"
        _sh_g5a = _sh_bof5(0x0005) + _sh_rec(0x0085, struct.pack("<IHBB", 0, 0, len(_sh_s5), 0) + _sh_s5.encode("gb18030")) + _sh_rec(0x000A)
        _sh_g5 = _sh_bof5(0x0005) + _sh_rec(0x0085, struct.pack("<IHBB", len(_sh_g5a), 0, len(_sh_s5), 0) + _sh_s5.encode("gb18030")) + _sh_rec(0x000A)
        _sh_st5 = _sh_bof5(0x0010) + _sh_l5(0, 0, "受检单位") + _sh_l5(0, 1, "检查日期") + _sh_l5(0, 2, "隐患数量") + _sh_l5(1, 0, "示例") + _sh_rec(0x000A)
        _sh_stream5 = _sh_g5 + _sh_st5
        _sh_stream5 += b"\x00" * (4096 - len(_sh_stream5))
        _sh_nsec5 = len(_sh_stream5) // 512
        _sh_fat5 = [0xFFFFFFFF] * 128
        _sh_fat5[0] = 0xFFFFFFFD; _sh_fat5[1] = 0xFFFFFFFE
        for _i5 in range(_sh_nsec5):
            _sh_fat5[2 + _i5] = (3 + _i5) if _i5 < _sh_nsec5 - 1 else 0xFFFFFFFE
        _sh_hdr5 = bytearray(512)
        _sh_hdr5[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        struct.pack_into("<HHHHH", _sh_hdr5, 0x18, 0x003E, 0x0003, 0xFFFE, 0x0009, 0x0006)
        struct.pack_into("<I", _sh_hdr5, 0x2C, 1); struct.pack_into("<I", _sh_hdr5, 0x30, 1); struct.pack_into("<I", _sh_hdr5, 0x38, 4096)
        struct.pack_into("<I", _sh_hdr5, 0x3C, 0xFFFFFFFE); struct.pack_into("<I", _sh_hdr5, 0x40, 0); struct.pack_into("<I", _sh_hdr5, 0x44, 0xFFFFFFFE); struct.pack_into("<I", _sh_hdr5, 0x48, 0)
        struct.pack_into("<109I", _sh_hdr5, 0x4C, *([0] + [0xFFFFFFFF] * 108))
        _sh_root5 = bytearray(_sh_dirent("Root Entry", 5, 0xFFFFFFFE, 0))
        struct.pack_into("<I", _sh_root5, 0x44, 1)
        _sh_dsec5 = bytearray(512)
        _sh_dsec5[0:128] = bytes(_sh_root5)
        _sh_dsec5[128:256] = _sh_dirent("Workbook", 2, 2, len(_sh_stream5))
        _sh_bf5 = os.path.join(_sh_tmp, "biff5.xls")
        with open(_sh_bf5, "wb") as _fh_bf5:
            _fh_bf5.write(bytes(_sh_hdr5) + struct.pack("<128I", *_sh_fat5) + bytes(_sh_dsec5) + _sh_stream5)
        _sh_b5wb = _sp.read_sheets(_sh_bf5)
        _sh_b5s = _sh_b5wb["sheets"][0]
        assert _sh_b5s["name"] == "旧版表" and _sh_b5s["rows"][0] == ["受检单位", "检查日期", "隐患数量"], "biff5 sheet: %s" % _sh_b5s["rows"]
        _sh_b5r = _sp.extract_fields(_sh_b5s, 0, 0)
        assert [f["label"] for f in _sh_b5r["fields"]] == ["受检单位", "检查日期", "隐患数量"] and _sh_b5r["fields"][1]["type"] == "date" and _sh_b5r["fields"][2]["type"] == "number", "biff5 fields: %s" % _sh_b5r["fields"]
        # SST CONTINUE 跨记录拆分
        _sh_sst_c1 = struct.pack("<II", 2, 2) + _sh_xstr("甲乙丙丁") + struct.pack("<HB", 4, 1) + "戊己庚".encode("utf-16le")
        _sh_sst_c2 = bytes([1]) + "辛".encode("utf-16le")
        assert _sp.parse_sst_chunks([_sh_sst_c1, _sh_sst_c2]) == ["甲乙丙丁", "戊己庚辛"], "sst continue"
        result["checks"].append("sheet_header_parse")

        # 12a2) v2.2.13：表单设计「表头导入」对话框（新建模板 / 追加字段）
        import sheet_import_ui as _siu
        assert getattr(_dpj, "btn_sheet", None) is not None, "design sheet header button"
        _ntd = page_design.NewTemplateDialog(app)
        root.update()
        assert hasattr(_ntd, "from_headers"), "new template sheet header entry"
        _ntd.close()
        _sh_dlg = _siu.SheetHeaderTemplateDialog(app)
        root.update()
        _sh_loaded = _sh_dlg.load_file(_sh_xlsx)
        root.update()
        assert _sh_loaded and list(_sh_dlg.sheet_combo["values"]) == ["单行", "多行", "边界"], "sheet dialog sheets"
        assert _sh_dlg.mode_var.get() == "single" and _sh_dlg.start_var.get() == "2" and len(_sh_dlg.fields) == 3, "sheet dialog default parse: %s/%s/%s" % (_sh_dlg.mode_var.get(), _sh_dlg.start_var.get(), len(_sh_dlg.fields))
        _sh_dlg.sheet_var.set("多行")
        _sh_dlg._on_sheet_change()
        root.update()
        assert _sh_dlg.mode_var.get() == "multi" and _sh_dlg.start_var.get() == "1" and _sh_dlg.end_var.get() == "2", "sheet dialog multi rows"
        assert [f["label"] for f in _sh_dlg.fields] == ["基本信息 / 检查日期", "基本信息 / 受检单位", "检查情况 / 存在问题", "检查情况 / 整改措施"], "sheet dialog multi fields"
        assert len(_sh_dlg.tree.get_children()) == 4, "sheet dialog preview tree"
        _sh_dlg.sep_var.set("-")
        _sh_dlg.refresh_preview()
        assert _sh_dlg.fields[0]["label"] == "基本信息-检查日期", "sheet dialog sep change"
        _sh_dname = "自检表头导入_%s" % _sh_suf
        _sh_dlg.name_var.set(_sh_dname)
        _sh_dlg_res = _sh_dlg.create()
        root.update()
        assert _sh_dlg_res and _sh_dlg_res["template"]["name"] == _sh_dname, "sheet dialog create"
        cleanup_template_ids.append(_sh_dlg_res["template"]["id"])
        _sh_tpl = db.get_template(_sh_dlg_res["template"]["id"])
        assert len(_sh_tpl["fields"]) == 4 and _sh_tpl["fields"][0]["label"] == "基本信息-检查日期" and _sh_tpl["fields"][0]["type"] == "date", "sheet dialog template fields: %s" % _sh_tpl["fields"]
        _dpj.dirty = False
        _before_n = len(_dpj.draft["fields"])
        _add_n = _dpj.append_fields_from_headers([{"label": "检查日期", "type": "date", "show_in_list": True}, {"label": "表头新增列", "type": "text", "show_in_list": True}])
        assert _add_n == 2 and len(_dpj.draft["fields"]) == _before_n + 2 and _dpj.dirty is True, "append header fields to draft"
        _last_labels = [f["label"] for f in _dpj.draft["fields"][-2:]]
        assert _last_labels[0].startswith("检查日期") and _last_labels[1] == "表头新增列", "append labels: %s" % _last_labels
        _dpj.dirty = False
        _sh_added = []
        _sh_dlg2 = _siu.SheetHeaderTemplateDialog(app, on_append=lambda fs: (_sh_added.extend(fs) or len(fs)))
        root.update()
        _sh_dlg2.load_file(_sh_xlsx)
        _sh_dlg2.target_var.set("append")
        _sh_dlg2._on_target_change()
        _sh_dlg2.create()
        root.update()
        assert len(_sh_added) == 3 and _sh_dlg2.closed, "append mode dialog callback"
        result["checks"].append("sheet_header_ui")

        # 12b) v1.5.1：日期分段输入掩码 + 单位字段可输入并匹配单位库
        v151_name = "自检v151模板_%d" % int(time.time() * 1000)
        v151_fields = [
            {"id": "f_date", "label": "检查日期", "type": "date"},
            {"id": "f_unit", "label": "受检单位", "type": "text"},
            {"id": "f_sel", "label": "负责单位", "type": "select", "source": "units"},
            {"id": "f_note", "label": "备注", "type": "text"},
        ]
        tpl_v151 = db.create_template(v151_name, "", v151_fields)
        cleanup_template_ids.append(tpl_v151["id"])
        vdlg = RecordFormDialog(app, tpl_v151)
        root.update()
        assert isinstance(vdlg.widgets["f_date"], T.DateMaskInput), "date mask widget"
        assert isinstance(vdlg.widgets["f_unit"], T.SearchableCombo), "unit text searchable combo"
        assert isinstance(vdlg.widgets["f_sel"], T.SearchableCombo), "unit select searchable combo"
        assert not isinstance(vdlg.widgets["f_note"], T.SearchableCombo), "plain text stays entry"
        dw = vdlg.widgets["f_date"]
        dw.set("")
        assert dw.get() == "" and dw.entries[0].get() == ""
        dw.entries[0].insert("end", "20")
        dw.entries[0].insert("end", "a")
        assert dw.entries[0].get() == "20", "date mask rejects non-digit"
        dw.entries[0].insert("end", "26")
        dw.entries[1].insert("end", "1")
        dw.entries[2].insert("end", "5")
        assert dw.get() == "2026-1-5" and vdlg.vars["f_date"].get() == "2026-1-5", "date segments sync"
        assert vdlg._collect()["f_date"] == "2026-01-05", "date collect pads"
        assert dw.entries[1].get() == "01" and dw.entries[2].get() == "05", "date segments padded"
        dw.set("2026/1/5")
        assert dw.get() == "2026-01-05" and dw.entries[0].get() == "2026" and dw.entries[2].get() == "05", "date set normalize"
        dw.delete(0, "end")
        assert dw.get() == "" and vdlg.vars["f_date"].get() == "", "date delete"
        dw.insert(0, "2026-12-24")
        assert dw.get() == "2026-12-24" and vdlg.vars["f_date"].get() == "2026-12-24", "date calendar insert"
        dw.set("")
        dw.entries[0].insert(0, "2026")
        dw.entries[1].insert(0, "02")
        dw.entries[2].insert(0, "30")
        vcol_bad = vdlg._collect()
        vbad_errs = vdlg._validate(vcol_bad)
        assert vbad_errs.get("f_date") and "不是有效日期" in vbad_errs["f_date"], "date invalid day message"
        dw.set("2026-12-24")
        result["checks"].append("date_mask_input")

        ucb = vdlg.widgets["f_unit"]
        scb = vdlg.widgets["f_sel"]
        assert "自检测试单位" in ucb.all_options and "自检测试单位" in scb.all_options, "unit options loaded"
        ucb.set("自检")
        fvals = ucb._filter("自检")
        assert "自检测试单位" in fvals and all("自检" in x for x in fvals), "searchable combo filter"
        ucb._on_key(type("E", (), {"keysym": "a"})())
        assert "自检测试单位" in ucb.filtered() and all("自检" in x.lower() for x in ucb.filtered()), "searchable combo key filter"
        ucb._reset_values()
        assert ucb.filtered() == ucb.all_options, "searchable combo reset values"
        vdlg.set_value("f_unit", "自检新单位甲")
        assert "自检新单位甲" in ucb.all_options and ucb.filtered() == ucb.all_options, "searchable combo set value keeps options"
        vdlg.set_value("f_sel", "自检新单位乙")
        vcol_u = vdlg._collect()
        assert vcol_u["f_unit"] == "自检新单位甲" and vcol_u["f_sel"] == "自检新单位乙", "unit free input collect"
        assert vdlg.save(False), "unit free input save"
        root.update()
        rr_v = db.query_records(tpl_v151["id"], q="自检新单位甲")
        assert rr_v["total"] == 1, "unit record saved"
        created_ids.append(rr_v["items"][0]["id"])
        assert "自检新单位甲" in db.list_unit_names() and "自检新单位乙" in db.list_unit_names(), "new units auto collected"
        for uu in db.list_units("自检新单位"):
            unit_ids_cleanup.append(uu["id"])
        result["checks"].append("searchable_unit_combo")

        # 12c) v1.5.3：JSON 数据导入（粘贴/文件 → 解析预览 → 提交）
        import json_import as _ji
        _imp_raw_obj = [
            {"type_name": "重点巡查", "archiving_unit_name": "自检导入单位甲", "recorder": "张三", "archiving_time": "2026-12-24 10:00:00"},
            {"type_name": "重点巡查", "archiving_unit_name": "自检导入单位乙", "recorder": "李四", "archiving_time": "2026-12-24 11:00:00"},
        ]
        _imp_parsed = _ji.parse_import_payload(_imp_raw_obj)
        assert _imp_parsed["inferred"] and len(_imp_parsed["fields"]) == 4 and len(_imp_parsed["records"]) == 2 and not _imp_parsed["record_errors"], "json import infer"
        assert _imp_parsed["name"] == "重点巡查检查记录", "json import suggest name"
        _imp_labels = [f["label"] for f in _imp_parsed["fields"]]
        assert all(x in _imp_labels for x in ("检查类型", "受检单位", "检查人", "归档时间")), "json import known labels"
        _imp_units_before = set(db.list_unit_names())
        _idlg = _ji.JsonDataImportDialog(app)
        root.update()
        _idlg.text.insert("1.0", _json.dumps(_imp_raw_obj, ensure_ascii=False))
        _ipv = _idlg.on_preview()
        root.update()
        assert _ipv and _idlg.ready and len(_ipv["records"]) == 2, "json import preview"
        assert _idlg.tree is not None and len(_idlg.tree["columns"]) == 5, "json import preview tree"
        assert _idlg.name_var.get() == "重点巡查检查记录", "json import suggested template name"
        _ires = _idlg.submit()
        root.update()
        assert _ires and _ires["imported"] == 2 and _ires["skipped"] == 0, "json import submit"
        cleanup_template_ids.append(_ires["template"]["id"])
        assert db.query_records(_ires["template"]["id"])["total"] == 2, "json import db count"
        for _un in set(db.list_unit_names()) - _imp_units_before:
            for _uu in db.list_units(_un):
                if _uu["name"] == _un and _uu["id"] not in unit_ids_cleanup:
                    unit_ids_cleanup.append(_uu["id"])
        # 追加到已有模板（按字段名对应，忽略未匹配字段）
        _imp_tname = "自检JSON导入目标_%d" % int(time.time() * 1000)
        _imp_tpl = db.create_template(_imp_tname, "", [
            {"label": "检查类型", "type": "text"},
            {"label": "受检单位", "type": "text", "required": True},
            {"label": "检查人", "type": "text"},
        ])
        cleanup_template_ids.append(_imp_tpl["id"])
        _iunits2 = set(db.list_unit_names())
        _idlg2 = _ji.JsonDataImportDialog(app)
        root.update()
        _idlg2.target_var.set(_imp_tname)
        _idlg2._on_target_change()
        # 用 .docx 文件方式加载（测试 Word 文本抽取 + 自动预览）
        _docx_imp = os.path.join(db.DATA_DIR, "自检_JSON导入.docx")
        cleanup_files.append(_docx_imp)
        import zipfile as _zf
        _doc_json = _json.dumps([{"检查类型": "日常检查", "受检单位": "自检导入单位丙", "检查人": "王五", "多余字段": "忽略"}], ensure_ascii=False)
        _doc_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'
                    + _doc_json + '</w:t></w:r></w:p></w:body></w:document>')
        with _zf.ZipFile(_docx_imp, "w") as _z:
            _z.writestr("word/document.xml", _doc_xml)
        assert _ji.read_data_file(_docx_imp).strip() == _doc_json, "json import docx extract"
        _idlg2.load_file(_docx_imp)
        root.update()
        assert _idlg2.ready and len(_idlg2.preview_records) == 1, "json import docx preview"
        assert "多余字段" in _idlg2.preview["unmatched"], "json import unmatched note"
        _ires2 = _idlg2.submit()
        root.update()
        assert _ires2 and _ires2["imported"] == 1 and db.query_records(_imp_tpl["id"])["total"] == 1, "json import existing template"
        for _un in set(db.list_unit_names()) - _iunits2:
            for _uu in db.list_units(_un):
                if _uu["name"] == _un and _uu["id"] not in unit_ids_cleanup:
                    unit_ids_cleanup.append(_uu["id"])
        _idlg3 = _ji.JsonDataImportDialog(app)
        root.update()
        _idlg3.text.insert("1.0", "不是JSON")
        assert _idlg3.on_preview() is None and str(_idlg3.btn_submit["state"]) == "disabled", "json import bad text"
        _idlg3.close()
        root.update()
        app.show_page("records", template_id=tid, _force=True)
        root.update()
        _rp_v153 = app.current_obj
        assert getattr(_rp_v153, "btn_json_import", None) is not None, "records json import button"
        _rp_dlg = _rp_v153.on_json_import()
        root.update()
        assert _rp_dlg is not None and not _rp_dlg.closed, "records json import dialog"
        _rp_dlg.close()
        root.update()
        app.show_page("io", template_id=tid, _force=True)
        root.update()
        assert getattr(app.current_obj, "btn_json_import", None) is not None, "io json import button"
        assert getattr(app, "btn_top_json_import", None) is not None, "topbar json import button"
        _top_dlg = app.open_json_import()
        root.update()
        assert _top_dlg is not None and not _top_dlg.closed, "topbar json import dialog"
        _top_dlg.close()
        root.update()
        result["checks"].append("json_import")

        # 12d) v1.5.5：记录管理列显示设置 + 勾选多选 / 全选本页
        _orig_col_pref = db.get_meta("records_columns")
        _tpl_col = db.create_template("自检列显示_%d" % int(time.time() * 1000), "", [
            {"id": "f_ctitle", "label": "标题", "type": "text", "show_in_list": True},
            {"id": "f_ccat", "label": "类别", "type": "select", "options": ["甲", "乙"], "show_in_list": True},
            {"id": "f_cnote", "label": "备注", "type": "text", "show_in_list": False},
        ])
        cleanup_template_ids.append(_tpl_col["id"])
        for _ci, (_vt, _vc, _vn) in enumerate([("记录甲", "甲", "备注1"), ("记录乙", "乙", "备注2"), ("记录丙", "甲", "备注3")]):
            _cr = db.create_record(_tpl_col["id"], {"f_ctitle": _vt, "f_ccat": _vc, "f_cnote": _vn})
            created_ids.append(_cr["id"])
        app.show_page("records", template_id=_tpl_col["id"], _force=True)
        root.update()
        _pcol = app.current_obj
        assert _pcol.col_keys[0] == "__check__" and [f["label"] for f in _pcol.vis_fields] == ["标题", "类别"], "records default columns"
        assert _pcol.tree.heading(_pcol.tree["columns"][0], "text") == "选", "records check heading"
        _ckids = list(_pcol.tree.get_children())
        assert len(_ckids) == 3 and str(_pcol.tree.item(_ckids[0], "values")[0]) == "☐", "records check mark"
        _pcol._toggle_check(_ckids[0])
        root.update()
        assert _pcol._selected_ids() == [int(_ckids[0])] and str(_pcol.tree.item(_ckids[0], "values")[0]) == "☑", "records toggle check"
        assert "已选 1 条" in _pcol.sel_label.cget("text"), "records sel label"
        _pcol._toggle_select_all()
        root.update()
        assert len(_pcol._selected_ids()) == 3, "records select all page"
        _pcol._clear_selection()
        root.update()
        assert not _pcol._selected_ids(), "records clear selection"
        _cdlg = _pcol.on_columns()
        root.update()
        assert _cdlg is not None and _cdlg.vars["f_ctitle"].get() and _cdlg.vars["f_ccat"].get() and not _cdlg.vars["f_cnote"].get(), "column dialog init"
        _cdlg.vars["f_ctitle"].set(True)
        _cdlg.vars["f_ccat"].set(False)
        _cdlg.vars["f_cnote"].set(True)
        _cdlg.created_var.set(False)
        assert _cdlg.apply() == ["f_ctitle", "f_cnote"], "column dialog apply"
        root.update()
        _pcol2 = app.current_obj
        assert _pcol2.col_keys == ["__check__", "f_ctitle", "f_cnote"], "records columns saved"
        assert [f["label"] for f in _pcol2.vis_fields] == ["标题", "备注"] and _pcol2.show_created_col is False, "records columns applied"
        _row_vals = list(_pcol2.tree.item(_pcol2.tree.get_children()[0], "values"))
        assert len(_row_vals) == 3 and _row_vals[0] == "☐", "records columns row values"
        assert "列显示（2）" in _pcol2.btn_columns.cget("text"), "records columns button count"
        _cdlg2 = _pcol2.on_columns()
        root.update()
        for _v in _cdlg2.vars.values():
            _v.set(False)
        _cdlg2.created_var.set(False)
        assert _cdlg2.apply() is None and "至少勾选一列" in _cdlg2.err.cget("text"), "column dialog empty guard"
        _cdlg2.close()
        try:
            if _orig_col_pref is None:
                db.delete_meta("records_columns")
            else:
                db.set_meta("records_columns", _orig_col_pref)
        except Exception:
            pass
        result["checks"].append("records_columns_multiselect")

        # 12e) v1.6.0：删除模板时记录自动归档 + 归档页
        _arc_tpl = db.create_template("自检归档模板_%d" % int(time.time() * 1000), "归档测试", [
            {"id": "f_aname", "label": "名称", "type": "text", "required": True, "show_in_list": True},
            {"id": "f_adate", "label": "日期", "type": "date", "show_in_list": True},
        ])
        cleanup_template_ids.append(_arc_tpl["id"])
        _ar1 = db.create_record(_arc_tpl["id"], {"f_aname": "自检归档记录一", "f_adate": "2026-12-24"})
        _ar2 = db.create_record(_arc_tpl["id"], {"f_aname": "自检归档记录二", "f_adate": "2026-12-25"}, pending=1)
        _adel = db.delete_template(_arc_tpl["id"])
        assert _adel["records_archived"] == 2 and _adel["archive_id"], "delete template archives records"
        assert all(t["id"] != _arc_tpl["id"] for t in db.list_templates()), "deleted template gone"
        _arcs = db.list_archive_templates()
        _arc_cur = next((a for a in _arcs if a["id"] == _adel["archive_id"]), None)
        assert _arc_cur is not None and _arc_cur["record_count"] == 2 and _arc_cur["name"].startswith("自检归档模板"), "archive template saved"
        _arc_recs = db.list_archive_records(_arc_cur["id"])
        assert len(_arc_recs) == 2 and {r["data"].get("f_aname") for r in _arc_recs} == {"自检归档记录一", "自检归档记录二"}, "archive records saved"
        assert len(db.list_archive_records(_arc_cur["id"], "记录二")) == 1, "archive search"
        app.show_page("archive", _force=True)
        root.update()
        _apg = app.current_obj
        assert _apg.tree is not None and len(_apg.items) == 2, "archive page tree"
        _adet = _apg.show_detail(_arc_recs[0])
        root.update()
        assert _adet is not None and _adet["record"]["id"] == _arc_recs[0]["id"], "archive detail"
        _apg._close_detail(_adet["win"])
        root.update()
        _axls = os.path.join(db.DATA_DIR, "自检归档导出.xlsx")
        cleanup_files.append(_axls)
        _apg.export_excel(_axls)
        assert os.path.exists(_axls) and os.path.getsize(_axls) > 0, "archive export"
        db.delete_archive_template(_arc_cur["id"])
        assert all(a["id"] != _arc_cur["id"] for a in db.list_archive_templates()), "archive delete"
        result["checks"].append("template_archive")

        # 12f) v1.6.0 / v1.7.0：局域网用户账号、个人数据隔离、软删除管理员确认与修改日志
        _orig_lan_meta = {k: db.get_meta(k) for k in ("lan_enabled", "lan_port")}
        try:
            db.set_lan_enabled(False)
            assert db.get_lan_enabled() is False, "lan enabled set"
            db.set_lan_enabled(True)
            db.set_lan_port(19001)
            assert db.get_lan_port() == 19001, "lan port set"
        finally:
            for _k, _v in _orig_lan_meta.items():
                try:
                    if _v is None:
                        db.delete_meta(_k)
                    else:
                        db.set_meta(_k, _v)
                except Exception:
                    pass
        import http.client as _hc
        import urllib.parse as _up
        import lan_server as _ls
        import lan_users_dialog as _lud
        _u1 = db.create_lan_user("自检手机用户", "pass1234", "自检手机用户", "测试账号")
        _u2 = db.create_lan_user("自检手机用户2", "pass5678", "自检手机用户2", "")
        lan_user_ids_cleanup.extend([_u1["id"], _u2["id"]])
        _dup_err = False
        try:
            db.create_lan_user("自检手机用户", "xxxx")
        except ValueError:
            _dup_err = True
        assert _dup_err, "lan duplicate username rejected"
        assert db.authenticate_lan_user("自检手机用户", "wrong") is None, "lan wrong password"
        assert db.authenticate_lan_user("自检手机用户", "pass1234") is not None, "lan auth ok"
        db.update_lan_user(_u1["id"], password="newpass99", display_name="自检手机用户")
        assert db.authenticate_lan_user("自检手机用户", "pass1234") is None and db.authenticate_lan_user("自检手机用户", "newpass99") is not None, "lan password update"
        _ludlg = _lud.LanUsersDialog(app)
        root.update()
        assert _ludlg.tree is not None and len(_ludlg.items) >= 2, "lan users dialog"
        _ludlg.close()
        root.update()
        _lan_unit_name = "自检手机单位_%d" % int(time.time() * 1000)
        _lan_tpl = db.create_template("自检局域网表单_%d" % int(time.time() * 1000), "", [
            {"id": "f_ltxt", "label": "标题", "type": "text", "required": True, "show_in_list": True},
            {"id": "f_lunit", "label": "受检单位", "type": "text", "placeholder": "可输入或从单位库选择"},
            {"id": "f_lsel", "label": "类别", "type": "select", "options": ["甲", "乙"], "required": True},
            {"id": "f_ldate", "label": "日期", "type": "date"},
            {"id": "f_lmulti", "label": "标签", "type": "checkbox", "options": ["A", "B"]},
            {"id": "f_lunitinfo", "label": "被检查单位信息", "type": "unit"},
        ])
        cleanup_template_ids.append(_lan_tpl["id"])
        _lan_unit = db.create_unit("自检局域网单位", note="自检")
        if _lan_unit.get("id"):
            unit_ids_cleanup.append(_lan_unit["id"])
        _lan_events = []
        _lsrv = _ls.LanServer(host="127.0.0.1", port=0, on_event=lambda *a: _lan_events.append(a))
        _lsrv.start()
        try:
            def _lreq(method, path, body=None, cookie=None):
                conn = _hc.HTTPConnection("127.0.0.1", _lsrv.port, timeout=5)
                headers = {}
                if cookie:
                    headers["Cookie"] = cookie
                if body is not None:
                    payload = _up.urlencode(body, doseq=True).encode("utf-8")
                    headers["Content-Type"] = "application/x-www-form-urlencoded"
                else:
                    payload = None
                conn.request(method, path, body=payload, headers=headers)
                resp = conn.getresponse()
                data = resp.read().decode("utf-8", "replace")
                hs = dict(resp.getheaders())
                conn.close()
                return resp.status, hs, data
            _st, _hs, _bd = _lreq("GET", "/")
            assert _st == 303 and _hs.get("Location") == "/login", "lan requires login"
            _st, _hs, _bd = _lreq("GET", "/login")
            assert _st == 200 and "局域网用户登录" in _bd and "用户名" in _bd and "login-card" in _bd and "type='password'" in _bd, "lan login page"
            _st, _hs, _bd = _lreq("POST", "/login", {"username": "自检手机用户", "password": "bad"})
            assert _st == 401, "lan wrong password rejected"
            _st, _hs, _bd = _lreq("POST", "/login", {"username": "自检手机用户", "password": "newpass99"})
            _lcookie1 = (_hs.get("Set-Cookie") or "").split(";")[0]
            assert _st == 303 and _lcookie1.startswith("lan_auth="), "lan login ok"
            _st, _hs, _bd = _lreq("POST", "/login", {"username": "自检手机用户2", "password": "pass5678"})
            _lcookie2 = (_hs.get("Set-Cookie") or "").split(";")[0]
            assert _st == 303 and _lcookie2.startswith("lan_auth="), "lan login user2"
            _st, _hs, _bd = _lreq("GET", "/", cookie=_lcookie1)
            assert _st == 200 and "自检局域网表单" in _bd, "lan home templates"
            _st, _hs, _bd = _lreq("GET", "/t/%d/new" % _lan_tpl["id"], cookie=_lcookie1)
            assert _st == 200 and all(x in _bd for x in ("标题", "受检单位", "类别", "日期", "标签")), "lan form render"
            assert "unitPicker" in _bd and "openUnitPicker" in _bd and "选择单位" in _bd and "自检局域网单位" in _bd and "lan_unit_options" not in _bd, "lan unit picker"
            assert "f_lunitinfo__name" in _bd and "f_lunitinfo__address" in _bd and "f_lunitinfo__contact" in _bd and "f_lunitinfo__phone" in _bd and "syncUnitFields" in _bd and "data-address=" in _bd, "lan unit info field"
            _st, _hs, _bd = _lreq("POST", "/t/%d/new" % _lan_tpl["id"], {
                "f_ltxt": "手机自检记录", "f_lunit": "自检局域网单位", "f_lsel": "甲", "f_ldate": "2026-12-24", "f_lmulti": ["A", "B"],
                "f_lunitinfo__name": _lan_unit_name, "f_lunitinfo__address": "手机地址", "f_lunitinfo__contact": "手机联系人", "f_lunitinfo__phone": "手机电话",
            }, cookie=_lcookie1)
            assert _st == 303 and "/r/" in (_hs.get("Location") or ""), "lan submit redirect"
            _q = db.query_records(_lan_tpl["id"], q="手机自检记录", owner_user_id=_u1["id"])
            assert _q["total"] == 1, "lan submit saved"
            _lrid = _q["items"][0]["id"]
            created_ids.append(_lrid)
            assert _q["items"][0]["data"].get("f_lmulti") == ["A", "B"], "lan multiselect saved"
            assert _q["items"][0]["data"].get("f_lunit") == "自检局域网单位", "lan unit text saved"
            assert _q["items"][0]["data"].get("f_lunitinfo") == {"name": _lan_unit_name, "address": "手机地址", "contact": "手机联系人", "phone": "手机电话"}, "lan unit info saved"
            _lu_lan = db.unit_by_name(_lan_unit_name)
            assert _lu_lan and _lu_lan["address"] == "手机地址" and _lu_lan["contact"] == "手机联系人" and _lu_lan["phone"] == "手机电话", "lan unit info auto collected"
            if _lu_lan:
                unit_ids_cleanup.append(_lu_lan["id"])
            assert _q["items"][0].get("owner_user_id") == _u1["id"] and _q["items"][0].get("owner_name") == "自检手机用户", "lan record owner"
            assert _lan_events and _lan_events[0][0] == "record_created", "lan event callback"
            _st, _hs, _bd = _lreq("GET", "/t/%d/r/%d?created=1" % (_lan_tpl["id"], _lrid), cookie=_lcookie1)
            assert _st == 200 and "记录已保存" in _bd and "手机自检记录" in _bd, "lan detail page"
            # 修改自己的记录并校验改动日志
            _st, _hs, _bd = _lreq("GET", "/t/%d/r/%d/edit" % (_lan_tpl["id"], _lrid), cookie=_lcookie1)
            assert _st == 200 and "编辑记录" in _bd, "lan edit form"
            _st, _hs, _bd = _lreq("POST", "/t/%d/r/%d/edit" % (_lan_tpl["id"], _lrid), {
                "f_ltxt": "手机自检记录-改", "f_lunit": "自检局域网单位", "f_lsel": "乙", "f_ldate": "2026-12-25", "f_lmulti": ["B"],
                "f_lunitinfo__name": _lan_unit_name, "f_lunitinfo__address": "手机地址改", "f_lunitinfo__contact": "手机联系人改", "f_lunitinfo__phone": "手机电话改",
            }, cookie=_lcookie1)
            assert _st == 303 and "updated=1" in (_hs.get("Location") or ""), "lan edit redirect"
            assert db.get_record(_lrid)["data"].get("f_ltxt") == "手机自检记录-改", "lan edit saved"
            assert db.get_record(_lrid)["data"].get("f_lunitinfo") == {"name": _lan_unit_name, "address": "手机地址改", "contact": "手机联系人改", "phone": "手机电话改"}, "lan unit info edited"
            assert db.unit_by_name(_lan_unit_name)["address"] == "手机地址", "lan unit library not overwritten by stale record"
            _llogs = [x for x in db.list_logs(q=str(_lrid), page=1, page_size=50)["items"] if int(x["record_id"]) == int(_lrid)]
            assert any(x["action"] == "update" and "局域网用户「自检手机用户」修改" in (x.get("detail") or "") for x in _llogs), "lan edit log"
            assert any(x["action"] == "create" and "局域网用户「自检手机用户」录入" in (x.get("detail") or "") for x in _llogs), "lan create log"
            # 用户2看不到、也改不了用户1的记录
            _st, _hs, _bd = _lreq("GET", "/t/%d" % _lan_tpl["id"], cookie=_lcookie2)
            assert _st == 200 and "手机自检记录-改" not in _bd, "lan owner isolation list"
            _st, _hs, _bd = _lreq("GET", "/t/%d/r/%d" % (_lan_tpl["id"], _lrid), cookie=_lcookie2)
            assert _st in (403, 404), "lan owner isolation detail"
            _st, _hs, _bd = _lreq("GET", "/t/%d/r/%d/edit" % (_lan_tpl["id"], _lrid), cookie=_lcookie2)
            assert _st in (403, 404), "lan owner isolation edit"
            _st, _hs, _bd = _lreq("POST", "/t/%d/r/%d/delete" % (_lan_tpl["id"], _lrid), {}, cookie=_lcookie2)
            assert _st in (403, 404), "lan owner isolation delete"
            # 用户1申请删除 → 软删除，待管理员确认
            _st, _hs, _bd = _lreq("POST", "/t/%d/r/%d/delete" % (_lan_tpl["id"], _lrid), {}, cookie=_lcookie1)
            assert _st == 303 and "msg=delete_requested" in (_hs.get("Location") or ""), "lan delete request redirect"
            _rdel = db.get_record(_lrid)
            assert _rdel["deleted_at"] and _rdel["delete_pending"] == 1, "lan delete soft pending"
            _rreqs = db.list_delete_requests()
            assert any(int(x["id"]) == int(_lrid) for x in _rreqs["items"]), "delete request listed"
            assert db.delete_pending_count() >= 1, "delete pending count"
            _llogs = [x for x in db.list_logs(q=str(_lrid), page=1, page_size=50)["items"] if int(x["record_id"]) == int(_lrid)]
            assert any(x["action"] == "delete_request" for x in _llogs), "lan delete request log"
            _st, _hs, _bd = _lreq("GET", "/t/%d" % _lan_tpl["id"], cookie=_lcookie1)
            assert _st == 200 and "手机自检记录-改" not in _bd, "lan deleted hidden from owner"
            app.show_page("delete_req", _force=True)
            root.update()
            _drp = app.current_obj
            assert _drp.tree is not None and _drp.tree.exists(str(_lrid)), "delete requests page row"
            _drp.tree.selection_set(str(_lrid))
            _drp._update_actions()
            _orig_ac = T.ask_confirm
            T.ask_confirm = lambda *a, **k: True
            try:
                assert _drp.on_reject() == 1, "admin reject delete restores"
            finally:
                T.ask_confirm = _orig_ac
            _rdel = db.get_record(_lrid)
            assert not _rdel["deleted_at"] and _rdel["delete_pending"] == 0, "record restored after reject"
            assert any(x["action"] == "restore" and "拒绝删除申请" in (x.get("detail") or "") for x in db.list_logs(q=str(_lrid), page=1, page_size=50)["items"] if int(x["record_id"]) == int(_lrid)), "reject delete log"
            # 再次申请删除，管理员确认彻底删除
            _st, _hs, _bd = _lreq("POST", "/t/%d/r/%d/delete" % (_lan_tpl["id"], _lrid), {}, cookie=_lcookie1)
            assert _st == 303, "lan delete request again"
            app.show_page("delete_req", _force=True)
            root.update()
            _drp2 = app.current_obj
            _drp2.tree.selection_set(str(_lrid))
            _drp2._update_actions()
            T.ask_confirm = lambda *a, **k: True
            try:
                assert _drp2.on_confirm() == 1, "admin confirm delete purges"
            finally:
                T.ask_confirm = _orig_ac
            _gone = False
            try:
                db.get_record(_lrid)
            except ValueError:
                _gone = True
            assert _gone, "record purged after admin confirm"
            # 停用用户后旧会话失效
            db.update_lan_user(_u1["id"], enabled=False)
            _st, _hs, _bd = _lreq("GET", "/", cookie=_lcookie1)
            assert _st == 303 and _hs.get("Location") == "/login", "disabled user session invalid"
        finally:
            _lsrv.stop()
        result["checks"].append("lan_access")
        result["checks"].append("lan_permissions")


        # 12h) v1.8.0：图片 / 附件字段（压缩、缩略图、桌面控件、Excel、模板包与归档清理）
        import tempfile as _tempfile
        import attachments_ui as _att_ui
        import json_template as _jt_att
        from record_dialogs import RecordFormDialog as _RFD, show_record_detail as _show_det
        from PIL import Image as _PILImage
        _bio_att = io.BytesIO()
        _PILImage.new("RGB", (2200, 1100), (180, 40, 40)).save(_bio_att, format="PNG")
        _png_att = _bio_att.getvalue()
        _att_tpl = db.create_template("自检图片附件表单_%d" % int(time.time() * 1000), "", [
            {"id": "f_att_t", "label": "标题", "type": "text", "required": True, "show_in_list": True},
            {"id": "f_att_img", "label": "现场照片", "type": "image", "show_in_list": True},
            {"id": "f_att_file", "label": "附件", "type": "file"},
        ])
        cleanup_template_ids.append(_att_tpl["id"])
        assert T.type_label("image") == "图片" and T.type_label("file") == "附件", "attachment type labels"
        _tf_att = {"id": "f_tf", "label": "类型测试", "type": "text", "options": ["a"], "default": "a", "source": "options", "remind": False}
        page_design.DesignPage._change_type(None, _tf_att, "image")
        assert _tf_att["type"] == "image" and _tf_att["default"] == "" and _tf_att["options"] == [], "design type image"
        page_design.DesignPage._change_type(None, _tf_att, "file")
        assert _tf_att["type"] == "file" and _tf_att["default"] == "", "design type file"
        _req_err = False
        try:
            db.clean_record_data({"fields": [{"id": "f_r", "label": "必传照片", "type": "image", "required": True}]}, {"f_r": []})
        except ValueError:
            _req_err = True
        assert _req_err, "required attachment validation"
        _img_meta = db.add_attachment("image", "自检照片源.png", _png_att)
        att_uids_cleanup.append(_img_meta["uid"])
        assert _img_meta["width"] == 1600 and _img_meta["height"] == 800 and _img_meta["mime"] == "image/jpeg", "image compression"
        _att_full = db.get_attachment(_img_meta["uid"])
        assert _att_full["data"][:2] == b"\xff\xd8" and _att_full["thumb"] and _att_full["thumb"][:2] == b"\xff\xd8", "image thumb"
        _file_meta = db.add_attachment("file", "自检整改通知.pdf", b"%PDF-1.4 selftest", "application/pdf")
        att_uids_cleanup.append(_file_meta["uid"])
        _bad_img = False
        try:
            db.add_attachment("image", "坏图片.png", b"not-an-image")
        except ValueError:
            _bad_img = True
        assert _bad_img, "invalid image rejected"
        _clean_ref = db.clean_record_data({"fields": [{"id": "f_x", "label": "照片", "type": "image"}]}, {"f_x": ["bad-ref", _img_meta["uid"], _img_meta["uid"]]})
        assert _clean_ref["f_x"] == [_img_meta["uid"]], "attachment refs sanitized"
        _jt_res = _jt_att.parse_template_json({"name": "自检附件模板", "fields": [
            {"label": "照片", "type": "image"}, {"label": "资料", "type": "附件"}]})
        assert [_f["type"] for _f in _jt_res["fields"]] == ["image", "file"], "json template attachment types"
        _tmp_att_dir = _tempfile.mkdtemp(prefix="inspection_att_selftest_")
        cleanup_dirs.append(_tmp_att_dir)
        _img_path = os.path.join(_tmp_att_dir, "自检照片.png")
        _file_path = os.path.join(_tmp_att_dir, "自检整改通知.pdf")
        with open(_img_path, "wb") as _fh:
            _fh.write(_png_att)
        with open(_file_path, "wb") as _fh:
            _fh.write(b"%PDF-1.4 selftest-desktop")
        root.update()
        _fdlg_att = _RFD(app, _att_tpl, mode="new")
        root.update()
        assert isinstance(_fdlg_att.widgets["f_att_img"], _att_ui.AttachmentPicker), "image picker widget"
        assert isinstance(_fdlg_att.widgets["f_att_file"], _att_ui.AttachmentPicker), "file picker widget"
        assert _fdlg_att.widgets["f_att_img"].add_files([_img_path]) == [], "picker add image"
        assert _fdlg_att.widgets["f_att_file"].add_files([_file_path]) == [], "picker add file"
        _fdlg_att.set_value("f_att_t", "自检附件记录")
        _col_att = _fdlg_att._collect()
        assert len(_col_att["f_att_img"]) == 1 and len(_col_att["f_att_file"]) == 1, "attachment collect"
        assert _fdlg_att.save(False) is True, "attachment form save"
        root.update()
        _arec = db.query_records(_att_tpl["id"], q="自检附件记录")["items"][0]
        created_ids.append(_arec["id"])
        _auid_img = _arec["data"]["f_att_img"][0]
        _auid_file = _arec["data"]["f_att_file"][0]
        att_uids_cleanup.extend([_auid_img, _auid_file])
        assert "1 张图片" in db.attachment_display({"type": "image"}, [_auid_img]) and "自检照片.png" in db.attachment_display({"type": "image"}, [_auid_img]), "attachment display"
        assert "1张图片" in db.summarize(_att_tpl["fields"], _arec["data"]) and "1个附件" in db.summarize(_att_tpl["fields"], _arec["data"]), "attachment summary"
        _xls_att = excel_io.export_template_xlsx(_att_tpl, [_arec])
        _wb_att = load_workbook(io.BytesIO(_xls_att))
        _ws_att = _wb_att.active
        _heads_att = [c.value for c in _ws_att[1]]
        _row_att = [c.value for c in _ws_att[2]]
        assert "自检照片.png" in str(_row_att[_heads_att.index("现场照片")]) and "自检整改通知.pdf" in str(_row_att[_heads_att.index("附件")]), "excel attachment display"
        _csv_att = ("记录ID,标题,现场照片,附件\n%d,自检附件记录-改,1 张图片：自检照片.png,1 个附件：自检整改通知.pdf\n" % _arec["id"]).encode("utf-8-sig")
        _parsed_att = excel_io.parse_table("att.csv", _csv_att)
        _label_to_id_att = {f["label"]: f["id"] for f in _att_tpl["fields"]}
        _map_att = {}
        for _i, _h in enumerate(_parsed_att["headers"]):
            if _h == "记录ID":
                _map_att[str(_i)] = "__id__"
            elif _h in _label_to_id_att:
                _map_att[str(_i)] = _label_to_id_att[_h]
        _res_att = excel_io.import_rows(_att_tpl, _parsed_att, _map_att)
        assert _res_att["updates"] and _res_att["updates"][0]["data"]["f_att_img"] == _arec["data"]["f_att_img"] and _res_att["updates"][0]["data"]["f_att_file"] == _arec["data"]["f_att_file"], "excel import preserves attachments"
        _det_att = _show_det(app, _arec["id"])
        root.update()
        assert len(_det_att.get("att_widgets") or []) == 2, "record detail attachment widgets"
        _det_att["win"].destroy()
        root.update()
        _pv_att = _att_ui.open_attachment_preview(root, _auid_img)
        root.update()
        assert _pv_att is not None and getattr(_pv_att, "_photo", None) is not None, "image preview dialog"
        _pv_att.destroy()
        _pv_att2 = _att_ui.open_attachment_preview(root, _auid_file)
        root.update()
        assert _pv_att2 is not None and _pv_att2._att["uid"] == _auid_file, "file preview dialog"
        _pv_att2.destroy()
        root.update()
        _pkg_att = db.export_template_package(_att_tpl["id"], include_records=True)
        assert len(_pkg_att.get("attachments") or []) == 2, "package includes attachments"
        _pstats_att = db.import_template_package(_pkg_att)
        assert _pstats_att["records_imported"] == 1 and _pstats_att["attachments_imported"] == 2, "package imports attachments"
        cleanup_template_ids.append(_pstats_att["template_id"])
        _imp_rec_att = db.query_records(_pstats_att["template_id"])["items"][0]
        _imp_uid_att = _imp_rec_att["data"]["f_att_img"][0]
        assert _imp_uid_att != _auid_img and db.get_attachment(_imp_uid_att) is not None, "package attachment remap"
        _tr_name_att = "自检附件转移模板_%d" % int(time.time() * 1000)
        _tr_block_att = _json.loads(_json.dumps(_pkg_att["template"], ensure_ascii=False))
        _tr_block_att["name"] = _tr_name_att
        _tr_stats_att = db.import_transfer({"format": "inspection-transfer", "version": 2, "settings": {},
                                            "templates": [_tr_block_att], "attachments": _pkg_att["attachments"]}, "merge")
        assert _tr_stats_att["records_imported"] == 1 and _tr_stats_att["attachments_imported"] == 2, "transfer attachments"
        for _t_att in db.list_templates():
            if _t_att["name"] == _tr_name_att:
                cleanup_template_ids.append(_t_att["id"])
        _arc_fields_att = [{"id": "f_aa_img", "label": "归档图", "type": "image", "show_in_list": True}]
        _arc_tpl_att = db.create_template("自检附件归档_%d" % int(time.time() * 1000), "", _arc_fields_att)
        _arc_att = db.add_attachment("image", "归档照片.png", _png_att)
        att_uids_cleanup.append(_arc_att["uid"])
        db.create_record(_arc_tpl_att["id"], {"f_aa_img": [_arc_att["uid"]]})
        _arc_res_att = db.delete_template(_arc_tpl_att["id"], archive=True)
        _aid_att = _arc_res_att.get("archive_id")
        assert _aid_att and db.get_attachment(_arc_att["uid"]) is not None, "archive keeps attachment"
        archive_ids_cleanup.append(_aid_att)
        _arows_att = db.list_archive_records(_aid_att)
        assert _arows_att and "归档照片.png" in db.attachment_display(_arc_fields_att[0], _arows_att[0]["data"]["f_aa_img"]), "archive attachment display"
        db.delete_archive_template(_aid_att)
        archive_ids_cleanup.remove(_aid_att)
        assert db.get_attachment(_arc_att["uid"]) is None, "archive delete cleans attachment"
        _edlg_att = _RFD(app, _att_tpl, mode="edit", record=db.get_record(_arec["id"]))
        root.update()
        _edlg_att.widgets["f_att_img"].remove(_auid_img)
        assert _edlg_att.save(False) is True, "attachment edit save"
        root.update()
        _after_att = db.get_record(_arec["id"])
        assert _after_att["data"]["f_att_img"] == [] and _after_att["data"]["f_att_file"] == [_auid_file], "attachment edit data"
        assert db.get_attachment(_auid_img) is None and db.get_attachment(_auid_file) is not None, "attachment edit cleanup"
        _cdlg_att = _RFD(app, _att_tpl, mode="new")
        root.update()
        _cdlg_att.widgets["f_att_img"].add_files([_img_path])
        _cuid_att = _cdlg_att.widgets["f_att_img"].get()[0]
        att_uids_cleanup.append(_cuid_att)
        _cdlg_att._close()
        root.update()
        assert db.get_attachment(_cuid_att) is None, "cancel cleans unsaved attachment"
        result["checks"].append("image_file_attachments")


        # 12h2) v1.8.1：原生文件拖拽、剪贴板粘贴与自定义命名
        import ctypes as _ctypes_att
        import windnd as _windnd
        import PIL.ImageGrab as _PILGrab
        assert _windnd.IS_WINDOWS and callable(_PILGrab.grabclipboard), "windnd / ImageGrab available"
        _ren_meta = db.rename_attachment(_file_meta["uid"], "自检改名附件")
        assert _ren_meta["filename"] == "自检改名附件.pdf", "rename keeps extension"
        _ren_meta2 = db.rename_attachment(_file_meta["uid"], "最终版通知.pdf")
        assert _ren_meta2["filename"] == "最终版通知.pdf", "rename custom extension"
        _ren_empty = False
        try:
            db.rename_attachment(_file_meta["uid"], "   ")
        except ValueError:
            _ren_empty = True
        assert _ren_empty, "rename rejects empty"
        assert "最终版通知.pdf" in db.attachment_display({"type": "file"}, [_file_meta["uid"]]), "rename display"
        root.update()
        _dnd_dlg = _RFD(app, _att_tpl, mode="new")
        root.update()
        assert _dnd_dlg._drop_token, "drop target registered"
        _orig_cb = _att_ui._clipboard_items
        try:
            _att_ui._clipboard_items = lambda: _PILImage.new("RGB", (320, 240), (20, 80, 200))
            _dnd_dlg._active_att_picker = _dnd_dlg.widgets["f_att_img"]
            assert _dnd_dlg._on_paste() == "break", "ctrl+v pasted image"
            assert len(_dnd_dlg.widgets["f_att_img"].get()) == 1, "pasted image added"
            _paste_uid = _dnd_dlg.widgets["f_att_img"].get()[0]
            _paste_meta = db.get_attachment_meta(_paste_uid)
            assert _paste_meta["filename"].startswith("粘贴图片_") and _paste_meta["mime"] == "image/jpeg", "pasted image name/format"
            _att_ui._clipboard_items = lambda: [_file_path]
            _dnd_dlg._active_att_picker = _dnd_dlg.widgets["f_att_file"]
            assert _dnd_dlg._on_paste() == "break", "ctrl+v pasted file"
            assert len(_dnd_dlg.widgets["f_att_file"].get()) == 1, "pasted file added"
            _att_ui._clipboard_items = lambda: None
            assert _dnd_dlg._on_paste() is None, "text clipboard falls through"
            assert _dnd_dlg.widgets["f_att_file"].paste_clipboard() is False, "empty clipboard returns False"
        finally:
            _att_ui._clipboard_items = _orig_cb
        _rn_meta = _dnd_dlg.widgets["f_att_img"].apply_rename(_paste_uid, "东门现场照片")
        assert _rn_meta["filename"] == "东门现场照片.png", "picker rename"
        _rn_win = _dnd_dlg.widgets["f_att_img"].rename(_paste_uid)
        root.update()
        assert _rn_win is not None and _rn_win.winfo_exists(), "rename dialog opens"
        _rn_win.destroy()
        root.update()
        # 直接投递路径（无效屏幕坐标时落到当前活动字段）与模拟 WM_DROPFILES
        _dnd_dlg._active_att_picker = _dnd_dlg.widgets["f_att_img"]
        _dnd_dlg._on_files_dropped([_img_path], -99999, -99999)
        assert len(_dnd_dlg.widgets["f_att_img"].get()) == 2, "drop path fallback to active picker"
        _total_before_drop = sum(len(w.get()) for w in (_dnd_dlg.widgets["f_att_img"], _dnd_dlg.widgets["f_att_file"]))
        assert _windnd.send_test_drop(_dnd_dlg.win, [_img_path]), "send WM_DROPFILES"
        root.update()
        root.update_idletasks()
        root.update()
        _total_after_drop = sum(len(w.get()) for w in (_dnd_dlg.widgets["f_att_img"], _dnd_dlg.widgets["f_att_file"]))
        assert _total_after_drop == _total_before_drop + 1, "WM_DROPFILES added file"
        _touched_dnd = []
        for _w in (_dnd_dlg.widgets["f_att_img"], _dnd_dlg.widgets["f_att_file"]):
            _touched_dnd.extend(_w.get())
        att_uids_cleanup.extend(_touched_dnd)
        _dnd_dlg._close()
        root.update()
        for _u in _touched_dnd:
            assert db.get_attachment(_u) is None, "dnd cancel cleans attachment"
        result["checks"].append("attachment_dnd_paste_rename")


        # 12h2b) v2.1.0：附件目录存储与后台自定义命名规则
        import sqlite3 as _ad_sqlite3
        _orig_att_tpl_now = db.get_meta("attachment_name_template")
        _ad_suf = str(int(time.time() * 1000))[-7:]
        try:
            db.delete_meta("attachment_name_template")
            assert db.get_attachment_name_template() == "{表单名称}-{单位名称}-{字段名称}", "default attachment template"
            _ad_tpl = db.create_template("自检附件命名表单_%s" % _ad_suf, "", [
                {"id": "f_ad_unit", "label": "受检单位", "type": "unit"},
                {"id": "f_ad_img", "label": "现场照片", "type": "image"},
                {"id": "f_ad_file", "label": "整改资料", "type": "file"},
            ])
            cleanup_template_ids.append(_ad_tpl["id"])
            _ad_dir = db.attachments_dir()
            _ad_ctx = {"template_name": _ad_tpl["name"], "unit_name": "东门/超市", "field_label": "现场照片", "seq": 1}
            _ad_img = db.add_attachment("image", "IMG_9001.png", _png_att, context=_ad_ctx, seq=1)
            att_uids_cleanup.append(_ad_img["uid"])
            assert _ad_img["path"] == "自检附件命名表单_%s-东门_超市-现场照片.jpg" % _ad_suf, "attachment dir default name: %s" % _ad_img["path"]
            assert os.path.isfile(os.path.join(_ad_dir, _ad_img["path"])), "attachment file written to dir"
            with db.connect() as _adc:
                _adrow = _adc.execute("SELECT path, length(data) AS n FROM attachments WHERE uid=?", (_ad_img["uid"],)).fetchone()
            assert _adrow["path"] == _ad_img["path"] and int(_adrow["n"] or 0) == 0, "attachment blob cleared"
            assert db.get_attachment(_ad_img["uid"])["data"][:2] == b"\xff\xd8", "attachment read from dir"
            _ad_img2 = db.add_attachment("image", "IMG_9002.png", _png_att, context=_ad_ctx, seq=2)
            att_uids_cleanup.append(_ad_img2["uid"])
            assert _ad_img2["path"].endswith("-2.jpg") and os.path.isfile(os.path.join(_ad_dir, _ad_img2["path"])), "attachment duplicate suffix"
            _ad_file = db.add_attachment("file", "通知.pdf", b"%PDF-1.4 dir", "application/pdf",
                                         context={"template_name": _ad_tpl["name"], "unit_name": "东门/超市", "field_label": "整改资料"}, seq=1)
            att_uids_cleanup.append(_ad_file["uid"])
            assert _ad_file["path"] == "自检附件命名表单_%s-东门_超市-整改资料.pdf" % _ad_suf, "attachment file ext kept"
            _ad_none = db.add_attachment("file", "无上下文.txt", b"plain")
            att_uids_cleanup.append(_ad_none["uid"])
            assert _ad_none["path"] == "无上下文.txt", "attachment no context fallback"
            for _bad_tpl in ("", "{不存在}", "{表单名称", "a{b}c"):
                _bad_ok = False
                try:
                    db.set_attachment_name_template(_bad_tpl)
                except ValueError:
                    _bad_ok = True
                assert _bad_ok, "invalid attachment template rejected: %r" % _bad_tpl
            assert db.set_attachment_name_template("{表单名称}_{单位名称}_{原文件名}_{序号}") == "{表单名称}_{单位名称}_{原文件名}_{序号}", "save attachment template"
            _ad_rec = db.create_record(_ad_tpl["id"], {"f_ad_unit": {"name": "东门/超市"}, "f_ad_img": [_ad_img["uid"], _ad_img2["uid"]], "f_ad_file": [_ad_file["uid"]]})
            created_ids.append(_ad_rec["id"])
            _ad_stats = db.reorganize_attachment_files()
            assert _ad_stats["failed"] == 0 and _ad_stats["renamed"] >= 3, "reorganize attachments: %r" % (_ad_stats,)
            _ad_img_after = db.get_attachment_meta(_ad_img["uid"])
            assert _ad_img_after["path"] == "自检附件命名表单_%s_东门_超市_IMG_9001_1.jpg" % _ad_suf, "reorganize new name: %s" % _ad_img_after["path"]
            assert _ad_img_after["filename"] == "IMG_9001.png", "reorganize keeps display name"
            assert not os.path.exists(os.path.join(_ad_dir, _ad_img["path"])), "reorganize removes old file"
            assert os.path.isfile(os.path.join(_ad_dir, _ad_img_after["path"])), "reorganize writes new file"
            assert db.get_attachment(_ad_img["uid"])["data"][:2] == b"\xff\xd8", "reorganize keeps content"
            _ad_legacy_uid = "a" + "fedcba9876543210fedcba9876543210"
            with db.connect() as _adc:
                _adc.execute("INSERT INTO attachments(uid, kind, filename, mime, size, orig_size, width, height, sha256, data, thumb, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (_ad_legacy_uid, "file", "旧版附件.pdf", "application/pdf", 11, 11, 0, 0, "0" * 64, _ad_sqlite3.Binary(b"%PDF-legacy"), None, "2026-01-02 03:04:05"))
            att_uids_cleanup.append(_ad_legacy_uid)
            with db.connect() as _adc:
                _ad_moved = db._migrate_attachments_to_dir(_adc)
            assert _ad_moved >= 1, "legacy attachment migrated"
            _ad_leg = db.get_attachment(_ad_legacy_uid)
            assert _ad_leg["path"] and os.path.isfile(os.path.join(_ad_dir, _ad_leg["path"])) and _ad_leg["data"] == b"%PDF-legacy", "legacy attachment file content"
            app.show_page("settings", _force=True)
            root.update()
            _sp_ad = app.current_obj
            assert getattr(_sp_ad, "att_tpl_var", None) is not None and hasattr(_sp_ad, "reorganize_attachments"), "settings attachment ui"
            _sp_ad.att_tpl_var.set("{表单名称}-{字段名称}")
            assert _sp_ad.save_attachment_template() == "{表单名称}-{字段名称}", "settings save attachment template"
            assert db.get_attachment_name_template() == "{表单名称}-{字段名称}", "settings template persisted"
            assert _sp_ad.reset_attachment_template() == db.DEFAULT_ATTACHMENT_NAME_TEMPLATE, "settings reset attachment template"
            _orig_ac_ad = T.ask_confirm
            try:
                T.ask_confirm = lambda *a, **k: True
                _ad_reorg2 = _sp_ad.reorganize_attachments()
            finally:
                T.ask_confirm = _orig_ac_ad
            assert _ad_reorg2 is not None and _ad_reorg2["failed"] == 0, "settings reorganize attachments"
            _ad_del_uid = _ad_none["uid"]
            _ad_del_path = db.get_attachment_meta(_ad_del_uid)["path"]
            db.delete_attachments_if_unreferenced([_ad_del_uid])
            assert db.get_attachment(_ad_del_uid) is None and not os.path.exists(os.path.join(_ad_dir, _ad_del_path)), "attachment delete removes file"
            _ad_bk = os.path.join(_tempfile.gettempdir(), "inspection_selftest_attdir_%s.db" % _ad_suf)
            db.backup_database_file(_ad_bk)
            cleanup_files.append(_ad_bk)
            _ad_cn = _ad_sqlite3.connect(_ad_bk)
            try:
                _ad_bk_rows = _ad_cn.execute("SELECT uid, path, length(data) FROM attachments WHERE uid=?", (_ad_img["uid"],)).fetchall()
            finally:
                _ad_cn.close()
            assert _ad_bk_rows and _ad_bk_rows[0][1] == "" and int(_ad_bk_rows[0][2] or 0) > 0, "db backup embeds attachment files"
        finally:
            try:
                if _orig_att_tpl_now is None:
                    db.delete_meta("attachment_name_template")
                else:
                    db.set_meta("attachment_name_template", _orig_att_tpl_now)
            except Exception:
                pass
        result["checks"].append("attachment_directory_naming")


        # 12h3) v1.9.0：单位信息字段（四子项联动、自动收录、单位合并、Excel / JSON / 手机端）
        import unit_field as _unit_field_mod
        _usuf = str(int(time.time() * 1000))[-7:]
        _u_tpl = db.create_template("自检单位信息表单_%s" % _usuf, "", [
            {"id": "f_utitle", "label": "标题", "type": "text", "required": True, "show_in_list": True},
            {"id": "f_uinfo", "label": "被检查单位", "type": "unit", "required": True, "show_in_list": True},
            {"id": "f_uplace", "label": "检查地点/单位", "type": "text"},
            {"id": "f_usel", "label": "责任单位", "type": "select", "source": "units"},
            {"id": "f_umulti", "label": "涉及单位", "type": "multiselect", "source": "units"},
        ])
        cleanup_template_ids.append(_u_tpl["id"])
        assert T.type_label("unit") == "单位信息" and "unit" in page_design.TYPE_VALUES, "unit type label"
        _tf_unit = {"id": "f_tu", "label": "单位", "type": "text", "options": ["a"], "default": "a", "source": "options", "remind": False}
        page_design.DesignPage._change_type(None, _tf_unit, "unit")
        assert _tf_unit["type"] == "unit" and _tf_unit["default"] == "" and _tf_unit["options"] == [], "design type unit"
        _u_req_err = False
        try:
            db.clean_record_data(_u_tpl, {"f_utitle": "x", "f_uinfo": {"name": ""}})
        except ValueError:
            _u_req_err = True
        assert _u_req_err, "unit required validation"
        _uname_a = "自检单位甲_%s" % _usuf
        _uname_b = "自检单位乙_%s" % _usuf
        _uname_c = "自检单位丙_%s" % _usuf
        _uname_new = "自检新单位_%s" % _usuf
        _urec1 = db.create_record(_u_tpl["id"], {"f_utitle": "单位记录1", "f_uinfo": {"name": _uname_a, "address": "甲地址", "contact": "甲联系人", "phone": "111"}})
        created_ids.append(_urec1["id"])
        _ua = db.unit_by_name(_uname_a)
        assert _ua and _ua["address"] == "甲地址" and _ua["contact"] == "甲联系人" and _ua["phone"] == "111", "unit info auto create"
        unit_ids_cleanup.append(_ua["id"])
        db.update_unit(_ua["id"], _uname_a, contact="甲联系人", phone="999", address="甲地址", note="")
        db.update_record(_urec1["id"], {"f_utitle": "单位记录1改", "f_uinfo": {"name": _uname_a, "address": "甲地址", "contact": "甲联系人", "phone": "111"}})
        assert db.unit_by_name(_uname_a)["phone"] == "999", "unit info not overwritten by stale record"
        _ub = db.create_unit(_uname_b, contact="乙联系人", note="")
        unit_ids_cleanup.append(_ub["id"])
        _urec2 = db.create_record(_u_tpl["id"], {"f_utitle": "单位记录2", "f_uinfo": {"name": _uname_b, "address": "乙地址", "contact": "", "phone": "222"}})
        created_ids.append(_urec2["id"])
        _ub2 = db.unit_by_name(_uname_b)
        assert _ub2["address"] == "乙地址" and _ub2["contact"] == "乙联系人" and _ub2["phone"] == "222", "unit info fills empty fields"
        _uc = db.create_unit(_uname_c, phone="333", address="丙地址", note="丙备注")
        unit_ids_cleanup.append(_uc["id"])
        _urec3 = db.create_record(_u_tpl["id"], {"f_utitle": "单位记录3", "f_uinfo": {"name": _uname_b, "address": "", "contact": "", "phone": ""},
                                                  "f_uplace": _uname_b, "f_usel": _uname_b, "f_umulti": [_uname_b, _uname_a]})
        created_ids.append(_urec3["id"])
        _urec4 = db.create_record(_u_tpl["id"], {"f_utitle": "单位记录4", "f_uinfo": {"name": _uname_c, "address": "自定义地址", "contact": "", "phone": ""},
                                                  "f_uplace": _uname_c, "f_usel": _uname_c, "f_umulti": [_uname_c]})
        created_ids.append(_urec4["id"])
        _umres = db.merge_units(_ua["id"], [_ub["id"], _uc["id"]])
        assert _umres["merged"] == 2 and _umres["records_updated"] == 3, "merge units stats"
        _utgt = db.get_unit(_ua["id"])
        assert _utgt["phone"] == "999" and _utgt["address"] == "甲地址" and _utgt["contact"] == "甲联系人", "merge target keeps own info"
        assert db.unit_by_name(_uname_b) is None and db.unit_by_name(_uname_c) is None, "merge removes source units"
        _ur3 = db.get_record(_urec3["id"])
        _ur4 = db.get_record(_urec4["id"])
        assert _ur3["data"]["f_uinfo"]["name"] == _uname_a and _ur3["data"]["f_uinfo"]["phone"] == "999" and _ur3["data"]["f_uinfo"]["address"] == "甲地址", "merge updates unit field"
        assert _ur3["data"]["f_uplace"] == _uname_a and _ur3["data"]["f_usel"] == _uname_a and _ur3["data"]["f_umulti"] == [_uname_a], "merge updates unit refs"
        assert _ur4["data"]["f_uinfo"]["name"] == _uname_a and _ur4["data"]["f_uinfo"]["address"] == "自定义地址" and _ur4["data"]["f_uinfo"]["phone"] == "999", "merge fills empty unit fields"
        _ulogs = [x for x in db.list_logs(q=str(_urec3["id"]), page=1, page_size=50)["items"] if int(x["record_id"]) == int(_urec3["id"])]
        assert any("单位库合并" in (x.get("detail") or "") for x in _ulogs), "merge log"
        _udisp = db.format_unit_value(_ur3["data"]["f_uinfo"])
        assert _uname_a in _udisp and "地址：甲地址" in _udisp and "电话：999" in _udisp, "unit display"
        assert _uname_a in db.summarize(_u_tpl["fields"], _ur3["data"]), "unit summary"
        _uxls = excel_io.export_template_xlsx(_u_tpl, [_ur3])
        _uwb = load_workbook(io.BytesIO(_uxls))
        _uws = _uwb.active
        _uheads = [c.value for c in _uws[1]]
        _urow = [c.value for c in _uws[2]]
        assert _uname_a in str(_urow[_uheads.index("被检查单位")]) and "甲地址" in str(_urow[_uheads.index("被检查单位")]), "excel unit display"
        _ucsv = ("记录ID,标题,被检查单位,检查地点/单位,责任单位,涉及单位\n%d,导入改,%s,,,\n" % (_urec3["id"], _uname_a)).encode("utf-8-sig")
        _uparsed = excel_io.parse_table("unit.csv", _ucsv)
        _umap = {}
        for _i, _h in enumerate(_uparsed["headers"]):
            if _h == "记录ID":
                _umap[str(_i)] = "__id__"
            elif _h == "标题":
                _umap[str(_i)] = "f_utitle"
            elif _h == "被检查单位":
                _umap[str(_i)] = "f_uinfo"
            elif _h == "检查地点/单位":
                _umap[str(_i)] = "f_uplace"
            elif _h == "责任单位":
                _umap[str(_i)] = "f_usel"
            elif _h == "涉及单位":
                _umap[str(_i)] = "f_umulti"
        _uimp = excel_io.import_rows(_u_tpl, _uparsed, _umap)
        assert _uimp["updates"] and _uimp["updates"][0]["data"]["f_uinfo"]["phone"] == "999" and _uimp["updates"][0]["data"]["f_uinfo"]["address"] == "甲地址", "excel import unit autofill"
        _ujt = _jt_att.parse_template_json({"name": "自检单位模板", "fields": [{"label": "单位", "type": "单位信息"}], "records": [{"单位": {"单位名称": _uname_a, "地址": "甲地址"}}]})
        assert _ujt["fields"][0]["type"] == "unit" and _ujt["records"] and _ujt["records"][0][_ujt["fields"][0]["id"]]["name"] == _uname_a, "json template unit"
        root.update()
        _udlg = _RFD(app, _u_tpl, mode="new")
        root.update()
        _uw = _udlg.widgets["f_uinfo"]
        assert isinstance(_uw, _unit_field_mod.UnitInfoControl), "unit info control"
        _uw.var_name.set(_uname_a)
        assert _uw.get()["address"] == "甲地址" and _uw.get()["contact"] == "甲联系人" and _uw.get()["phone"] == "999", "unit control autofill"
        _uw.var_name.set(_uname_new)
        assert _uw.get()["address"] == "" and _uw.get()["contact"] == "" and _uw.get()["phone"] == "", "unit control clears untouched autofill"
        _uw.var_address.set("新地址")
        _uw.var_contact.set("新联系人")
        _uw.var_phone.set("新电话")
        _uw.var_name.set(_uname_new + "二")
        assert _uw.get()["phone"] == "新电话" and _uw.get()["address"] == "新地址", "unit control keeps manual edits"
        _udlg.set_value("f_uinfo", {"name": "", "address": "", "contact": "", "phone": ""})
        assert "f_uinfo" in _udlg._validate(_udlg._collect()), "unit control required validation"
        _udlg.set_value("f_utitle", "自检单位控件记录")
        _udlg.set_value("f_uinfo", {"name": _uname_new, "address": "新地址", "contact": "新联系人", "phone": "新电话"})
        assert _udlg.save(False) is True, "unit control save"
        root.update()
        _unew_rec = db.query_records(_u_tpl["id"], q="自检单位控件记录")["items"][0]
        created_ids.append(_unew_rec["id"])
        _unew_u = db.unit_by_name(_uname_new)
        assert _unew_u and _unew_u["address"] == "新地址" and _unew_u["contact"] == "新联系人" and _unew_u["phone"] == "新电话", "unit control auto create"
        unit_ids_cleanup.append(_unew_u["id"])
        _um_a = db.create_unit("自检合并界面A_%s" % _usuf, contact="A联系人")
        _um_b = db.create_unit("自检合并界面B_%s" % _usuf, phone="B电话")
        unit_ids_cleanup.extend([_um_a["id"], _um_b["id"]])
        app.show_page("units", _force=True)
        root.update()
        _upg = app.current_obj
        assert getattr(_upg, "btn_merge", None) is not None, "units merge button"
        _upg.tree.selection_set(str(_um_a["id"]), str(_um_b["id"]))
        _upg._update_actions()
        _umdlg = _upg.on_merge()
        root.update()
        assert _umdlg is not None, "merge dialog opens"
        _umdlg.target_var.set(str(_um_a["id"]))
        _umres2 = _umdlg.merge()
        root.update()
        assert _umres2 and _umres2["merged"] == 1 and db.unit_by_name("自检合并界面B_%s" % _usuf) is None, "merge dialog merges"
        assert db.unit_by_name("自检合并界面A_%s" % _usuf)["phone"] == "B电话", "merge dialog fills info"
        import lan_server as _ls_unit
        _uhtml = _ls_unit._form_body(_u_tpl["id"], {"id": 1, "username": "自检"})
        assert "f_uinfo__name" in _uhtml and "f_uinfo__address" in _uhtml and "f_uinfo__contact" in _uhtml and "f_uinfo__phone" in _uhtml and "syncUnitFields" in _uhtml and "data-address=" in _uhtml, "lan unit info html"
        _udata_lan = _ls_unit._record_data_from_form(_u_tpl, {"f_utitle": ["手机单位"], "f_uinfo__name": [_uname_a], "f_uinfo__address": ["手机地址"], "f_uinfo__contact": ["手机联系人"], "f_uinfo__phone": ["手机电话"]})
        assert _udata_lan["f_uinfo"] == {"name": _uname_a, "address": "手机地址", "contact": "手机联系人", "phone": "手机电话"}, "lan unit info collect"
        result["checks"].append("unit_info_field")


        # 12h4) v1.9.1：单位信息子项处理方式（入单位库不入记录表 / 仅显示 / 都不入）
        _msuf = str(int(time.time() * 1000))[-7:]
        _m_unit_name = "自检模式单位_%s" % _msuf
        _m_unit_new = "自检模式新单位_%s" % _msuf
        _m_tpl = db.create_template("自检单位模式表单_%s" % _msuf, "", [
            {"id": "f_mtitle", "label": "标题", "type": "text", "required": True, "show_in_list": True},
            {"id": "f_munit", "label": "单位", "type": "unit", "required": True, "show_in_list": True,
             "unit_modes": {"address": "library_only", "contact": "display_only", "phone": "none"}},
        ])
        cleanup_template_ids.append(_m_tpl["id"])
        assert db.unit_modes(_m_tpl["fields"][1]) == {"address": "library_only", "contact": "display_only", "phone": "none"}, "unit modes normalized"
        _m_base = db.create_unit(_m_unit_name, contact="库联系人", phone="库电话", address="库地址")
        unit_ids_cleanup.append(_m_base["id"])
        _m_rec = db.create_record(_m_tpl["id"], {"f_mtitle": "模式记录", "f_munit": {"name": _m_unit_name, "address": "记录地址", "contact": "记录联系人", "phone": "记录电话"}})
        created_ids.append(_m_rec["id"])
        assert _m_rec["data"]["f_munit"] == {"name": _m_unit_name, "address": "记录地址", "contact": "", "phone": ""}, "unit modes storage"
        _m_rec2 = db.create_record(_m_tpl["id"], {"f_mtitle": "模式新单位", "f_munit": {"name": _m_unit_new, "address": "新地址", "contact": "新联系人", "phone": "新电话"}})
        created_ids.append(_m_rec2["id"])
        _m_newu = db.unit_by_name(_m_unit_new)
        assert _m_newu and _m_newu["address"] == "新地址" and _m_newu["contact"] == "" and _m_newu["phone"] == "", "unit modes library sync"
        unit_ids_cleanup.append(_m_newu["id"])
        _m_fld = _m_tpl["fields"][1]
        assert db.format_unit_value(_m_rec["data"]["f_munit"], field=_m_fld) == _m_unit_name, "unit modes display"
        assert T.plain_value(_m_fld, _m_rec["data"]["f_munit"]) == _m_unit_name, "unit modes plain_value"
        assert _ls_unit._plain_value(_m_fld, _m_rec["data"]["f_munit"]) == _m_unit_name, "unit modes lan display"
        _m_xls = excel_io.export_template_xlsx(_m_tpl, [_m_rec])
        _m_wb = load_workbook(io.BytesIO(_m_xls))
        _m_ws = _m_wb.active
        _m_heads = [c.value for c in _m_ws[1]]
        _m_row = [c.value for c in _m_ws[2]]
        assert _m_row[_m_heads.index("单位")] == _m_unit_name, "unit modes excel display"
        _m_html = _ls_unit._form_body(_m_tpl["id"], {"id": 1, "username": "自检"})
        assert "f_munit__name" in _m_html and "f_munit__address" in _m_html and "f_munit__contact" in _m_html and "f_munit__phone" not in _m_html, "unit modes mobile form"
        root.update()
        _m_dlg = _RFD(app, _m_tpl, mode="new")
        root.update()
        _m_w = _m_dlg.widgets["f_munit"]
        assert sorted(_m_w.entries.keys()) == ["address", "contact", "name"], "unit modes desktop entries"
        _m_w.var_name.set(_m_unit_name)
        assert _m_w.get()["address"] == "库地址" and _m_w.get()["contact"] == "库联系人" and _m_w.get()["phone"] == "", "unit modes desktop autofill"
        _m_dlg.set_value("f_mtitle", "控件模式记录")
        assert _m_dlg.save(False) is True, "unit modes desktop save"
        root.update()
        _m_ctrl_rec = db.query_records(_m_tpl["id"], q="控件模式记录")["items"][0]
        created_ids.append(_m_ctrl_rec["id"])
        # 设计页子项设置保存
        app.show_page("design", template_id=_m_tpl["id"], _force=True)
        root.update()
        _m_dp = app.current_obj
        _m_dp.select_field("f_munit")
        root.update()
        assert "unit_mode_vars" in _m_dp.form and set(_m_dp.form["unit_mode_vars"].keys()) == {"address", "contact", "phone"}, "design unit mode vars"
        _m_dp.form["unit_mode_vars"]["address"].set(db.UNIT_MODE_LABEL_MAP["both"])
        _m_dp._on_unit_mode("address", _m_dp.form["unit_mode_vars"]["address"])
        assert _m_dp.save_template(), "design save unit modes"
        _m_tpl_after = db.get_template(_m_tpl["id"])
        assert db.unit_modes(_m_tpl_after["fields"][1]) == {"address": "both", "contact": "display_only", "phone": "none"}, "design unit modes persisted"
        result["checks"].append("unit_field_modes")


        # 12h5) v2.0：备份 / 数据包包含归档与附件，SQLite 在线备份
        import sqlite3 as _sqlite3
        _ba_name = "自检归档备份模板_%s" % _usuf
        _ba_tpl = db.create_template(_ba_name, "", [
            {"id": "f_ba_img", "label": "照片", "type": "image"},
            {"id": "f_ba_t", "label": "标题", "type": "text"},
        ])
        _ba_att = db.add_attachment("image", "归档备份照片.png", _png_att)
        att_uids_cleanup.append(_ba_att["uid"])
        _ba_rec = db.create_record(_ba_tpl["id"], {"f_ba_t": "归档备份记录", "f_ba_img": [_ba_att["uid"]]})
        created_ids.append(_ba_rec["id"])
        _ba_del = db.delete_template(_ba_tpl["id"], archive=True)
        _ba_aid = _ba_del.get("archive_id")
        assert _ba_aid, "archive created for backup"
        archive_ids_cleanup.append(_ba_aid)
        _ba_bk = db.export_backup()
        assert _ba_bk.get("version") == 3 and any(a.get("name") == _ba_name for a in _ba_bk.get("archives") or []), "backup includes archives"
        assert any(a.get("uid") == _ba_att["uid"] for a in _ba_bk.get("attachments") or []), "backup includes archive attachment"
        _ba_tr = db.export_transfer()
        assert any(a.get("name") == _ba_name for a in _ba_tr.get("archives") or []), "transfer includes archives"
        _ba_stats = db.import_backup(_ba_bk, "merge")
        assert _ba_stats.get("archives_imported", 0) >= 1 and _ba_stats.get("archive_records_imported", 0) >= 1, "backup restore archives"
        _ba_arcs = [a for a in db.list_archive_templates() if a.get("name") == _ba_name]
        assert len(_ba_arcs) >= 2, "restored archive exists"
        for _a in _ba_arcs:
            if int(_a["id"]) != int(_ba_aid):
                archive_ids_cleanup.append(_a["id"])
        _ba_new_arc = next(a for a in _ba_arcs if int(a["id"]) != int(_ba_aid))
        _ba_rows = db.list_archive_records(_ba_new_arc["id"])
        _ba_new_uid = _ba_rows[0]["data"]["f_ba_img"][0]
        assert _ba_new_uid != _ba_att["uid"] and db.get_attachment(_ba_new_uid) is not None, "restored archive attachment remapped"
        _ba_manual = os.path.join(_tempfile.gettempdir(), "inspection_selftest_backup_%s.db" % _usuf)
        db.backup_database_file(_ba_manual)
        cleanup_files.append(_ba_manual)
        _ba_conn = _sqlite3.connect(_ba_manual)
        try:
            _ba_tables = set(r[0] for r in _ba_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())
        finally:
            _ba_conn.close()
        assert {"templates", "records", "attachments", "archive_templates"} <= _ba_tables, "sqlite online backup valid"
        result["checks"].append("backup_archives")


        # 12i) v1.8.0：手机端图片 / 附件 multipart 上传、显示、权限隔离与删除清理
        _au3 = db.create_lan_user("自检附件用户1", "pass1234", "附件用户1")
        _au4 = db.create_lan_user("自检附件用户2", "pass5678", "附件用户2")
        lan_user_ids_cleanup.extend([_au3["id"], _au4["id"]])
        _al_tpl = db.create_template("自检手机附件表单_%d" % int(time.time() * 1000), "", [
            {"id": "f_al_t", "label": "标题", "type": "text", "required": True, "show_in_list": True},
            {"id": "f_al_img", "label": "现场照片", "type": "image", "show_in_list": True},
            {"id": "f_al_file", "label": "附件", "type": "file"},
        ])
        cleanup_template_ids.append(_al_tpl["id"])
        _al_png_io = io.BytesIO()
        _PILImage.new("RGB", (900, 600), (20, 110, 200)).save(_al_png_io, format="PNG")
        _al_png = _al_png_io.getvalue()
        _al_pdf = b"%PDF-1.4 selftest-lan"
        _alsrv = _ls.LanServer(host="127.0.0.1", port=0)
        _alsrv.start()
        try:
            def _al_req(method, path, raw_body=None, ctype=None, cookie=None):
                conn = _hc.HTTPConnection("127.0.0.1", _alsrv.port, timeout=10)
                headers = {}
                if cookie:
                    headers["Cookie"] = cookie
                if ctype:
                    headers["Content-Type"] = ctype
                conn.request(method, path, body=raw_body, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
                hs = dict(resp.getheaders())
                st = resp.status
                conn.close()
                return st, hs, data

            def _al_url(d):
                return _up.urlencode(d, doseq=True).encode("utf-8"), "application/x-www-form-urlencoded"

            def _al_mp(fields, files):
                boundary = "----selftest180"
                parts = []
                for k, vs in fields.items():
                    if not isinstance(vs, list):
                        vs = [vs]
                    for v in vs:
                        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode("utf-8"))
                for k, items in files.items():
                    for fn, data, ct in items:
                        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n" % (boundary, k, fn, ct)).encode("utf-8") + data + b"\r\n")
                parts.append(("--%s--\r\n" % boundary).encode("utf-8"))
                return b"".join(parts), "multipart/form-data; boundary=" + boundary

            _b, _ct = _al_url({"username": "自检附件用户1", "password": "pass1234"})
            _st, _hs, _bd = _al_req("POST", "/login", _b, _ct)
            _ck1 = (_hs.get("Set-Cookie") or "").split(";")[0]
            assert _st == 303 and _ck1.startswith("lan_auth="), "lan att login1"
            _b, _ct = _al_url({"username": "自检附件用户2", "password": "pass5678"})
            _st, _hs, _bd = _al_req("POST", "/login", _b, _ct)
            _ck2 = (_hs.get("Set-Cookie") or "").split(";")[0]
            assert _st == 303 and _ck2.startswith("lan_auth="), "lan att login2"
            _st, _hs, _bd = _al_req("GET", "/t/%d/new" % _al_tpl["id"], cookie=_ck1)
            _html = _bd.decode("utf-8", "replace")
            assert _st == 200 and "multipart/form-data" in _html and "type='file'" in _html and "accept='image/*'" in _html, "lan att form"
            _b, _ct = _al_mp({"f_al_t": "手机附件自检"}, {
                "f_al_img": [("手机照片.png", _al_png, "image/png")],
                "f_al_file": [("手机附件.pdf", _al_pdf, "application/pdf")]})
            _st, _hs, _bd = _al_req("POST", "/t/%d/new" % _al_tpl["id"], _b, _ct, _ck1)
            assert _st == 303 and "/r/" in (_hs.get("Location") or ""), "lan att submit"
            _aitems = db.query_records(_al_tpl["id"], owner_user_id=_au3["id"])["items"]
            assert len(_aitems) == 1, "lan att saved"
            _ar = _aitems[0]
            _ar_id = _ar["id"]
            created_ids.append(_ar_id)
            _al_uid_img = _ar["data"]["f_al_img"][0]
            _al_uid_file = _ar["data"]["f_al_file"][0]
            att_uids_cleanup.extend([_al_uid_img, _al_uid_file])
            _st, _hs, _bd = _al_req("GET", "/t/%d/r/%d" % (_al_tpl["id"], _ar_id), cookie=_ck1)
            _html = _bd.decode("utf-8", "replace")
            assert _st == 200 and ("/att/%s?thumb=1" % _al_uid_img) in _html and "手机附件.pdf" in _html, "lan att detail"
            _st, _hs, _bd = _al_req("GET", "/att/%s?thumb=1" % _al_uid_img, cookie=_ck1)
            assert _st == 200 and _hs.get("Content-Type") == "image/jpeg" and _bd[:2] == b"\xff\xd8", "lan att thumb"
            _st, _hs, _bd = _al_req("GET", "/att/%s?dl=1" % _al_uid_file, cookie=_ck1)
            assert _st == 200 and _bd == _al_pdf and "attachment" in (_hs.get("Content-Disposition") or ""), "lan att file download"
            _st, _hs, _bd = _al_req("GET", "/att/%s" % _al_uid_img, cookie=_ck2)
            assert _st == 404, "lan att isolation"
            _st, _hs, _bd = _al_req("GET", "/t/%d/r/%d/edit" % (_al_tpl["id"], _ar_id), cookie=_ck1)
            _html = _bd.decode("utf-8", "replace")
            assert _st == 200 and ("name='rm_f_al_img' value='%s'" % _al_uid_img) in _html, "lan att edit form"
            _b, _ct = _al_mp({"f_al_t": "手机附件自检-改", "rm_f_al_img": [_al_uid_img]}, {})
            _st, _hs, _bd = _al_req("POST", "/t/%d/r/%d/edit" % (_al_tpl["id"], _ar_id), _b, _ct, _ck1)
            assert _st == 303, "lan att edit submit"
            _ar2 = db.get_record(_ar_id)
            assert _ar2["data"]["f_al_img"] == [] and _ar2["data"]["f_al_file"] == [_al_uid_file], "lan att edit data"
            assert db.get_attachment(_al_uid_img) is None and db.get_attachment(_al_uid_file) is not None, "lan att edit cleanup"
            # 手机端详情页重命名附件
            _st, _hs, _bd = _al_req("GET", "/t/%d/r/%d/att/%s/rename" % (_al_tpl["id"], _ar_id, _al_uid_file), cookie=_ck1)
            _html = _bd.decode("utf-8", "replace")
            assert _st == 200 and "手机附件.pdf" in _html and "保存名称" in _html, "lan rename page"
            _st, _hs, _bd = _al_req("GET", "/t/%d/r/%d/att/%s/rename" % (_al_tpl["id"], _ar_id, _al_uid_file), cookie=_ck2)
            assert _st == 404, "lan rename isolation"
            _b, _ct = _al_url({"filename": "现场整改附件"})
            _st, _hs, _bd = _al_req("POST", "/t/%d/r/%d/att/%s/rename" % (_al_tpl["id"], _ar_id, _al_uid_file), _b, _ct, _ck1)
            assert _st == 303 and "renamed=1" in (_hs.get("Location") or ""), "lan rename submit"
            _rmeta_lan = db.get_attachment_meta(_al_uid_file)
            assert _rmeta_lan["filename"] == "现场整改附件.pdf", "lan rename keeps extension"
            _st, _hs, _bd = _al_req("GET", "/t/%d/r/%d?renamed=1" % (_al_tpl["id"], _ar_id), cookie=_ck1)
            _html = _bd.decode("utf-8", "replace")
            assert _st == 200 and "附件名称已更新" in _html and "现场整改附件.pdf" in _html and "/rename" in _html, "lan rename detail"
            _b, _ct = _al_url({"filename": "   "})
            _st, _hs, _bd = _al_req("POST", "/t/%d/r/%d/att/%s/rename" % (_al_tpl["id"], _ar_id, _al_uid_file), _b, _ct, _ck1)
            assert _st == 400 and "请输入文件名" in _bd.decode("utf-8", "replace"), "lan rename empty rejected"
            _b, _ct = _al_mp({"f_al_t": "坏图"}, {"f_al_img": [("坏.png", b"not-image", "image/png")]})
            _st, _hs, _bd = _al_req("POST", "/t/%d/new" % _al_tpl["id"], _b, _ct, _ck1)
            _html = _bd.decode("utf-8", "replace")
            assert _st == 400 and "无法读取图片" in _html and "坏图" in _html, "lan att bad image message"
            assert db.query_records(_al_tpl["id"], owner_user_id=_au3["id"])["total"] == 1, "lan att bad image not saved"
            db.lan_delete_record(_ar_id, _au3["id"], "自检附件用户1")
            db.purge_records([_ar_id])
            assert db.get_attachment(_al_uid_file) is None, "lan att purge cleanup"
        finally:
            _alsrv.stop()
        result["checks"].append("lan_attachments")


        # 12j) v2.0：局域网新安装默认关闭 + 登录失败限速
        assert db.get_meta("lan_enabled") == "0" and db.get_lan_enabled() is False, "new install lan default off"
        _rl_name = "自检限速用户_%s" % _usuf
        _rl_u = db.create_lan_user(_rl_name, "pass1234", "限速用户")
        lan_user_ids_cleanup.append(_rl_u["id"])
        _rlsrv = _ls.LanServer(host="127.0.0.1", port=0)
        _rlsrv.start()
        try:
            def _rl_req(username, password):
                conn = _hc.HTTPConnection("127.0.0.1", _rlsrv.port, timeout=5)
                payload = _up.urlencode({"username": username, "password": password}).encode("utf-8")
                conn.request("POST", "/login", body=payload, headers={"Content-Type": "application/x-www-form-urlencoded"})
                resp = conn.getresponse()
                data = resp.read()
                hs = dict(resp.getheaders())
                st = resp.status
                conn.close()
                return st, hs, data

            for _i in range(5):
                _st, _hs, _bd = _rl_req(_rl_name, "wrong")
                assert _st == 401, "login failure counted"
            _st, _hs, _bd = _rl_req(_rl_name, "pass1234")
            assert _st == 429 and "登录失败次数过多" in _bd.decode("utf-8", "replace"), "login rate limited"
            _rlsrv.clear_login_failures("127.0.0.1", _rl_name)
            _st, _hs, _bd = _rl_req(_rl_name, "pass1234")
            assert _st == 303 and "lan_auth=" in (_hs.get("Set-Cookie") or ""), "login after clear"
        finally:
            _rlsrv.stop()
        result["checks"].append("lan_security")


        # 12k) v2.0：字段类型注册表、SQL 分页快路径、自动备份与设置页入口
        import field_types as _ft
        assert _ft.FIELD_TYPES == db.FIELD_TYPES and _ft.TYPE_LABELS.get("unit") == "单位信息", "field registry"
        assert _ft.ATTACHMENT_TYPES == db.ATTACHMENT_TYPES and _ft.CHOICE_TYPES == db.CHOICE_TYPES, "field registry caps"
        assert T.type_label("image") == _ft.TYPE_LABELS["image"] and excel_io.TYPE_LABELS == _ft.TYPE_LABELS and page_design.TYPE_VALUES == _ft.FIELD_TYPES, "field registry consumers"
        _q_tpl = db.create_template("自检分页模板_%s" % _usuf, "", [{"id": "f_qt", "label": "标题", "type": "text", "show_in_list": True}])
        cleanup_template_ids.append(_q_tpl["id"])
        _q_ids = []
        for _i in range(3):
            _qr = db.create_record(_q_tpl["id"], {"f_qt": "分页记录%d" % _i})
            created_ids.append(_qr["id"])
            _q_ids.append(_qr["id"])
        _qp1 = db.query_records(_q_tpl["id"], page=1, page_size=2, sort="created_at", order="desc")
        _qp2 = db.query_records(_q_tpl["id"], page=2, page_size=2, sort="created_at", order="desc")
        _qpa = db.query_records(_q_tpl["id"], page=1, page_size=10, sort="id", order="asc")
        assert _qp1["total"] == 3 and len(_qp1["items"]) == 2 and _qp1["pages"] == 2 and len(_qp2["items"]) == 1, "query fast path pagination"
        assert [r["id"] for r in _qpa["items"]] == sorted(_q_ids), "query fast path sort id"
        _orig_ab = db.get_meta("auto_backup_enabled")
        _orig_last_ab = db.get_meta("last_auto_backup")
        try:
            db.set_auto_backup_enabled(True)
            db.delete_meta("last_auto_backup")
            _ab_path = db.auto_backup_daily()
            assert _ab_path and os.path.exists(_ab_path), "auto backup daily"
            cleanup_files.append(_ab_path)
            assert db.auto_backup_daily() is None, "auto backup once per day"
            db.set_auto_backup_enabled(False)
            db.delete_meta("last_auto_backup")
            assert db.auto_backup_daily() is None, "auto backup disabled"
            db.set_auto_backup_enabled(True)
            app.show_page("settings", _force=True)
            root.update()
            _sp_ab = app.current_obj
            assert getattr(_sp_ab, "auto_backup_var", None) is not None and hasattr(_sp_ab, "on_backup_now"), "settings backup ui"
            _sp_ab.auto_backup_var.set(False)
            _sp_ab.on_toggle_auto_backup()
            assert db.get_auto_backup_enabled() is False, "settings toggle backup"
            _sp_ab.auto_backup_var.set(True)
            _sp_ab.on_toggle_auto_backup()
            _ab_manual = _sp_ab.on_backup_now()
            assert _ab_manual and os.path.exists(_ab_manual), "settings backup now"
            cleanup_files.append(_ab_manual)
        finally:
            try:
                if _orig_ab is None:
                    db.delete_meta("auto_backup_enabled")
                else:
                    db.set_meta("auto_backup_enabled", _orig_ab)
                if _orig_last_ab is None:
                    db.delete_meta("last_auto_backup")
                else:
                    db.set_meta("last_auto_backup", _orig_last_ab)
            except Exception:
                pass
        result["checks"].append("platform_improvements")


        # 12g) v1.7.1：自动锁定设置与手动锁定 / 解锁
        import lock_dialog as _lock_mod
        _orig_auto_en = db.get_auto_lock_enabled()
        _orig_auto_min = db.get_auto_lock_minutes()
        _orig_pw_lock = db.get_meta("app_password")
        try:
            app.set_guard(None)
            db.clear_password()
            assert app.lock_app(auto=True) is False and not app.locked, "lock requires password"
            db.set_password("1234")
            db.set_auto_lock_enabled(True)
            db.set_auto_lock_minutes(17)
            assert db.get_auto_lock_enabled() and db.get_auto_lock_minutes() == 17, "lock settings db"
            assert app.lock_app(auto=False) is True and app.locked and app.lock_dialog is not None, "manual lock"
            _ld = app.lock_dialog
            assert _ld.pw_var.get() == "" and "锁定" in _ld.sub_text, "lock dialog init"
            _ld.pw_var.set("wrong")
            assert _ld.submit() is False and app.locked and not _ld.closed, "lock wrong password rejected"
            _ld.pw_var.set("1234")
            assert _ld.submit() is True and not app.locked and _ld.closed and app.lock_dialog is None, "lock unlock correct password"
            assert app.lock_app(auto=True) is True and app.locked and app.lock_dialog is not None, "auto lock state"
            assert app.unlock_app() is True and not app.locked, "auto unlock state"
            app._on_user_activity()
            app.show_page("settings", _force=True)
            root.update()
            _sp_lock = app.current_obj
            assert getattr(_sp_lock, "lock_auto_var", None) is not None and getattr(_sp_lock, "btn_lock_now", None) is not None, "lock settings ui"
            _sp_lock.lock_auto_var.set(False)
            _sp_lock.lock_minutes_var.set("15")
            _lr = _sp_lock.save_lock()
            assert _lr and _lr["enabled"] is False and _lr["minutes"] == 15, "lock settings save off"
            _sp_lock.lock_auto_var.set(True)
            _sp_lock.lock_minutes_var.set("17")
            assert _sp_lock.save_lock()["enabled"] is True, "lock settings save on"
            root.update()
        finally:
            try:
                db.set_auto_lock_enabled(_orig_auto_en)
                db.set_auto_lock_minutes(_orig_auto_min)
                if _orig_pw_lock is None:
                    db.clear_password()
                else:
                    db.set_meta("app_password", _orig_pw_lock)
            except Exception:
                pass
        result["checks"].append("lock_auto_manual")

        # 12.5) 队员填报：表单发布 / 配对 / 离线提交收件 / 版本兼容 / 撤回补传 / 权限 / 页面
        import http.client as _fhc
        import uuid as _fuuid
        from PIL import Image as _FImage
        import fill_store as _fs
        import lan_server as _fls
        _f_tpl_id = None
        _f_mid = None
        _f_srv = None
        _f_orig_auto = _fs.get_auto_import()
        _f_orig_sync = _fs.get_fill_sync_enabled()
        _f_orig_cloud = db.get_meta("fill_cloud")
        _f_orig_cloud_last = db.get_meta("fill_cloud_last")
        try:
            _fs.set_fill_sync_enabled(True)
            _fts = int(time.time() * 1000)
            _ftpl = db.create_template("自检队员填报表单_%d" % _fts, "自检", [
                {"id": "f_ftxt", "label": "检查人", "type": "text", "required": True, "default_from": "member"},
                {"id": "f_fdate", "label": "检查日期", "type": "date", "required": True, "default": "today"},
                {"id": "f_fres", "label": "检查结果", "type": "radio", "options": ["合格", "不合格"], "required": True},
                {"id": "f_funit", "label": "受检单位", "type": "unit", "required": True},
                {"id": "f_fimg", "label": "现场照片", "type": "image", "required": True, "max_count": 2},
                {"id": "f_ffile", "label": "附件", "type": "file"},
            ])
            _f_tpl_id = _ftpl["id"]
            cleanup_template_ids.append(_f_tpl_id)
            _fpub = _fs.publish_form(_f_tpl_id)
            assert _fpub["changed"] and _fpub["version"] == 1, "fill publish v1"
            _fpub2 = _fs.publish_form(_f_tpl_id)
            assert not _fpub2["changed"] and _fpub2["version"] == 1, "fill publish unchanged"
            _fpkg = _fs.export_package(_f_tpl_id)
            assert _fpkg["kind"] == "xf-fill-form" and _fpkg["schema"] == 1 and _fpkg["form"]["id"] == _fpub["form_id"], "fill export package"
            _f_fld = {x["id"]: x for x in _fpkg["form"]["fields"]}
            assert _f_fld["f_ftxt"].get("default_from") == "member" and _f_fld["f_fimg"]["min_count"] == 1 and _f_fld["f_fimg"]["max_count"] == 2, "fill publish attrs"
            result["checks"].append("fill_publish_package")

            _f_mem = _fs.add_member("自检队员_%d" % _fts, "自检")
            _f_mid = _f_mem["id"]
            _fs.set_auto_import(True)
            _f_srv = _fls.LanServer(host="127.0.0.1", port=0)
            _f_srv.start()

            def _f_req(method, path, body=None, headers=None):
                _conn = _fhc.HTTPConnection("127.0.0.1", _f_srv.port, timeout=15)
                _conn.request(method, path, body=body, headers=headers or {})
                _resp = _conn.getresponse()
                _data = _resp.read()
                _hs = dict(_resp.getheaders())
                _conn.close()
                return _resp.status, _hs, _data

            def _f_multipart(payload, files):
                _b = "----fillself" + _fuuid.uuid4().hex
                _out = io.BytesIO()

                def _w(x):
                    _out.write(x.encode("utf-8") if isinstance(x, str) else x)

                _w("--" + _b + "\r\n")
                _w('Content-Disposition: form-data; name="payload"\r\n\r\n')
                _w(_json.dumps(payload, ensure_ascii=False))
                _w("\r\n")
                for _uid, (_fn, _raw, _ct) in files.items():
                    _w("--" + _b + "\r\n")
                    _w('Content-Disposition: form-data; name="att:%s"; filename="%s"\r\n' % (_uid, _fn))
                    _w("Content-Type: %s\r\n\r\n" % _ct)
                    _w(_raw)
                    _w("\r\n")
                _w("--" + _b + "--\r\n")
                return _out.getvalue(), "multipart/form-data; boundary=" + _b

            _fst, _fhs, _fbd = _f_req("GET", "/api/fill/v1/ping")
            assert _fst == 200 and _json.loads(_fbd)["ok"], "fill ping"
            _fst, _fhs, _fbd = _f_req("GET", "/fill/")
            assert _fst == 200 and b"<!doctype html" in _fbd.lower(), "fill static page"
            _fst, _fhs, _fbd = _f_req("OPTIONS", "/api/fill/v1/pair")
            assert _fst == 204 and _fhs.get("Access-Control-Allow-Origin") == "*", "fill cors options"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/forms/check", _json.dumps({"forms": {}}).encode("utf-8"), {"Content-Type": "application/json"})
            assert _fst == 401, "fill requires token"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/pair", _json.dumps({"code": "000000"}).encode("utf-8"), {"Content-Type": "application/json"})
            assert _fst == 400 and _json.loads(_fbd)["code"] == "PAIR_CODE_INVALID", "fill pair wrong code"
            _f_srv.clear_login_failures("127.0.0.1", _fs.PAIR_LOCK_KEY)
            _fcode = _fs.generate_pair_code(_f_mid)["code"]
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/pair", _json.dumps({"code": _fcode, "device_name": "selftest", "platform": "web", "app_version": "1.0.0"}).encode("utf-8"), {"Content-Type": "application/json"})
            assert _fst == 200, "fill pair ok: %s" % _fbd[:120]
            _ftok = _json.loads(_fbd)["token"]
            _fauth = {"Authorization": "Bearer " + _ftok}
            _fjson = dict(_fauth, **{"Content-Type": "application/json"})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/forms/check", _json.dumps({"forms": {}, "units_hash": ""}).encode("utf-8"), _fjson)
            _fchk = _json.loads(_fbd)
            assert _fst == 200 and len(_fchk["forms"]) == 1 and _fchk["forms"][0]["id"] == _fpub["form_id"], "fill forms check"
            _fform = _fchk["forms"][0]
            _fuh = _fchk["units_hash"]
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/forms/check", _json.dumps({"forms": {_fform["id"]: 1}, "units_hash": _fuh}).encode("utf-8"), _fjson)
            _fchk2 = _json.loads(_fbd)
            assert _fchk2["forms"] == [] and _fchk2["units"] is None, "fill forms check unchanged"
            result["checks"].append("fill_pair_forms_api")

            _fimg_io = io.BytesIO()
            _FImage.new("RGB", (320, 240), (200, 40, 40)).save(_fimg_io, format="JPEG")
            _fjpg = _fimg_io.getvalue()
            _fatt_uid = "a" + _fuuid.uuid4().hex
            _frec = {"record_uid": str(_fuuid.uuid4()), "form_id": _fpub["form_id"], "form_version": 1,
                     "filled_at": "2026-12-25T10:30:00+08:00",
                     "data": {"f_ftxt": "自检队员", "f_fdate": "2026-12-25", "f_fres": "合格",
                              "f_funit": {"name": "自检队员单位_%d" % _fts, "address": "自检路1号", "contact": "联系人", "phone": "13800000000"},
                              "f_fimg": [{"uid": _fatt_uid, "name": "自检照片.jpg", "mime": "image/jpeg", "size": len(_fjpg), "width": 320, "height": 240}]}}
            _fpayload = {"schema": 1, "batch_id": "b_self", "platform": "web", "app_version": "1.0.0", "device_name": "selftest", "records": [_frec]}
            _fbody, _fctype = _f_multipart(_fpayload, {_fatt_uid: ("自检照片.jpg", _fjpg, "image/jpeg")})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fbody, dict(_fauth, **{"Content-Type": _fctype}))
            _fr1 = _json.loads(_fbd)["results"][0]
            assert _fst == 200 and _fr1["status"] == "accepted", "fill submit: %s" % _fbd[:160]
            _frid = _fr1["record_id"]
            created_ids.append(_frid)
            _frec_row = db.get_record(_frid)
            assert _frec_row.get("owner_name") == _f_mem["name"] and len(_frec_row["data"]["f_fimg"]) == 1 and db.ATTACHMENT_UID_RE.match(_frec_row["data"]["f_fimg"][0]), "fill record saved"
            assert db.get_attachment_meta(_frec_row["data"]["f_fimg"][0]) is not None, "fill attachment saved"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fbody, dict(_fauth, **{"Content-Type": _fctype}))
            _fr2 = _json.loads(_fbd)["results"][0]
            assert _fr2["status"] == "duplicate" and _fr2["record_id"] == _frid, "fill idempotent duplicate"
            _fsub = _fs.get_submission(_frec["record_uid"])
            assert _fsub and _fsub["status"] == "accepted" and int(_fsub["record_id"]) == _frid, "fill submission row"
            result["checks"].append("fill_submit_idempotent")

            _ftpl_now = db.get_template(_f_tpl_id)
            db.update_template(_f_tpl_id, _ftpl_now["name"], _ftpl_now["description"], _ftpl_now["fields"] + [{"id": "f_fnew", "label": "新增必填", "type": "text", "required": True}])
            _fpub_v2 = _fs.publish_form(_f_tpl_id)
            assert _fpub_v2["version"] == 2 and _fpub_v2["changed"], "fill publish v2"
            _frec_old = dict(_frec, record_uid=str(_fuuid.uuid4()))
            _fb2, _fc2 = _f_multipart(dict(_fpayload, records=[_frec_old]), {_fatt_uid: ("自检照片.jpg", _fjpg, "image/jpeg")})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb2, dict(_fauth, **{"Content-Type": _fc2}))
            _fro = _json.loads(_fbd)["results"][0]
            assert _fro["status"] == "accepted", "fill old version accept: %s" % _fbd[:160]
            created_ids.append(_fro["record_id"])
            _frec_new = dict(_frec, record_uid=str(_fuuid.uuid4()), form_version=2)
            _fb3, _fc3 = _f_multipart(dict(_fpayload, records=[_frec_new]), {_fatt_uid: ("自检照片.jpg", _fjpg, "image/jpeg")})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb3, dict(_fauth, **{"Content-Type": _fc3}))
            _frn = _json.loads(_fbd)["results"][0]
            assert _frn["status"] == "rejected" and _frn["code"] == "INVALID_DATA", "fill v2 missing required"
            _frec_new["data"] = dict(_frec["data"], f_fnew="补充")
            _fb4, _fc4 = _f_multipart(dict(_fpayload, records=[_frec_new]), {_fatt_uid: ("自检照片.jpg", _fjpg, "image/jpeg")})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb4, dict(_fauth, **{"Content-Type": _fc4}))
            _frn2 = _json.loads(_fbd)["results"][0]
            assert _frn2["status"] == "accepted", "fill v2 resubmit fixed: %s" % _fbd[:160]
            created_ids.append(_frn2["record_id"])
            result["checks"].append("fill_version_compat")

            assert _fs.withdraw_form(_f_tpl_id), "fill withdraw"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/forms/check", _json.dumps({"forms": {}, "units_hash": _fuh}).encode("utf-8"), _fjson)
            _fchk3 = _json.loads(_fbd)
            assert _fchk3["forms"] == [] and _fpub["form_id"] in _fchk3["withdrawn"], "fill withdrawn list"
            _frec_late = dict(_frec, record_uid=str(_fuuid.uuid4()))
            _fb5, _fc5 = _f_multipart(dict(_fpayload, records=[_frec_late]), {_fatt_uid: ("自检照片.jpg", _fjpg, "image/jpeg")})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb5, dict(_fauth, **{"Content-Type": _fc5}))
            _frl = _json.loads(_fbd)["results"][0]
            assert _frl["status"] == "accepted", "fill late submit after withdraw"
            created_ids.append(_frl["record_id"])
            _frec_unk = dict(_frec, record_uid=str(_fuuid.uuid4()), form_id="f_notexist")
            _fb6, _fc6 = _f_multipart(dict(_fpayload, records=[_frec_unk]), {})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb6, dict(_fauth, **{"Content-Type": _fc6}))
            _fru = _json.loads(_fbd)["results"][0]
            assert _fru["status"] == "rejected" and _fru["code"] == "FORM_UNKNOWN", "fill unknown form rejected"
            result["checks"].append("fill_withdraw_late_submit")

            _fs.revoke_member_tokens(_f_mid)
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/forms/check", _json.dumps({"forms": {}}).encode("utf-8"), _fjson)
            assert _fst == 401, "fill revoked token 401"
            _fs.set_auto_import(False)
            _fcode2 = _fs.generate_pair_code(_f_mid)["code"]
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/pair", _json.dumps({"code": _fcode2, "device_name": "selftest2", "platform": "web", "app_version": "1.0.0"}).encode("utf-8"), {"Content-Type": "application/json"})
            assert _fst == 200, "fill re-pair"
            _fauth2 = {"Authorization": "Bearer " + _json.loads(_fbd)["token"]}
            _frec_p = dict(_frec, record_uid=str(_fuuid.uuid4()))
            _fb7, _fc7 = _f_multipart(dict(_fpayload, records=[_frec_p]), {_fatt_uid: ("自检照片.jpg", _fjpg, "image/jpeg")})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb7, dict(_fauth2, **{"Content-Type": _fc7}))
            _frp = _json.loads(_fbd)["results"][0]
            assert _frp["status"] == "accepted", "fill pending submit"
            created_ids.append(_frp["record_id"])
            assert int(db.get_record(_frp["record_id"]).get("pending") or 0) == 1, "fill pending flag"
            result["checks"].append("fill_revoke_pending")

            # 在线心跳 / 主动拉取（需设备同意）/ 配对二维码
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/heartbeat", _json.dumps({"pending": 2, "platform": "web", "device_name": "selftest2"}).encode("utf-8"), dict(_fauth2, **{"Content-Type": "application/json"}))
            assert _fst == 200 and _json.loads(_fbd)["ok"], "fill heartbeat"
            _fdev = None
            for _fd in _fs.list_devices():
                if _fd["member_id"] == _f_mid and _fd["online"]:
                    _fdev = _fd
                    break
            assert _fdev is not None and _fdev["pending_count"] == 2, "fill online device"
            _fpr = _fs.create_pull_request(_fdev["token_hash"])
            assert _fpr.get("ok"), "fill pull create: %s" % _fpr
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/heartbeat", _json.dumps({"pending": 1}).encode("utf-8"), dict(_fauth2, **{"Content-Type": "application/json"}))
            _fbeat = _json.loads(_fbd)
            assert _fbeat.get("pull_request") and _fbeat["pull_request"]["id"] == _fpr["id"], "fill pull delivered"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/pull/respond", _json.dumps({"id": _fpr["id"], "action": "accept"}).encode("utf-8"), dict(_fauth2, **{"Content-Type": "application/json"}))
            assert _fst == 200 and _json.loads(_fbd)["status"] == "accepted", "fill pull accept"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/pull/respond", _json.dumps({"id": _fpr["id"], "action": "done", "uploaded": 1}).encode("utf-8"), dict(_fauth2, **{"Content-Type": "application/json"}))
            assert _fst == 200 and _json.loads(_fbd)["status"] == "done", "fill pull done"
            _fd2 = None
            for _fd in _fs.list_devices():
                if _fd["token_hash"] == _fdev["token_hash"]:
                    _fd2 = _fd
                    break
            assert _fd2 and _fd2["pull"] and _fd2["pull"]["status"] == "done", "fill pull status"
            _fpr2 = _fs.create_pull_request(_fdev["token_hash"])
            assert _fpr2.get("ok"), "fill pull2 create"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/heartbeat", _json.dumps({"pending": 1}).encode("utf-8"), dict(_fauth2, **{"Content-Type": "application/json"}))
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/pull/respond", _json.dumps({"id": _fpr2["id"], "action": "reject"}).encode("utf-8"), dict(_fauth2, **{"Content-Type": "application/json"}))
            assert _fst == 200 and _json.loads(_fbd)["status"] == "rejected", "fill pull reject"
            import fill_qr as _fqr
            _furi = _fqr.pair_uri("http://192.168.1.10:8765/", "123456")
            assert _furi == "xf-fill://pair?u=http%3A%2F%2F192.168.1.10%3A8765&c=123456", "fill qr uri"
            assert len(_fqr.png_base64(_furi)) > 200, "fill qr png"
            result["checks"].append("fill_presence_pull_qr")

            # 管理员确认 / 退回闭环 + 同步收件列表状态
            _fsub_pend = _fs.get_submission(_frec_p["record_uid"])
            assert _fsub_pend and _fsub_pend.get("status") == "accepted", "fill pending submission exists"
            _fp = next((x for x in _fs.list_submissions(50) if x["record_uid"] == _frec_p["record_uid"]), None)
            assert _fp is not None and int(_fp.get("rec_pending") or 0) == 1, "fill list pending flag"
            assert _fs.return_pending_record(_frp["record_id"], "照片不清晰，请重拍"), "fill return pending"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/returns", b"{}", dict(_fauth2, **{"Content-Type": "application/json"}))
            _fret = _json.loads(_fbd)
            assert _fst == 200 and len(_fret["items"]) >= 1, "fill returns list"
            _fitem = next(x for x in _fret["items"] if x["record_uid"] == _frec_p["record_uid"])
            assert "照片不清晰" in _fitem["reason"] and _fitem["form"] is not None, "fill return item"
            assert _fitem["data"].get("f_fimg") and _fitem["data"]["f_fimg"][0].get("remote") is True, "fill return remote attachment"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/returns/ack", _json.dumps({"record_uids": [_frec_p["record_uid"]]}).encode("utf-8"), dict(_fauth2, **{"Content-Type": "application/json"}))
            assert _fst == 200 and _json.loads(_fbd)["updated"] == 1, "fill returns ack"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/returns", b"{}", dict(_fauth2, **{"Content-Type": "application/json"}))
            _fret_after = _json.loads(_fbd)["items"]
            assert any(x["record_uid"] == _frec_p["record_uid"] for x in _fret_after), "fill returns kept for reinstall recovery: %s" % _fret_after
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/heartbeat", _json.dumps({"pending": 1}).encode("utf-8"), dict(_fauth2, **{"Content-Type": "application/json"}))
            _fbeat_ret = _json.loads(_fbd)
            assert int(_fbeat_ret.get("returns_unseen") or 0) == 0, "fill returns unseen cleared after ack: %s" % _fbeat_ret.get("returns_unseen")
            # 退回后未修改原样重提：拒绝且保留退回状态 / 原因（不重新出现在待确认入库）
            _frec_resub_same = {"record_uid": _frec_p["record_uid"], "form_id": _frec_p["form_id"], "form_version": _frec_p["form_version"],
                                "filled_at": _frec_p["filled_at"], "data": _fitem["data"]}
            _fbsame, _fcsame = _f_multipart({"schema": 1, "batch_id": "b_resub_same", "platform": "web", "app_version": "1.0.0", "device_name": "selftest2", "records": [_frec_resub_same]}, {})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fbsame, dict(_fauth2, **{"Content-Type": _fcsame}))
            _frsame = _json.loads(_fbd)["results"][0]
            assert _frsame["status"] == "rejected" and _frsame["code"] == "NOT_MODIFIED", "fill resubmit unchanged returned rejected: %s" % _frsame
            assert _fs.get_submission(_frec_p["record_uid"])["status"] == "returned", "fill unchanged resubmit keeps returned status"
            _fresub_data = dict(_fitem["data"], f_fres="不合格")
            _frec_resub = {"record_uid": _frec_p["record_uid"], "form_id": _frec_p["form_id"], "form_version": _frec_p["form_version"],
                           "filled_at": _frec_p["filled_at"], "data": _fresub_data}
            _fb8, _fc8 = _f_multipart({"schema": 1, "batch_id": "b_resub", "platform": "web", "app_version": "1.0.0", "device_name": "selftest2", "records": [_frec_resub]}, {})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb8, dict(_fauth2, **{"Content-Type": _fc8}))
            _frr = _json.loads(_fbd)["results"][0]
            assert _frr["status"] == "accepted", "fill resubmit returned: %s" % _fbd[:200]
            created_ids.append(_frr["record_id"])
            _fnew_rec = db.get_record(_frr["record_id"])
            assert len(_fnew_rec["data"]["f_fimg"]) == 1 and db.get_attachment_meta(_fnew_rec["data"]["f_fimg"][0]) is not None, "fill resubmit reuse attachment"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/returns", b"{}", dict(_fauth2, **{"Content-Type": "application/json"}))
            assert not any(x["record_uid"] == _frec_p["record_uid"] for x in _json.loads(_fbd)["items"]), "fill returns cleared after resubmit"
            result["checks"].append("fill_return_cycle")
            _fs.set_fill_sync_enabled(False)
            _fst, _fhs, _fbd = _f_req("GET", "/api/fill/v1/ping")
            assert _fst == 403 and _json.loads(_fbd)["code"] == "FILL_SYNC_DISABLED", "fill sync disabled gate"
            _fs.set_fill_sync_enabled(True)
            result["checks"].append("fill_sync_gate")

            # 指定队员 / 配额 / 单表单自动同步
            _fjson2 = dict(_fauth2, **{"Content-Type": "application/json"})
            _fpub_r = _fs.publish_form(_f_tpl_id)
            assert _fpub_r["changed"] and _fpub_r["version"] == 3, "fill republish after withdraw: %s" % _fpub_r
            _fset = _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=0, auto_sync=False)
            assert _fset.get("version_bumped") and _fset.get("version") == 4, "fill settings auto_sync bump: %s" % _fset
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/forms/check", _json.dumps({"forms": {}, "units_hash": _fuh}).encode("utf-8"), _fjson2)
            _fchk4 = _json.loads(_fbd)
            _fnewform = next((x for x in _fchk4["forms"] if x["id"] == _fpub["form_id"]), None)
            assert _fpub["form_id"] in _fchk4["active"] and _fnewform and _fnewform.get("auto_sync") is False, "fill auto_sync false delivered"
            assert int((_fchk4["quotas"].get(_fpub["form_id"]) or {}).get("limit") or 0) == 0, "fill quotas no limit"
            _fother = _fs.check_forms({}, _fuh, member={"id": 999999, "name": "其他"})
            assert _fpub["form_id"] in _fother["withdrawn"] and not any(x["id"] == _fpub["form_id"] for x in _fother["forms"]), "fill assign filter"
            _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=1, auto_sync=False)
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/forms/check", _json.dumps({"forms": {_fpub["form_id"]: 4}, "units_hash": _fuh}).encode("utf-8"), _fjson2)
            _fchk5 = _json.loads(_fbd)
            _fqinfo = _fchk5["quotas"].get(_fpub["form_id"]) or {}
            assert _fqinfo.get("limit") == 1 and int(_fqinfo.get("used") or 0) >= 1, "fill quota info"
            _fqdata = dict(_frec["data"], f_fnew="补充")
            _frec_q = {"record_uid": str(_fuuid.uuid4()), "form_id": _fpub["form_id"], "form_version": 4,
                       "filled_at": "2026-12-25T10:30:00+08:00", "data": _fqdata}
            _fb9, _fc9 = _f_multipart(dict(_fpayload, records=[_frec_q]), {_fatt_uid: ("自检照片.jpg", _fjpg, "image/jpeg")})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb9, dict(_fauth2, **{"Content-Type": _fc9}))
            _frq = _json.loads(_fbd)["results"][0]
            assert _frq["status"] == "rejected" and _frq["code"] == "QUOTA_EXCEEDED", "fill quota exceeded: %s" % _fbd[:180]
            _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=99, auto_sync=False)
            _fb9, _fc9 = _f_multipart(dict(_fpayload, records=[_frec_q]), {_fatt_uid: ("自检照片.jpg", _fjpg, "image/jpeg")})
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/submissions", _fb9, dict(_fauth2, **{"Content-Type": _fc9}))
            _frq2 = _json.loads(_fbd)["results"][0]
            assert _frq2["status"] == "accepted", "fill quota raised resubmit: %s" % _fbd[:180]
            created_ids.append(_frq2["record_id"])
            result["checks"].append("fill_assign_quota_autosync")

            # 单位配额（按受检单位名单限填）/ bundle 导出 / 云端设置
            _hu_a = "自检酒店甲_%d" % _fts
            _hu_b = "自检酒店乙_%d" % _fts
            _hu_c = "自检酒店丙_%d" % _fts
            for _hun in (_hu_a, _hu_b, _hu_c):
                _hu_obj = db.create_unit(_hun, contact="自检", phone="13800000000", address="自检路")
                unit_ids_cleanup.append(_hu_obj["id"])
            _reuse_att = _fnew_rec["data"]["f_fimg"][0]
            def _uqd(_name, _tag):
                return dict(_frec_q["data"], f_funit={"name": _name, "address": "自检路", "contact": "", "phone": ""}, f_fnew=_tag,
                            f_fimg=[{"uid": _reuse_att, "name": "自检照片.jpg", "mime": "image/jpeg", "size": len(_fjpg)}])
            _uqa = _uqd(_hu_a, "单位配额甲")
            _uqb = _uqd(_hu_b, "单位配额乙")
            _uq_x = _uqd(_hu_c, "不在名单")
            _uq_none = _uqd("", "缺单位")
            _fset_u = _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=99, auto_sync=False,
                                               unit_quota_enabled=True, unit_quota_per_unit=1,
                                               unit_quota_units=[_hu_a, _hu_b], unit_field_id="f_funit")
            assert _fset_u.get("ok") and not _fset_u.get("version_bumped"), "fill unit quota settings save: %s" % _fset_u
            _fchku = _fs.check_forms({_fpub["form_id"]: 4}, _fuh, member={"id": _f_mid, "name": "自检"})
            _uqi = (_fchku.get("unit_quotas") or {}).get(_fpub["form_id"]) or {}
            assert _uqi.get("enabled") is True and _uqi.get("field_id") == "f_funit" and int(_uqi.get("limit") or 0) == 1, "fill unit quota check info: %s" % _uqi
            assert _uqi.get("units") == [_hu_a, _hu_b], "fill unit quota list: %s" % _uqi.get("units")

            def _f_sub_unit(_u):
                _r = {"record_uid": str(_fuuid.uuid4()), "form_id": _fpub["form_id"], "form_version": 4,
                      "filled_at": "2026-12-25T11:00:00+08:00", "data": _u}
                _fb, _fc = _f_multipart(dict(_fpayload, records=[_r]), {})
                _st, _hs, _bd = _f_req("POST", "/api/fill/v1/submissions", _fb, dict(_fauth2, **{"Content-Type": _fc}))
                assert _st == 200, "fill unit quota submit http: %s" % _bd[:160]
                return _json.loads(_bd)["results"][0]

            _ru1 = _f_sub_unit(_uqa)
            assert _ru1["status"] == "accepted", "fill unit quota first accepted: %s" % _ru1
            created_ids.append(_ru1["record_id"])
            _sub_a = _fs.get_submission(_ru1["record_uid"])
            assert _sub_a and _sub_a.get("unit_name") == _hu_a, "fill unit quota unit_name stored"
            _ru2 = _f_sub_unit(_uqa)
            assert _ru2["status"] == "rejected" and _ru2["code"] == "UNIT_QUOTA_EXCEEDED", "fill unit quota exceeded: %s" % _ru2
            _rux = _f_sub_unit(_uq_x)
            assert _rux["status"] == "rejected" and _rux["code"] == "UNIT_NOT_IN_LIST", "fill unit not in list: %s" % _rux
            _run = _f_sub_unit(_uq_none)
            assert _run["status"] == "rejected" and _run["code"] == "UNIT_REQUIRED", "fill unit required: %s" % _run
            _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=99, auto_sync=False,
                                     unit_quota_enabled=True, unit_quota_per_unit=2,
                                     unit_quota_units=[_hu_a, _hu_b], unit_field_id="f_funit")
            _ru3 = _f_sub_unit(_uqb)
            assert _ru3["status"] == "accepted", "fill unit quota B accepted: %s" % _ru3
            created_ids.append(_ru3["record_id"])
            _ru4 = _f_sub_unit(_uqa)
            assert _ru4["status"] == "accepted", "fill unit quota per 2 second accepted: %s" % _ru4
            created_ids.append(_ru4["record_id"])
            _ru5 = _f_sub_unit(_uqa)
            assert _ru5["status"] == "rejected" and _ru5["code"] == "UNIT_QUOTA_EXCEEDED", "fill unit quota per 2 third rejected: %s" % _ru5
            _fchku2 = _fs.check_forms({_fpub["form_id"]: 4}, _fuh, member={"id": _f_mid, "name": "自检"})
            _uqi2 = (_fchku2.get("unit_quotas") or {}).get(_fpub["form_id"]) or {}
            assert int((_uqi2.get("used") or {}).get(_hu_a) or 0) == 2 and int((_uqi2.get("used") or {}).get(_hu_b) or 0) == 1, "fill unit quota used counts: %s" % (_uqi2.get("used") or {})
            # 名单为空 → 动态使用整个单位库
            _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=99, auto_sync=False,
                                     unit_quota_enabled=True, unit_quota_per_unit=1,
                                     unit_quota_units=[], unit_field_id="f_funit")
            _fchku3 = _fs.check_forms({_fpub["form_id"]: 4}, _fuh, member={"id": _f_mid, "name": "自检"})
            _uqi3 = (_fchku3.get("unit_quotas") or {}).get(_fpub["form_id"]) or {}
            assert _hu_a in (_uqi3.get("units") or []) and _hu_c in (_uqi3.get("units") or []), "fill unit quota dynamic units"
            _ruc = _f_sub_unit(_uq_x)
            assert _ruc["status"] == "accepted", "fill unit quota dynamic C accepted: %s" % _ruc
            created_ids.append(_ruc["record_id"])
            _fchku4 = _fs.check_forms({_fpub["form_id"]: 4}, _fuh, member={"id": _f_mid, "name": "自检"})
            _uqi4 = (_fchku4.get("unit_quotas") or {}).get(_fpub["form_id"]) or {}
            assert int((_uqi4.get("used") or {}).get(_hu_c) or 0) == 1, "fill unit quota used C"
            result["checks"].append("fill_unit_quota")

            # 单位标签 + 单位配额按标签筛选（标签与名单并集；都不选=整个单位库动态名单）
            _tg_tag1 = "自检宾馆%d" % _fts
            _tg_tag2 = "自检重点%d" % _fts
            _tg_tag3 = "自检餐饮%d" % _fts
            _tg_tag4 = "自检网吧%d" % _fts
            _tu1 = db.create_unit("自检标签单位一_%d" % _fts, tags="%s，%s" % (_tg_tag1, _tg_tag2))
            _tu2 = db.create_unit("自检标签单位二_%d" % _fts, tags=[_tg_tag1])
            _tu3 = db.create_unit("自检标签单位三_%d" % _fts, tags="%s、%s" % (_tg_tag3, _tg_tag2))
            _tu4 = db.create_unit("自检标签单位四_%d" % _fts)
            for _tu in (_tu1, _tu2, _tu3, _tu4):
                unit_ids_cleanup.append(_tu["id"])
            assert _tu1.get("tags") == [_tg_tag1, _tg_tag2], "unit tags create: %s" % _tu1.get("tags")
            db.update_unit(_tu4["id"], _tu4["name"], tags=" %s , " % _tg_tag4)
            _tu4b = db.get_unit(_tu4["id"])
            assert _tu4b.get("tags") == [_tg_tag4], "unit tags update: %s" % _tu4b.get("tags")
            _tag_counts = {x["tag"]: x["count"] for x in db.list_unit_tags()}
            assert _tag_counts.get(_tg_tag1) == 2 and _tag_counts.get(_tg_tag2) == 2 and _tag_counts.get(_tg_tag3) == 1 and _tag_counts.get(_tg_tag4) == 1, "unit tag counts: %s" % _tag_counts
            _tag_search = [u["name"] for u in db.list_units(_tg_tag1)]
            assert _tu1["name"] in _tag_search and _tu2["name"] in _tag_search and _tu3["name"] not in _tag_search, "unit search by tag"
            try:
                db.create_unit("自检超长标签单位_%d" % _fts, tags="超" * 21)
                raise AssertionError("unit tag too long should fail")
            except ValueError:
                pass
            _tm1 = db.create_unit("自检标签合并甲_%d" % _fts, tags=[_tg_tag1])
            _tm2 = db.create_unit("自检标签合并乙_%d" % _fts, tags=[_tg_tag2])
            unit_ids_cleanup.append(_tm1["id"])
            _tmres = db.merge_units(_tm1["id"], [_tm2["id"]])
            assert set(_tmres["target"].get("tags") or []) == set([_tg_tag1, _tg_tag2]), "unit merge tags: %s" % (_tmres["target"].get("tags") or [])
            db.delete_units([_tm1["id"]])
            _tg_tpl = db.create_template("自检标签配额_%d" % _fts, "", [
                {"id": "f_tg_name", "label": "检查人", "type": "text", "required": True, "title_field": True},
                {"id": "f_tg_unit", "label": "受检单位", "type": "unit", "required": True},
            ], unit_quota={"enabled": True, "per_unit": 1, "units": [], "tags": [_tg_tag1], "field_id": "f_tg_unit"})
            _tg_tid = _tg_tpl["id"]
            cleanup_template_ids.append(_tg_tid)
            assert (_tg_tpl.get("unit_quota") or {}).get("tags") == [_tg_tag1], "template quota tags create: %s" % _tg_tpl.get("unit_quota")
            _tg_pub = _fs.publish_form(_tg_tid)
            _tg_fid = _tg_pub["form_id"]
            assert (_tg_pub.get("unit_quota") or {}).get("tags") == [_tg_tag1], "publish quota tags: %s" % _tg_pub.get("unit_quota")
            _tg_epkg = _fs.export_package(_tg_tid)
            assert any(x.get("id") == "f_tg_name" and x.get("title_field") is True for x in ((_tg_epkg.get("form") or {}).get("fields") or [])), "publish title_field"
            _tg_nf = db.normalize_fields([{"id": "f_nt_t", "label": "标题项", "type": "text", "title_field": True}, {"id": "f_nt_i", "label": "图片", "type": "image", "title_field": True}])
            assert _tg_nf[0].get("title_field") is True and "title_field" not in _tg_nf[1], "normalize title_field only non-attachment"
            _tg_dup = db.duplicate_template(_tg_tid)
            cleanup_template_ids.append(_tg_dup["id"])
            assert (_tg_dup.get("unit_quota") or {}).get("tags") == [_tg_tag1], "duplicate template quota tags: %s" % _tg_dup.get("unit_quota")
            _tg_pkg = db.export_template_package(_tg_tid, include_records=False)
            assert (_tg_pkg["template"].get("unit_quota") or {}).get("tags") == [_tg_tag1], "template package quota tags export"
            _tg_imp = db.import_template_package(_tg_pkg)
            cleanup_template_ids.append(_tg_imp["template_id"])
            assert ((db.get_template(_tg_imp["template_id"]).get("unit_quota") or {}).get("tags")) == [_tg_tag1], "template package quota tags import"
            _tg_set = _fs.update_form_settings(_tg_tid, assign_all=True, member_ids=[], quota_per_member=0, auto_sync=True,
                                               unit_quota_enabled=True, unit_quota_per_unit=1, unit_quota_units=[],
                                               unit_quota_tags=[_tg_tag1], unit_field_id="f_tg_unit")
            assert (_tg_set.get("unit_quota") or {}).get("tags") == [_tg_tag1] and _tg_set.get("version_bumped") is False, "form settings quota tags: %s" % _tg_set
            _tg_tpl2 = db.get_template(_tg_tid)
            assert (_tg_tpl2.get("unit_quota") or {}).get("tags") == [_tg_tag1], "form settings sync tags back template: %s" % _tg_tpl2.get("unit_quota")
            _tg_sig1 = _fs.forms_signature(_f_mid)
            _tg_chk = _fs.check_forms({}, _fuh, member={"id": _f_mid, "name": "自检"})
            _tg_uq = (_tg_chk.get("unit_quotas") or {}).get(_tg_fid) or {}
            assert _tg_uq.get("enabled") is True and set(_tg_uq.get("units") or []) == set([_tu1["name"], _tu2["name"]]) and _tg_uq.get("tags") == [_tg_tag1], "check_forms tag quota: %s" % _tg_uq
            _tg_form = next((x for x in (_tg_chk.get("forms") or []) if x.get("id") == _tg_fid), None)
            assert _tg_form is not None and any(x.get("id") == "f_tg_name" and x.get("title_field") is True for x in (_tg_form.get("fields") or [])), "check_forms title_field"
            assert _tg_form is not None and set((_tg_form.get("unit_quota") or {}).get("units") or []) == set([_tu1["name"], _tu2["name"]]) and (_tg_form.get("unit_quota") or {}).get("tags") == [_tg_tag1], "check_forms form unit_quota tags: %s" % (_tg_form or {}).get("unit_quota")
            _tg_none = _fs.update_form_settings(_tg_tid, assign_all=True, member_ids=[], quota_per_member=0, auto_sync=True,
                                               unit_quota_enabled=True, unit_quota_per_unit=1, unit_quota_units=[], unit_field_id="f_tg_unit")
            assert (_tg_none.get("unit_quota") or {}).get("tags") == [_tg_tag1], "form settings keep tags when None: %s" % _tg_none.get("unit_quota")
            _tg_bundle = _fs.export_bundle()
            _tg_bf = next((x for x in (_tg_bundle.get("forms") or []) if x.get("id") == _tg_fid), None)
            assert _tg_bf is not None and set((_tg_bf.get("unit_quota") or {}).get("units") or []) == set([_tu1["name"], _tu2["name"]]) and (_tg_bf.get("unit_quota") or {}).get("tags") == [_tg_tag1], "bundle quota tags resolved units: %s" % (_tg_bf or {}).get("unit_quota")
            assert all(set(x.keys()) == {"id", "name"} for x in (_tg_bundle.get("units") or [])), "bundle units remain id+name with tags feature"
            _tg_exp = _fs.export_package(_tg_tid)
            assert set(((_tg_exp.get("form") or {}).get("unit_quota") or {}).get("units") or []) == set([_tu1["name"], _tu2["name"]]), "package quota tags resolved units"
            def _tg_rec(_uname, _uid=None):
                return {"record_uid": _uid or str(_fuuid.uuid4()), "form_id": _tg_fid, "form_version": 1,
                        "filled_at": "2026-12-25T13:00:00+08:00",
                        "data": {"f_tg_name": "自检", "f_tg_unit": {"name": _uname, "address": "", "contact": "", "phone": ""}}}
            _tg_r0 = _fs.receive_record({"id": _f_mid, "name": "自检"}, _tg_rec(_tu4["name"]))
            assert _tg_r0["status"] == "rejected" and _tg_r0["code"] == "UNIT_NOT_IN_LIST", "tag quota rejects untagged unit: %s" % _tg_r0
            _tg_u1 = str(_fuuid.uuid4())
            _tg_r1 = _fs.receive_record({"id": _f_mid, "name": "自检"}, _tg_rec(_tu1["name"], _tg_u1))
            assert _tg_r1["status"] == "accepted" and _tg_r1.get("record_id"), "tag quota accepts tagged unit: %s" % _tg_r1
            created_ids.append(_tg_r1["record_id"])
            assert _fs.get_submission(_tg_u1)["status"] == "accepted", "tag quota submission stored"
            _tg_r2 = _fs.receive_record({"id": _f_mid, "name": "自检"}, _tg_rec(_tu1["name"]))
            assert _tg_r2["status"] == "rejected" and _tg_r2["code"] == "UNIT_QUOTA_EXCEEDED", "tag quota per unit exceeded: %s" % _tg_r2
            _tg_r3 = _fs.receive_record({"id": _f_mid, "name": "自检"}, _tg_rec(_tu3["name"]))
            assert _tg_r3["status"] == "rejected" and _tg_r3["code"] == "UNIT_NOT_IN_LIST", "tag quota other-tag unit rejected: %s" % _tg_r3
            _tg_r4 = _fs.receive_record({"id": _f_mid, "name": "自检"}, _tg_rec(_tu2["name"]))
            assert _tg_r4["status"] == "accepted" and _tg_r4.get("record_id"), "tag quota second tagged unit accepted: %s" % _tg_r4
            created_ids.append(_tg_r4["record_id"])
            _tg_qp = _fs.quota_progress(_tg_tid)
            assert (_tg_qp.get("unit_quota") or {}).get("tags") == [_tg_tag1] and _tg_qp["unit_quota"]["dynamic"] is False, "quota progress tags: %s" % _tg_qp.get("unit_quota")
            assert _tg_qp["units_total"] == 2 and _tg_qp["units_filled"] == 2 and _tg_qp["units_full"] == 2, "quota progress tag totals: %s" % {k: _tg_qp.get(k) for k in ("units_total", "units_filled", "units_full")}
            time.sleep(1.05)
            _tu5 = db.create_unit("自检标签单位五_%d" % _fts, tags=[_tg_tag1])
            unit_ids_cleanup.append(_tu5["id"])
            _tg_sig2 = _fs.forms_signature(_f_mid)
            assert _tg_sig2 != _tg_sig1, "forms_signature changes when tagged unit added: %s" % _tg_sig2
            _tg_chk2 = _fs.check_forms({}, _fuh, member={"id": _f_mid, "name": "自检"})
            _tg_uq2 = (_tg_chk2.get("unit_quotas") or {}).get(_tg_fid) or {}
            assert _tu5["name"] in (_tg_uq2.get("units") or []), "new tagged unit auto included in quota: %s" % _tg_uq2.get("units")
            _tg_qp2 = _fs.quota_progress(_tg_tid)
            assert _tg_qp2["units_total"] == 3, "quota progress total grows with tagged unit: %s" % _tg_qp2["units_total"]
            result["checks"].append("fill_unit_tags_quota")

            # 主程序新增/编辑记录同样执行单位配额（候选过滤 + 保存校验 + 使用统计）
            _tg_tpl_live = db.get_template(_tg_tid)
            _qm_field = db.unit_quota_field(_tg_tpl_live)
            assert _qm_field and _qm_field.get("id") == "f_tg_unit", "main quota field resolve"
            _qm_used = db.unit_quota_usage_map(_tg_tid, "f_tg_unit")
            assert int(_qm_used.get(_tu1["name"]) or 0) == 1 and int(_qm_used.get(_tu2["name"]) or 0) == 1, "main quota usage map: %s" % _qm_used
            def _qm_data(_un):
                return {"f_tg_name": "主程序", "f_tg_unit": {"name": _un, "address": "", "contact": "", "phone": ""}}
            _qm_err, _qm_fid = db.unit_quota_validate(_tg_tpl_live, _qm_data(_tu1["name"]))
            assert _qm_fid == "f_tg_unit" and "已填报" in _qm_err, "main quota full rejected: %s" % _qm_err
            _qm_err2, _ = db.unit_quota_validate(_tg_tpl_live, _qm_data(_tu3["name"]))
            assert "不在本次可填报" in _qm_err2, "main quota out-of-list rejected: %s" % _qm_err2
            _qm_err3, _ = db.unit_quota_validate(_tg_tpl_live, {"f_tg_name": "主程序", "f_tg_unit": {"name": ""}})
            assert "请填写" in _qm_err3, "main quota requires unit: %s" % _qm_err3
            _qm_err4, _ = db.unit_quota_validate(_tg_tpl_live, _qm_data(_tu5["name"]))
            assert _qm_err4 == "", "main quota free tagged unit allowed: %s" % _qm_err4
            with db.connect() as _qmc:
                _qm_rows = _qmc.execute("SELECT id, data FROM records WHERE template_id=? AND deleted_at IS NULL", (_tg_tid,)).fetchall()
            _qm_one = None
            for _qmr in _qm_rows:
                try:
                    _qmd = _json.loads(_qmr["data"] or "{}")
                except Exception:
                    continue
                if db.quota_unit_name_from_data("f_tg_unit", _qmd) == _tu1["name"]:
                    _qm_one = (int(_qmr["id"]), _qmd)
                    break
            assert _qm_one is not None, "main quota existing record found"
            _qm_err5, _ = db.unit_quota_validate(_tg_tpl_live, _qm_data(_tu1["name"]), exclude_record_id=_qm_one[0], original_data=_qm_one[1])
            assert _qm_err5 == "", "edit same unit allowed: %s" % _qm_err5
            _qm_err6, _ = db.unit_quota_validate(_tg_tpl_live, _qm_data(_tu2["name"]), exclude_record_id=_qm_one[0], original_data=_qm_one[1])
            assert "已填报" in _qm_err6, "edit to full unit rejected: %s" % _qm_err6
            _qm_err7, _ = db.unit_quota_validate(_tg_tpl_live, _qm_data(_tu3["name"]), exclude_record_id=_qm_one[0], original_data=_qm_one[1])
            assert "不在本次可填报" in _qm_err7, "edit to out-of-list unit rejected: %s" % _qm_err7
            _qdlg = RecordFormDialog(app, _tg_tpl_live, mode="new")
            root.update()
            assert _qdlg.quota_info is not None and _qdlg.quota_hint_label is not None and "单位配额" in str(_qdlg.quota_hint_label.cget("text")), "record dialog quota hint: %s" % (_qdlg.quota_hint_label.cget("text") if _qdlg.quota_hint_label else None)
            _qunit_ctrl = _qdlg.widgets.get("f_tg_unit")
            _qopts_now = list(getattr(_qunit_ctrl, "_unit_names", []) or [])
            assert _qunit_ctrl is not None and _tu5["name"] in _qopts_now and _tu1["name"] not in _qopts_now, "record dialog quota options filter: %s" % _qopts_now
            _qdlg.set_value("f_tg_name", "主程序弹窗")
            _qdlg.set_value("f_tg_unit", {"name": _tu1["name"], "address": "", "contact": "", "phone": ""})
            _qerrs = _qdlg._validate(_qdlg._collect())
            assert "f_tg_unit" in _qerrs and "已填报" in str(_qerrs.get("f_tg_unit")), "record dialog quota validate: %s" % _qerrs
            _qdlg._close()
            # 待确认记录不占名额；主程序新增记录计入并联动 App 校验与配额进度；移入回收站释放名额
            _qm_pending = db.create_record(_tg_tid, _qm_data(_tu5["name"]), pending=1)
            created_ids.append(_qm_pending["id"])
            assert db.unit_quota_usage_count(_tg_tid, "f_tg_unit", _tu5["name"]) == 0, "pending record should not count"
            _qm_admin = db.create_record(_tg_tid, _qm_data(_tu5["name"]))
            created_ids.append(_qm_admin["id"])
            assert db.unit_quota_usage_count(_tg_tid, "f_tg_unit", _tu5["name"]) == 1, "admin record counts"
            _qm_err8, _ = db.unit_quota_validate(_tg_tpl_live, _qm_data(_tu5["name"]))
            assert "已填报" in _qm_err8, "admin record fills quota: %s" % _qm_err8
            _tg_chk3 = _fs.check_forms({}, _fuh, member={"id": _f_mid, "name": "自检"})
            _tg_uq3 = (_tg_chk3.get("unit_quotas") or {}).get(_tg_fid) or {}
            assert int((_tg_uq3.get("used") or {}).get(_tu5["name"]) or 0) == 1, "check_forms used includes admin record: %s" % (_tg_uq3.get("used") or {})
            _tg_qp3 = _fs.quota_progress(_tg_tid)
            assert _tg_qp3["units_filled"] == 3 and _tg_qp3["units_full"] == 3 and _tg_qp3["accepted_total"] == 3, "quota progress includes admin record: %s" % {k: _tg_qp3.get(k) for k in ("units_filled", "units_full", "accepted_total")}
            _qmap3 = {u["name"]: u for u in _tg_qp3["units"]}
            assert any(e.get("member_name") == "主程序" and e.get("record_id") == _qm_admin["id"] for e in _qmap3[_tu5["name"]]["entries"]), "quota progress lists admin entry: %s" % _qmap3.get(_tu5["name"])
            db.soft_delete_records([_qm_admin["id"]])
            assert db.unit_quota_usage_count(_tg_tid, "f_tg_unit", _tu5["name"]) == 0, "deleted record frees quota"
            _tg_qp4 = _fs.quota_progress(_tg_tid)
            assert _tg_qp4["units_filled"] == 2 and _tg_qp4["units_full"] == 2 and _tg_qp4["accepted_total"] == 2, "quota progress frees deleted record: %s" % {k: _tg_qp4.get(k) for k in ("units_filled", "units_full", "accepted_total")}
            result["checks"].append("quota_main_program")

            # 云端 bundle 导出
            _bundle = _fs.export_bundle()
            assert _bundle.get("kind") == "xf-fill-bundle" and _bundle.get("schema") == 1, "fill bundle meta"
            _bf = next((x for x in (_bundle.get("forms") or []) if x.get("id") == _fpub["form_id"]), None)
            assert _bf is not None and "units" not in _bf, "fill bundle form without units"
            _b_uq = _bf.get("unit_quota") or {}
            assert _b_uq.get("enabled") is True and _b_uq.get("per_unit") == 1 and _b_uq.get("units") == [], "fill bundle unit_quota config: %s" % _b_uq
            _bu_names = [x.get("name") for x in (_bundle.get("units") or [])]
            assert _hu_a in _bu_names and _hu_b in _bu_names, "fill bundle units snapshot"
            _pkg_u = _fs.export_package(_f_tpl_id)
            assert (_pkg_u.get("form") or {}).get("unit_quota", {}).get("field_id") == "f_funit", "fill package unit_quota injected"
            result["checks"].append("fill_bundle_export")

            # 云端设置（脱敏 / 保留令牌 / 清除令牌 / 校验仓库格式）
            _cloud_cs = _fs.set_cloud_settings("ichq1069/inspection-records", branch="main", dir="fill-forms", file="bundle.json", token="ghp_selftest_token")
            assert _cloud_cs.get("configured") and _cloud_cs.get("has_token"), "fill cloud settings save"
            assert "token" not in _cloud_cs and "ghp_selftest_token" not in _json.dumps(_cloud_cs), "fill cloud settings mask token"
            assert _cloud_cs.get("raw_url") == "https://raw.githubusercontent.com/ichq1069/inspection-records/main/fill-forms/bundle.json", "fill cloud raw url: %s" % _cloud_cs.get("raw_url")
            assert _cloud_cs.get("api_url") == "https://api.github.com/repos/ichq1069/inspection-records/contents/fill-forms/bundle.json?ref=main", "fill cloud api url: %s" % _cloud_cs.get("api_url")
            _cloud_keep = _fs.set_cloud_settings("ichq1069/inspection-records", branch="main", dir="fill-forms", file="bundle.json", token=None)
            assert _cloud_keep.get("has_token"), "fill cloud token kept when blank"
            _cloud_cleared = _fs.set_cloud_settings("ichq1069/inspection-records", token=None, clear_token=True)
            assert not _cloud_cleared.get("has_token"), "fill cloud token cleared"
            try:
                _fs.set_cloud_settings("not-a-repo")
                raise AssertionError("fill cloud bad repo should fail")
            except ValueError:
                pass
            result["checks"].append("fill_cloud_settings")

            # 推送提醒开关 / 表单签名（心跳触发及时同步）/ 云端公告 / 云端推送 bundle announcement
            _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=99, auto_sync=False,
                                     unit_quota_enabled=True, unit_quota_per_unit=1, unit_quota_units=[], unit_field_id="f_funit",
                                     notify_members=False)
            _flist = _fs.list_forms_admin()
            _frow_n = next((x for x in _flist if x["id"] == _fpub["form_id"]), None)
            assert _frow_n is not None and int(_frow_n.get("notify_members") or 0) == 0, "fill notify_members off saved: %s" % (_frow_n or {})
            _fchk_n = _fs.check_forms({_fpub["form_id"]: 4}, _fuh, member={"id": _f_mid, "name": "自检"})
            assert (_fchk_n.get("notify_members") or {}).get(_fpub["form_id"]) is False, "fill notify_members check false: %s" % (_fchk_n.get("notify_members") or {})
            _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=99, auto_sync=False,
                                     unit_quota_enabled=True, unit_quota_per_unit=1, unit_quota_units=[], unit_field_id="f_funit",
                                     notify_members=True)
            _fchk_y = _fs.check_forms({_fpub["form_id"]: 4}, _fuh, member={"id": _f_mid, "name": "自检"})
            assert (_fchk_y.get("notify_members") or {}).get(_fpub["form_id"]) is True, "fill notify_members check true"
            _fm_sig_on = _fchk_y.get("forms_ver") or ""
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/heartbeat", b"{}", _fjson2)
            _fhb = _json.loads(_fbd)
            assert _fm_sig_on and _fhb.get("forms_ver") == _fm_sig_on, "fill heartbeat forms_ver: %s vs %s" % (_fhb.get("forms_ver"), _fm_sig_on)
            time.sleep(1.05)
            _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=99, auto_sync=False,
                                     unit_quota_enabled=True, unit_quota_per_unit=1, unit_quota_units=[], unit_field_id="f_funit",
                                     notify_members=False)
            _fm_sig_off = _fs.forms_signature(_f_mid)
            assert _fm_sig_off != _fm_sig_on and _fs.forms_signature(999999) != _fm_sig_off, "fill forms_ver per member"
            _fs.update_form_settings(_f_tpl_id, assign_all=False, member_ids=[_f_mid], quota_per_member=99, auto_sync=False,
                                     unit_quota_enabled=True, unit_quota_per_unit=1, unit_quota_units=[], unit_field_id="f_funit",
                                     notify_members=True)
            result["checks"].append("fill_notify_and_forms_ver")

            _cs_a1 = _fs.set_cloud_settings("ichq1069/inspection-records", branch="main", dir="fill-forms", file="bundle.json",
                                            token="ghp_selftest_token", notice_text="自检云端公告一_%d" % _fts)
            _ann1 = _cs_a1.get("notice_text") or ""
            _ann_at1 = _cs_a1.get("notice_updated_at") or ""
            assert _ann1 == "自检云端公告一_%d" % _fts and _ann_at1, "fill cloud notice saved: %s" % _cs_a1
            _cs_a2 = _fs.set_cloud_settings("ichq1069/inspection-records", branch="main", dir="fill-forms", file="bundle.json",
                                            token=None, notice_text=None)
            assert _cs_a2.get("notice_text") == _ann1 and _cs_a2.get("notice_updated_at") == _ann_at1, "fill cloud notice kept: %s" % _cs_a2
            time.sleep(1.05)
            _cs_a3 = _fs.set_cloud_settings("ichq1069/inspection-records", branch="main", dir="fill-forms", file="bundle.json",
                                            token=None, notice_text="自检云端公告二_%d" % _fts)
            assert _cs_a3.get("notice_text") == "自检云端公告二_%d" % _fts and _cs_a3.get("notice_updated_at") != _ann_at1, "fill cloud notice updated_at: %s" % _cs_a3
            time.sleep(1.05)
            _cs_a4 = _fs.set_cloud_settings("ichq1069/inspection-records", branch="main", dir="fill-forms", file="bundle.json",
                                            token=None, notice_text="自检云端公告二_%d" % _fts)
            assert _cs_a4.get("notice_updated_at") == _cs_a3.get("notice_updated_at"), "fill cloud notice same text keeps time"
            _cloud_todo = _fs.create_todo("自检云端待办_%d" % _fts, "云端通知内容", "2099-12-31", [], True)
            _cloud_todo_off = _fs.create_todo("自检云端停用待办_%d" % _fts, "不应推送", "", [], False)
            _gh_seen = {}
            _gh_orig = _fs._gh_api
            def _gh_fake(url, method="GET", body=None, token="", allow_404=False):
                _gh_seen["url"] = url
                _gh_seen["method"] = method
                _gh_seen["body"] = body
                if method == "GET":
                    return 404, {}
                return 200, {"commit": {"sha": "selftest" + "0" * 32}, "content": {"html_url": "https://github.com/ichq1069/inspection-records/blob/main/fill-forms/bundle.json"}}
            _fs._gh_api = _gh_fake
            try:
                _push_res = _fs.push_bundle_to_cloud()
            finally:
                _fs._gh_api = _gh_orig
            assert _push_res.get("ok") and int(_push_res.get("forms") or 0) >= 1 and _gh_seen.get("method") == "PUT", "fill cloud push: %s" % _push_res
            _pushed_bundle = _json.loads(_fs.base64.b64decode(_gh_seen["body"]["content"]).decode("utf-8"))
            _pann = _pushed_bundle.get("announcement") or {}
            assert _pann.get("text") == "自检云端公告二_%d" % _fts and _pann.get("updated_at") == _cs_a3.get("notice_updated_at"), "fill bundle announcement: %s" % _pann
            _pform = next((x for x in (_pushed_bundle.get("forms") or []) if x.get("id") == _fpub["form_id"]), None)
            assert _pform is not None and _pform.get("notify_members") is True, "fill bundle form notify_members: %s" % _pform
            assert all(set([k for k in (u or {}).keys() if k not in ("id", "name")]) == set() for u in (_pushed_bundle.get("units") or [])), "fill bundle units minimal"
            _ptodos = _pushed_bundle.get("todos") or []
            assert any(t.get("id") == _cloud_todo["id"] and t.get("title", "").startswith("自检云端待办") and t.get("content") == "云端通知内容" and t.get("all_members") is True and t.get("updated_at") for t in _ptodos), "fill bundle cloud todos: %s" % _ptodos
            assert not any(t.get("id") == _cloud_todo_off["id"] for t in _ptodos), "fill bundle excludes disabled todo"
            assert _push_res.get("todos") == len(_ptodos) and (_fs.get_cloud_settings().get("last_push") or {}).get("todos") == len(_ptodos), "fill cloud push todos meta: %s" % (_fs.get_cloud_settings().get("last_push") or {})
            _fs.delete_todo(_cloud_todo["id"])
            _fs.delete_todo(_cloud_todo_off["id"])
            result["checks"].append("fill_cloud_announcement_push")

            # APK 更新地址：云端绝对链接（.apk 直链 / 发布页）、本地缺失回退、局域网默认
            import tempfile as _ftemp
            import shutil as _fshutil
            import fill_server as _fsrv
            _orig_dd = db.DATA_DIR
            _tmp_apk = _ftemp.mkdtemp(prefix="xf_apk_selftest_")
            try:
                os.makedirs(os.path.join(_tmp_apk, "fill"))
                _ai_path = os.path.join(_tmp_apk, "fill", "apk_info.json")
                with open(_ai_path, "w", encoding="utf-8") as _fh:
                    _json.dump({"versionCode": 9, "versionName": "9.9.9", "notes": "自检",
                                "url": "https://github.com/ichq1069/inspection-records/releases/download/v9.9.9/app.apk"}, _fh, ensure_ascii=False)
                db.DATA_DIR = _tmp_apk
                _au = _fsrv._apk_update_info()
                assert _au and _au["versionCode"] == 9 and _au["url"].startswith("https://github.com/") and _au["size"] == 0, "fill apk update absolute url: %s" % _au
                with open(_ai_path, "w", encoding="utf-8") as _fh:
                    _json.dump({"versionCode": 10, "versionName": "10.0.0", "url": "https://github.com/ichq1069/inspection-records/releases/latest"}, _fh, ensure_ascii=False)
                _au2 = _fsrv._apk_update_info()
                assert _au2 and _au2["url"].endswith("/releases/latest"), "fill apk update page url: %s" % _au2
                with open(_ai_path, "w", encoding="utf-8") as _fh:
                    _json.dump({"versionCode": 11, "versionName": "11.0.0"}, _fh, ensure_ascii=False)
                assert _fsrv._apk_update_info() is None, "fill apk update local missing"
                with open(os.path.join(_tmp_apk, "fill", "队员填报.apk"), "wb") as _fh:
                    _fh.write(b"PK" + b"0" * 1024)
                _au3 = _fsrv._apk_update_info()
                assert _au3 and _au3["url"] == "/fill/app.apk" and _au3["size"] > 1024, "fill apk update local default: %s" % _au3
            finally:
                db.DATA_DIR = _orig_dd
                _fshutil.rmtree(_tmp_apk, ignore_errors=True)
            result["checks"].append("fill_apk_update_url")

            # 表单设计页模板级单位配额 / 复制 / 模板包 / 与发布同步
            _dq_units = [_hu_a, _hu_b]
            _dq_fields = [
                {"id": "f_dqtxt", "label": "说明", "type": "text", "required": True},
                {"id": "f_dqunit", "label": "受检单位", "type": "unit", "required": True},
            ]
            _dq_tpl = db.create_template("自检设计配额_%d" % _fts, "自检", _dq_fields,
                                         unit_quota={"enabled": True, "per_unit": 2, "units": _dq_units, "field_id": "f_dqunit"})
            _dq_tid = _dq_tpl["id"]
            cleanup_template_ids.append(_dq_tid)
            assert (_dq_tpl.get("unit_quota") or {}).get("enabled") is True and _dq_tpl["unit_quota"]["per_unit"] == 2, "design template quota create: %s" % _dq_tpl.get("unit_quota")
            _dq_pub = _fs.publish_form(_dq_tid)
            assert _dq_pub.get("created"), "design quota publish create"
            _dq_fid = _dq_pub["form_id"]
            _dq_chk = _fs.check_forms({}, _fuh, member={"id": _f_mid, "name": "自检"})
            _dq_uq = (_dq_chk.get("unit_quotas") or {}).get(_dq_fid) or {}
            assert _dq_uq.get("enabled") is True and int(_dq_uq.get("limit") or 0) == 2 and _dq_uq.get("units") == _dq_units and _dq_uq.get("field_id") == "f_dqunit", "design quota publish initial: %s" % _dq_uq
            # 修改模板配额（字段未变、hash 不变）→ 发布同步配额但不升版本
            _dq_saved = db.update_template(_dq_tid, "自检设计配额_%d" % _fts, "自检", _dq_fields,
                                           unit_quota={"enabled": True, "per_unit": 1, "units": [], "field_id": "f_dqunit"})
            assert _dq_saved["unit_quota"]["per_unit"] == 1 and _dq_saved["unit_quota"]["units"] == [], "design template quota update"
            _dq_pub2 = _fs.publish_form(_dq_tid, apply_unit_quota=True)
            assert not _dq_pub2.get("changed") and _dq_pub2.get("unit_quota_updated") is True and _dq_pub2.get("version") == 1, "design quota publish apply w/o bump: %s" % _dq_pub2
            _dq_chk2 = _fs.check_forms({_dq_fid: 1}, _fuh, member={"id": _f_mid, "name": "自检"})
            _dq_uq2 = (_dq_chk2.get("unit_quotas") or {}).get(_dq_fid) or {}
            assert int(_dq_uq2.get("limit") or 0) == 1 and _hu_a in (_dq_uq2.get("units") or []), "design quota publish applied: %s" % _dq_uq2
            # 填报设置页保存配额 → 反向同步到模板配置
            _fs.update_form_settings(_dq_tid, assign_all=True, member_ids=[], quota_per_member=0, auto_sync=True,
                                     unit_quota_enabled=True, unit_quota_per_unit=3, unit_quota_units=[_hu_b], unit_field_id="f_dqunit")
            _dq_tpl2 = db.get_template(_dq_tid)
            assert _dq_tpl2["unit_quota"]["per_unit"] == 3 and _dq_tpl2["unit_quota"]["units"] == [_hu_b], "fill settings sync back template quota: %s" % _dq_tpl2.get("unit_quota")
            # 复制模板携带配额（字段 ID 重映射）
            _dq_dup = db.duplicate_template(_dq_tid)
            cleanup_template_ids.append(_dq_dup["id"])
            _dq_dup_uq = _dq_dup.get("unit_quota") or {}
            _dq_dup_unit_ids = [f["id"] for f in _dq_dup["fields"] if f.get("type") == "unit"]
            assert _dq_dup_uq.get("enabled") is True and _dq_dup_uq.get("per_unit") == 3 and _dq_dup_uq.get("field_id") in _dq_dup_unit_ids, "duplicate template quota: %s" % _dq_dup_uq
            # 模板包导出 / 导入携带配额
            _dq_pkg = db.export_template_package(_dq_tid, include_records=False)
            assert (_dq_pkg["template"].get("unit_quota") or {}).get("per_unit") == 3, "template package quota export"
            _dq_imp = db.import_template_package(_dq_pkg)
            cleanup_template_ids.append(_dq_imp["template_id"])
            _dq_imp_tpl = db.get_template(_dq_imp["template_id"])
            assert _dq_imp_tpl["unit_quota"]["enabled"] is True and _dq_imp_tpl["unit_quota"]["per_unit"] == 3, "template package quota import: %s" % _dq_imp_tpl.get("unit_quota")
            try:
                db.create_template("自检设计配额非法_%d" % _fts, "", [{"id": "f_onlytext", "label": "说明", "type": "text"}],
                                   unit_quota={"enabled": True, "per_unit": 1, "units": [], "field_id": ""})
                raise AssertionError("design quota without unit field should fail")
            except ValueError:
                pass
            result["checks"].append("fill_template_quota_design")

            # 我的提交回拉 + 编辑已同步记录（修订 / 配额排除自身 / 过期校验 / 版本升级 / 附件元数据）
            _rv_member = {"id": _f_mid, "name": "自检"}
            _rv_tpl = db.create_template("自检修订表单_%d" % _fts, "自检", _dq_fields,
                                         unit_quota={"enabled": True, "per_unit": 1, "units": _dq_units, "field_id": "f_dqunit"})
            _rv_tid = _rv_tpl["id"]
            cleanup_template_ids.append(_rv_tid)
            _rv_pub = _fs.publish_form(_rv_tid)
            _rv_fid = _rv_pub["form_id"]
            _fs.update_form_settings(_rv_tid, assign_all=True, member_ids=[], quota_per_member=99, auto_sync=True,
                                     unit_quota_enabled=True, unit_quota_per_unit=1, unit_quota_units=_dq_units, unit_field_id="f_dqunit")
            _rv_u1 = str(_fuuid.uuid4())
            _rv_rec1 = {"record_uid": _rv_u1, "form_id": _rv_fid, "form_version": 1, "filled_at": "2026-12-25T12:00:00+08:00",
                        "data": {"f_dqtxt": "初始", "f_dqunit": {"name": _hu_a, "address": "", "contact": "", "phone": ""}}}
            _rv_res1 = _fs.receive_record(_rv_member, _rv_rec1)
            assert _rv_res1["status"] == "accepted" and _rv_res1.get("record_id"), "revise base accepted: %s" % _rv_res1
            _rv_rid = _rv_res1["record_id"]
            created_ids.append(_rv_rid)
            _rv_stamp = db.get_record(_rv_rid).get("updated_at") or db.get_record(_rv_rid)["updated_at"]
            # 修改自身（同单位同人）：配额均排除自身 → 允许
            _rv_edit1 = dict(_rv_rec1, revise=True, base_stamp=_rv_stamp,
                             data={"f_dqtxt": "修改1", "f_dqunit": {"name": _hu_a, "address": "", "contact": "", "phone": ""}})
            _rv_r1 = _fs.receive_record(_rv_member, _rv_edit1)
            assert _rv_r1["status"] == "updated" and _rv_r1["record_id"] == _rv_rid, "revise same unit accepted: %s" % _rv_r1
            assert db.get_record(_rv_rid)["data"]["f_dqtxt"] == "修改1", "revise record data updated"
            assert (_fs.get_submission(_rv_u1).get("revised_at") or ""), "revise submission revised_at"
            _rv_stamp = db.get_record(_rv_rid)["updated_at"]
            # 改到 B 单位（B 空闲）→ 允许，A 名额释放
            _rv_edit2 = dict(_rv_rec1, revise=True, base_stamp=_rv_stamp,
                             data={"f_dqtxt": "修改2", "f_dqunit": {"name": _hu_b, "address": "", "contact": "", "phone": ""}})
            _rv_r2 = _fs.receive_record(_rv_member, _rv_edit2)
            assert _rv_r2["status"] == "updated", "revise move to B accepted: %s" % _rv_r2
            _rv_stamp = db.get_record(_rv_rid)["updated_at"]
            _rv_chk = _fs.check_forms({_rv_fid: 1}, _fuh, member=_rv_member)
            _rv_uq = (_rv_chk.get("unit_quotas") or {}).get(_rv_fid) or {}
            assert int((_rv_uq.get("used") or {}).get(_hu_a) or 0) == 0 and int((_rv_uq.get("used") or {}).get(_hu_b) or 0) == 1, "revise unit counts moved: %s" % (_rv_uq.get("used") or {})
            # A 已释放 → 再提交一条 A 成功；此时把第一条改回 A 应超限且原记录不变
            _rv_u2 = str(_fuuid.uuid4())
            _rv_rec2 = {"record_uid": _rv_u2, "form_id": _rv_fid, "form_version": 1, "filled_at": "2026-12-25T12:10:00+08:00",
                        "data": {"f_dqtxt": "第二条A", "f_dqunit": {"name": _hu_a, "address": "", "contact": "", "phone": ""}}}
            _rv_res2 = _fs.receive_record(_rv_member, _rv_rec2)
            assert _rv_res2["status"] == "accepted", "revise freed A accepted new: %s" % _rv_res2
            created_ids.append(_rv_res2["record_id"])
            _rv_edit3 = dict(_rv_rec1, revise=True, base_stamp=_rv_stamp,
                             data={"f_dqtxt": "改回A", "f_dqunit": {"name": _hu_a, "address": "", "contact": "", "phone": ""}})
            _rv_r3 = _fs.receive_record(_rv_member, _rv_edit3)
            assert _rv_r3["status"] == "rejected" and _rv_r3["code"] == "UNIT_QUOTA_EXCEEDED", "revise to full unit rejected: %s" % _rv_r3
            assert db.get_record(_rv_rid)["data"]["f_dqtxt"] == "修改2" and _fs.get_submission(_rv_u1)["status"] == "accepted", "rejected revise keeps accepted intact"
            # 管理员 / 其他设备改过 → STALE_RECORD
            with db.connect() as _rvc:
                _rvc.execute("UPDATE records SET updated_at='2099-01-01 00:00:00' WHERE id=?", (_rv_rid,))
            _rv_r4 = _fs.receive_record(_rv_member, dict(_rv_rec1, revise=True, base_stamp=_rv_stamp,
                                                          data={"f_dqtxt": "过期修改", "f_dqunit": {"name": _hu_b, "address": "", "contact": "", "phone": ""}}))
            assert _rv_r4["status"] == "rejected" and _rv_r4["code"] == "STALE_RECORD", "revise stale rejected: %s" % _rv_r4
            assert db.get_record(_rv_rid)["data"]["f_dqtxt"] == "修改2", "stale revise keeps data"
            _rv_stamp = db.get_record(_rv_rid)["updated_at"]
            # 校验失败（必填为空）不破坏原已接收记录
            _rv_r5 = _fs.receive_record(_rv_member, dict(_rv_rec1, revise=True, base_stamp=_rv_stamp,
                                                          data={"f_dqtxt": "", "f_dqunit": {"name": _hu_b, "address": "", "contact": "", "phone": ""}}))
            assert _rv_r5["status"] == "rejected" and _rv_r5["code"] == "INVALID_DATA", "revise invalid rejected: %s" % _rv_r5
            assert _fs.get_submission(_rv_u1)["status"] == "accepted", "invalid revise keeps accepted"
            # 其他队员不能修改
            _rv_r6 = _fs.receive_record({"id": 999999, "name": "其他"}, dict(_rv_rec1, revise=True, base_stamp=_rv_stamp,
                                                                           data={"f_dqtxt": "越权", "f_dqunit": {"name": _hu_b, "address": "", "contact": "", "phone": ""}}))
            assert _rv_r6["status"] == "rejected" and _rv_r6["code"] == "FORBIDDEN", "revise forbidden: %s" % _rv_r6
            # 表单升级 v2（新增字段）：按新版本快照修订成功且记录字段更新
            _rv_fields2 = list(_dq_fields) + [{"id": "f_dqnew", "label": "新增项", "type": "text", "required": False}]
            db.update_template(_rv_tid, "自检修订表单_%d" % _fts, "自检", _rv_fields2,
                               unit_quota={"enabled": True, "per_unit": 1, "units": _dq_units, "field_id": "f_dqunit"})
            _rv_pub2 = _fs.publish_form(_rv_tid, apply_unit_quota=True)
            assert _rv_pub2["changed"] and _rv_pub2["version"] == 2, "revise form upgrade v2: %s" % _rv_pub2
            _rv_edit_v2 = {"record_uid": _rv_u1, "form_id": _rv_fid, "form_version": 2, "revise": True, "base_stamp": _rv_stamp,
                           "filled_at": "2026-12-25T12:00:00+08:00",
                           "data": {"f_dqtxt": "v2修改", "f_dqnew": "新增值", "f_dqunit": {"name": _hu_b, "address": "", "contact": "", "phone": ""}}}
            _rv_r7 = _fs.receive_record(_rv_member, _rv_edit_v2)
            assert _rv_r7["status"] == "updated" and _rv_r7["record_id"] == _rv_rid, "revise on form v2 accepted: %s" % _rv_r7
            _rv_rec_v2 = db.get_record(_rv_rid)
            assert _rv_rec_v2["data"].get("f_dqnew") == "新增值" and _rv_rec_v2["data"].get("f_dqtxt") == "v2修改", "revise v2 record data"
            assert int(_fs.get_submission(_rv_u1)["form_version"]) == 2, "revise submission form_version v2"
            # 我的提交回拉：包含修订后记录 / 表单快照 / 附件 remote 元数据
            _rv_mine = _fs.my_submissions(_f_mid)
            _rv_item = next((x for x in _rv_mine if x["record_uid"] == _rv_u1), None)
            assert _rv_item is not None and _rv_item["form_version"] == 2 and _rv_item["data"].get("f_dqnew") == "新增值", "my submissions revised item: %s" % _rv_item
            assert _rv_item.get("record_updated_at") and (_rv_item.get("form") or {}).get("fields"), "my submissions item meta"
            _rv_att_item = next((x for x in _rv_mine if x["record_uid"] == _ru1["record_uid"]), None)
            assert _rv_att_item is not None and _rv_att_item["data"].get("f_fimg") and _rv_att_item["data"]["f_fimg"][0].get("remote") is True, "my submissions attachment remote meta"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/my/submissions", b"{}", _fjson2)
            assert _fst == 200 and any(x.get("record_uid") == _rv_u1 for x in (_json.loads(_fbd).get("items") or [])), "my submissions api: %s" % _fbd[:160]
            result["checks"].append("fill_my_submissions_revise")

            # JSON 单位库脱敏（仅 id + 名称）+ 同步入库按名称从主程序单位库补全地址/联系人/电话
            _priv_pkg = _fs.export_package(_f_tpl_id)
            _priv_bundle = _fs.export_bundle()
            for _pu in (list(_priv_pkg.get("units") or []) + list(_priv_bundle.get("units") or [])):
                assert set(_pu.keys()) == {"id", "name"}, "json units minimal keys: %s" % _pu
                assert _pu.get("id") is not None and _pu.get("name"), "json units id/name: %s" % _pu
            _priv_tpl = db.create_template("自检脱敏补全_%d" % _fts, "自检", [
                {"id": "f_ptxt", "label": "说明", "type": "text", "required": True},
                {"id": "f_punit", "label": "受检单位", "type": "unit", "required": True},
            ])
            cleanup_template_ids.append(_priv_tpl["id"])
            _priv_pub = _fs.publish_form(_priv_tpl["id"])
            _priv_uid = str(_fuuid.uuid4())
            _priv_res = _fs.receive_record(_rv_member, {
                "record_uid": _priv_uid, "form_id": _priv_pub["form_id"], "form_version": 1,
                "filled_at": "2026-12-25T13:00:00+08:00",
                "data": {"f_ptxt": "只填单位名", "f_punit": {"name": _hu_a, "address": "", "contact": "", "phone": ""}}})
            assert _priv_res["status"] == "accepted", "json privacy enrich accepted: %s" % _priv_res
            created_ids.append(_priv_res["record_id"])
            _priv_rec = db.get_record(_priv_res["record_id"])
            _priv_u = _priv_rec["data"].get("f_punit") or {}
            assert _priv_u.get("address") == "自检路" and _priv_u.get("contact") == "自检" and _priv_u.get("phone") == "13800000000", "enrich unit from library: %s" % _priv_u
            result["checks"].append("fill_json_units_privacy")

            # 待办事项：创建 / 分配过滤 / 同步接口 / 完成回执 / 停用删除 / 心跳字段
            _td1 = _fs.create_todo("自检待办一_%d" % _fts, "请完成自检任务", "2099-12-31", [], True)
            _td2 = _fs.create_todo("自检待办二_%d" % _fts, "仅指定队员", "", [999999], True)
            _td_admin = _fs.list_todos_admin()
            assert any(x["id"] == _td1["id"] and x["all_members"] for x in _td_admin), "todo admin list"
            _td_list = _fs.todos_for_member(_f_mid)
            assert any(x["id"] == _td1["id"] and not x["done"] for x in _td_list) and not any(x["id"] == _td2["id"] for x in _td_list), "todo member filter"
            _td_sig1 = _fs.todos_signature(_f_mid)
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/todos", b"{}", _fjson2)
            _td_resp = _json.loads(_fbd)
            assert _fst == 200 and any(x["id"] == _td1["id"] for x in _td_resp["items"]) and _td_resp.get("ver") == _td_sig1, "todo sync api"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/todos/done", _json.dumps({"id": _td1["id"], "done": True}).encode("utf-8"), _fjson2)
            _td_done = _json.loads(_fbd)
            assert _fst == 200 and _td_done.get("item") and _td_done["item"]["done"] is True, "todo done api: %s" % _td_done
            _td_sig2 = _fs.todos_signature(_f_mid)
            assert _td_sig2 != _td_sig1, "todo signature changes on done"
            assert next(x for x in _fs.todos_for_member(_f_mid) if x["id"] == _td1["id"])["done"] is True, "todo done persisted"
            _td_bad = _fs.mark_todo_done(_f_mid, _td2["id"], True)
            assert not _td_bad.get("ok") and _td_bad.get("code") == "TODO_NOT_FOUND", "todo not assigned rejected"
            _fs.update_todo(_td1["id"], "自检待办一改_%d" % _fts, "更新说明", "", [], True)
            assert any(x["id"] == _td1["id"] and x["title"].startswith("自检待办一改") for x in _fs.todos_for_member(_f_mid)), "todo updated"
            _fs.update_todo(_td1["id"], "自检待办一改_%d" % _fts, "更新说明", "", [], False)
            assert not any(x["id"] == _td1["id"] for x in _fs.todos_for_member(_f_mid)), "todo disabled hidden"
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/heartbeat", _json.dumps({"pending": 0}).encode("utf-8"), _fjson2)
            _td_beat = _json.loads(_fbd)
            assert "todos_ver" in _td_beat and "returns_unseen" in _td_beat, "heartbeat todo/returns fields"
            assert _fs.delete_todo(_td1["id"]) and _fs.delete_todo(_td2["id"]), "todo delete"
            result["checks"].append("fill_todos_sync")

            # 配额完成情况（单位配额 / 每人配额）
            _qp = _fs.quota_progress(_rv_tid)
            assert _qp["unit_quota"]["enabled"] and _qp["unit_quota"]["per_unit"] == 1, "quota progress config: %s" % _qp.get("unit_quota")
            assert _qp["units_total"] == 2 and _qp["units_filled"] == 2 and _qp["units_full"] == 2, "quota progress totals: %s" % {k: _qp.get(k) for k in ("units_total", "units_filled", "units_full")}
            _qp_map = {u["name"]: u for u in _qp["units"]}
            assert _qp_map[_hu_a]["used"] == 1 and _qp_map[_hu_a]["full"] is True and _qp_map[_hu_a]["entries"][0]["record_id"], "quota progress unit A: %s" % _qp_map.get(_hu_a)
            assert _qp_map[_hu_b]["used"] == 1 and _qp_map[_hu_b]["full"] is True, "quota progress unit B"
            assert _qp["accepted_total"] == 2 and any(m["member_id"] == _f_mid and m["used"] == 2 for m in _qp["members"]), "quota progress member stats"
            result["checks"].append("fill_quota_progress")

            try:
                db.delete_template(_f_tpl_id)
                raise AssertionError("fill template delete should be blocked")
            except ValueError:
                pass
            result["checks"].append("fill_template_delete_guard")

            app.show_page("fill", _force=True)
            root.update()
            _fpage = app.current_obj
            assert getattr(_fpage, "trees", None) and "forms" in _fpage.trees and "members" in _fpage.trees and "inbox" in _fpage.trees and "todos" in _fpage.trees, "fill page ui"
            assert hasattr(_fpage, "btn_quota_progress") and hasattr(_fpage, "btn_todo_edit"), "fill page quota/todo buttons"
            result["checks"].append("fill_page_ui")

            # 表单设计页：模板级单位配额入口与状态显示
            app.show_page("design", template_id=_f_tpl_id, _force=True)
            root.update()
            _dpage = app.current_obj
            assert hasattr(_dpage, "btn_quota") and hasattr(_dpage, "quota_label"), "design quota ui"
            assert "单位配额" in str(_dpage.btn_quota.cget("text")) and "每单位限填" in str(_dpage.quota_label.cget("text")), "design quota label: %s" % _dpage.quota_label.cget("text")
            result["checks"].append("fill_design_quota_ui")

            # v2.2.14：配额已满强制推送 + 管理员合并 / 删除 + 队员端新增单位同步 + 营业执照代码
            _qc_suf = int(time.time() * 1000)
            _qc_unit = "自检冲突单位_%d" % _qc_suf
            _qc_lic = "91320100MA1SELF001"
            _qc_u0 = db.create_unit(_qc_unit, "联系人甲", "13800000001", "冲突路1号", "自检", tags=["重点"], license_code=_qc_lic)
            unit_ids_cleanup.append(_qc_u0["id"])
            assert db.get_unit_by_name(_qc_unit)["license_code"] == _qc_lic, "unit license_code"
            assert any(u["id"] == _qc_u0["id"] for u in db.list_units(_qc_lic)), "unit search by license_code"
            _qc_tpl = db.create_template("自检配额冲突_%d" % _qc_suf, "自检", [
                {"id": "f_qcu", "label": "受检单位", "type": "unit", "required": True},
                {"id": "f_qca", "label": "检查情况", "type": "text"},
                {"id": "f_qcb", "label": "备注", "type": "text"},
            ])
            cleanup_template_ids.append(_qc_tpl["id"])
            _qc_pub = _fs.publish_form(_qc_tpl["id"])
            _fs.update_form_settings(_qc_tpl["id"], assign_all=True, member_ids=[], quota_per_member=0, auto_sync=True,
                                     unit_quota_enabled=True, unit_quota_per_unit=1, unit_quota_units=[_qc_unit],
                                     unit_field_id="f_qcu")
            _qc_chk0 = _fs.check_forms({}, _fs.units_hash(), member={"id": _f_mid, "name": "自检"})
            _qc_form = next((f for f in _qc_chk0["forms"] if f["id"] == _qc_pub["form_id"]), None)
            assert _qc_form is not None and (_qc_form.get("unit_quota") or {}).get("enabled") is True, "quota conflict form snapshot: %s" % (_qc_form or {})
            _qc_fver = int(_qc_form["version"])
            _qc_prev = db.create_record(_qc_tpl["id"], {
                "f_qcu": {"name": _qc_unit, "address": "", "contact": "", "phone": ""},
                "f_qca": "前期A", "f_qcb": "前期B"})
            created_ids.append(_qc_prev["id"])

            def _qc_rec(uid, a, b, force=False):
                r = {"record_uid": uid, "form_id": _qc_pub["form_id"], "form_version": _qc_fver,
                     "filled_at": "2026-12-26T06:00:00+08:00",
                     "data": {"f_qcu": {"name": _qc_unit, "address": "", "contact": "", "phone": ""}, "f_qca": a, "f_qcb": b}}
                if force:
                    r["force_quota"] = True
                return r

            _qc_member = {"id": _f_mid, "name": "自检队员"}
            _qc_uid_nf = "qc-no-force-%d" % _qc_suf
            _qc_r0 = _fs.receive_record(_qc_member, _qc_rec(_qc_uid_nf, "拒收A", "拒收B"))
            assert _qc_r0.get("status") == "rejected" and _qc_r0.get("code") == "UNIT_QUOTA_EXCEEDED", "quota full without force still rejected: %s" % _qc_r0
            _qc_u1 = "qc-force-1-%d" % _qc_suf
            _qc_r1 = _fs.receive_record(_qc_member, _qc_rec(_qc_u1, "新A1", "新B1", force=True))
            assert _qc_r1.get("status") == "accepted" and _qc_r1.get("quota_conflict") is True and _qc_r1.get("pending") is True and _qc_r1.get("record_id"), "force quota accepted: %s" % _qc_r1
            _qc_rid1 = int(_qc_r1["record_id"])
            assert db.unit_quota_usage_count(_qc_tpl["id"], "f_qcu", _qc_unit, form_id=_qc_pub["form_id"]) == 1, "conflict pending should not count quota"
            _qc_sub1 = _fs.get_submission(_qc_u1)
            assert _qc_sub1["status"] == "accepted" and int(_qc_sub1["conflict"]) == 1 and _qc_sub1.get("unit_name") == _qc_unit, "conflict submission row: %s" % _qc_sub1
            _qc_m1 = next((x for x in _fs.my_submissions(_f_mid) if x.get("record_uid") == _qc_u1), None)
            assert _qc_m1 is not None and int(_qc_m1.get("conflict") or 0) == 1 and _qc_m1.get("quota_conflict") is True and _qc_m1.get("record_deleted") is False, "my submissions conflict flags: %s" % _qc_m1
            _qc_ctx = _fs.get_quota_conflict_context(_qc_u1)
            assert _qc_ctx.get("unit_name") == _qc_unit and any(int(p["id"]) == int(_qc_prev["id"]) for p in _qc_ctx.get("prev_records") or []), "conflict ctx prev: %s" % (_qc_ctx.get("prev_records") or [])
            _qc_merge = _fs.resolve_quota_conflict(_qc_u1, "merge", existing_record_id=_qc_prev["id"],
                                                   choices={"f_qcu": "prev", "f_qca": "new", "f_qcb": "prev"})
            assert _qc_merge.get("ok") and int(_qc_merge["record_id"]) == int(_qc_prev["id"]), "merge result: %s" % _qc_merge
            _qc_gone1 = False
            try:
                db.get_record(_qc_rid1)
            except Exception:
                _qc_gone1 = True
            assert _qc_gone1, "merged new record should be purged"
            _qc_pd = db.get_record(_qc_prev["id"])
            assert _qc_pd["data"].get("f_qca") == "新A1" and _qc_pd["data"].get("f_qcb") == "前期B", "merge choices result: %s" % _qc_pd["data"]
            _qc_s1 = _fs.get_submission(_qc_u1)
            assert int(_qc_s1["conflict"]) == 0 and int(_qc_s1["record_id"]) == int(_qc_prev["id"]), "submission after merge: %s" % _qc_s1
            assert db.unit_quota_usage_count(_qc_tpl["id"], "f_qcu", _qc_unit, form_id=_qc_pub["form_id"]) == 1, "usage after merge"
            _qc_u2 = "qc-force-2-%d" % _qc_suf
            _qc_r2 = _fs.receive_record(_qc_member, _qc_rec(_qc_u2, "新A2", "新B2", force=True))
            assert _qc_r2.get("status") == "accepted" and _qc_r2.get("quota_conflict") is True, "force2 accepted: %s" % _qc_r2
            _qc_rid2 = int(_qc_r2["record_id"])
            _qc_del = _fs.resolve_quota_conflict(_qc_u2, "delete_new")
            assert _qc_del.get("ok") and _qc_del.get("record_id") is None, "delete_new result: %s" % _qc_del
            _qc_gone2 = False
            try:
                db.get_record(_qc_rid2)
            except Exception:
                _qc_gone2 = True
            assert _qc_gone2, "deleted new record should be purged"
            _qc_s2 = _fs.get_submission(_qc_u2)
            assert _qc_s2["status"] == "rejected" and int(_qc_s2["conflict"]) == 2 and not _qc_s2.get("record_id"), "submission after delete_new: %s" % _qc_s2
            _qc_m2 = next((x for x in _fs.my_submissions(_f_mid) if x.get("record_uid") == _qc_u2), None)
            assert _qc_m2 is not None and _qc_m2.get("record_deleted") is True and int(_qc_m2.get("conflict") or 0) == 2, "my submissions deleted flag: %s" % _qc_m2
            assert db.unit_quota_usage_count(_qc_tpl["id"], "f_qcu", _qc_unit, form_id=_qc_pub["form_id"]) == 1, "usage after delete_new"

            # 队员端新增单位同步到主程序（本地 local_units → 新增 / 补空字段 / 返回更新后的单位库）
            _qc_local_name = "队员新增单位_%d" % _qc_suf
            _qc_unit2 = "自检补全单位_%d" % _qc_suf
            _qc_u0b = db.create_unit(_qc_unit2, "", "", "", "", tags=[])
            unit_ids_cleanup.append(_qc_u0b["id"])
            _qc_http_name = "接口新增单位_%d" % _qc_suf
            _qc_chk = _fs.check_forms({}, "sha256:" + "0" * 64, member=_qc_member, local_units=[
                {"name": _qc_local_name, "contact": "王五", "phone": "13900000000", "address": "同步路1号", "license_code": "91320100MA1NEW001"},
                {"name": _qc_unit, "contact": "不应覆盖", "phone": "", "address": "", "license_code": "不应覆盖"},
                {"name": _qc_unit2, "contact": "补齐联系人", "phone": "13700000000", "address": "", "license_code": "91320100MA1FILL001"},
            ])
            _qc_lres = _qc_chk.get("local_units") or {}
            assert _qc_local_name in (_qc_lres.get("added") or []), "local_units added: %s" % _qc_lres
            assert _qc_unit2 in (_qc_lres.get("updated") or []) and _qc_unit not in (_qc_lres.get("updated") or []), "local_units updated: %s" % _qc_lres
            _qc_newu = db.get_unit_by_name(_qc_local_name)
            assert _qc_newu is not None and _qc_newu["license_code"] == "91320100MA1NEW001" and _qc_newu["note"] == "由队员端新增" and _qc_newu["contact"] == "王五", "local new unit saved: %s" % _qc_newu
            unit_ids_cleanup.append(_qc_newu["id"])
            _qc_exu = db.get_unit_by_name(_qc_unit)
            assert _qc_exu["contact"] == "联系人甲" and _qc_exu["license_code"] == _qc_lic, "existing unit not overwritten: %s" % _qc_exu
            _qc_fillu = db.get_unit_by_name(_qc_unit2)
            assert _qc_fillu["contact"] == "补齐联系人" and _qc_fillu["license_code"] == "91320100MA1FILL001", "existing unit empty fields filled: %s" % _qc_fillu
            assert _qc_chk.get("units") and any(u.get("name") == _qc_local_name and u.get("license_code") == "91320100MA1NEW001" for u in _qc_chk["units"]), "check_forms returns units with license"
            assert _qc_chk.get("units_hash") == _fs.units_hash(), "check_forms units_hash refreshed"
            _qc_http_body = _json.dumps({"forms": {}, "units_hash": "sha256:" + "0" * 64, "local_units": [
                {"name": _qc_http_name, "contact": "赵六", "phone": "13600000000", "address": "", "license_code": "91320100MA1HTTP01"}]}).encode("utf-8")
            _fst, _fhs, _fbd = _f_req("POST", "/api/fill/v1/forms/check", _qc_http_body, _fjson2)
            _qc_http_res = _json.loads(_fbd)
            assert _fst == 200 and _qc_http_name in ((_qc_http_res.get("local_units") or {}).get("added") or []) and _qc_http_res.get("units"), "forms/check local_units api: %s" % _fbd[:200]
            _qc_hu = db.get_unit_by_name(_qc_http_name)
            assert _qc_hu is not None and _qc_hu["license_code"] == "91320100MA1HTTP01", "http local unit saved: %s" % _qc_hu
            unit_ids_cleanup.append(_qc_hu["id"])
            assert any(u.get("id") == _qc_u0["id"] and u.get("license_code") == _qc_lic for u in db.export_units()), "export units license_code"
            assert all(set(u.keys()) <= {"id", "name"} for u in _fs.units_minimal()), "public units minimal still id+name"
            result["checks"].append("fill_quota_conflict")

            # v2.2.14：主程序配额冲突对话框 / 收件筛选与按钮 / 单位营业执照代码界面
            import quota_conflict_ui as _qcu
            import page_units as _pu_qc
            _qc_u3 = "qc-force-3-%d" % _qc_suf
            _qc_r3 = _fs.receive_record(_qc_member, _qc_rec(_qc_u3, "新A3", "新B3", force=True))
            assert _qc_r3.get("status") == "accepted" and _qc_r3.get("quota_conflict") is True, "force3 accepted: %s" % _qc_r3
            app.show_page("fill", _force=True)
            root.update()
            _qc_page = app.current_obj
            assert getattr(_qc_page, "btn_conflict", None) is not None, "fill page conflict button"
            _qc_page.switch_tab("inbox")
            _qc_page.inbox_status_var.set("配额冲突")
            _qc_page.reload_inbox()
            root.update()
            _qc_tree = _qc_page.trees["inbox"]
            _qc_row = next((s for s in _qc_page.submissions if s.get("record_uid") == _qc_u3), None)
            assert _qc_row is not None and _qc_page._inbox_state(_qc_row) == "配额冲突" and _qc_tree.exists(_qc_u3), "inbox conflict filter row"
            assert "配额冲突" in str(_qc_page.inbox_hint.cget("text")), "inbox hint conflict count: %s" % _qc_page.inbox_hint.cget("text")
            assert "已有前期数据" in _qc_page._inbox_msg(_qc_row, "配额冲突"), "inbox conflict msg"
            _qc_tree.selection_set(_qc_u3)
            root.update()
            assert str(_qc_page.btn_conflict["state"]) != "disabled", "conflict button enabled for single row"
            _qc_dlg = _qc_page.on_resolve_conflict()
            root.update()
            assert _qc_dlg is not None and not _qc_dlg.closed and len(_qc_dlg.prev_records) >= 1 and int(_qc_dlg.prev_records[0]["id"]) == int(_qc_prev["id"]), "conflict dialog opened: %s" % (_qc_dlg.prev_records if _qc_dlg else None)
            _qc_fids = [r["fid"] for r in _qc_dlg.rows]
            assert _qc_fids == ["f_qcu", "f_qca", "f_qcb"], "conflict dialog rows: %s" % _qc_fids
            assert len(_qc_dlg.tree.get_children()) == 3, "conflict dialog tree rows"
            _qc_dlg.set_all("prev")
            assert all(r["pick"] == "prev" for r in _qc_dlg.rows), "conflict dialog set all prev"
            _qc_dlg.set_all("new")
            assert all(r["pick"] == "new" for r in _qc_dlg.rows), "conflict dialog set all new"
            for _qi, _qr in enumerate(_qc_dlg.rows):
                if _qr["fid"] == "f_qcb":
                    assert _qc_dlg.toggle_row(_qi, force="prev") and _qc_dlg.rows[_qi]["pick"] == "prev", "conflict dialog toggle prev"
            assert _qc_dlg.rows[0]["pick"] == "new", "conflict dialog default new"
            _qc_dmerge = _qc_dlg.do_merge(confirm=False)
            root.update()
            assert _qc_dmerge and _qc_dmerge.get("action") == "merge" and int(_qc_dmerge["record_id"]) == int(_qc_prev["id"]) and _qc_dlg.closed, "dialog merge: %s" % _qc_dmerge
            _qc_pd2 = db.get_record(_qc_prev["id"])
            assert _qc_pd2["data"].get("f_qca") == "新A3" and _qc_pd2["data"].get("f_qcb") == "前期B", "dialog merge data: %s" % _qc_pd2["data"]
            assert str(_qc_page.btn_conflict["state"]) == "disabled", "conflict button disabled after resolve"
            _qc_u4 = "qc-force-4-%d" % _qc_suf
            _qc_r4 = _fs.receive_record(_qc_member, _qc_rec(_qc_u4, "新A4", "新B4", force=True))
            assert _qc_r4.get("status") == "accepted" and _qc_r4.get("quota_conflict") is True, "force4 accepted"
            _qc_rid4 = int(_qc_r4["record_id"])
            _qc_dlg2 = _qcu.QuotaConflictDialog(app, _qc_u4)
            root.update()
            assert _qc_dlg2.prev_records and _qc_dlg2.rows and _qc_dlg2.rows[1]["pick"] == "new", "dialog2 defaults to new non-empty"
            _qc_ddel = _qc_dlg2.do_delete_new(confirm=False)
            root.update()
            assert _qc_ddel and _qc_ddel.get("action") == "delete_new" and _qc_dlg2.closed, "dialog delete_new: %s" % _qc_ddel
            _qc_gone4 = False
            try:
                db.get_record(_qc_rid4)
            except Exception:
                _qc_gone4 = True
            assert _qc_gone4, "dialog delete_new purged record"
            _qc_u5 = "qc-force-5-%d" % _qc_suf
            _qc_r5 = _fs.receive_record(_qc_member, _qc_rec(_qc_u5, "新A5", "新B5", force=True))
            assert _qc_r5.get("status") == "accepted" and _qc_r5.get("quota_conflict") is True, "force5 accepted"
            _qc_rid5 = int(_qc_r5["record_id"])
            _qc_dlg3 = _qcu.QuotaConflictDialog(app, _qc_u5)
            root.update()
            _qc_drep = _qc_dlg3.do_replace_prev(confirm=False)
            root.update()
            assert _qc_drep and _qc_drep.get("action") == "replace_prev" and int(_qc_drep["record_id"]) == _qc_rid5 and _qc_dlg3.closed, "dialog replace_prev: %s" % _qc_drep
            _qc_old = db.get_record(_qc_prev["id"])
            assert _qc_old.get("deleted_at"), "replace_prev soft deletes prev record"
            _qc_new5 = db.get_record(_qc_rid5)
            assert int(_qc_new5.get("pending") or 0) == 0 and _qc_new5["data"].get("f_qca") == "新A5", "replace_prev new record confirmed: %s" % _qc_new5
            assert db.unit_quota_usage_count(_qc_tpl["id"], "f_qcu", _qc_unit, form_id=_qc_pub["form_id"]) == 1, "usage after replace_prev"
            _qc_m5 = next((x for x in _fs.my_submissions(_f_mid) if x.get("record_uid") == _qc_u5), None)
            assert _qc_m5 is not None and int(_qc_m5.get("record_id") or 0) == _qc_rid5 and int(_qc_m5.get("pending") or 0) == 0 and _qc_m5.get("record_deleted") is False, "my submissions after replace: %s" % _qc_m5

            app.show_page("units", _force=True)
            root.update()
            _qc_up = app.current_obj
            _qc_ud = _qc_up.on_add()
            root.update()
            assert "license_code" in _qc_ud.vars, "unit dialog license entry"
            _qc_ud_name = "自检执照弹窗单位_%d" % _qc_suf
            _qc_ud.vars["name"].set(_qc_ud_name)
            _qc_ud.vars["license_code"].set("91320100MA1UI0001")
            _qc_uds = _qc_ud.save()
            root.update()
            assert _qc_uds and _qc_uds.get("license_code") == "91320100MA1UI0001", "unit dialog license save: %s" % (_qc_uds or {})
            unit_ids_cleanup.append(_qc_uds["id"])
            _qc_up.reload()
            root.update()
            assert _qc_up.tree.exists(str(_qc_uds["id"])), "units page reload new license unit"
            _qc_vals = [str(x) for x in _qc_up.tree.item(str(_qc_uds["id"]), "values")]
            assert "91320100MA1UI0001" in _qc_vals, "units tree license column: %s" % _qc_vals
            _qc_xp = os.path.join(_tempfile_uio.gettempdir(), "selftest_units_lic_%s.xlsx" % _qc_suf)
            _qc_cp = os.path.join(_tempfile_uio.gettempdir(), "selftest_units_lic_%s.csv" % _qc_suf)
            cleanup_files.extend([_qc_xp, _qc_cp])
            _pu_qc.write_units_export_file(_qc_xp, db.export_units())
            _pu_qc.write_units_export_file(_qc_cp, db.export_units())
            from openpyxl import load_workbook as _lw_qc
            _qc_wb = _lw_qc(_qc_xp, read_only=True)
            _qc_hdr = [c.value for c in next(_qc_wb.active.iter_rows(min_row=1, max_row=1))]
            _qc_wb.close()
            assert "营业执照代码" in _qc_hdr, "units export xlsx header license: %s" % _qc_hdr
            _qc_xitems = _pu_qc.parse_units_import_file(_qc_xp)
            _qc_xi = next((it for it in _qc_xitems if str(it.get("id")) == str(_qc_uds["id"])), None)
            assert _qc_xi is not None and _qc_xi.get("license_code") == "91320100MA1UI0001", "units xlsx parse license: %s" % _qc_xi
            assert any(str(it.get("id")) == str(_qc_uds["id"]) and it.get("license_code") == "91320100MA1UI0001" for it in _pu_qc.parse_units_import_file(_qc_cp)), "units csv parse license"
            with open(_qc_cp, "w", encoding="utf-8-sig", newline="") as _qfh:
                _qfh.write("单位名称,统一社会信用代码,联系人\n自检别名执照单位_%s,91320100MA1ALIAS1,钱七\n" % _qc_suf)
            _qc_alias = _pu_qc.parse_units_import_file(_qc_cp)
            assert _qc_alias and _qc_alias[0].get("license_code") == "91320100MA1ALIAS1" and _qc_alias[0].get("name") == "自检别名执照单位_%s" % _qc_suf, "units import license alias: %s" % _qc_alias
            result["checks"].append("quota_conflict_ui")
        finally:
            try:
                _fs.set_auto_import(_f_orig_auto)
            except Exception:
                pass
            try:
                _fs.set_fill_sync_enabled(_f_orig_sync)
            except Exception:
                pass
            try:
                if _f_orig_cloud is None:
                    db.delete_meta("fill_cloud")
                else:
                    db.set_meta("fill_cloud", _f_orig_cloud)
                if _f_orig_cloud_last is None:
                    db.delete_meta("fill_cloud_last")
                else:
                    db.set_meta("fill_cloud_last", _f_orig_cloud_last)
            except Exception:
                pass
            try:
                with db.connect() as _tc:
                    for _tdel in _tc.execute("SELECT id FROM fill_todos WHERE title LIKE '自检待办%' OR title LIKE '自检云端%'").fetchall():
                        _tc.execute("DELETE FROM fill_todo_receipts WHERE todo_id=?", (_tdel["id"],))
                        _tc.execute("DELETE FROM fill_todos WHERE id=?", (_tdel["id"],))
            except Exception:
                pass
            if _f_srv is not None:
                try:
                    _f_srv.stop()
                except Exception:
                    pass
            if _f_mid is not None:
                try:
                    with db.connect() as _fc:
                        _fc.execute("DELETE FROM fill_submissions WHERE member_id=?", (_f_mid,))
                        _fc.execute("DELETE FROM fill_pull_requests WHERE member_id=?", (_f_mid,))
                except Exception:
                    pass
                try:
                    _fs.delete_member(_f_mid)
                except Exception:
                    pass
            try:
                db.cleanup_unreferenced_attachments()
            except Exception:
                pass

        # 12.5) 自动计数字段（隐患数按具体隐患文本条数自动计算）
        _ac_fields = db.normalize_fields([
            {"id": "f_ac_src", "label": "具体隐患", "type": "textarea"},
            {"id": "f_ac_num", "label": "发现一般隐患（处）", "type": "number", "required": True, "auto_count_from": "f_ac_src", "default": "9"},
            {"id": "f_ac_txt", "label": "整改具体隐患", "type": "text"},
            {"id": "f_ac_num2", "label": "整改一般隐患（处）", "type": "number", "auto_count_from": "f_ac_txt"},
            {"id": "f_ac_bad", "label": "错误自动计数", "type": "number", "auto_count_from": "f_ac_num"},
            {"id": "f_ac_missing", "label": "缺失来源", "type": "number", "auto_count_from": "f_not_exist"},
        ])
        _ac_map = {x["id"]: x for x in _ac_fields}
        assert _ac_map["f_ac_num"].get("auto_count_from") == "f_ac_src", "auto count normalize keep"
        assert _ac_map["f_ac_num2"].get("auto_count_from") == "f_ac_txt", "auto count normalize text source"
        assert "auto_count_from" not in _ac_map["f_ac_bad"] and "auto_count_from" not in _ac_map["f_ac_missing"], "auto count normalize strip invalid"
        assert db.count_items_from_text("") == 0 and db.count_items_from_text("无") == 0 and db.count_items_from_text("暂无隐患。") == 0, "auto count empty/no"
        assert db.count_items_from_text("1. 疏散通道堵塞\n2. 灭火器过期") == 2, "auto count lines"
        assert db.count_items_from_text("1、甲\n2、乙\n3、丙") == 3, "auto count numbered"
        assert db.count_items_from_text("1.甲 2.乙") == 2 and db.count_items_from_text("1.5米") == 1, "auto count inline/single"
        assert db.count_items_from_text("甲；乙;丙") == 3, "auto count semicolon"
        _ac_tpl = db.create_template("自检自动计数模板_%d" % int(time.time() * 1000), "自检", _ac_fields)
        cleanup_template_ids.append(_ac_tpl["id"])
        _ac_rec = db.create_record(_ac_tpl["id"], {"f_ac_src": "1. 疏散通道堵塞\n2. 灭火器过期", "f_ac_num": 99, "f_ac_txt": "已整改"})
        created_ids.append(_ac_rec["id"])
        assert _ac_rec["data"]["f_ac_num"] == 2 and _ac_rec["data"]["f_ac_num2"] == 1, "auto count save recompute: %s" % _ac_rec["data"]
        _ac_rec0 = db.create_record(_ac_tpl["id"], {"f_ac_src": "无", "f_ac_num": 55, "f_ac_txt": ""})
        created_ids.append(_ac_rec0["id"])
        assert _ac_rec0["data"]["f_ac_num"] == 0 and _ac_rec0["data"]["f_ac_num2"] == 0, "auto count save zero: %s" % _ac_rec0["data"]
        _ac_pub = _fs.publish_form(_ac_tpl["id"])
        _ac_pkg = _fs.export_package(_ac_tpl["id"])
        _ac_pf = {x["id"]: x for x in _ac_pkg["form"]["fields"]}
        assert _ac_pf["f_ac_num"].get("auto_count_from") == "f_ac_src" and _ac_pf["f_ac_num2"].get("auto_count_from") == "f_ac_txt", "auto count publish snapshot"
        _fs.withdraw_form(_ac_tpl["id"])
        _ac_dlg = RecordFormDialog(app, _ac_tpl)
        try:
            assert str(_ac_dlg.widgets["f_ac_num"].cget("state")) == "readonly", "auto count num readonly"
            _ac_dlg.set_value("f_ac_src", "1. 甲\n2. 乙\n3. 丙")
            assert _ac_dlg.vars["f_ac_num"].get() == "3", "auto count gui recalc 3: %s" % _ac_dlg.vars["f_ac_num"].get()
            _ac_dlg.set_value("f_ac_src", "无")
            assert _ac_dlg.vars["f_ac_num"].get() == "0", "auto count gui recalc 0"
            _ac_dlg.set_value("f_ac_txt", "1.甲 2.乙")
            assert _ac_dlg.vars["f_ac_num2"].get() == "2", "auto count gui text"
        finally:
            try:
                _ac_dlg._close()
            except Exception:
                pass
        result["checks"].append("auto_count_fields")

        # 12.6) 配额统计表：按配额名单原顺序显示全部单位、已完成/未完成数与明细，Excel 导出留空未填单位
        _qss = int(time.time() * 1000)
        _qs_n1 = "丙小区_%d" % _qss
        _qs_n2 = "甲小区_%d" % _qss
        _qs_n3 = "乙小区_%d" % _qss
        _qs_tpl = db.create_template("自检配额统计表_%d" % _qss, "自检", [
            {"id": "f_qs_unit", "label": "受检小区", "type": "unit", "required": True},
            {"id": "f_qs_date", "label": "检查日期", "type": "date"},
            {"id": "f_qs_checker", "label": "检查人", "type": "text"},
            {"id": "f_qs_x", "label": "具体隐患", "type": "textarea"},
            {"id": "f_qs_w", "label": "发现一般隐患（处）", "type": "number", "auto_count_from": "f_qs_x"},
        ], unit_quota={"enabled": True, "per_unit": 1, "field_id": "f_qs_unit",
                       "units": [_qs_n1, _qs_n2, _qs_n3], "tags": []})
        cleanup_template_ids.append(_qs_tpl["id"])
        _qs_pub = _fs.publish_form(_qs_tpl["id"])
        _qs_r1 = db.create_record(_qs_tpl["id"], {"f_qs_unit": {"name": _qs_n2, "address": "", "contact": "", "phone": ""},
                                                  "f_qs_date": "2027-01-05", "f_qs_checker": "张三",
                                                  "f_qs_x": "1. 消防栓缺失\n2. 疏散通道堵塞"})
        _qs_r2 = db.create_record(_qs_tpl["id"], {"f_qs_unit": {"name": _qs_n3, "address": "", "contact": "", "phone": ""},
                                                  "f_qs_date": "2027-01-06", "f_qs_checker": "李四", "f_qs_x": "1. 应急灯损坏"})
        created_ids.extend([_qs_r1["id"], _qs_r2["id"]])
        _qs_stats = _fs.quota_stats(_qs_tpl["id"])
        assert _qs_stats["enabled"] and [r["name"] for r in _qs_stats["rows"]] == [_qs_n1, _qs_n2, _qs_n3], "quota stats order: %s" % [r["name"] for r in _qs_stats["rows"]]
        _qs_sum = _qs_stats["summary"]
        assert _qs_sum["total_units"] == 3 and _qs_sum["completed_units"] == 2 and _qs_sum["unfinished_units"] == 1 and _qs_sum["completed_count"] == 2 and _qs_sum["unfinished_count"] == 1, "quota stats summary: %s" % _qs_sum
        _qs_row_map = {r["name"]: r for r in _qs_stats["rows"]}
        assert _qs_row_map[_qs_n1]["status"] == "未完成" and _qs_row_map[_qs_n1]["used"] == 0 and _qs_row_map[_qs_n1]["unfinished_count"] == 1 and not _qs_row_map[_qs_n1]["entries"], "quota stats unfinished row: %s" % _qs_row_map[_qs_n1]
        assert _qs_row_map[_qs_n2]["status"] == "已完成" and _qs_row_map[_qs_n2]["unfinished_count"] == 0 and _qs_row_map[_qs_n2]["entries"][0]["data"].get("f_qs_checker") == "张三" and _qs_row_map[_qs_n2]["entries"][0]["data"].get("f_qs_w") == 2, "quota stats detail: %s" % _qs_row_map[_qs_n2]
        _qs_xlsx = os.path.join(_tempfile.gettempdir(), "selftest_quota_stats_%d.xlsx" % _qss)
        cleanup_files.append(_qs_xlsx)
        import quota_stats_io as _qs_io
        _qs_io.export_xlsx(_qs_xlsx, _qs_stats)
        _qs_wb = load_workbook(_qs_xlsx)
        try:
            assert _qs_wb.sheetnames[:3] == ["配额统计表", "统计汇总", "记录明细"], "quota stats sheets: %s" % _qs_wb.sheetnames
            _qs_ws = _qs_wb["配额统计表"]
            _qs_hdr = [c.value for c in next(_qs_ws.iter_rows(min_row=1, max_row=1))]
            assert _qs_hdr == ["记录ID", "受检小区", "检查日期", "检查人", "具体隐患", "发现一般隐患（处）"], "quota stats header: %s" % _qs_hdr
            assert _qs_ws.max_row == 4, "quota stats row count: %d" % _qs_ws.max_row
            _qs_blank_row = [c.value for c in next(_qs_ws.iter_rows(min_row=2, max_row=2))]
            assert _qs_blank_row[0] is None and _qs_blank_row[1] == _qs_n1 and all(v in (None, "") for v in _qs_blank_row[2:]), "quota stats blank row: %s" % _qs_blank_row
            _qs_done_row = [c.value for c in next(_qs_ws.iter_rows(min_row=3, max_row=3))]
            assert _qs_done_row[0] == _qs_r1["id"] and _qs_n2 in str(_qs_done_row[1]) and _qs_done_row[2] == "2027-01-05" and _qs_done_row[3] == "张三" and "消防栓缺失" in str(_qs_done_row[4]) and _qs_done_row[5] == 2, "quota stats done row: %s" % _qs_done_row
            _qs_done_row2 = [c.value for c in next(_qs_ws.iter_rows(min_row=4, max_row=4))]
            assert _qs_done_row2[0] == _qs_r2["id"] and _qs_n3 in str(_qs_done_row2[1]) and _qs_done_row2[2] == "2027-01-06" and _qs_done_row2[3] == "李四" and _qs_done_row2[5] == 1, "quota stats done row2: %s" % _qs_done_row2
            _qs_sumws = _qs_wb["统计汇总"]
            _qs_summap = {_qs_sumws.cell(row=r, column=1).value: _qs_sumws.cell(row=r, column=2).value for r in range(2, _qs_sumws.max_row + 1)}
            assert _qs_summap.get("已完成单位数") == 2 and _qs_summap.get("未完成单位数") == 1 and _qs_summap.get("配额单位总数") == 3, "quota stats summary sheet: %s" % _qs_summap
            assert _qs_wb["记录明细"].max_row == 3, "quota stats detail sheet rows: %d" % _qs_wb["记录明细"].max_row
        finally:
            _qs_wb.close()
        _qs_xp2 = os.path.join(_tempfile.gettempdir(), "selftest_quota_ops_%d.xlsx" % _qss)
        cleanup_files.append(_qs_xp2)
        import ops as _ops_mod
        _ops_mod.export_template_records(app, _qs_tpl["id"], fmt="xlsx", scope="all", use_dialog=False, path=_qs_xp2)
        _qs_wb2 = load_workbook(_qs_xp2)
        try:
            assert "配额统计表" in _qs_wb2.sheetnames, "quota ops export sheet: %s" % _qs_wb2.sheetnames
            _qs_ws2 = _qs_wb2["配额统计表"]
            assert _qs_ws2.max_row == 4 and [c.value for c in next(_qs_ws2.iter_rows(min_row=1, max_row=1))][:2] == ["记录ID", "受检小区"], "quota ops export layout"
            assert _qs_ws2.cell(row=2, column=2).value == _qs_n1 and _qs_ws2.cell(row=3, column=1).value == _qs_r1["id"], "quota ops export rows"
        finally:
            _qs_wb2.close()
        _fs.withdraw_form(_qs_tpl["id"])
        import page_fill as _pf_mod
        import page_records as _pr_mod
        import quota_stats_ui as _qs_ui
        assert hasattr(_pf_mod.FillPage, "on_quota_stats") and hasattr(_pf_mod.FillPage, "on_quota_progress"), "fill page quota stats method"
        assert callable(_qs_ui.open_quota_stats_dialog) and hasattr(_pr_mod.RecordsPage, "on_quota_stats"), "records page quota stats entry"
        result["checks"].append("quota_stats_table")

        # 12.7) 隐藏字段：设计保存 / 规范化 / 发布透传 / 主程序录入表单不显示且必填豁免 / 历史值保留
        _hss = int(time.time() * 1000)
        _h_fields = db.normalize_fields([
            {"id": "f_hs", "label": "可见来源", "type": "text"},
            {"id": "f_hh", "label": "隐藏必填", "type": "text", "required": True, "hidden": True, "default": "隐藏默认"},
            {"id": "f_hn", "label": "隐藏自动数", "type": "number", "hidden": True, "auto_count_from": "f_hs"},
        ])
        _h_map = {x["id"]: x for x in _h_fields}
        assert _h_map["f_hh"].get("hidden") is True and _h_map["f_hn"].get("hidden") is True and not _h_map["f_hs"].get("hidden"), "hidden normalize"
        _h_tpl = db.create_template("自检隐藏字段_%d" % _hss, "自检", _h_fields)
        cleanup_template_ids.append(_h_tpl["id"])
        _h_pub = _fs.publish_form(_h_tpl["id"])
        _h_pkg = _fs.export_package(_h_tpl["id"])
        _h_pf = {x["id"]: x for x in _h_pkg["form"]["fields"]}
        assert _h_pf["f_hh"].get("hidden") is True and _h_pf["f_hn"].get("hidden") is True and not _h_pf["f_hs"].get("hidden"), "hidden publish snapshot"
        _h_dlg = RecordFormDialog(app, _h_tpl)
        try:
            assert "f_hh" not in _h_dlg.vars and "f_hh" not in _h_dlg.widgets and "f_hn" not in _h_dlg.vars, "hidden field not rendered"
            _h_dlg.set_value("f_hs", "1.甲\n2.乙")
            _h_col = _h_dlg._collect()
            assert _h_col.get("f_hh") == "隐藏默认" and _h_col.get("f_hn") == 2 and _h_col.get("f_hs") == "1.甲\n2.乙", "hidden collect: %s" % _h_col
            assert _h_dlg.save(False), "hidden required field save"
        finally:
            try:
                _h_dlg._close()
            except Exception:
                pass
        _h_items = db.query_records(_h_tpl["id"]).get("items") or []
        assert _h_items, "hidden record saved"
        _h_rid = _h_items[0]["id"]
        created_ids.append(_h_rid)
        _h_rec = db.get_record(_h_rid)
        assert _h_rec["data"].get("f_hh") == "隐藏默认" and _h_rec["data"].get("f_hn") == 2, "hidden saved data: %s" % _h_rec["data"]
        _h_upd = db.update_record(_h_rid, {"f_hs": "1.甲\n2.乙\n3.丙"})
        assert _h_upd["data"].get("f_hh") == "隐藏默认" and _h_upd["data"].get("f_hn") == 3, "hidden preserved on update: %s" % _h_upd["data"]
        _h_edlg = RecordFormDialog(app, _h_tpl, mode="edit", record=_h_upd)
        try:
            assert "f_hh" not in _h_edlg.vars and _h_edlg._collect().get("f_hh") == "隐藏默认", "hidden edit preserve"
        finally:
            try:
                _h_edlg._close()
            except Exception:
                pass
        import lan_server as _lsrv
        _h_lan_keep = _lsrv._record_data_from_form({"fields": _h_fields}, {}, existing_data={"f_hh": "旧值"})
        assert _h_lan_keep.get("f_hh") == "旧值", "hidden lan preserve: %s" % _h_lan_keep
        _h_lan_new = _lsrv._record_data_from_form({"fields": _h_fields}, {})
        assert _h_lan_new.get("f_hh") == "隐藏默认", "hidden lan default: %s" % _h_lan_new
        _fs.withdraw_form(_h_tpl["id"])
        result["checks"].append("hidden_fields")

        # 12.8) 配额名单导入：表格/文本解析、与本地单位匹配预览、匹配沿用 / 未匹配新增、顺序保持
        _iss = int(time.time() * 1000)
        _iu = db.create_unit("自检配额已有单位_%d" % _iss, "原联系人", "13900000000", "原地址")
        _iname_match = _iu["name"]
        unit_ids_cleanup.append(_iu["id"])
        _iname_new = "自检配额新增单位_%d" % _iss
        import quota_import_ui as _qiu
        from openpyxl import Workbook as _WB
        _qpath = os.path.join(_tempfile.gettempdir(), "selftest_quota_names_%d.xlsx" % _iss)
        cleanup_files.append(_qpath)
        _qwb = _WB()
        _qws = _qwb.active
        _qws.title = "配额名单"
        _qws.append(["序号", "受检小区", "地址", "联系人", "联系电话"])
        _qws.append([1, _iname_match, "不应覆盖地址", "不应覆盖联系人", "13000000000"])
        _qws.append([2, _iname_new, "新地址1号", "新联系人", "13800000000"])
        _qwb.save(_qpath)
        _qwb.close()
        _qsheets = _qiu.load_quota_file(_qpath)
        assert len(_qsheets) == 1 and _qsheets[0][0] == "配额名单", "quota import sheet"
        _qinfo = _qiu.detect_sheet_info(_qsheets[0][1])
        assert _qinfo["header_row"] == 0 and _qinfo["name_col"] == 1, "quota import detect header"
        _qitems = _qiu.extract_quota_items(_qinfo)
        assert [x["name"] for x in _qitems] == [_iname_match, _iname_new], "quota import items: %s" % _qitems
        _qcls = _qiu.classify_items(_qitems)
        assert _qcls["total"] == 2 and _qcls["matched"] == 1 and _qcls["new"] == 1 and _qcls["rows"][0]["matched"] and not _qcls["rows"][1]["matched"], "quota import classify: %s" % _qcls
        _qadded, _qerrs = _qiu.add_unmatched_units(_qcls)
        assert _qadded == 1 and not _qerrs, "quota import add unmatched: %s %s" % (_qadded, _qerrs)
        _qnewunit = next((u for u in db.list_units() if u.get("name") == _iname_new), None)
        assert _qnewunit and _qnewunit.get("address") == "新地址1号" and _qnewunit.get("contact") == "新联系人", "quota import new unit fields"
        if _qnewunit:
            unit_ids_cleanup.append(_qnewunit["id"])
        _qm_unit = next((u for u in db.list_units() if u.get("name") == _iname_match), None)
        assert _qm_unit and _qm_unit.get("contact") == "原联系人" and _qm_unit.get("address") == "原地址", "quota import matched unit untouched"
        assert _qiu.compose_final_order(["旧甲", "旧乙"], [_iname_match, _iname_new], replace=True) == [_iname_match, _iname_new], "quota import replace order"
        assert _qiu.compose_final_order(["旧甲", "旧乙"], [_iname_new, "旧甲"], replace=False) == ["旧甲", "旧乙", _iname_new], "quota import append order"
        _qtxt = os.path.join(_tempfile.gettempdir(), "selftest_quota_names_%d.txt" % _iss)
        cleanup_files.append(_qtxt)
        with open(_qtxt, "w", encoding="utf-8") as _qfh:
            _qfh.write("甲小区_%d\n乙小区_%d\n甲小区_%d\n" % (_iss, _iss, _iss))
        _qtxt_info = _qiu.detect_sheet_info(_qiu.load_quota_file(_qtxt)[0][1])
        _qtxt_items = _qiu.extract_quota_items(_qtxt_info)
        assert [x["name"] for x in _qtxt_items] == ["甲小区_%d" % _iss, "乙小区_%d" % _iss], "quota import txt dedupe: %s" % _qtxt_items
        result["checks"].append("quota_import_names")

        # 12.9) 跨平台（Windows / UOS Linux）基础适配
        import windnd as _windnd_mod
        assert callable(T.open_external_path) and T.open_external_path("") is False, "cross-platform open path"
        assert _windnd_mod.clipboard_has_text() in (True, False), "windnd portability"
        assert os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(db.__file__)), "app.ico")), "app icon exists"
        result["checks"].append("cross_platform")

        # 12.10) 滚轮方向解析（Windows MouseWheel / Linux X11 Button-4 Button-5）
        class _Wev(object):
            pass
        _we4 = _Wev(); _we4.num = 4; _we4.delta = 0
        _we5 = _Wev(); _we5.num = 5; _we5.delta = 0
        _wew = _Wev(); _wew.num = None; _wew.delta = -120
        _weu = _Wev(); _weu.num = None; _weu.delta = 1
        assert T.wheel_delta(_we4) == 120.0 and T.wheel_delta(_we5) == -120.0, "wheel delta linux"
        assert T.wheel_delta(_wew) == -120.0 and T.wheel_delta(_weu) == 120.0, "wheel delta mousewheel"
        result["checks"].append("wheel_scroll")

        # 12.11) 本地离线升级：升级包校验 / 版本规则 / UOS 文件应用与备份 / Windows 更新计划与实际替换
        import app_upgrade as _au
        import hashlib as _hashlib
        import zipfile as _zipf
        _up_ts = int(time.time() * 1000)
        _utmp = _tempfile.gettempdir()
        assert _au.version_tuple("v2.2.24") == (2, 2, 24) and _au.version_tuple("2.2.9") < _au.version_tuple("2.2.24"), "upgrade version tuple"
        def _mk_up_zip(_zp, _plat, _files, _ver="99.0.0", _minver="", _notes="自检升级包"):
            _fm = [{"path": _rel, "size": len(_data), "sha256": _hashlib.sha256(_data).hexdigest()} for _rel, _data in _files.items()]
            _man = {"kind": "inspection-records-upgrade", "schema": 1, "app": "inspection-records",
                    "version": _ver, "platform": _plat, "min_version": _minver, "notes": _notes, "files": _fm}
            with _zipf.ZipFile(_zp, "w") as _zf:
                _zf.writestr("upgrade.json", _json.dumps(_man, ensure_ascii=False))
                for _rel, _data in _files.items():
                    _zf.writestr("payload/" + _rel, _data)
        _up_root = os.path.join(_utmp, "selftest_uos_up_%d" % _up_ts)
        os.makedirs(os.path.join(_up_root, "src"), exist_ok=True)
        with open(os.path.join(_up_root, "src", "old.py"), "w", encoding="utf-8") as _fh:
            _fh.write("OLD")
        with open(os.path.join(_up_root, "start_uos.sh"), "w", encoding="utf-8") as _fh:
            _fh.write("#!/usr/bin/env bash\necho old\n")
        cleanup_dirs.append(_up_root)
        _up_zip_uos = os.path.join(_utmp, "selftest_up_uos_%d.zip" % _up_ts)
        cleanup_files.append(_up_zip_uos)
        _mk_up_zip(_up_zip_uos, "uos", {
            "src/old.py": b"NEW",
            "src/new.py": b"NEWFILE",
            "start_uos.sh": b"#!/usr/bin/env bash\necho new\n",
        })
        _up_info = _au.inspect_package(_up_zip_uos, current_version=db.APP_VERSION, platform_name="uos")
        assert _up_info["version"] == "99.0.0" and _up_info["platform"] == "uos" and len(_up_info["files"]) == 3, "upgrade inspect uos"
        try:
            _au.inspect_package(_up_zip_uos, current_version=db.APP_VERSION, platform_name="win")
            raise AssertionError("upgrade platform mismatch not rejected")
        except _au.UpgradeError:
            pass
        for _curv, _frag in (("99.0.0", "无需"), ("100.0.0", "低于")):
            try:
                _au.inspect_package(_up_zip_uos, current_version=_curv, platform_name="uos")
                raise AssertionError("upgrade version check not rejected: " + _curv)
            except _au.UpgradeError as _ue:
                assert _frag in str(_ue), str(_ue)
        _up_zip_min = os.path.join(_utmp, "selftest_up_min_%d.zip" % _up_ts)
        cleanup_files.append(_up_zip_min)
        _mk_up_zip(_up_zip_min, "uos", {"src/old.py": b"NEW"}, _minver="98.0.0")
        try:
            _au.inspect_package(_up_zip_min, current_version=db.APP_VERSION, platform_name="uos")
            raise AssertionError("upgrade min_version gate not rejected")
        except _au.UpgradeError as _ue:
            assert "不低于" in str(_ue), str(_ue)
        assert _au.inspect_package(_up_zip_min, current_version="98.0.0", platform_name="uos")["version"] == "99.0.0", "upgrade min_version accept"
        try:
            _au._safe_rel("../evil")
            raise AssertionError("upgrade unsafe path not rejected")
        except _au.UpgradeError:
            pass
        _up_work = os.path.join(_utmp, "selftest_uos_up_work_%d" % _up_ts)
        cleanup_dirs.append(_up_work)
        _up_res = _au.apply_uos_package(_up_zip_uos, _up_info, app_root=_up_root, work_dir=_up_work)
        assert open(os.path.join(_up_root, "src", "old.py"), "r", encoding="utf-8").read() == "NEW", "upgrade uos apply old"
        assert open(os.path.join(_up_root, "src", "new.py"), "r", encoding="utf-8").read() == "NEWFILE", "upgrade uos apply new"
        assert "echo new" in open(os.path.join(_up_root, "start_uos.sh"), "r", encoding="utf-8").read(), "upgrade uos apply script"
        assert os.path.isfile(_up_res.get("backup_db") or "") and os.path.isfile(os.path.join(_up_work, "files_backup", "src", "old.py")), "upgrade uos backup"
        assert _up_res.get("restart_script", "").replace("\\", "/").endswith("/start_uos.sh"), "upgrade uos restart script"
        # Windows 更新计划 + 辅助进程替换（用假 exe 文件测试，不实际运行 exe）
        _up_win_tgt = os.path.join(_utmp, "selftest_win_target_%d.exe" % _up_ts)
        _up_win_upd = os.path.join(_utmp, "selftest_win_updater_%d.exe" % _up_ts)
        cleanup_files.extend([_up_win_tgt, _up_win_upd])
        with open(_up_win_tgt, "wb") as _fh:
            _fh.write(b"OLDEXE")
        with open(_up_win_upd, "wb") as _fh:
            _fh.write(b"UPDATER")
        _up_zip_win = os.path.join(_utmp, "selftest_up_win_%d.zip" % _up_ts)
        cleanup_files.append(_up_zip_win)
        _mk_up_zip(_up_zip_win, "win", {"检查记录管理.exe": b"NEWEXE"})
        _up_wi = _au.inspect_package(_up_zip_win, current_version=db.APP_VERSION, platform_name="win")
        _up_wwork = os.path.join(_utmp, "selftest_win_up_work_%d" % _up_ts)
        cleanup_dirs.append(_up_wwork)
        _up_prep = _au.prepare_windows_update(_up_zip_win, _up_wi, target_exe=_up_win_tgt, updater_source=_up_win_upd,
                                               work_dir=_up_wwork, wait_pid=0, restart=False)
        assert open(_up_prep["new_exe"], "rb").read() == b"NEWEXE" and open(_up_prep["updater"], "rb").read() == b"UPDATER", "upgrade win prepare"
        assert os.path.isfile(_up_prep.get("backup_db") or ""), "upgrade win db backup"
        assert _au.run_apply_upgrade(_up_prep["plan"]) == 0, "upgrade win apply exit"
        assert open(_up_win_tgt, "rb").read() == b"NEWEXE", "upgrade win target replaced"
        assert open(_up_prep["backup_exe"], "rb").read() == b"OLDEXE", "upgrade win old exe backed up"
        assert "升级完成" in open(_up_prep["plan_data"]["log"], "r", encoding="utf-8").read(), "upgrade win log"
        import page_settings as _ps_mod
        assert hasattr(_ps_mod.SettingsPage, "on_local_upgrade"), "upgrade settings entry"
        result["checks"].append("local_upgrade")

        # 12.12) 表单设计列表页 + UOS .desktop 快捷方式文本
        app.show_page("design", _force=True)
        root.update()
        _dp = app.current_obj
        assert getattr(_dp, "view_mode", "") == "list" and getattr(_dp, "_list_tree", None) is not None, "design list view"
        _dp_all = _dp._list_tree.get_children()
        assert len(_dp_all) == len(app.templates), "design list rows: %d != %d" % (len(_dp_all), len(app.templates))
        _dp.list_search_var.set(str(app.templates[0]["name"]))
        root.update()
        assert len(_dp._list_tree.get_children()) >= 1, "design list search"
        _dp.on_clear_list_search()
        root.update()
        _dp_iid = _dp._list_tree.get_children()[0]
        _dp_tid = int(_dp_iid)
        _dp._list_tree.selection_set(_dp_iid)
        root.update()
        _dp.on_open_list_selected()
        root.update()
        _dp2 = app.current_obj
        assert getattr(_dp2, "view_mode", "") == "editor" and _dp2.draft.get("id") == _dp_tid, "design open from list"
        _dp2.on_back_to_list()
        root.update()
        assert getattr(app.current_obj, "view_mode", "") == "list", "design back to list"
        import quick_access as _qa_mod
        _dicon = os.path.join(_tempfile.gettempdir(), "selftest_desktop_icon_%d.png" % _up_ts)
        with open(_dicon, "wb") as _dh:
            _dh.write(b"PNG")
        cleanup_files.append(_dicon)
        _dtxt = _qa_mod.build_desktop_entry("/tmp/测试表单.desktop", "/usr/bin/bash",
                                            '"/opt/app/start_uos.sh" --quick-form 3', "/opt/app",
                                            _dicon, "测试说明")
        assert "[Desktop Entry]" in _dtxt and "Exec=/usr/bin/bash" in _dtxt and "--quick-form 3" in _dtxt, "desktop entry exec"
        assert "Name=测试表单" in _dtxt and "Path=/opt/app" in _dtxt and ("Icon=" + _dicon) in _dtxt, "desktop entry fields: %s" % _dtxt
        result["checks"].append("design_list_page")
        result["checks"].append("desktop_shortcut_linux")

        # 13) 托盘与全局快捷键模块可用性（不实际创建托盘图标，避免自检残留）
        import tray_hotkeys as _tray
        assert _tray.available() and callable(_tray.TrayHotkeys), "tray module"
        assert hasattr(_tray.TrayHotkeys, "set_extra_hotkeys"), "tray extra hotkeys"
        result["checks"].append("tray_module")

        T.SILENT = False
        root.destroy()
        root = None
        result["ok"] = True
    except Exception:
        result["error"] = traceback.format_exc()
    finally:
        T.SILENT = False
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass
        for rid in set(created_ids):
            try:
                db.purge_records([rid])
            except Exception:
                pass
        for tid_x in set(cleanup_template_ids):
            try:
                db.delete_template(tid_x, archive=False)
            except Exception:
                pass
        for uid in set(unit_ids_cleanup):
            try:
                db.delete_units([uid])
            except Exception:
                pass
        for luid in set(lan_user_ids_cleanup):
            try:
                db.delete_lan_user(luid)
            except Exception:
                pass
        for aid_x in set(archive_ids_cleanup):
            try:
                db.delete_archive_template(aid_x)
            except Exception:
                pass
        if att_uids_cleanup:
            try:
                db.delete_attachments_if_unreferenced(att_uids_cleanup)
            except Exception:
                pass
        for dpath in cleanup_dirs:
            try:
                shutil.rmtree(dpath, ignore_errors=True)
            except Exception:
                pass
        for fpath in cleanup_files:
            try:
                if os.path.exists(fpath):
                    os.remove(fpath)
            except Exception:
                pass
        try:
            page_io._overwrite_decider = None
        except Exception:
            pass
        try:
            if orig_pw is not None:
                db.set_meta("app_password", orig_pw)
            else:
                db.clear_password()
            db.set_app_title(orig_title or "")
            db.set_remind_enabled(orig_remind_enabled)
            db.set_remind_days(orig_remind_days)
            db.set_background_enabled(orig_bg)
            db.set_hotkeys_enabled(orig_hk)
            if orig_quick_hk is None:
                db.delete_meta("quick_hotkeys")
            else:
                db.set_meta("quick_hotkeys", orig_quick_hk)
            if orig_att_tpl is None:
                db.delete_meta("attachment_name_template")
            else:
                db.set_meta("attachment_name_template", orig_att_tpl)
        except Exception:
            pass
    try:
        with open(outfile, "w", encoding="utf-8") as fh:
            _json.dump(result, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return 0 if result.get("ok") else 1
