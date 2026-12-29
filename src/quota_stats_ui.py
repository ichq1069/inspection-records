# -*- coding: utf-8 -*-
"""配额统计表窗口（记录管理 / 队员填报共用）：按配额名单原顺序展示并导出 Excel。"""
import datetime
import os
import re
import tkinter as tk

import fill_store
import quota_stats_io
import tkutil as T


def open_quota_stats_dialog(app, template_id):
    try:
        stats = fill_store.quota_stats(template_id)
    except Exception as e:
        T.show_warning(app.root, "提示", str(e))
        return None
    if not stats.get("enabled"):
        T.show_warning(app.root, "提示", "该表单未启用单位配额，暂无配额统计表。\n请先在「填报设置」或表单设计中启用单位配额。")
        return None
    panel = T.COLORS["panel"]
    summ = stats.get("summary") or {}
    uq = stats.get("unit_quota") or {}
    rows = stats.get("rows") or []
    fields = stats.get("fields") or []
    per = int(summ.get("per_unit") or uq.get("per_unit") or 1)
    top = tk.Toplevel(app.root)
    top.title("配额统计表 — %s" % stats.get("form_name"))
    top.configure(bg=panel)
    try:
        top.transient(app.root)
    except Exception:
        pass
    top.geometry("1060x700")
    top.minsize(880, 540)
    wrap = tk.Frame(top, bg=panel)
    wrap.pack(padx=16, pady=12, fill="both", expand=True)
    tk.Label(wrap, text="表单：%s（v%s）%s" % (stats.get("form_name"), stats.get("version"),
                                                "" if stats.get("published") else " · 已撤回"),
             bg=panel, fg=T.COLORS["ink"], font=T.f(11, True), anchor="w").pack(anchor="w")
    _sum_txt = "已完成 %d 家 · 未完成 %d 家 · 配额名单 %d 家 · 每单位限填 %d 份 · 已入库 %d 条 · 尚缺 %d 份" % (
        int(summ.get("completed_units") or 0), int(summ.get("unfinished_units") or 0),
        int(summ.get("total_units") or 0), per, int(summ.get("completed_count") or 0),
        int(summ.get("unfinished_count") or 0))
    if int(summ.get("extra_units") or 0) > 0:
        _sum_txt += " · 名单外已填 %d 家" % int(summ.get("extra_units") or 0)
    tk.Label(wrap, text=_sum_txt, bg=panel, fg=T.COLORS["ink"], font=T.f(10, True), anchor="w",
             justify="left", wraplength=1000).pack(anchor="w", pady=(4, 2))
    tk.Label(wrap, text="下表按配额单位名单原顺序列出全部单位（未完成也在其中）；导出 Excel 主表为 A 记录ID、B 受检小区、C 起为检查字段（2027 季度表 C–T 共 18 列），未填写单位仅保留小区名称、其余字段为空，可按原顺序复制 C–T 粘贴到原检查表对应行。",
             bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=1000).pack(anchor="w", pady=(0, 6))
    tf, tree = T.make_tree(wrap, ("seq", "name", "status", "done", "todo", "detail"),
                          ("序号", "受检小区/单位名称", "完成状态", "已完成数", "未完成数", "明细"),
                          widths=(54, 230, 110, 76, 76, 440), anchors=("center", "w", "w", "center", "center", "w"),
                          height=18, selectmode="browse")
    tf.pack(fill="both", expand=True, pady=(0, 6))
    try:
        tree.tag_configure("done", foreground="#1a7f37")
        tree.tag_configure("todo", foreground="#b45309")
    except Exception:
        pass
    for idx, r in enumerate(rows, start=1):
        entries = r.get("entries") or []
        if not entries:
            detail = "-"
        else:
            parts = []
            for e in entries[:4]:
                who = str(e.get("member_name") or "?").strip()
                rid = e.get("record_id")
                seg = who + (("#%s" % rid) if rid not in (None, "") else "")
                d = e.get("data") or {}
                extras = []
                for f in fields:
                    lab = str(f.get("label") or "")
                    if f.get("type") == "unit" or not any(k in lab for k in ("检查日期", "检查人", "检查次数", "填报人")):
                        continue
                    v = d.get(f.get("id"))
                    if isinstance(v, dict):
                        v = v.get("name")
                    if v in (None, ""):
                        continue
                    extras.append("%s:%s" % (lab, str(v)[:18]))
                    if len(extras) >= 2:
                        break
                if extras:
                    seg += "（" + " ".join(extras) + "）"
                parts.append(seg)
            if len(entries) > 4:
                parts.append("等 %d 条" % len(entries))
            detail = "；".join(parts)
        tag = ("done",) if r.get("completed") else ("todo",)
        tree.insert("", "end", values=(idx, r.get("name") or "", r.get("status") or "",
                                       int(r.get("used") or 0), int(r.get("unfinished_count") or 0), detail), tags=tag)
    if not rows:
        tree.insert("", "end", values=("-", "（配额名单为空，请先在填报设置中维护单位名单）", "-", "-", "-", "-"))
    btns = tk.Frame(wrap, bg=panel)
    btns.pack(fill="x", pady=(4, 0))

    def export_table():
        safe = re.sub(r'[\\/:*?"<>|]', "_", str(stats.get("form_name") or "表单")).strip() or "表单"
        default = "%s_配额统计表_%s.xlsx" % (safe, datetime.datetime.now().strftime("%Y%m%d"))
        path = T.ask_save_path(app.root, "导出配额统计表", default, "xlsx")
        if not path:
            return
        try:
            quota_stats_io.export_xlsx(path, stats)
        except Exception as e:
            T.show_error(app.root, "导出失败", str(e))
            return
        T.toast(app.root, "已导出：%s" % os.path.basename(path), "success")

    def copy_unfinished():
        names = [r.get("name") for r in rows if r.get("in_list") and not r.get("completed")]
        if not names:
            T.toast(app.root, "所有配额单位均已完成", "info")
            return
        try:
            app.root.clipboard_clear()
            app.root.clipboard_append("\n".join(names))
            app.root.update()
        except Exception:
            pass
        T.toast(app.root, "已复制未完成单位 %d 家" % len(names), "success")

    T.button(btns, "导出统计表（Excel）", export_table, kind="primary", small=True).pack(side="left")
    T.button(btns, "复制未完成单位", copy_unfinished, small=True).pack(side="left", padx=(6, 0))
    T.button(btns, "关闭", top.destroy, small=True).pack(side="right")
    top.bind("<Escape>", lambda e: top.destroy())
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
