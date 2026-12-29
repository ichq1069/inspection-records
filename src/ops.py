# -*- coding: utf-8 -*-
"""导出 / 备份等文件操作（与界面解耦，便于测试）。"""
import json
import os
import re
from datetime import datetime

import db
import excel_io
import tkutil as T


def _ts():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def safe_name(name):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(name or "").strip()) or "未命名"
    return s[:60]


def write_bytes(path, data):
    with open(path, "wb") as fh:
        fh.write(data)


def save_bytes_dialog(app, initialfile, ext, data, title="保存文件"):
    path = T.ask_save_path(app.root, title, initialfile, ext)
    if not path:
        return None
    try:
        write_bytes(path, data)
    except Exception as e:
        T.show_error(app.root, "保存失败", "无法写入文件：\n%s\n%s" % (path, e))
        return None
    return path


def export_template_records(app, template_id, fmt="xlsx", scope="all", ids=None, q="", filters=None,
                            sort="created_at", order="desc", use_dialog=True, path=None):
    tpl = db.get_template(template_id)
    # 启用单位配额的表单：常规 Excel 导出也按配额名单原顺序输出全部单位（未填留空）
    if fmt == "xlsx" and scope in ("all", "filtered") and not str(q or "").strip() and not (filters or {}):
        try:
            _uq = tpl.get("unit_quota") or {}
        except Exception:
            _uq = {}
        if isinstance(_uq, dict) and _uq.get("enabled"):
            try:
                import fill_store
                import quota_stats_io
                _stats = fill_store.quota_stats(template_id)
            except Exception:
                _stats = None
            if _stats and _stats.get("enabled"):
                _data = quota_stats_io.export_xlsx_bytes(_stats)
                _base = safe_name(tpl["name"])
                if use_dialog:
                    path = save_bytes_dialog(app, "%s_配额统计表_%s.xlsx" % (_base, _ts()), "xlsx", _data, "导出配额统计表")
                else:
                    write_bytes(path, _data)
                if path:
                    _sm = _stats.get("summary") or {}
                    T.toast(app.root, "已按配额顺序导出 %d 家单位（已完成 %d 家）：%s" % (
                        int(_sm.get("total_units") or 0), int(_sm.get("completed_units") or 0),
                        os.path.basename(path)), "success")
                    return path
                return None
    records = db.records_for_export(tpl, scope=scope, ids=ids, q=q, filters=filters, sort=sort, order=order)
    base = safe_name(tpl["name"])
    if fmt == "xlsx":
        data = excel_io.export_template_xlsx(tpl, records)
        ext = "xlsx"
    else:
        data = excel_io.export_template_csv(tpl, records)
        ext = "csv"
    if use_dialog:
        path = save_bytes_dialog(app, "%s_检查记录_%s.%s" % (base, _ts(), ext), ext, data, "导出记录")
    else:
        write_bytes(path, data)
    if path:
        T.toast(app.root, "已导出 %d 条记录：%s" % (len(records), os.path.basename(path)), "success")
        return path
    return None


def export_all_templates(app, use_dialog=True, path=None):
    data = excel_io.export_all_xlsx()
    if use_dialog:
        path = save_bytes_dialog(app, "全部检查记录_%s.xlsx" % _ts(), "xlsx", data, "导出全部模板")
    else:
        write_bytes(path, data)
    if path:
        T.toast(app.root, "已导出全部模板：%s" % os.path.basename(path), "success")
        return path
    return None


def _confirm_large_export(app, data, label):
    mb = len(data) / 1048576.0
    if mb >= 50 and not T.SILENT:
        return T.ask_confirm(app.root, "备份文件较大",
                             "当前%s约 %.1f MB（含图片 / 附件），导出和导入可能需要较长时间和内存，是否继续？" % (label, mb))
    return True


def export_backup(app, use_dialog=True, path=None):
    payload = db.export_backup()
    data = json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8")
    if not _confirm_large_export(app, data, "完整备份"):
        return None
    if use_dialog:
        path = save_bytes_dialog(app, "检查记录备份_%s.json" % _ts(), "json", data, "导出完整备份")
    else:
        write_bytes(path, data)
    if path:
        T.toast(app.root, "已导出完整备份（%.1f MB）：%s" % (len(data) / 1048576.0, os.path.basename(path)), "success")
        return path
    return None


def download_import_template(app, template_id, fmt="xlsx", use_dialog=True, path=None):
    tpl = db.get_template(template_id)
    base = safe_name(tpl["name"])
    if fmt == "csv":
        data = excel_io.build_import_template_csv(tpl)
        ext = "csv"
    else:
        data = excel_io.build_import_template_xlsx(tpl)
        ext = "xlsx"
    if use_dialog:
        path = save_bytes_dialog(app, "%s_导入模板.%s" % (base, ext), ext, data, "保存导入模板")
    else:
        write_bytes(path, data)
    if path:
        T.toast(app.root, "已保存导入模板：%s" % os.path.basename(path), "success")
        return path
    return None


def export_transfer_package(app, use_dialog=True, path=None):
    """导出数据包（换电脑迁移）：全部模板 + 记录 + 归档 + 软件名称。"""
    payload = db.export_transfer()
    data = json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8")
    if not _confirm_large_export(app, data, "数据包"):
        return None
    if use_dialog:
        path = save_bytes_dialog(app, "检查记录数据包_%s.json" % _ts(), "json", data, "导出数据包")
    else:
        write_bytes(path, data)
    if path:
        T.toast(app.root, "已导出数据包（%.1f MB）：%s" % (len(data) / 1048576.0, os.path.basename(path)), "success")
        return path
    return None
