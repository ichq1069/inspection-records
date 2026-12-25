# -*- coding: utf-8 -*-
"""概览页"""
import datetime
import tkinter as tk

import db
import tkutil as T
from record_dialogs import RecordFormDialog, show_record_detail
from reminder_dialog import ReminderDialog


def open_form(app, tpl, source=None, on_saved=None, on_closed=None, quick=False):
    if not (tpl.get("fields") or []):
        T.show_warning(app.root, "该表单还没有字段", "请先到「表单设计」为「%s」添加字段，再录入记录。" % tpl["name"])
        return None

    def _saved(rec):
        if on_saved:
            on_saved(rec)
        elif not quick and app.current_page == "home":
            app.show_page("home", _force=True)

    dlg = RecordFormDialog(app, tpl, mode="new", source=source, on_saved=_saved, on_closed=on_closed, quick=quick)
    app.last_form_dialog = dlg
    return dlg


def choose_template(app, callback):
    templates = app.templates
    if not templates:
        return None
    win = T.make_dialog(app.root, "选择表单", 460, 420)
    win.minsize(400, 300)
    panel = T.COLORS["panel"]
    bg = T.COLORS["bg"]
    head = tk.Frame(win, bg=panel)
    head.pack(fill="x")
    hp = tk.Frame(head, bg=panel)
    hp.pack(fill="x", padx=20, pady=13)
    tk.Label(hp, text="快速录入", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
    tk.Label(hp, text="选择要录入的表单", bg=panel, fg=T.COLORS["ink"], font=T.f(14, True), anchor="w").pack(fill="x", pady=(1, 0))
    tk.Label(hp, text="点击表单即可直接打开录入窗口", bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w").pack(fill="x", pady=(3, 0))
    tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

    def close():
        try:
            win.grab_release()
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass

    def pick(tpl):
        close()
        callback(tpl)

    foot = tk.Frame(win, bg=panel)
    T.button(foot, "取消", close).pack(side="right", padx=20, pady=11)
    foot.pack(side="bottom", fill="x")
    sc = T.Scrollable(win, bg=bg)
    sc.pack(fill="both", expand=True, padx=12, pady=(10, 6))
    for tpl in templates:
        b = tk.Frame(sc.inner, bg=panel, highlightbackground=T.COLORS["line"], highlightthickness=1, cursor="hand2")
        b.pack(fill="x", padx=6, pady=4)
        inner = tk.Frame(b, bg=panel)
        inner.pack(fill="x", padx=13, pady=10)
        tk.Label(inner, text="表", bg=T.COLORS["primary_soft"], fg=T.COLORS["primary"], font=T.f(10, True), width=3, pady=4).pack(side="left")
        col = tk.Frame(inner, bg=panel)
        col.pack(side="left", padx=(10, 0), fill="x", expand=True)
        name = tk.Label(col, text=tpl["name"], bg=panel, fg=T.COLORS["ink"], font=T.f(10, True), anchor="w")
        name.pack(fill="x")
        meta = tk.Label(col, text="%d 个字段 · 已有 %d 条记录" % (len(tpl.get("fields") or []), tpl.get("record_count", 0)),
                        bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w")
        meta.pack(fill="x", pady=(1, 0))
        for w in (b, inner, col, name, meta):
            w.bind("<Button-1>", lambda e, t=tpl: pick(t))
        T.hover_highlight(b)
    try:
        win.grab_set()
        win.focus_set()
    except Exception:
        pass
    app.last_dialog = win
    return win


class HomePage:
    def __init__(self, app):
        self.app = app
        self.host = app.page_host
        app.refresh_templates()
        self.templates = app.templates
        self.ov = db.overview()
        try:
            self.pending_n = int(self.ov.get("stats", {}).get("pending_count", db.pending_count()))
        except Exception:
            self.pending_n = 0
        try:
            self.reminders = db.get_due_reminders() if db.get_remind_enabled() else []
        except Exception:
            self.reminders = []
        self.reminder_dialog = None
        self._build()

    def open_reminders(self):
        self.reminder_dialog = ReminderDialog(self.app, list(self.reminders), on_close=None)
        return self.reminder_dialog

    def _build(self):
        app = self.app
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        ink = T.COLORS["ink"]
        ink3 = T.COLORS["ink3"]
        self.outer = T.Scrollable(self.host, bg=bg)
        self.outer.pack(fill="both", expand=True)
        page = self.outer.inner
        wrap = tk.Frame(page, bg=bg)
        wrap.pack(fill="both", expand=True, padx=2, pady=2)
        self.wrap = wrap
        templates = self.templates
        ov = self.ov

        def refresh():
            app.show_page("home", _force=True)

        def new_record():
            if not templates:
                T.ask_ok(app.root, "还没有表单模板", "请先到「表单设计」创建一个表单模板，再录入记录。")
                return
            if len(templates) == 1:
                open_form(app, templates[0])
            else:
                choose_template(app, lambda tpl: open_form(app, tpl))

        def section_header(title, sub):
            sec = tk.Frame(wrap, bg=bg)
            sec.pack(fill="x", pady=(18, 9))
            tk.Frame(sec, bg=T.COLORS["gold"], width=3, height=16).pack(side="left", pady=(1, 0))
            tk.Label(sec, text=title, bg=bg, fg=ink, font=T.f(12, True)).pack(side="left", padx=(8, 0))
            tk.Label(sec, text=sub, bg=bg, fg=ink3, font=T.f(9)).pack(side="left", padx=(8, 0), pady=(3, 0))
            return sec

        # 页头：印章 + 标题
        hero = T.card(wrap)
        hero.pack(fill="x", pady=(0, 12))
        hb = tk.Frame(hero, bg=panel)
        hb.pack(fill="x", padx=18, pady=15)
        seal = tk.Frame(hb, bg=T.COLORS["seal"], width=46, height=46)
        seal.pack(side="left", anchor="n")
        seal.pack_propagate(False)
        tk.Label(seal, text="检", bg=T.COLORS["seal"], fg="#ffffff", font=T.f(19, True)).pack(expand=True)
        htxt = tk.Frame(hb, bg=panel)
        htxt.pack(side="left", padx=(14, 0), fill="x", expand=True)
        today = datetime.date.today()
        tk.Label(htxt, text="工作台  ·  %d 年 %d 月 %d 日" % (today.year, today.month, today.day),
                 bg=panel, fg=ink3, font=T.f(8, True), anchor="w").pack(anchor="w")
        tk.Label(htxt, text=app.app_title, bg=panel, fg=ink, font=T.f(19, True), anchor="w",
                 justify="left", wraplength=520).pack(anchor="w", pady=(2, 0))
        tk.Label(htxt, text="检查记录与本地数据一屏掌握 · 数据只保存在本机", bg=panel, fg=ink3, font=T.f(9)).pack(anchor="w", pady=(4, 0))
        T.button(hb, "＋ 新增记录", new_record, kind="primary").pack(side="right", anchor="n")
        T.button(hb, "JSON 导入", app.open_json_import).pack(side="right", anchor="n", padx=(0, 8))

        # 到期提醒横幅
        if self.reminders:
            rb = tk.Frame(wrap, bg=T.COLORS["warn_soft"], highlightbackground="#ecd9b6", highlightthickness=1)
            rb.pack(fill="x", pady=(0, 10))
            tk.Frame(rb, bg=T.COLORS["warn"], width=4).pack(side="left", fill="y")
            rrow = tk.Frame(rb, bg=T.COLORS["warn_soft"])
            rrow.pack(side="left", fill="x", expand=True, padx=12, pady=9)
            over = len([x for x in self.reminders if x.get("status") == "overdue"])
            first = self.reminders[0]
            ftxt = ("已逾期 %d 天" % first["over"]) if first.get("status") == "overdue" else ("剩 %d 天" % first["left"])
            rtxt = "到期提醒：%d 条记录已逾期或即将到期（其中已逾期 %d 条），如「%s · %s · %s」（%s）" % (
                len(self.reminders), over, first.get("template_name", ""), T.truncate(first.get("summary") or "（空记录）", 20),
                first.get("date", ""), ftxt)
            tk.Label(rrow, text=rtxt, bg=T.COLORS["warn_soft"], fg="#7c4a08", font=T.f(9), anchor="w", justify="left",
                     wraplength=640).pack(side="left", fill="x", expand=True)
            T.button(rrow, "查看提醒", self.open_reminders, small=True).pack(side="right")

        # 待确认提示横幅
        if self.pending_n > 0:
            pb = tk.Frame(wrap, bg=T.COLORS["primary_soft"], highlightbackground=T.COLORS["primary_line"], highlightthickness=1)
            pb.pack(fill="x", pady=(0, 10))
            tk.Frame(pb, bg=T.COLORS["primary"], width=4).pack(side="left", fill="y")
            prow = tk.Frame(pb, bg=T.COLORS["primary_soft"])
            prow.pack(side="left", fill="x", expand=True, padx=12, pady=9)
            tk.Label(prow, text="有 %d 条游客提交的记录等待确认入库，确认后才会计入正式记录。" % self.pending_n,
                     bg=T.COLORS["primary_soft"], fg="#1f417a", font=T.f(9), anchor="w").pack(side="left", fill="x", expand=True)
            T.button(prow, "去确认入库", lambda: app.show_page("pending"), kind="primary", small=True).pack(side="right")

        # 统计卡
        stats_row = tk.Frame(wrap, bg=bg)
        stats_row.pack(fill="x", pady=(0, 4))
        stat_defs = [
            ("表单模板", ov["stats"]["template_count"], T.COLORS["primary"], None),
            ("记录总数", ov["stats"]["record_count"], T.COLORS["success"], None),
            ("今日新增", ov["stats"]["today_count"], T.COLORS["gold"], None),
            ("待确认入库", self.pending_n, T.COLORS["warn"], lambda: app.show_page("pending")),
            ("回收站中", ov["stats"]["trash_count"], "#7889a0", lambda: app.show_page("trash")),
        ]
        last_i = len(stat_defs) - 1
        for i, (lab, num, accent, cmd) in enumerate(stat_defs):
            stats_row.columnconfigure(i, weight=1, uniform="st")
            c = T.card(stats_row)
            c.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0 if i == last_i else 6))
            tk.Frame(c, bg=accent, height=3).pack(fill="x")
            inner = tk.Frame(c, bg=panel)
            inner.pack(fill="x", padx=15, pady=(11, 12))
            tlab = tk.Label(inner, text=lab, bg=panel, fg=ink3, font=T.f(9), anchor="w")
            tlab.pack(anchor="w")
            nlab = tk.Label(inner, text=str(num), bg=panel, fg=(accent if (cmd is not None and num) else ink),
                            font=T.mono(20, True), anchor="w")
            nlab.pack(anchor="w", pady=(3, 0))
            if cmd:
                for w in (c, inner, tlab, nlab):
                    w.configure(cursor="hand2")
                    w.bind("<Button-1>", lambda e, fn=cmd: fn())
                T.hover_highlight(c)
            else:
                T.hover_highlight(c)

        # 表单模板
        section_header("表单模板", "共 %d 个 · 在「表单设计」中可自定义字段与快捷录入" % len(templates))
        if not templates:
            c = T.card(wrap)
            c.pack(fill="x")
            box = tk.Frame(c, bg=panel)
            box.pack(pady=30)
            tk.Label(box, text="还没有表单模板", bg=panel, fg=T.COLORS["ink2"], font=T.f(11, True)).pack()
            tk.Label(box, text="创建一个表单模板，就可以开始录入检查记录了。", bg=panel, fg=ink3, font=T.f(9)).pack(pady=(4, 12))
            T.button(box, "去表单设计", lambda: app.show_page("design"), kind="primary").pack()
        else:
            grid = tk.Frame(wrap, bg=bg)
            grid.pack(fill="x")
            cols = 3
            for i in range(cols):
                grid.columnconfigure(i, weight=1, uniform="tg")
            for i, tpl in enumerate(templates):
                ci = i % cols
                c = T.card(grid)
                c.grid(row=i // cols, column=ci, sticky="nsew",
                       padx=(0 if ci == 0 else 6, 0 if ci == cols - 1 else 6), pady=(0, 10))
                body = tk.Frame(c, bg=panel)
                body.pack(fill="both", expand=True, padx=16, pady=13)
                top = tk.Frame(body, bg=panel)
                top.pack(fill="x")
                tk.Label(top, text="表", bg=T.COLORS["primary_soft"], fg=T.COLORS["primary"], font=T.f(11, True), width=3, pady=5).pack(side="left")
                tt = tk.Frame(top, bg=panel)
                tt.pack(side="left", padx=(10, 0), fill="x", expand=True)
                tk.Label(tt, text=tpl["name"], bg=panel, fg=ink, font=T.f(11, True), anchor="w").pack(fill="x")
                tk.Label(tt, text="%d 个字段 · %d 条记录" % (len(tpl.get("fields") or []), tpl.get("record_count", 0)),
                         bg=panel, fg=ink3, font=T.f(8), anchor="w").pack(fill="x", pady=(2, 0))
                tk.Label(body, text=tpl.get("description") or "暂无说明", bg=panel, fg=ink3, font=T.f(9),
                         anchor="w", justify="left", wraplength=270, height=3).pack(fill="x", pady=(9, 8))
                foot = tk.Frame(body, bg=panel)
                foot.pack(fill="x")
                T.button(foot, "录入记录", lambda tp=tpl: open_form(app, tp), kind="primary", small=True).pack(side="left")
                T.button(foot, "查看记录", lambda tp=tpl: app.show_page("records", template_id=tp["id"]), small=True).pack(side="left", padx=(6, 0))
                T.button(foot, "表单设计", lambda tp=tpl: app.show_page("design", template_id=tp["id"]), kind="ghost", small=True).pack(side="left", padx=(2, 0))
                T.hover_highlight(c)

        # 最近录入
        section_header("最近录入", "最新 %d 条记录" % len(ov.get("recent") or []))
        recent = ov.get("recent") or []
        if not recent:
            c = T.card(wrap)
            c.pack(fill="x")
            box = tk.Frame(c, bg=panel)
            box.pack(pady=28)
            tk.Label(box, text="还没有检查记录", bg=panel, fg=T.COLORS["ink2"], font=T.f(11, True)).pack()
            tk.Label(box, text="点击「新增记录」选择表单开始录入，所有数据保存在本机。", bg=panel, fg=ink3, font=T.f(9)).pack(pady=(4, 12))
            T.button(box, "＋ 新增记录", new_record, kind="primary", small=True).pack()
        else:
            frame, tree = T.make_tree(wrap, ("summary", "template", "time"), ("记录摘要", "所属表单", "录入时间"),
                                      widths=(480, 170, 130), height=min(8, max(3, len(recent))), selectmode="browse")
            frame.pack(fill="x")
            self.recent_tree = tree
            for r in recent:
                tree.insert("", "end", iid=str(r["id"]),
                            values=(T.truncate(r.get("summary") or "（空记录）", 70), r.get("template_name", ""), T.fmt_time(r.get("created_at"))))

            def open_detail(e=None):
                sel = tree.selection()
                if not sel:
                    return
                show_record_detail(app, int(sel[0]), on_changed=refresh)

            tree.bind("<Double-1>", open_detail)
            tree.bind("<Return>", open_detail)
