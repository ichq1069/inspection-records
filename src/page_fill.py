# -*- coding: utf-8 -*-
"""「队员填报」页面：同步服务状态、表单发布 / JSON 导出、队员与配对码、同步收件。"""
import json
import os
import tkinter as tk

import db
import fill_store
import tkutil as T
from lan_server import get_lan_urls


def _fmt(iso):
    s = str(iso or "")
    if not s:
        return "-"
    return T.fmt_time(s.replace("T", " "))


class FillPage:
    def __init__(self, app):
        self.app = app
        self.host = app.page_host
        self.tab = "forms"
        self.templates = []
        self.form_rows = {}
        self.members = []
        self.submissions = []
        self.trees = {}
        self.tab_btns = {}
        self.panels = {}
        self.devices_by_member = {}
        self._alive = True
        self._auto_id = None
        self._qr_photos = []
        self._build()
        self.reload()

    # ------------------------------------------------------------------ 基础
    def _urls(self):
        srv = getattr(self.app, "lan_server", None)
        if srv is not None and getattr(srv, "running", False):
            try:
                return srv.urls()
            except Exception:
                return []
        return []

    def _build(self):
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        head = tk.Frame(self.frame, bg=bg)
        head.pack(fill="x", pady=(0, 10))
        tk.Label(head, text="队员填报", bg=bg, fg=T.COLORS["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(head, text="把表单发布给队员在 APK / 网页上离线填写；队员回站连局域网后点同步，记录自动归入正式记录",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))

        # 同步服务状态卡
        sc = T.card(self.frame)
        sc.pack(fill="x", pady=(0, 10))
        row = tk.Frame(sc, bg=panel)
        row.pack(fill="x", padx=14, pady=(10, 4))
        self.lan_dot = tk.Label(row, text="●", bg=panel, fg="#8a9bb5", font=T.f(12, True))
        self.lan_dot.pack(side="left")
        self.lan_label = tk.Label(row, text="", bg=panel, fg=T.COLORS["ink"], font=T.f(10, True))
        self.lan_label.pack(side="left", padx=(6, 12))
        self.addr_label = tk.Label(row, text="", bg=panel, fg=T.COLORS["ink2"], font=T.f(9))
        self.addr_label.pack(side="left")
        self.btn_toggle_lan = T.button(row, "开启局域网访问", self.on_toggle_lan, kind="primary", small=True)
        self.btn_toggle_lan.pack(side="right")
        self.btn_copy = T.button(row, "复制地址", self.on_copy_addr, small=True)
        self.btn_copy.pack(side="right", padx=(0, 6))
        self.web_hint = tk.Label(sc, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=980)
        self.web_hint.pack(fill="x", padx=14, pady=(0, 10))

        # 标签栏
        tb = tk.Frame(self.frame, bg=bg)
        tb.pack(fill="x", pady=(0, 8))
        for key in ("forms", "members", "inbox"):
            b = T.button(tb, "", lambda k=key: self.switch_tab(k), small=True)
            b.pack(side="left", padx=(0, 6))
            self.tab_btns[key] = b
        self.body = tk.Frame(self.frame, bg=bg)
        self.body.pack(fill="both", expand=True)
        self._build_forms_panel()
        self._build_members_panel()
        self._build_inbox_panel()
        self.frame.bind("<Destroy>", self._on_destroy)

    def _tab_text(self, key, active):
        label = {"forms": "表单发布", "members": "队员与配对", "inbox": "同步收件"}[key]
        return ("● " if active else "") + label

    def _build_forms_panel(self):
        panel = T.COLORS["panel"]
        fr = T.card(self.body)
        self.panels["forms"] = fr
        tk.Label(fr, text="选择一个表单模板发布给队员；修改模板后需再次点「发布 / 更新发布」才会同步到队员端。已发布的模板只能撤回、不能删除。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=960).pack(fill="x", padx=14, pady=(10, 6))
        tf, tree = T.make_tree(fr, ("tpl", "state", "ver", "time"), ("表单模板", "发布状态", "版本", "最近发布"),
                               widths=(240, 150, 70, 150), height=7, selectmode="browse")
        tf.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.trees["forms"] = tree
        tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions())
        act = tk.Frame(fr, bg=panel)
        act.pack(fill="x", padx=14, pady=(0, 12))
        self.btn_publish = T.button(act, "发布 / 更新发布", self.on_publish, kind="primary", small=True)
        self.btn_publish.pack(side="left")
        self.btn_settings = T.button(act, "填报设置", self.on_form_settings, small=True)
        self.btn_settings.pack(side="left", padx=(6, 0))
        self.btn_export = T.button(act, "导出 JSON 文件", self.on_export_json, small=True)
        self.btn_export.pack(side="left", padx=(6, 0))
        self.btn_copy_json = T.button(act, "复制 JSON 文本", self.on_copy_json, small=True)
        self.btn_copy_json.pack(side="left", padx=(6, 0))
        self.btn_withdraw = T.button(act, "撤回", self.on_withdraw, kind="danger_ghost", small=True)
        self.btn_withdraw.pack(side="left", padx=(6, 0))
        self.forms_hint = tk.Label(act, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.forms_hint.pack(side="right")

    def _build_members_panel(self):
        panel = T.COLORS["panel"]
        fr = T.card(self.body)
        self.panels["members"] = fr
        tk.Label(fr, text="队员无需单独账号：管理员为队员生成 6 位一次性配对码（10 分钟有效），队员在自己手机的 APK 或浏览器网页版输入即可配对。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=960).pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(fr, text="在线状态来自队员端心跳（打开 APK / 网页时每 10 秒上报，超过 25 秒判离线）。「拉取待同步」需对方在线，并在对方手机上点击「同意」后才会开始上传。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=960).pack(fill="x", padx=14, pady=(0, 6))
        tf, tree = T.make_tree(fr, ("name", "online", "source", "device", "pending", "hb", "pull", "state"),
                               ("姓名", "在线", "来源", "设备", "待同步", "最近心跳", "拉取状态", "启用"),
                               widths=(90, 55, 55, 135, 55, 80, 145, 50), height=7, selectmode="browse")
        tf.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.trees["members"] = tree
        tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions())
        act = tk.Frame(fr, bg=panel)
        act.pack(fill="x", padx=14, pady=(0, 12))
        T.button(act, "新增队员", self.on_add_member, kind="primary", small=True).pack(side="left")
        self.btn_code = T.button(act, "显示配对码", self.on_show_code, small=True)
        self.btn_code.pack(side="left", padx=(6, 0))
        self.btn_qr = T.button(act, "配对二维码", self.on_show_qr, small=True)
        self.btn_qr.pack(side="left", padx=(6, 0))
        self.btn_pull = T.button(act, "拉取待同步", self.on_pull, small=True)
        self.btn_pull.pack(side="left", padx=(6, 0))
        self.btn_revoke = T.button(act, "撤销设备", self.on_revoke_tokens, kind="danger_ghost", small=True)
        self.btn_revoke.pack(side="left", padx=(6, 0))
        self.btn_toggle_member = T.button(act, "停用", self.on_toggle_member, small=True)
        self.btn_toggle_member.pack(side="left", padx=(6, 0))
        self.btn_rename = T.button(act, "改名 / 备注", self.on_rename_member, small=True)
        self.btn_rename.pack(side="left", padx=(6, 0))

    def _build_inbox_panel(self):
        panel = T.COLORS["panel"]
        fr = T.card(self.body)
        self.panels["inbox"] = fr
        top = tk.Frame(fr, bg=panel)
        top.pack(fill="x", padx=14, pady=(10, 6))
        self.auto_var = tk.BooleanVar(value=True)
        tk.Checkbutton(top, text="队员提交直接入正式记录（取消勾选则先进入「待确认入库」由管理员确认）", variable=self.auto_var,
                       command=self.on_auto_changed, bg=panel, activebackground=panel, selectcolor="#ffffff",
                       font=T.f(9), highlightthickness=0, bd=0, cursor="hand2").pack(side="left")
        tk.Label(top, text="只显示最近 500 条", bg=panel, fg=T.COLORS["ink4"], font=T.f(8)).pack(side="right")
        flt = tk.Frame(fr, bg=panel)
        flt.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(flt, text="状态", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left")
        self.inbox_status_var = tk.StringVar(value="全部")
        cb = T.combo(flt, values=["全部", "待管理员确认", "已入库", "已退回", "已拒收", "已收件", "记录已删除"], textvariable=self.inbox_status_var, width=12)
        cb.pack(side="left", padx=(4, 10))
        cb.bind("<<ComboboxSelected>>", lambda e: self.on_inbox_filter_changed())
        tk.Label(flt, text="关键词", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left")
        self.inbox_q_var = tk.StringVar()
        qe = T.entry(flt, textvariable=self.inbox_q_var, width=20)
        qe.pack(side="left", padx=(4, 0), ipady=3)
        qe.bind("<Return>", lambda e: self.on_inbox_filter_changed())
        T.button(flt, "筛选", self.on_inbox_filter_changed, small=True).pack(side="left", padx=(6, 0))
        T.button(flt, "重置", self.on_inbox_reset, kind="ghost", small=True).pack(side="left", padx=(4, 0))
        self.inbox_hint = tk.Label(flt, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.inbox_hint.pack(side="right")
        tf, tree = T.make_tree(fr, ("time", "member", "form", "status", "msg"), ("接收时间", "队员", "表单", "状态", "说明"),
                               widths=(140, 90, 180, 90, 330), height=8, selectmode="extended")
        tf.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.trees["inbox"] = tree
        tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions())
        tree.bind("<Double-1>", lambda e: self.on_view_submission())
        act = tk.Frame(fr, bg=panel)
        act.pack(fill="x", padx=14, pady=(0, 12))
        self.btn_view_sub = T.button(act, "查看详情（原始数据）", self.on_view_submission, kind="primary", small=True)
        self.btn_view_sub.pack(side="left")
        self.btn_confirm_sel = T.button(act, "批量确认入库", self.on_confirm_selected, small=True)
        self.btn_confirm_sel.pack(side="left", padx=(6, 0))
        self.btn_return_sel = T.button(act, "批量退回…", self.on_return_selected, kind="danger_ghost", small=True)
        self.btn_return_sel.pack(side="left", padx=(6, 0))
        T.button(act, "刷新", self.reload_active, small=True).pack(side="left", padx=(6, 0))

    # ------------------------------------------------------------------ 刷新
    def reload(self):
        self.reload_status()
        self.reload_forms()
        self.reload_members()
        self.reload_inbox()
        self.switch_tab(self.tab)
        self._schedule_auto()

    def reload_active(self):
        if self.tab == "forms":
            self.reload_forms()
        elif self.tab == "members":
            self.reload_members()
        else:
            self.reload_inbox()
        self._update_actions()

    def switch_tab(self, key):
        self.tab = key if key in self.panels else "forms"
        for k, fr in self.panels.items():
            if k == self.tab:
                fr.pack(fill="both", expand=True)
            else:
                fr.pack_forget()
        for k, b in self.tab_btns.items():
            try:
                b.configure(text=self._tab_text(k, k == self.tab))
            except Exception:
                pass
        self._update_actions()

    def reload_status(self):
        try:
            fill_on = db.get_fill_sync_enabled()
        except Exception:
            fill_on = False
        try:
            lan_on = db.get_lan_enabled()
        except Exception:
            lan_on = False
        srv = getattr(self.app, "lan_server", None)
        running = srv is not None and getattr(srv, "running", False)
        urls = self._urls()
        lan_note = "旧版手机端页面（设置 → 局域网访问）：%s" % ("已开启" if lan_on else "未开启（不影响队员填报）")
        if fill_on and running:
            self.lan_dot.configure(fg="#2f855a")
            self.lan_label.configure(text="队员填报同步：运行中")
            self.addr_label.configure(text=("   ".join(urls)) if urls else ("端口 %s" % getattr(srv, "port", "")))
            first = urls[0] if urls else "http://<本机IP>:%s" % getattr(srv, "port", db.get_lan_port())
            self.web_hint.configure(text="队员网页版：%s/fill/    ·    APK：设置页输入上方地址 + 配对码，或点「扫码配对」扫描「配对二维码」；%s" % (first, lan_note))
            self.btn_toggle_lan.configure(text="关闭队员填报同步")
            T.set_enabled(self.btn_copy, bool(urls))
        elif fill_on:
            self.lan_dot.configure(fg="#c43d32")
            self.lan_label.configure(text="队员填报同步：服务未启动")
            self.addr_label.configure(text=(getattr(self.app, "lan_error", "") or "端口可能被占用"))
            self.web_hint.configure(text="已开启队员填报同步但服务未启动，请点右侧按钮重试；若仍失败请到「设置 → 局域网访问」更换端口。")
            self.btn_toggle_lan.configure(text="重新启动服务")
            T.set_enabled(self.btn_copy, False)
        else:
            self.lan_dot.configure(fg="#8a9bb5")
            self.lan_label.configure(text="队员填报同步：未开启")
            self.addr_label.configure(text="开启后队员才能同步表单、提交记录（与「设置 → 局域网访问」共用同一端口）")
            self.web_hint.configure(text="队员填报同步与旧版「局域网访问」相互独立：开启本开关不会打开旧版手机端页面；%s。首次开启若弹出 Windows 防火墙提示，请选择允许。" % lan_note)
            self.btn_toggle_lan.configure(text="开启队员填报同步")
            T.set_enabled(self.btn_copy, False)

    def reload_forms(self):
        try:
            self.app.refresh_templates()
        except Exception:
            pass
        self.templates = list(getattr(self.app, "templates", None) or [])
        try:
            rows = {r["template_id"]: r for r in fill_store.list_forms_admin()}
        except Exception:
            rows = {}
        self.form_rows = rows
        tree = self.trees.get("forms")
        if tree is None:
            return
        selected = tree.selection()[0] if tree.selection() else None
        tree.delete(*tree.get_children())
        for t in self.templates:
            row = rows.get(t["id"])
            if row:
                state = "已发布" if int(row["published"]) else "已撤回"
                vals = (t["name"], state, "v%s" % row["version"], _fmt(row["updated_at"]))
            else:
                vals = (t["name"], "未发布", "-", "-")
            tree.insert("", "end", iid=str(t["id"]), values=vals)
        if selected and tree.exists(selected):
            tree.selection_set(selected)
        published = sum(1 for r in rows.values() if int(r["published"]))
        self.forms_hint.configure(text="已发布 %d 个表单" % published if self.templates else "还没有表单模板，请先到「表单设计」创建")

    def reload_members(self):
        try:
            self.members = fill_store.list_members()
        except Exception:
            self.members = []
        try:
            devices = fill_store.list_devices()
        except Exception:
            devices = []
        by_member = {}
        for d in devices:
            if d["member_id"] not in by_member:
                by_member[d["member_id"]] = d
        self.devices_by_member = by_member
        tree = self.trees.get("members")
        if tree is None:
            return
        selected = tree.selection()[0] if tree.selection() else None
        tree.delete(*tree.get_children())
        for m in self.members:
            d = by_member.get(m["id"])
            online = bool(d and d.get("online"))
            src = "-" if not d else ("APK" if d.get("platform") == "apk" else ("网页" if d.get("platform") == "web" else (d.get("platform") or "-")))
            device = T.truncate(d.get("device_name") or "-", 22) if d else "-"
            pending = str(d.get("pending_count", 0)) if d else "-"
            hb = self._heartbeat_text(d) if d else "从未"
            pull = self._pull_text(d.get("pull") if d else None)
            tree.insert("", "end", iid=str(m["id"]), values=(
                m["name"], "在线" if online else "离线", src, device, pending, hb, pull,
                "启用" if int(m["enabled"]) else "已停用"))
        if selected and tree.exists(selected):
            tree.selection_set(selected)

    def reload_inbox(self):
        try:
            self.auto_var.set(fill_store.get_auto_import())
        except Exception:
            pass
        try:
            all_subs = fill_store.list_submissions(500)
        except Exception:
            all_subs = []
        want = str(self.inbox_status_var.get() or "全部") if hasattr(self, "inbox_status_var") else "全部"
        kw = str(self.inbox_q_var.get() or "").strip().lower() if hasattr(self, "inbox_q_var") else ""
        shown = []
        pending_n = 0
        for s in all_subs:
            state = self._inbox_state(s)
            if want != "全部" and state != want:
                continue
            if kw:
                hay = " ".join([str(s.get("member_name") or ""), str(s.get("form_name") or ""), str(s.get("return_reason") or ""),
                                str(s.get("message") or ""), str(s.get("record_uid") or "")]).lower()
                if kw not in hay:
                    continue
            shown.append(s)
            if state == "待管理员确认":
                pending_n += 1
        self.submissions = shown
        tree = self.trees.get("inbox")
        if tree is None:
            return
        selected = set(tree.selection()) if tree.selection() else set()
        tree.delete(*tree.get_children())
        for s in shown:
            state = self._inbox_state(s)
            tree.insert("", "end", iid=s["record_uid"], values=(
                _fmt(s.get("received_at")), s.get("member_name") or "-",
                "%s v%s" % (s.get("form_name") or "-", s.get("form_version")),
                state, T.truncate(self._inbox_msg(s, state), 46)))
        keep = [x for x in selected if tree.exists(x)]
        if keep:
            tree.selection_set(keep)
        try:
            self.inbox_hint.configure(text="显示 %d / %d 条 · 待管理员确认 %d 条" % (len(shown), len(all_subs), pending_n))
        except Exception:
            pass

    def _inbox_state(self, s):
        st = s.get("status")
        if st == "returned":
            return "已退回"
        if st == "rejected":
            return "已拒收"
        if s.get("record_id"):
            if int(s.get("rec_pending") or 0):
                return "待管理员确认"
            if s.get("rec_deleted"):
                return "记录已删除"
            return "已入库"
        return "已收件"

    def _inbox_msg(self, s, state):
        if state == "已退回":
            return s.get("return_reason") or "管理员退回，请修改后重新提交"
        if state == "已拒收":
            return (s.get("message") or "").strip("[] ")
        if state == "待管理员确认":
            return "在「待确认入库」确认或拒绝（拒绝会退回队员并附原因）"
        if state == "记录已删除":
            return "记录 #%s 已在回收站" % s.get("record_id")
        if state == "已入库":
            return "记录 #%s" % s.get("record_id")
        return ""

    def on_inbox_filter_changed(self):
        self.reload_inbox()
        self._update_actions()

    def on_inbox_reset(self):
        try:
            self.inbox_status_var.set("全部")
            self.inbox_q_var.set("")
        except Exception:
            pass
        self.reload_inbox()
        self._update_actions()

    # ------------------------------------------------------------------ 选择与按钮状态
    def _current_template(self):
        tree = self.trees.get("forms")
        sel = tree.selection() if tree is not None else ()
        if not sel:
            return None
        try:
            tid = int(sel[0])
        except Exception:
            return None
        return next((t for t in self.templates if t["id"] == tid), None)

    def _current_member(self):
        tree = self.trees.get("members")
        sel = tree.selection() if tree is not None else ()
        if not sel:
            return None
        try:
            mid = int(sel[0])
        except Exception:
            return None
        return next((m for m in self.members if m["id"] == mid), None)

    def _current_subs(self):
        tree = self.trees.get("inbox")
        sel = list(tree.selection()) if tree is not None else []
        by_uid = {s["record_uid"]: s for s in self.submissions}
        return [by_uid[u] for u in sel if u in by_uid]

    def _current_sub(self):
        subs = self._current_subs()
        return subs[0] if len(subs) == 1 else None

    def _pending_subs(self):
        return [s for s in self._current_subs() if s.get("record_id") and int(s.get("rec_pending") or 0)]

    def _update_actions(self):
        if self.tab == "forms":
            t = self._current_template()
            row = self.form_rows.get(t["id"]) if t else None
            T.set_enabled(self.btn_publish, t is not None)
            T.set_enabled(self.btn_settings, bool(row))
            T.set_enabled(self.btn_export, bool(row))
            T.set_enabled(self.btn_copy_json, bool(row))
            T.set_enabled(self.btn_withdraw, bool(row and int(row["published"])))
        elif self.tab == "members":
            m = self._current_member()
            for b in (self.btn_code, self.btn_qr, self.btn_revoke, self.btn_toggle_member, self.btn_rename):
                T.set_enabled(b, m is not None)
            d = self.devices_by_member.get(m["id"]) if m is not None else None
            T.set_enabled(self.btn_pull, bool(m is not None and d and d.get("online")))
            if m is not None:
                self.btn_toggle_member.configure(text=("停用" if int(m["enabled"]) else "启用"))
        elif self.tab == "inbox":
            _subs = self._current_subs()
            T.set_enabled(self.btn_view_sub, len(_subs) == 1)
            _pend = [s for s in _subs if s.get("record_id") and int(s.get("rec_pending") or 0)]
            T.set_enabled(self.btn_confirm_sel, len(_pend) >= 1)
            T.set_enabled(self.btn_return_sel, len(_pend) >= 1)

    # ------------------------------------------------------------------ 服务状态操作
    def on_toggle_lan(self):
        try:
            fill_on = db.get_fill_sync_enabled()
        except Exception:
            fill_on = False
        if fill_on:
            if not T.ask_confirm(self.app.root, "关闭队员填报同步",
                                 "关闭后队员将无法同步表单、无法上传记录，网页版也无法打开。\n队员手机里未同步的数据不会丢失，重新开启后可以继续同步。\n确定关闭吗？", danger=True):
                return
            db.set_fill_sync_enabled(False)
        else:
            db.set_fill_sync_enabled(True)
        try:
            self.app.apply_lan_settings()
        except Exception as e:
            T.show_error(self.app.root, "操作失败", "切换同步服务失败：%s" % e)
        if db.get_fill_sync_enabled() and not self._urls():
            T.show_error(self.app.root, "开启失败", "同步服务启动失败：\n%s" % (getattr(self.app, "lan_error", "") or "未知原因"))
        self.reload_status()
        self._update_actions()

    def on_copy_addr(self):
        urls = self._urls()
        if not urls:
            T.toast(self.app.root, "当前没有可用地址", "info")
            return
        url = urls[0]
        try:
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(url)
            self.app.root.update()
            T.toast(self.app.root, "已复制主程序地址：%s" % url, "success")
        except Exception:
            T.show_warning(self.app.root, "复制失败", "请手动记录主程序地址：\n%s" % url)

    # ------------------------------------------------------------------ 在线状态 / 拉取 / 二维码
    def _on_destroy(self, event=None):
        if event is not None and getattr(event, "widget", None) is not self.frame:
            return
        self._alive = False
        if self._auto_id is not None:
            try:
                self.app.root.after_cancel(self._auto_id)
            except Exception:
                pass
            self._auto_id = None

    def _schedule_auto(self):
        if not self._alive:
            return
        if self._auto_id is not None:
            try:
                self.app.root.after_cancel(self._auto_id)
            except Exception:
                pass
        try:
            self._auto_id = self.app.root.after(3000, self._auto_tick)
        except Exception:
            self._auto_id = None

    def _auto_tick(self):
        self._auto_id = None
        if not self._alive or getattr(self.app, "current_obj", None) is not self:
            return
        try:
            if self.tab == "members":
                self.reload_members()
                self._update_actions()
        except Exception:
            pass
        self._schedule_auto()

    def _heartbeat_text(self, d):
        if not d or not d.get("last_seen"):
            return "从未"
        import time as _time
        diff = int(_time.time()) - int(d.get("last_seen") or 0)
        if diff < 0:
            diff = 0
        if diff <= 5:
            return "刚刚"
        if diff < 60:
            return "%d 秒前" % diff
        if diff < 3600:
            return "%d 分钟前" % (diff // 60)
        try:
            return _time.strftime("%m-%d %H:%M", _time.localtime(int(d.get("last_seen") or 0)))
        except Exception:
            return "-"

    def _pull_text(self, pr):
        if not pr:
            return "-"
        st = pr.get("status")
        if st == "pending":
            return "等待对方确认"
        if st == "accepted":
            return "已同意·上传中"
        if st == "done":
            return pr.get("note") or "已完成"
        if st == "rejected":
            return "对方已拒绝"
        if st == "expired":
            return "已过期"
        if st == "canceled":
            return "已取消"
        return str(st or "-")

    def on_pull(self):
        m = self._current_member()
        if m is None:
            return
        d = self.devices_by_member.get(m["id"])
        if not d or not d.get("online"):
            T.show_warning(self.app.root, "设备不在线",
                           "「%s」当前没有在线设备。\n请让队员打开「队员填报」APK 或网页版并保持页面在前台，再点刷新/拉取。" % m["name"])
            return
        src = "APK" if d.get("platform") == "apk" else ("网页" if d.get("platform") == "web" else (d.get("platform") or "设备"))
        msg = ("向「%s」的在线设备发送拉取请求？\n\n设备：%s · %s\n当前待同步：%s 条\n\n"
               "对方设备会弹出确认框，队员点击「同意」后才会开始上传（只上传待同步记录，不读取草稿和已同步记录）。\n60 秒内未回应自动失效。") % (
            m["name"], src, d.get("device_name") or "未知设备", d.get("pending_count", 0))
        if not T.ask_confirm(self.app.root, "拉取待同步（需对方同意）", msg):
            return
        try:
            res = fill_store.create_pull_request(d["token_hash"])
        except Exception as e:
            T.show_error(self.app.root, "发送失败", str(e))
            return
        if not res.get("ok"):
            T.show_warning(self.app.root, "无法拉取", res.get("message") or "发送拉取请求失败")
            return
        T.toast(self.app.root, "已发送拉取请求，等待「%s」在手机上确认" % m["name"], "success")
        self.reload_members()
        self._update_actions()

    def _qr_photo(self, text, scale=6):
        try:
            import fill_qr
            b64 = fill_qr.png_base64(text, scale=scale, border=2)
            photo = tk.PhotoImage(data=b64)
        except Exception as e:
            T.show_warning(self.app.root, "二维码生成失败", "无法生成二维码：%s" % e)
            return None
        self._qr_photos.append(photo)
        return photo

    def on_show_qr(self):
        m = self._current_member()
        if m is None:
            return
        try:
            res = fill_store.generate_pair_code(m["id"])
        except Exception as e:
            T.show_warning(self.app.root, "无法生成配对码", str(e))
            return
        import fill_qr
        urls = self._urls()
        addr = urls[0] if urls else ("http://<本机IP>:%s" % db.get_lan_port())
        uri = fill_qr.pair_uri(addr, res["code"])
        photo = self._qr_photo(uri, scale=6)
        if photo is None:
            return
        apk_photo = None
        if urls:
            apk_photo = self._qr_photo(urls[0] + "/fill/app.apk", scale=4)
        panel = T.COLORS["panel"]
        top = tk.Toplevel(self.app.root)
        top.title("配对二维码 — %s" % m["name"])
        top.configure(bg=panel)
        top.transient(self.app.root)
        top.resizable(False, False)
        top._qr_keep = [photo] + ([apk_photo] if apk_photo is not None else [])
        body = tk.Frame(top, bg=panel)
        body.pack(padx=22, pady=18)
        left = tk.Frame(body, bg=panel)
        left.pack(side="left", anchor="n")
        tk.Label(left, text="队员：%s" % m["name"], bg=panel, fg=T.COLORS["ink"], font=T.f(13, True)).pack(anchor="w")
        tk.Label(left, text="用「队员填报」APK 的「扫码配对」扫描", bg=panel, fg=T.COLORS["ink2"], font=T.f(9)).pack(anchor="w", pady=(2, 8))
        tk.Label(left, image=photo, bg="#ffffff", bd=1, relief="solid").pack()
        tk.Label(left, text="主程序地址：%s   配对码：%s" % (addr, res["code"]), bg=panel, fg=T.COLORS["ink"], font=T.f(11, True)).pack(anchor="w", pady=(8, 2))
        tk.Label(left, text="配对码 10 分钟内有效，仅可使用一次；扫完自动完成配对并同步表单。", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(anchor="w")
        if apk_photo is not None:
            right = tk.Frame(body, bg=panel)
            right.pack(side="left", anchor="n", padx=(20, 0))
            tk.Label(right, text="下载安装 APK", bg=panel, fg=T.COLORS["ink"], font=T.f(10, True)).pack(anchor="w")
            tk.Label(right, text="手机扫码下载", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(anchor="w", pady=(2, 8))
            tk.Label(right, image=apk_photo, bg="#ffffff", bd=1, relief="solid").pack()
            tk.Label(right, text=urls[0] + "/fill/app.apk", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(anchor="w", pady=(6, 0))
        btns = tk.Frame(top, bg=panel)
        btns.pack(fill="x", padx=22, pady=(0, 14))
        T.button(btns, "关闭", top.destroy, small=True).pack(side="right")
        top.update_idletasks()
        try:
            x = self.app.root.winfo_rootx() + (self.app.root.winfo_width() - top.winfo_width()) // 2
            y = self.app.root.winfo_rooty() + (self.app.root.winfo_height() - top.winfo_height()) // 3
            top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        except Exception:
            pass
        top.grab_set()
        top.bind("<Escape>", lambda e: top.destroy())
        self.reload_members()

    # ------------------------------------------------------------------ 表单填报设置（指定队员 / 配额 / 自动同步）
    def on_form_settings(self):
        t = self._current_template()
        if t is None:
            return
        row = self.form_rows.get(t["id"])
        if not row:
            T.show_warning(self.app.root, "提示", "请先点「发布 / 更新发布」把表单发布给队员，再设置填报范围、配额与自动同步。")
            return
        panel = T.COLORS["panel"]
        top = tk.Toplevel(self.app.root)
        top.title("填报设置 — %s" % t["name"])
        top.configure(bg=panel)
        top.transient(self.app.root)
        top.resizable(False, False)
        wrap = tk.Frame(top, bg=panel)
        wrap.pack(padx=18, pady=14, fill="both", expand=True)
        tk.Label(wrap, text="表单：%s（v%s）" % (t["name"], row["version"]), bg=panel, fg=T.COLORS["ink"], font=T.f(11, True)).pack(anchor="w")
        tk.Label(wrap, text="设置指定队员填报、每人限填份数与是否自动同步；保存后队员端下次同步 / 心跳生效。", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(anchor="w", pady=(2, 8))
        mode_var = tk.StringVar(value=("all" if int(row.get("assign_all", 1)) else "selected"))
        mrow = tk.Frame(wrap, bg=panel)
        mrow.pack(fill="x")
        tk.Label(mrow, text="适用队员", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(side="left")
        tk.Radiobutton(mrow, text="全部队员", value="all", variable=mode_var, command=lambda: on_mode_set(), bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), anchor="w").pack(side="left", padx=(10, 0))
        tk.Radiobutton(mrow, text="仅指定队员", value="selected", variable=mode_var, command=lambda: on_mode_set(), bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), anchor="w").pack(side="left", padx=(12, 0))
        mtf, mtree = T.make_tree(wrap, ("name",), ("队员（可按住 Ctrl 多选；仅「仅指定队员」时生效）",), widths=(320,), height=6, selectmode="extended")
        mtf.pack(fill="x", pady=(6, 6))
        try:
            members = fill_store.list_members()
        except Exception:
            members = []
        wanted = set()
        try:
            wanted = set(int(x) for x in json.loads(row.get("member_ids") or "[]"))
        except Exception:
            wanted = set()
        for m in members:
            label = m["name"] + ("（已停用）" if not int(m["enabled"]) else "")
            mtree.insert("", "end", iid=str(m["id"]), values=(label,))
        pre = [str(m["id"]) for m in members if m["id"] in wanted]
        if pre:
            try:
                mtree.selection_set(pre)
            except Exception:
                pass

        def on_mode_set():
            try:
                mtree.configure(selectmode=("extended" if mode_var.get() == "selected" else "none"))
            except Exception:
                pass
        on_mode_set()

        qrow = tk.Frame(wrap, bg=panel)
        qrow.pack(fill="x", pady=(4, 0))
        tk.Label(qrow, text="每人限填份数（0 = 不限）", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(side="left")
        qvar = tk.StringVar(value=str(int(row.get("quota_per_member") or 0)))
        qe = T.entry(qrow, textvariable=qvar, width=8)
        qe.pack(side="left", padx=(8, 0), ipady=3)
        tk.Label(qrow, text="退回 / 拒收的记录不占名额", bg=panel, fg=T.COLORS["ink4"], font=T.f(8)).pack(side="left", padx=(8, 0))
        avar = tk.BooleanVar(value=bool(int(row.get("auto_sync", 1))))
        tk.Checkbutton(wrap, text="自动同步：打开队员端时自动上传该表单的记录（关闭后需队员手动点同步或主程序拉取）", variable=avar,
                       bg=panel, activebackground=panel, selectcolor="#ffffff", font=T.f(9), anchor="w", justify="left", wraplength=430,
                       highlightthickness=0, bd=0).pack(anchor="w", pady=(10, 0))
        btns = tk.Frame(wrap, bg=panel)
        btns.pack(fill="x", pady=(12, 0))

        def save(*a):
            try:
                q = int(str(qvar.get() or "0").strip() or "0")
            except Exception:
                T.show_warning(top, "提示", "每人限填份数应为 0–9999 的整数")
                return
            if q < 0 or q > 9999:
                T.show_warning(top, "提示", "每人限填份数应为 0–9999 的整数")
                return
            sel_all = (mode_var.get() == "all")
            ids = [int(x) for x in mtree.selection()] if not sel_all else []
            if not sel_all and not ids:
                T.show_warning(top, "提示", "选择了「仅指定队员」时，请至少选择一名队员。")
                return
            try:
                res = fill_store.update_form_settings(t["id"], assign_all=sel_all, member_ids=ids, quota_per_member=q, auto_sync=bool(avar.get()))
            except Exception as e:
                T.show_error(top, "保存失败", str(e))
                return
            top.destroy()
            if res.get("version_bumped"):
                T.toast(self.app.root, "已保存填报设置，自动同步变更，表单版本升为 v%s" % res.get("version"), "success")
            else:
                T.toast(self.app.root, "已保存填报设置", "success")
            self.reload_forms()
            self._update_actions()

        T.button(btns, "取消", top.destroy, small=True).pack(side="right")
        T.button(btns, "保存设置", save, kind="primary", small=True).pack(side="right", padx=(0, 6))
        top.bind("<Escape>", lambda e: top.destroy())
        top.update_idletasks()
        try:
            x = self.app.root.winfo_rootx() + (self.app.root.winfo_width() - top.winfo_width()) // 2
            y = self.app.root.winfo_rooty() + (self.app.root.winfo_height() - top.winfo_height()) // 3
            top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        except Exception:
            pass
        top.grab_set()

    # ------------------------------------------------------------------ 表单发布
    def on_publish(self):
        t = self._current_template()
        if t is None:
            return
        try:
            res = fill_store.publish_form(t["id"])
        except Exception as e:
            T.show_error(self.app.root, "发布失败", str(e))
            return
        if res.get("changed"):
            T.toast(self.app.root, "已发布「%s」v%s" % (t["name"], res["version"]), "success")
        else:
            T.toast(self.app.root, "内容没有变化，无需更新发布", "info")
        self.reload_forms()
        self._update_actions()

    def on_export_json(self):
        t = self._current_template()
        if t is None or t["id"] not in self.form_rows:
            T.show_warning(self.app.root, "提示", "请先发布该表单，再导出 JSON。")
            return
        try:
            pkg = fill_store.export_package(t["id"])
        except Exception as e:
            T.show_error(self.app.root, "导出失败", str(e))
            return
        form = pkg.get("form") or {}
        default = "填报表单_%s_v%s.xform.json" % (form.get("name") or "表单", form.get("version") or 1)
        path = T.ask_save_path(self.app.root, "导出表单 JSON", default, "json")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(pkg, ensure_ascii=False, indent=1))
        except Exception as e:
            T.show_error(self.app.root, "导出失败", "写入文件失败：%s" % e)
            return
        T.toast(self.app.root, "已导出：%s" % os.path.basename(path), "success")

    def on_copy_json(self):
        t = self._current_template()
        if t is None or t["id"] not in self.form_rows:
            T.show_warning(self.app.root, "提示", "请先发布该表单，再复制 JSON。")
            return
        try:
            pkg = fill_store.export_package(t["id"])
            text = json.dumps(pkg, ensure_ascii=False, indent=1)
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(text)
            self.app.root.update()
            T.toast(self.app.root, "JSON 文本已复制，可粘贴发给队员导入", "success")
        except Exception as e:
            T.show_error(self.app.root, "复制失败", str(e))

    def on_withdraw(self):
        t = self._current_template()
        row = self.form_rows.get(t["id"]) if t else None
        if not row or not int(row["published"]):
            return
        if not T.ask_confirm(self.app.root, "撤回表单",
                             "撤回后队员端不再显示该表单（「%s」）；已有草稿仍可提交，主程序仍会接收补传。\n已同步入库的记录不受影响。确定撤回吗？" % t["name"], danger=True):
            return
        try:
            fill_store.withdraw_form(t["id"])
        except Exception as e:
            T.show_error(self.app.root, "撤回失败", str(e))
            return
        T.toast(self.app.root, "已撤回「%s」" % t["name"], "success")
        self.reload_forms()
        self._update_actions()

    # ------------------------------------------------------------------ 队员与配对
    def on_add_member(self):
        res = self._ask_member("新增队员", "", "")
        if res is None:
            return
        name, remark = res
        try:
            fill_store.add_member(name, remark)
        except Exception as e:
            T.show_warning(self.app.root, "无法新增", str(e))
            return
        T.toast(self.app.root, "已新增队员「%s」" % name, "success")
        self.reload_members()
        self._update_actions()

    def on_show_code(self):
        m = self._current_member()
        if m is None:
            return
        try:
            res = fill_store.generate_pair_code(m["id"])
        except Exception as e:
            T.show_warning(self.app.root, "无法生成配对码", str(e))
            return
        urls = self._urls()
        addr = urls[0] if urls else ("http://<本机IP>:%s" % db.get_lan_port())
        T.ask_ok(self.app.root, "配对码 — %s" % m["name"],
                 "队员：%s\n\n主程序地址：%s\n配对码：%s\n\n配对码 10 分钟内有效，仅可使用一次。\n请在队员端「设置 / 配对」里输入主程序地址与配对码；配对成功后即可同步表单。" % (m["name"], addr, res["code"]))
        self.reload_members()

    def on_revoke_tokens(self):
        m = self._current_member()
        if m is None:
            return
        if not T.ask_confirm(self.app.root, "撤销设备",
                             "将让「%s」已经配对的手机 / 浏览器在下次同步时失效，需要重新输入配对码。\n队员手机里未同步的草稿和记录不会丢失。确定撤销吗？" % m["name"], danger=True):
            return
        try:
            fill_store.revoke_member_tokens(m["id"])
        except Exception as e:
            T.show_error(self.app.root, "撤销失败", str(e))
            return
        T.toast(self.app.root, "已撤销「%s」的设备令牌" % m["name"], "success")
        self.reload_members()

    def on_toggle_member(self):
        m = self._current_member()
        if m is None:
            return
        new_enabled = not bool(int(m["enabled"]))
        try:
            fill_store.update_member(m["id"], enabled=new_enabled)
        except Exception as e:
            T.show_error(self.app.root, "操作失败", str(e))
            return
        T.toast(self.app.root, "已%s队员「%s」" % ("启用" if new_enabled else "停用", m["name"]), "success")
        self.reload_members()
        self._update_actions()

    def on_rename_member(self):
        m = self._current_member()
        if m is None:
            return
        res = self._ask_member("修改队员信息", m["name"], m.get("remark") or "")
        if res is None:
            return
        name, remark = res
        try:
            fill_store.update_member(m["id"], name=name, remark=remark)
        except Exception as e:
            T.show_warning(self.app.root, "无法保存", str(e))
            return
        T.toast(self.app.root, "已保存队员信息", "success")
        self.reload_members()
        self._update_actions()

    # ------------------------------------------------------------------ 同步收件
    def on_auto_changed(self):
        try:
            fill_store.set_auto_import(bool(self.auto_var.get()))
        except Exception as e:
            T.show_error(self.app.root, "保存失败", str(e))
            return
        if self.auto_var.get():
            T.toast(self.app.root, "队员提交将直接进入正式记录", "success")
        else:
            T.toast(self.app.root, "队员提交将先进入「待确认入库」", "info")

    def on_confirm_selected(self):
        pend = self._pending_subs()
        if not pend:
            T.show_warning(self.app.root, "提示", "请先选择状态为「待管理员确认」的记录。")
            return
        ids = [int(s["record_id"]) for s in pend]
        if not T.ask_confirm(self.app.root, "批量确认入库",
                             "确定将选中的 %d 条队员记录确认入库吗？\n确认后计入正式记录，可参与查询、统计和导出。" % len(ids)):
            return
        try:
            n = db.confirm_pending(ids)
        except Exception as e:
            T.show_error(self.app.root, "确认失败", str(e))
            return
        T.toast(self.app.root, "已确认入库 %d 条记录" % n, "success")
        self.app.refresh_badge()
        self.reload_inbox()
        self._update_actions()

    def on_return_selected(self):
        pend = self._pending_subs()
        if not pend:
            T.show_warning(self.app.root, "提示", "请先选择状态为「待管理员确认」的记录。")
            return
        from tkinter import simpledialog
        reason = simpledialog.askstring(
            "批量退回给队员",
            "将退回选中的 %d 条队员记录（并移入回收站）。\n请填写退回原因（队员端会显示，方便其修改后重新提交）：" % len(pend),
            parent=self.app.root, initialvalue="请核对并修改后重新提交")
        if reason is None:
            return
        reason = str(reason).strip()[:200] or "管理员未通过，请核对后修改并重新提交"
        if not T.ask_confirm(self.app.root, "批量退回队员",
                             "确定将选中的 %d 条记录退回给提交的队员吗？\n\n退回原因：%s\n\n记录会移入回收站；队员端下次同步会在「待同步」看到退回记录和原因，修改后可重新提交。" % (len(pend), reason), danger=True):
            return
        ids = [int(s["record_id"]) for s in pend]
        try:
            n = db.soft_delete_records(ids)
            ret = 0
            for rid in ids:
                if fill_store.return_pending_record(rid, reason):
                    ret += 1
        except Exception as e:
            T.show_error(self.app.root, "退回失败", str(e))
            return
        T.toast(self.app.root, "已退回 %d 条给队员（另移入回收站 %d 条）" % (ret, n), "success")
        self.app.refresh_badge()
        self.reload_inbox()
        self._update_actions()

    def on_view_submission(self):
        s = self._current_sub()
        if s is None:
            return
        lines = []
        lines.append("队员：%s（ID %s）" % (s.get("member_name") or "-", s.get("member_id")))
        lines.append("表单：%s  v%s" % (s.get("form_name") or "-", s.get("form_version")))
        lines.append("填报时间：%s" % (s.get("filled_at") or "-").replace("T", " "))
        lines.append("接收时间：%s" % (s.get("received_at") or "-").replace("T", " "))
        lines.append("来源：%s %s  %s" % (s.get("platform") or "-", s.get("app_version") or "", s.get("device_name") or ""))
        if s.get("status") == "returned":
            lines.append("状态：已退回给队员 · 原因：%s（退回时间 %s）" % (s.get("return_reason") or "", (s.get("returned_at") or "").replace("T", " ")))
        elif s.get("status") == "rejected":
            lines.append("状态：已拒收 · %s" % (s.get("message") or ""))
        elif s.get("record_id"):
            if int(s.get("rec_pending") or 0):
                lines.append("状态：待管理员确认 · 记录 #%s（请在「待确认入库」确认或拒绝；拒绝会退回队员并附原因）" % s.get("record_id"))
            elif s.get("rec_deleted"):
                lines.append("状态：记录 #%s 已移入回收站" % s.get("record_id"))
            else:
                lines.append("状态：已入库 · 记录 #%s（可在「记录管理」中查看 / 修改 / 导出）" % s.get("record_id"))
        else:
            lines.append("状态：已接收（未关联记录）")
        lines.append("")
        lines.append("—— 提交的原始数据 ——")
        try:
            data = json.loads(s.get("data_json") or "{}")
            lines.append(json.dumps(data, ensure_ascii=False, indent=2))
        except Exception:
            lines.append(str(s.get("data_json")))
        self._show_text_dialog("收件详情 — %s" % (s.get("member_name") or ""), "\n".join(lines))

    # ------------------------------------------------------------------ 对话框
    def _ask_member(self, title, name0, remark0):
        root = self.app.root
        panel = T.COLORS["panel"]
        top = tk.Toplevel(root)
        top.title(title)
        top.configure(bg=panel)
        top.transient(root)
        top.resizable(False, False)
        out = {"value": None}
        tk.Label(top, text="队员姓名  *", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", padx=18, pady=(14, 2))
        nv = tk.StringVar(value=name0)
        ne = T.entry(top, textvariable=nv, width=32)
        ne.pack(fill="x", padx=18, ipady=5)
        tk.Label(top, text="备注（可选）", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", padx=18, pady=(10, 2))
        rv = tk.StringVar(value=remark0)
        re_ = T.entry(top, textvariable=rv, width=32)
        re_.pack(fill="x", padx=18, ipady=5)
        btns = tk.Frame(top, bg=panel)
        btns.pack(fill="x", padx=18, pady=12)

        def ok(*a):
            nm = nv.get().strip()
            if not nm:
                T.show_warning(top, "提示", "请填写队员姓名")
                return
            out["value"] = (nm, rv.get().strip())
            top.destroy()

        def cancel(*a):
            top.destroy()

        T.button(btns, "取消", cancel, small=True).pack(side="right")
        T.button(btns, "确定", ok, kind="primary", small=True).pack(side="right", padx=(0, 6))
        ne.bind("<Return>", ok)
        re_.bind("<Return>", ok)
        top.bind("<Escape>", cancel)
        top.update_idletasks()
        try:
            x = root.winfo_rootx() + (root.winfo_width() - top.winfo_width()) // 2
            y = root.winfo_rooty() + (root.winfo_height() - top.winfo_height()) // 3
            top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        except Exception:
            pass
        top.grab_set()
        ne.focus_set()
        top.wait_window()
        return out["value"]

    def _show_text_dialog(self, title, text):
        root = self.app.root
        panel = T.COLORS["panel"]
        top = tk.Toplevel(root)
        top.title(title)
        top.configure(bg=panel)
        top.transient(root)
        top.geometry("640x480")
        wrap = tk.Frame(top, bg=panel)
        wrap.pack(fill="both", expand=True, padx=14, pady=(12, 8))
        ta = T.text_area(wrap, height=18)
        ta.pack(fill="both", expand=True)
        ta.insert("1.0", text)
        ta.configure(state="disabled")
        T.button(top, "关闭", top.destroy, small=True).pack(anchor="e", padx=14, pady=(0, 12))
        top.bind("<Escape>", lambda e: top.destroy())
