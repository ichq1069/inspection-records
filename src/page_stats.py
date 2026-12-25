# -*- coding: utf-8 -*-
"""数据统计页：按日 / 周 / 月 / 季 / 半年 / 年统计记录新增情况（Canvas 自绘柱状图）。"""
import math
import tkinter as tk

import db
import tkutil as T

PERIOD_LABELS = dict(db.STAT_PERIODS)


class StatsPage:
    def __init__(self, app, period="month"):
        self.app = app
        self.host = app.page_host
        self.period = period if period in PERIOD_LABELS else "month"
        self.summary = None
        self.canvas = None
        self.tree = None
        self.period_bar = None
        self.period_btns = {}
        self.card_labels = {}
        self.range_label = None
        self.templates_frame = None
        self._build()
        self.reload()

    # ------------------------------------------------------------------ build
    def _build(self):
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        head = tk.Frame(self.frame, bg=bg)
        head.pack(fill="x", pady=(0, 14))
        tk.Label(head, text="数据统计", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(head, text="按日、周、月、季、半年、年查看记录新增趋势（仅统计正式记录，不含待确认与回收站）",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))

        # 周期切换
        card = T.card(self.frame)
        card.pack(fill="x", pady=(0, 12))
        bar = tk.Frame(card, bg=panel)
        bar.pack(fill="x", padx=16, pady=12)
        tk.Label(bar, text="统计周期", bg=panel, fg=T.COLORS["ink2"], font=T.f(9, True)).pack(side="left")
        self.period_bar = tk.Frame(bar, bg=panel)
        self.period_bar.pack(side="left", padx=(10, 0))
        self.range_label = tk.Label(bar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.range_label.pack(side="right")

        # 指标卡
        cards = tk.Frame(self.frame, bg=bg)
        cards.pack(fill="x", pady=(0, 12))
        defs = [("cur", "本周期新增", T.COLORS["primary_soft"], T.COLORS["primary"]),
                ("prev", "上周期新增", T.COLORS["warn_soft"], T.COLORS["warn"]),
                ("delta", "环比变化", T.COLORS["success_soft"], T.COLORS["success"]),
                ("total", "记录总数（全部）", "#eef2f7", "#61718c")]
        for i, (key, lab, soft, accent) in enumerate(defs):
            cards.columnconfigure(i, weight=1, uniform="st")
            c = T.card(cards)
            c.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0 if i == len(defs) - 1 else 6))
            inner = tk.Frame(c, bg=panel)
            inner.pack(fill="x", padx=14, pady=11)
            tile = tk.Label(inner, text={"cur": "本", "prev": "上", "delta": "比", "total": "总"}[key],
                            bg=soft, fg=accent, font=T.f(10, True), width=3, pady=4)
            tile.pack(side="left")
            col = tk.Frame(inner, bg=panel)
            col.pack(side="left", padx=(10, 0), fill="x", expand=True)
            nlab = tk.Label(col, text="0", bg=panel, fg=T.COLORS["ink"], font=T.f(15, True), anchor="w")
            nlab.pack(anchor="w")
            tlab = tk.Label(col, text=lab, bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w")
            tlab.pack(anchor="w")
            self.card_labels[key] = {"num": nlab, "cap": tlab}

        # 柱状图
        chart = T.card(self.frame)
        chart.pack(fill="x", pady=(0, 12))
        cb = tk.Frame(chart, bg=panel)
        cb.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(cb, text="新增记录趋势", bg=panel, fg=T.COLORS["ink"], font=T.f(10, True)).pack(side="left")
        self.chart_hint = tk.Label(cb, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8))
        self.chart_hint.pack(side="right")
        self.canvas = tk.Canvas(chart, bg=panel, highlightthickness=0, height=232)
        self.canvas.pack(fill="x", padx=10, pady=(0, 8))
        self.canvas.bind("<Configure>", lambda e: self.draw_chart())

        # 分模板统计
        c2 = T.card(self.frame)
        c2.pack(fill="both", expand=True)
        tb = tk.Frame(c2, bg=panel)
        tb.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(tb, text="各表单模板统计", bg=panel, fg=T.COLORS["ink"], font=T.f(10, True)).pack(side="left")
        self.tpl_hint = tk.Label(tb, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8))
        self.tpl_hint.pack(side="right")
        self.templates_frame, self.tree = T.make_tree(c2, ("name", "current", "total"),
                                                      ("表单模板", "本周期新增", "累计记录"),
                                                      widths=(420, 160, 160), height=6, selectmode="browse")
        self.templates_frame.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.tree.bind("<Double-1>", lambda e: self._open_selected())

    # ------------------------------------------------------------------ 周期切换
    def _render_period_buttons(self):
        for w in self.period_bar.winfo_children():
            w.destroy()
        self.period_btns = {}
        for code, lab in db.STAT_PERIODS:
            active = (code == self.period)
            b = T.button(self.period_bar, lab, lambda c=code: self.set_period(c),
                         kind=("primary" if active else "default"), small=True)
            b.pack(side="left", padx=(0, 5))
            self.period_btns[code] = b

    def set_period(self, period):
        if period not in PERIOD_LABELS:
            return False
        self.period = period
        self.reload()
        return True

    # ------------------------------------------------------------------ 数据刷新
    def reload(self):
        self._render_period_buttons()
        sm = db.stats_summary(self.period)
        self.summary = sm
        cur, prev, total = sm["current"], sm["previous"], sm["total"]
        cur_label = PERIOD_LABELS.get(self.period, self.period)
        self.card_labels["cur"]["cap"].configure(text="%s新增（%s）" % (cur_label, sm["current_label"]))
        self.card_labels["prev"]["cap"].configure(text="上%s新增" % cur_label)
        self.card_labels["cur"]["num"].configure(text=str(cur))
        self.card_labels["prev"]["num"].configure(text=str(prev))
        self.card_labels["total"]["num"].configure(text=str(total))
        if prev == 0:
            delta_txt = "—" if cur == 0 else ("新增 %d" % cur)
            dcolor = T.COLORS["ink"] if cur == 0 else T.COLORS["success"]
        else:
            pct = (cur - prev) * 100.0 / prev
            delta_txt = ("%+.1f%%" % pct)
            dcolor = T.COLORS["success"] if pct > 0 else (T.COLORS["danger"] if pct < 0 else T.COLORS["ink"])
        self.card_labels["delta"]["num"].configure(text=delta_txt, fg=dcolor)
        self.card_labels["delta"]["cap"].configure(text="较上%s（上%s %d 条）" % (cur_label, cur_label, prev))
        buckets = sm["buckets"]
        self.range_label.configure(text="统计范围：%s ~ %s · 共 %d 个周期" % (buckets[0]["start"], buckets[-1]["end"], len(buckets)))
        self.chart_hint.configure(text="最近 %d 个%s，共 %d 条" % (len(buckets), cur_label, sum(b["count"] for b in buckets)))
        if self.tree is not None:
            self.tree.delete(*self.tree.get_children())
            for t in sm["templates"]:
                self.tree.insert("", "end", iid=str(t["id"]), values=(t["name"], str(t["current"]), str(t["total"])))
            self.tpl_hint.configure(text="共 %d 个表单模板" % len(sm["templates"]))
        self.draw_chart()

    def draw_chart(self):
        cv = self.canvas
        if cv is None or self.summary is None:
            return
        try:
            cv.delete("all")
            w = cv.winfo_width()
            h = int(cv.winfo_height() or 232)
        except Exception:
            return
        if w < 80:
            return
        panel = T.COLORS["panel"]
        buckets = self.summary["buckets"]
        n = len(buckets)
        pad_l, pad_r, pad_t, pad_b = 44, 16, 18, 34
        plot_w = max(10, w - pad_l - pad_r)
        plot_h = max(10, h - pad_t - pad_b)
        base_y = pad_t + plot_h
        max_v = max([b["count"] for b in buckets] + [1])
        # 让 4 等分刻度都是整数：步长取 1/2/4/5/10 × 10^k，刻度上界 = 4 × 步长
        rough = max(1.0, max_v / 4.0)
        mag = 10 ** int(math.floor(math.log10(rough)))
        step = None
        for mult in (1, 2, 4, 5, 10):
            cand = mag * mult
            if cand >= rough - 1e-9:
                step = cand
                break
        if step is None:
            step = mag * 10
        step = max(1, int(math.ceil(step)))
        top = step * 4
        # 网格与 Y 轴刻度
        for i in range(5):
            val = top * i / 4.0
            y = base_y - plot_h * i / 4.0
            color = T.COLORS["line"] if i == 0 else T.COLORS["line2"]
            cv.create_line(pad_l, y, pad_l + plot_w, y, fill=color)
            txt = str(int(round(val))) if abs(val - round(val)) < 1e-6 else ("%.1f" % val)
            cv.create_text(pad_l - 8, y, text=txt, anchor="e", fill=T.COLORS["ink3"], font=T.f(8))
        if sum(b["count"] for b in buckets) == 0:
            cv.create_text(pad_l + plot_w / 2.0, pad_t + plot_h / 2.0, text="所选周期内暂无新增记录",
                           fill=T.COLORS["ink4"], font=T.f(10))
            return
        slot = plot_w / float(n)
        bar_w = max(6.0, min(36.0, slot * 0.58))
        label_px = 0
        for b in buckets:
            label_px = max(label_px, len(str(b["label"])) * 6.4)
        label_px = max(label_px, 30)
        step = max(1, int(math.ceil(label_px / max(slot, 1.0))))
        last_label_x = -1e9
        for i, b in enumerate(buckets):
            count = b["count"]
            cx = pad_l + slot * (i + 0.5)
            bh = plot_h * count / float(top)
            x0, x1 = cx - bar_w / 2.0, cx + bar_w / 2.0
            y0 = base_y - bh
            fill = T.COLORS["primary"] if i == n - 1 else "#9db9ee"
            if count > 0:
                cv.create_rectangle(x0, y0, x1, base_y, fill=fill, outline=fill)
                cv.create_text(cx, y0 - 8, text=str(count), fill=T.COLORS["ink2"], font=T.f(8, True))
            else:
                cv.create_rectangle(x0, base_y - 1, x1, base_y, fill="#dbe4f3", outline="")
            show_label = (i % step == 0) or (i == n - 1)
            if show_label and (i == n - 1 or cx - last_label_x >= label_px + 4):
                cv.create_text(cx, base_y + 14, text=str(b["label"]), fill=T.COLORS["ink3"], font=T.f(8))
                last_label_x = cx

    def _open_selected(self):
        try:
            sel = self.tree.selection()
        except Exception:
            sel = []
        if not sel:
            return
        try:
            tid = int(sel[0])
        except Exception:
            return
        self.app.show_page("records", template_id=tid, _force=True)
