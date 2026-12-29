# -*- coding: utf-8 -*-
"""设置页：欢迎页名称、启动密码、数据包迁移与数据目录。"""
import json
import os
import time
import tkinter as tk

import app_upgrade
import db
import ops
import quick_access
import tkutil as T
from page_io import RestoreDialog


class PasswordDialog:
    def __init__(self, app, mode="set", on_done=None):
        self.app = app
        self.mode = mode
        self.on_done = on_done
        self.closed = False
        titles = {"set": "设置启动密码", "change": "修改启动密码", "clear": "关闭密码保护"}
        win = T.make_dialog(app.root, titles.get(mode, "密码"), 460, 400 if mode != "clear" else 310)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=22, pady=(16, 8))
        self.vars = {}
        self.entries = {}
        self.first_key = None

        def add_field(key, label):
            tk.Label(body, text=label, bg=bg, fg=T.COLORS["ink2"], font=T.f(9, True)).pack(anchor="w", pady=(10 if self.vars else 0, 0))
            var = tk.StringVar()
            e = tk.Entry(body, textvariable=var, show="●", font=T.f(10), relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=T.COLORS["field"], highlightcolor=T.COLORS["primary_line"], bg=T.COLORS["field"],
                         fg=T.COLORS["ink"], insertbackground=T.COLORS["ink"])
            e.pack(fill="x", ipady=5, pady=(4, 0))
            e.bind("<Return>", lambda ev: self.submit())
            self.vars[key] = var
            self.entries[key] = e
            if self.first_key is None:
                self.first_key = key

        if mode == "clear":
            add_field("old", "当前密码")
            note = "关闭后，下次启动软件将不再需要输入密码；已有数据不受影响。"
        else:
            if mode == "change":
                add_field("old", "当前密码")
            add_field("new", "新密码（4–64 位）")
            add_field("new2", "确认新密码")
            note = "设置后下次启动软件时生效。密码以不可逆哈希形式保存在本机数据库，忘记后无法找回，请妥善保管。"
        self.err = tk.Label(body, text="", bg=bg, fg=T.COLORS["danger"], font=T.f(9), anchor="w", justify="left")
        self.err.pack(fill="x", pady=(8, 0))
        tk.Label(body, text=note, bg=bg, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=390).pack(fill="x", pady=(4, 0))
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=22, pady=12)
        self.ok_text = {"set": "设置密码", "change": "保存新密码", "clear": "关闭密码保护"}.get(mode, "确定")
        self.btn_ok = T.button(fp, self.ok_text, self.submit, kind=("danger" if mode == "clear" else "primary"))
        self.btn_ok.pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if T.SILENT:
            try:
                win.withdraw()
            except Exception:
                pass
        else:
            try:
                win.grab_set()
                win.focus_set()
                win.after(70, lambda: self.entries[self.first_key].focus_set())
            except Exception:
                pass
        app.last_dialog = self

    def submit(self):
        if self.closed:
            return False
        v = dict((k, var.get()) for k, var in self.vars.items())
        try:
            if self.mode == "set":
                if len(v["new"]) < 4:
                    raise ValueError("密码长度至少 4 位")
                if v["new"] != v["new2"]:
                    raise ValueError("两次输入的新密码不一致")
                db.set_password(v["new"])
                msg = "已设置启动密码，下次启动软件时生效"
            elif self.mode == "change":
                if not db.verify_password(v["old"]):
                    raise ValueError("当前密码不正确")
                if len(v["new"]) < 4:
                    raise ValueError("密码长度至少 4 位")
                if v["new"] != v["new2"]:
                    raise ValueError("两次输入的新密码不一致")
                if v["new"] == v["old"]:
                    raise ValueError("新密码不能与当前密码相同")
                db.set_password(v["new"])
                msg = "启动密码已修改，下次启动软件时生效"
            else:
                if not db.verify_password(v["old"]):
                    raise ValueError("当前密码不正确")
                db.clear_password()
                msg = "已关闭密码保护，下次启动软件无需输入密码"
        except ValueError as e:
            self.err.configure(text=str(e))
            return False
        T.toast(self.app.root, msg, "success")
        self.close()
        if self.on_done:
            self.on_done()
        return True

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass


class SettingsPage:
    def __init__(self, app):
        self.app = app
        self.host = app.page_host
        self.title_var = tk.StringVar(value=app.app_title)
        self.pw_dialog = None
        self.transfer_dialog = None
        self.remind_dialog = None
        self.quick_dialog = None
        self.last_export_path = None
        self._build()

    def _card_head(self, parent, ch, title, desc, soft, accent):
        panel = T.COLORS["panel"]
        head = tk.Frame(parent, bg=panel)
        head.pack(fill="x")
        tk.Label(head, text=ch, bg=soft, fg=accent, font=T.f(11, True), width=3, pady=6).pack(side="left", anchor="n")
        col = tk.Frame(head, bg=panel)
        col.pack(side="left", padx=(11, 0), fill="x", expand=True)
        tk.Label(col, text=title, bg=panel, fg=T.COLORS["ink"], font=T.f(11, True), anchor="w").pack(fill="x")
        tk.Label(col, text=desc, bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=790).pack(fill="x", pady=(2, 0))

    def _build(self):
        pat = T.COLORS
        bg = pat["bg"]
        panel = pat["panel"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        self.scroll = T.Scrollable(self.frame, bg=bg)
        self.scroll.pack(fill="both", expand=True)
        wrap = tk.Frame(self.scroll.inner, bg=bg)
        wrap.pack(fill="both", expand=True, padx=2, pady=2)
        hdr = tk.Frame(wrap, bg=bg)
        hdr.pack(fill="x", pady=(0, 14))
        tk.Label(hdr, text="设置", bg=bg, fg=pat["ink"], font=T.f(18, True)).pack(anchor="w")
        tk.Label(hdr, text="软件名称、启动密码、局域网访问、附件命名与数据包迁移", bg=bg, fg=pat["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))

        # ---------------- 软件名称（欢迎页名称） ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "名", "软件名称（欢迎页名称）",
                        "显示在概览（欢迎）页顶部、窗口标题和左侧栏。留空或填回默认名称「检查记录管理」即可恢复默认。",
                        pat["primary_soft"], pat["primary"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        tk.Label(row, text="欢迎页名称", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left")
        self.title_entry = T.entry(row, textvariable=self.title_var, width=32)
        self.title_entry.pack(side="left", padx=(8, 10), ipady=5)
        self.title_entry.bind("<Return>", lambda e: self.save_title())
        T.button(row, "保存名称", self.save_title, kind="primary").pack(side="left")
        T.button(row, "恢复默认", self.reset_title).pack(side="left", padx=(8, 0))
        self.title_hint = tk.Label(body, text="当前生效：%s" % self.app.app_title, bg=panel, fg=pat["ink3"], font=T.f(8), anchor="w")
        self.title_hint.pack(fill="x", pady=(10, 0))

        # ---------------- 启动密码 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "锁", "启动密码",
                        "开启后，每次启动软件都需要先输入密码。密码以不可逆哈希形式保存在本机数据库；忘记后无法通过软件找回，请妥善保管。",
                        pat["warn_soft"], pat["warn"])
        self.security_body = tk.Frame(body, bg=panel)
        self.security_body.pack(fill="x", pady=(12, 0))
        self._render_security()

        # ---------------- 到期提醒 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "提", "到期提醒",
                        "开启后，启动软件时与概览页会提醒已逾期或即将到期的记录；可关闭，也可设置提前提醒天数。可在「表单设计」中把日期字段（如整改期限）设为「到期提醒日期」。",
                        pat["danger_soft"], pat["danger"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        self.remind_var = tk.BooleanVar(value=bool(db.get_remind_enabled()))
        tk.Checkbutton(row, text="开启到期提醒", variable=self.remind_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(side="left")
        tk.Label(row, text="   提前提醒天数", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left", padx=(12, 0))
        self.remind_days_var = tk.StringVar(value=str(db.get_remind_days()))
        self.remind_spin = tk.Spinbox(row, from_=0, to=365, width=5, textvariable=self.remind_days_var, font=T.f(10), relief="flat", bd=0,
                                      highlightthickness=1, highlightbackground=pat["field"], highlightcolor=pat["primary_line"],
                                      bg=pat["field"], fg=pat["ink"])
        self.remind_spin.pack(side="left", padx=(6, 4), ipady=3)
        tk.Label(row, text="天（0 表示到期当天起提醒）", bg=panel, fg=pat["ink3"], font=T.f(8)).pack(side="left", padx=(0, 12))
        self.btn_remind_save = T.button(row, "保存提醒设置", self.save_remind, kind="primary", small=True)
        self.btn_remind_save.pack(side="left")
        T.button(row, "立即查看", self.on_view_reminders, small=True).pack(side="left", padx=(6, 0))
        self.remind_hint = tk.Label(body, text="", bg=panel, fg=pat["ink3"], font=T.f(8), anchor="w")
        self.remind_hint.pack(fill="x", pady=(8, 0))
        self._update_remind_hint()

        # ---------------- 后台运行与快捷键 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "托", "后台运行与快捷键",
                        "关闭主窗口时可最小化到系统托盘继续后台运行；全局快捷键在其他程序中也能呼出主界面或直接打开快速录入（程序需在运行中）。",
                        pat["success_soft"], pat["success"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        self.background_var = tk.BooleanVar(value=bool(db.get_background_enabled()))
        tk.Checkbutton(row, text="关闭主窗口时最小化到系统托盘（后台运行）", variable=self.background_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(side="left")
        row2 = tk.Frame(body, bg=panel)
        row2.pack(fill="x", pady=(8, 0))
        self.hotkeys_var = tk.BooleanVar(value=bool(db.get_hotkeys_enabled()))
        tk.Checkbutton(row2, text="启用全局快捷键", variable=self.hotkeys_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(side="left")
        tk.Label(row2, text="   Ctrl+Alt+1 呼出主界面；Ctrl+Alt+2 呼出主界面并打开快速录入", bg=panel, fg=pat["ink3"], font=T.f(8)).pack(side="left")
        row3 = tk.Frame(body, bg=panel)
        row3.pack(fill="x", pady=(10, 0))
        self.btn_behavior_save = T.button(row3, "保存后台与快捷键设置", self.save_behavior, kind="primary", small=True)
        self.btn_behavior_save.pack(side="left")
        T.button(row3, "立即隐藏到托盘", self.hide_to_tray, small=True).pack(side="left", padx=(6, 0))
        self.behavior_hint = tk.Label(body, text="", bg=panel, fg=pat["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=820)
        self.behavior_hint.pack(fill="x", pady=(8, 0))
        self._update_behavior_hint()

        # ---------------- 局域网访问（手机查询 / 录入） ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "网", "局域网访问（手机查询与录入）",
                        "开启后，同一局域网 / Wi-Fi 下的手机用浏览器打开下面网址，使用「局域网用户」的用户名和密码登录，即可查询、录入和管理自己的记录；电脑需保持本软件运行（可最小化到托盘）。若手机打不开，请允许 Windows 防火墙对「检查记录管理」的专用网络访问。",
                        pat["primary_soft"], pat["primary"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        self.lan_enabled_var = tk.BooleanVar(value=bool(db.get_lan_enabled()))
        tk.Checkbutton(row, text="开启局域网访问", variable=self.lan_enabled_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(side="left")
        tk.Label(row, text="   端口", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left", padx=(10, 0))
        self.lan_port_var = tk.StringVar(value=str(db.get_lan_port()))
        self.lan_port_entry = T.entry(row, textvariable=self.lan_port_var, width=7)
        self.lan_port_entry.pack(side="left", padx=(6, 10), ipady=4)
        self.btn_lan_save = T.button(row, "保存并应用", self.save_lan, kind="primary", small=True)
        self.btn_lan_save.pack(side="left", padx=(10, 0))
        T.button(row, "复制手机地址", self.copy_lan_url, small=True).pack(side="left", padx=(6, 0))
        self.btn_lan_users = T.button(row, "管理局域网用户…", self.on_lan_users, small=True)
        self.btn_lan_users.pack(side="left", padx=(6, 0))
        self.lan_hint = tk.Label(body, text="", bg=panel, fg=pat["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=820)
        self.lan_hint.pack(fill="x", pady=(8, 0))
        tk.Label(body, text="安全提示：局域网访问使用 HTTP 明文传输，请仅在可信 Wi-Fi / 局域网使用，并为局域网用户设置较强密码；连续登录失败 5 次将暂时限制登录 5 分钟。",
                 bg=panel, fg=pat["warn"], font=T.f(8), anchor="w", justify="left", wraplength=820).pack(fill="x", pady=(4, 0))
        self._update_lan_hint()

        # ---------------- 锁定保护（自动锁定 / 手动锁定） ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "锁", "锁定保护（离开自动锁定 / 手动锁定）",
                        "开启后，超过设定时间没有键盘 / 鼠标操作会自动锁定并隐藏界面；顶栏的「锁定」按钮可随时手动锁定。锁定后需输入启动密码才能解锁查看记录（请先在「启动密码」中设置密码）。",
                        pat["seal_soft"], pat["seal"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        self.lock_auto_var = tk.BooleanVar(value=bool(db.get_auto_lock_enabled()))
        tk.Checkbutton(row, text="无操作时自动锁定", variable=self.lock_auto_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(side="left")
        tk.Label(row, text="   空闲", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left", padx=(10, 0))
        self.lock_minutes_var = tk.StringVar(value=str(db.get_auto_lock_minutes()))
        self.lock_spin = tk.Spinbox(row, from_=1, to=120, width=5, textvariable=self.lock_minutes_var, font=T.f(10), relief="flat", bd=0,
                                    highlightthickness=1, highlightbackground=pat["field"], highlightcolor=pat["primary_line"],
                                    bg=pat["field"], fg=pat["ink"])
        self.lock_spin.pack(side="left", padx=(6, 4), ipady=2)
        tk.Label(row, text="分钟后自动锁定", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left")
        self.btn_lock_save = T.button(row, "保存锁定设置", self.save_lock, kind="primary", small=True)
        self.btn_lock_save.pack(side="left", padx=(12, 0))
        self.btn_lock_now = T.button(row, "立即锁定", self.lock_now, kind="danger_ghost", small=True)
        self.btn_lock_now.pack(side="left", padx=(6, 0))
        self.lock_hint = tk.Label(body, text="", bg=panel, fg=pat["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=820)
        self.lock_hint.pack(fill="x", pady=(8, 0))
        self._update_lock_hint()

        # ---------------- 表单快速录入 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "快", "表单快速录入（快捷键与快捷方式）",
                        "为常用表单设置专属全局快捷键，或创建桌面 / 开始菜单快捷方式：按下快捷键或双击快捷方式即可直接打开该表单的录入窗口，无需进入主界面。",
                        pat["seal_soft"], pat["seal"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        self.btn_quick_access = T.button(row, "管理表单快速录入…", self.on_quick_access, kind="primary", small=True)
        self.btn_quick_access.pack(side="left")
        self.quick_hint = tk.Label(row, text="", bg=panel, fg=pat["ink3"], font=T.f(8))
        self.quick_hint.pack(side="left", padx=(12, 0))
        self._update_quick_hint()

        # ---------------- 数据包迁移 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "迁", "数据包迁移（换电脑）",
                        "把全部表单模板、检查记录和软件名称打包成一个数据包文件；拷贝到新电脑后导入即可继续使用。数据包不含启动密码，也不含回收站中的记录。",
                        pat["success_soft"], pat["success"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        T.button(row, "导出数据包", self.on_export_transfer, kind="primary").pack(side="left")
        T.button(row, "导入数据包…", self.on_import_transfer).pack(side="left", padx=(8, 0))
        tk.Label(row, text="新电脑上安装本软件后，在设置页点「导入数据包」并选择覆盖方式即可。", bg=panel, fg=pat["ink3"], font=T.f(8)).pack(side="left", padx=(12, 0))

        # ---------------- 附件目录与命名规则 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "附", "附件目录与命名规则",
                        "图片 / 附件文件保存在数据目录的 attachments 文件夹中，目录内的文件名可在此自定义，默认按「表单名称-单位名称-字段名称」命名。"
                        "可用占位符：{表单名称}、{单位名称}、{字段名称}、{原文件名}、{序号}、{日期}；重名时自动追加 -2、-3，"
                        "非法字符自动替换，缺少的单位名称等自动省略。",
                        pat["success_soft"], pat["success"])
        row = tk.Frame(body, bg=panel)
        row.pack(fill="x", pady=(12, 0))
        tk.Label(row, text="命名规则", bg=panel, fg=pat["ink2"], font=T.f(9)).pack(side="left")
        self.att_tpl_var = tk.StringVar(value=db.get_attachment_name_template())
        self.att_tpl_entry = T.entry(row, textvariable=self.att_tpl_var, width=38)
        self.att_tpl_entry.pack(side="left", padx=(8, 10), ipady=5)
        self.att_tpl_entry.bind("<Return>", lambda e: self.save_attachment_template())
        T.button(row, "保存规则", self.save_attachment_template, kind="primary").pack(side="left")
        T.button(row, "恢复默认", self.reset_attachment_template).pack(side="left", padx=(8, 0))
        self.btn_att_reorg = T.button(row, "按当前规则重命名已有附件", self.reorganize_attachments, small=True)
        self.btn_att_reorg.pack(side="left", padx=(8, 0))
        self.att_tpl_hint = tk.Label(body, text="", bg=panel, fg=pat["ink3"], font=T.f(8), anchor="w",
                                     justify="left", wraplength=820)
        self.att_tpl_hint.pack(fill="x", pady=(10, 0))
        self._update_attachment_hint()

        # ---------------- 本地离线升级 ----------------
        card = T.card(wrap)
        card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(card, bg=panel)
        body.pack(fill="x", padx=20, pady=16)
        self._card_head(body, "升", "软件升级（离线升级包）",
                        "选择官方离线升级包（.zip）：自动校验平台、版本与文件完整性，升级前自动备份数据库，原有 data 数据保留；升级完成后程序自动重启。升级包为完整累计包，通常可直接跨版本升级（如升级包注明最低版本要求，则需先升级到该版本）。",
                        pat["primary_soft"], pat["primary"])
        urow = tk.Frame(body, bg=panel)
        urow.pack(fill="x", pady=(12, 0))
        _plat_cn = "Windows" if app_upgrade.current_platform() == "win" else "UOS / Linux"
        tk.Label(urow, text="当前版本 v%s（%s） · 离线升级无需联网，升级包请按平台选择对应 zip" % (db.APP_VERSION, _plat_cn),
                 bg=panel, fg=pat["ink2"], font=T.f(9), anchor="w").pack(side="left")
        self.btn_local_upgrade = T.button(urow, "选择离线升级包…", self.on_local_upgrade, kind="primary")
        self.btn_local_upgrade.pack(side="right")

        # ---------------- 数据目录 ----------------
        card = T.card(wrap)
        card.pack(fill="x")
        drow = tk.Frame(card, bg=panel)
        drow.pack(fill="x", padx=20, pady=12)
        tk.Label(drow, text="数据目录：%s    当前版本 v%s · 数据仅保存在本机" % (db.DATA_DIR, db.APP_VERSION), bg=panel, fg=pat["ink3"],
                 font=T.f(8), anchor="w").pack(side="left", fill="x", expand=True)
        T.button(drow, "打开数据目录", self.app.open_data_dir, small=True).pack(side="right")
        brow = tk.Frame(card, bg=panel)
        brow.pack(fill="x", padx=20, pady=(0, 4))
        self.auto_backup_var = tk.BooleanVar(value=db.get_auto_backup_enabled())
        tk.Checkbutton(brow, text="每日自动备份数据库（保留最近 3 份）", variable=self.auto_backup_var,
                       command=self.on_toggle_auto_backup, bg=panel, activebackground=panel, selectcolor="#ffffff",
                       font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(side="left")
        T.button(brow, "立即备份数据库", self.on_backup_now, small=True).pack(side="left", padx=(12, 0))
        self.backup_hint = tk.Label(card, text="", bg=panel, fg=pat["ink3"], font=T.f(8), anchor="w",
                                    justify="left", wraplength=820)
        self.backup_hint.pack(fill="x", padx=20, pady=(0, 12))
        self._update_backup_hint()

    def on_local_upgrade(self):
        return app_upgrade.upgrade_ui(self.app, self)

    def _render_security(self):
        for w in self.security_body.winfo_children():
            w.destroy()
        panel = T.COLORS["panel"]
        if db.has_password():
            tk.Label(self.security_body, text="● 已开启密码保护：打开软件时需要输入密码", bg=panel, fg=T.COLORS["success"],
                     font=T.f(9, True), anchor="w").pack(fill="x")
            row = tk.Frame(self.security_body, bg=panel)
            row.pack(fill="x", pady=(10, 0))
            self.btn_pw_change = T.button(row, "修改密码", self.on_change_password, kind="primary")
            self.btn_pw_change.pack(side="left")
            self.btn_pw_clear = T.button(row, "关闭密码保护", self.on_clear_password, kind="danger_ghost")
            self.btn_pw_clear.pack(side="left", padx=(8, 0))
            self.btn_pw_set = None
        else:
            tk.Label(self.security_body, text="○ 未设置密码：打开软件无需密码", bg=panel, fg=T.COLORS["ink3"],
                     font=T.f(9, True), anchor="w").pack(fill="x")
            row = tk.Frame(self.security_body, bg=panel)
            row.pack(fill="x", pady=(10, 0))
            self.btn_pw_set = T.button(row, "设置启动密码", self.on_set_password, kind="primary")
            self.btn_pw_set.pack(side="left")
            self.btn_pw_change = None
            self.btn_pw_clear = None
        if hasattr(self, "lock_hint"):
            try:
                self._update_lock_hint()
            except Exception:
                pass

    # ------------------------------------------------------------------ 名称
    def save_title(self):
        try:
            new = db.set_app_title(self.title_var.get())
        except ValueError as e:
            T.show_warning(self.app.root, "无法保存", str(e))
            return None
        self.title_var.set(new)
        self.app.apply_app_title(new)
        self.title_hint.configure(text="当前生效：%s" % new)
        T.toast(self.app.root, "已保存欢迎页名称", "success")
        return new

    def reset_title(self):
        self.title_var.set(db.DEFAULT_APP_TITLE)
        return self.save_title()

    # ------------------------------------------------------------------ 附件命名
    def _update_attachment_hint(self):
        try:
            n = len(os.listdir(db.attachments_dir()))
        except Exception:
            n = 0
        try:
            cur = db.get_attachment_name_template()
        except Exception:
            cur = db.DEFAULT_ATTACHMENT_NAME_TEMPLATE
        self.att_tpl_hint.configure(text="附件目录：%s（当前 %d 个文件）    当前生效规则：%s" % (
            db.attachments_dir(), n, cur))

    def save_attachment_template(self):
        try:
            new = db.set_attachment_name_template(self.att_tpl_var.get())
        except ValueError as e:
            T.show_warning(self.app.root, "无法保存命名规则", str(e))
            return None
        self.att_tpl_var.set(new)
        self._update_attachment_hint()
        T.toast(self.app.root, "已保存附件命名规则（对之后新添加的附件生效）", "success")
        return new

    def reset_attachment_template(self):
        self.att_tpl_var.set(db.DEFAULT_ATTACHMENT_NAME_TEMPLATE)
        return self.save_attachment_template()

    def reorganize_attachments(self):
        if not T.ask_confirm(self.app.root, "重命名已有附件",
                             "将按当前命名规则重命名附件目录中的已有文件。\n只修改目录中的文件名，不改变附件显示名称和内容。\n\n是否继续？"):
            return None
        try:
            stats = db.reorganize_attachment_files()
        except Exception as e:
            T.show_error(self.app.root, "重命名失败", "无法重命名已有附件：%s" % e)
            return None
        msg = "共 %d 个附件：重命名 %d 个，未变化 %d 个" % (stats["total"], stats["renamed"], stats["unchanged"])
        if stats.get("failed"):
            msg += "，失败 %d 个（文件被占用或缺失，已保持原状）" % stats["failed"]
        T.toast(self.app.root, msg, "success")
        self._update_attachment_hint()
        return stats

    # ------------------------------------------------------------------ 密码
    def on_set_password(self):
        self.pw_dialog = PasswordDialog(self.app, mode="set", on_done=self._render_security)
        return self.pw_dialog

    def on_change_password(self):
        self.pw_dialog = PasswordDialog(self.app, mode="change", on_done=self._render_security)
        return self.pw_dialog

    def on_clear_password(self):
        self.pw_dialog = PasswordDialog(self.app, mode="clear", on_done=self._render_security)
        return self.pw_dialog

    # ------------------------------------------------------------------ 到期提醒
    def _update_remind_hint(self):
        try:
            enabled = db.get_remind_enabled()
            days = db.get_remind_days()
            n = len(db.get_due_reminders()) if enabled else 0
        except Exception:
            enabled, days, n = True, 3, 0
        if enabled:
            txt = "当前：已开启，提前 %d 天提醒；当前有 %d 条记录需要提醒。" % (days, n)
        else:
            txt = "当前：已关闭到期提醒（启动与概览页不再弹出或显示提醒）。"
        self.remind_hint.configure(text=txt)

    def save_remind(self):
        enabled = bool(self.remind_var.get())
        try:
            days = int(str(self.remind_days_var.get()).strip())
        except Exception:
            T.show_warning(self.app.root, "无法保存", "提前提醒天数请输入 0–365 之间的整数。")
            return False
        if days < 0 or days > 365:
            T.show_warning(self.app.root, "无法保存", "提前提醒天数请输入 0–365 之间的整数。")
            return False
        db.set_remind_enabled(enabled)
        db.set_remind_days(days)
        self.remind_days_var.set(str(db.get_remind_days()))
        self._update_remind_hint()
        T.toast(self.app.root, "已保存到期提醒设置（%s，提前 %d 天）" % ("开启" if db.get_remind_enabled() else "关闭", db.get_remind_days()), "success")
        return {"enabled": db.get_remind_enabled(), "days": db.get_remind_days()}

    def on_view_reminders(self):
        from reminder_dialog import ReminderDialog
        self.remind_dialog = ReminderDialog(self.app)
        return self.remind_dialog

    # ------------------------------------------------------------------ 后台运行与快捷键
    def _update_behavior_hint(self):
        try:
            import tray_hotkeys
            avail = tray_hotkeys.available()
        except Exception:
            avail = False
        if not avail:
            self.behavior_hint.configure(text="当前系统不支持托盘 / 全局快捷键（仅 Windows 桌面可用）。")
            return
        parts = []
        parts.append("托盘图标：%s" % ("已启用" if (db.get_background_enabled() or db.get_hotkeys_enabled()) else "未启用（关闭窗口将直接退出）"))
        if db.get_hotkeys_enabled():
            tray = getattr(self.app, "tray", None)
            synced = tray is not None and bool(getattr(tray, "_hotkeys_synced", False))
            if synced:
                tkd = tray.hotkeys_active()
                parts.append("快捷键：Ctrl+Alt+1 %s，Ctrl+Alt+2 %s" % (
                    "可用" if tkd.get("show") else "未注册（可能被其他程序占用）",
                    "可用" if tkd.get("quick") else "未注册（可能被其他程序占用）"))
            else:
                parts.append("快捷键：Ctrl+Alt+1 呼出主界面 / Ctrl+Alt+2 快速录入")
        else:
            parts.append("快捷键：未启用")
        if not db.get_background_enabled():
            parts.append("关闭主窗口将退出程序")
        self.behavior_hint.configure(text="；".join(parts) + "。")

    def save_behavior(self):
        bg = bool(self.background_var.get())
        hk = bool(self.hotkeys_var.get())
        db.set_background_enabled(bg)
        db.set_hotkeys_enabled(hk)
        if hasattr(self.app, "apply_behavior_settings"):
            self.app.apply_behavior_settings()
        try:
            self.frame.after(350, self._update_behavior_hint)
        except Exception:
            pass
        T.toast(self.app.root, "已保存后台运行与快捷键设置", "success")
        return {"background": db.get_background_enabled(), "hotkeys": db.get_hotkeys_enabled()}

    def hide_to_tray(self):
        if not (db.get_background_enabled() or db.get_hotkeys_enabled()):
            T.show_warning(self.app.root, "提示", "请先勾选并保存「后台运行」或「全局快捷键」，启用托盘图标后才能隐藏到托盘。")
            return False
        if hasattr(self.app, "hide_to_tray"):
            ok = self.app.hide_to_tray()
            if not ok:
                T.show_warning(self.app.root, "提示", "当前环境无法创建系统托盘图标，暂时不能隐藏到托盘。")
            return ok
        return False

    # ------------------------------------------------------------------ 锁定保护
    def _update_lock_hint(self):
        try:
            enabled = db.get_auto_lock_enabled()
            mins = db.get_auto_lock_minutes()
            haspw = db.has_password()
        except Exception:
            enabled, mins, haspw = True, 10, False
        if not haspw:
            txt = "当前：启动密码未设置，锁定功能无法生效；请先在上方「启动密码」中设置密码。"
        elif enabled:
            txt = "当前：已开启自动锁定，空闲 %d 分钟自动锁定；也可点击顶栏「锁定」或右侧「立即锁定」手动锁定。" % mins
        else:
            txt = "当前：已关闭自动锁定；仍可手动锁定（顶栏「锁定」或「立即锁定」）。"
        try:
            self.lock_hint.configure(text=txt)
        except Exception:
            pass

    def save_lock(self):
        try:
            mins = int(str(self.lock_minutes_var.get()).strip())
        except Exception:
            T.show_warning(self.app.root, "无法保存", "自动锁定分钟数请输入 1–120 之间的整数。")
            return False
        if mins < 1 or mins > 120:
            T.show_warning(self.app.root, "无法保存", "自动锁定分钟数请输入 1–120 之间的整数。")
            return False
        enabled = bool(self.lock_auto_var.get())
        db.set_auto_lock_enabled(enabled)
        db.set_auto_lock_minutes(mins)
        self.lock_minutes_var.set(str(db.get_auto_lock_minutes()))
        if hasattr(self.app, "_last_activity"):
            self.app._last_activity = time.time()
        self._update_lock_hint()
        if enabled and not db.has_password():
            T.show_warning(self.app.root, "提示", "已保存自动锁定设置，但当前尚未设置启动密码，锁定功能不会生效；请先在「启动密码」中设置密码。")
        else:
            T.toast(self.app.root, "已保存锁定设置（%s）" % ("自动锁定 %d 分钟" % db.get_auto_lock_minutes() if enabled else "仅手动锁定"), "success")
        return {"enabled": db.get_auto_lock_enabled(), "minutes": db.get_auto_lock_minutes()}

    def lock_now(self):
        if not db.has_password():
            T.show_warning(self.app.root, "无法锁定", "请先在上方「启动密码」中设置启动密码，再使用锁定功能。")
            return False
        if hasattr(self.app, "lock_app"):
            return bool(self.app.lock_app())
        return False

    # ------------------------------------------------------------------ 数据库备份
    def _update_backup_hint(self):
        try:
            bdir = os.path.join(db.DATA_DIR, "backups")
            last = db.get_meta("last_auto_backup", "") or "尚未自动备份"
            self.backup_hint.configure(text="备份目录：%s（自动备份保留最近 3 份；上次自动备份：%s）" % (bdir, last))
        except Exception:
            pass

    def on_toggle_auto_backup(self):
        enabled = bool(self.auto_backup_var.get())
        db.set_auto_backup_enabled(enabled)
        T.toast(self.app.root, "已开启每日自动备份数据库" if enabled else "已关闭每日自动备份数据库", "success")
        self._update_backup_hint()
        return enabled

    def on_backup_now(self):
        try:
            path = db.create_backup_now()
        except Exception as e:
            T.show_error(self.app.root, "备份失败", "无法备份数据库：%s" % e)
            return None
        T.toast(self.app.root, "已备份数据库：%s" % os.path.basename(path), "success")
        self._update_backup_hint()
        return path

    # ------------------------------------------------------------------ 局域网访问
    def _update_lan_hint(self):
        try:
            enabled = db.get_lan_enabled()
        except Exception:
            enabled = False
        try:
            users = db.list_lan_users()
        except Exception:
            users = []
        active_users = [u for u in users if int(u.get("enabled") or 0)]
        srv = getattr(self.app, "lan_server", None)
        if not enabled:
            txt = "当前：未开启局域网访问。勾选「开启局域网访问」并点击「保存并应用」后生效。"
        elif srv is not None and getattr(srv, "running", False):
            urls = srv.urls()
            txt = "正在运行：手机浏览器打开 %s" % (urls[0] if urls else "")
            if len(urls) > 1:
                txt += "（其他网卡：%s）" % "、".join(urls[1:])
            txt += "；手机端使用局域网用户名/密码登录（已启用 %d 个用户）。" % len(active_users)
            if not active_users:
                txt += "当前没有可用用户，请点击「管理局域网用户…」新增。"
            txt += "手机与电脑需在同一 Wi-Fi / 局域网。"
        elif getattr(self.app, "lan_error", ""):
            txt = "启动失败：%s。请修改端口后重新保存，或检查端口是否被占用。" % self.app.lan_error
        else:
            txt = "当前：局域网访问未运行，请点击「保存并应用」重新启动。"
        try:
            self.lan_hint.configure(text=txt)
        except Exception:
            pass

    def on_lan_users(self):
        import lan_users_dialog
        self.lan_users_dialog = lan_users_dialog.LanUsersDialog(self.app, on_changed=self._update_lan_hint)
        return self.lan_users_dialog

    def save_lan(self):
        enabled = bool(self.lan_enabled_var.get())
        try:
            port = int(str(self.lan_port_var.get()).strip())
        except Exception:
            T.show_warning(self.app.root, "无法保存", "端口请输入 1024–65535 之间的整数。")
            return False
        if port < 1024 or port > 65535:
            T.show_warning(self.app.root, "无法保存", "端口请输入 1024–65535 之间的整数。")
            return False
        db.set_lan_enabled(enabled)
        db.set_lan_port(port)
        self.lan_port_var.set(str(db.get_lan_port()))
        srv = None
        if hasattr(self.app, "apply_lan_settings"):
            srv = self.app.apply_lan_settings()
        self._update_lan_hint()
        if enabled and srv is None and getattr(self.app, "lan_error", ""):
            T.show_warning(self.app.root, "局域网服务未能启动", self.app.lan_error)
            return False
        T.toast(self.app.root, "已保存局域网访问设置" + ("，服务已启动" if (enabled and srv is not None) else ""), "success")
        return {"enabled": enabled, "port": db.get_lan_port(), "running": srv is not None}

    def copy_lan_url(self):
        srv = getattr(self.app, "lan_server", None)
        urls = srv.urls() if (srv is not None and getattr(srv, "running", False)) else []
        if not urls:
            T.show_warning(self.app.root, "提示", "局域网访问尚未运行，请先勾选开启并点击「保存并应用」。")
            return None
        text = urls[0]
        try:
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(text)
            self.app.root.update()
        except Exception:
            pass
        T.toast(self.app.root, "已复制手机访问地址", "success")
        return text

    # ------------------------------------------------------------------ 表单快速录入
    def _update_quick_hint(self):
        try:
            hks = db.get_quick_hotkeys()
        except Exception:
            hks = {}
        if hks:
            names = {}
            try:
                for t in db.list_templates():
                    names[t["id"]] = t["name"]
            except Exception:
                pass
            parts = []
            for k, v in list(hks.items())[:3]:
                try:
                    nm = names.get(int(k), "#%s" % k)
                except Exception:
                    nm = "#%s" % k
                parts.append("%s：%s" % (nm, v))
            txt = "已设置 %d 个表单快捷键（%s）%s" % (len(hks), "；".join(parts), " 等" if len(hks) > 3 else "")
        else:
            txt = "尚未设置表单专属快捷键或快捷方式"
        try:
            self.quick_hint.configure(text=txt)
        except Exception:
            pass

    def on_quick_access(self):
        self.quick_dialog = quick_access.QuickAccessDialog(self.app, on_done=self._update_quick_hint)
        return self.quick_dialog

    # ------------------------------------------------------------------ 数据包
    def on_export_transfer(self):
        self.last_export_path = ops.export_transfer_package(self.app)
        return self.last_export_path

    def on_import_transfer(self):
        path = T.ask_open_path(self.app.root, "选择数据包文件（.json）", ["json"])
        if not path:
            return None
        return self.import_transfer_file(path)

    def import_transfer_file(self, path):
        try:
            with open(path, "rb") as fh:
                content = fh.read()
            payload = json.loads(content.decode("utf-8-sig"))
        except Exception:
            T.show_error(self.app.root, "无法读取数据包", "无法解析数据包文件，请确认是本程序导出的数据包 .json 文件。")
            return None
        if not isinstance(payload, dict) or payload.get("format") != "inspection-transfer":
            T.show_error(self.app.root, "无法读取数据包", "不是有效的数据包文件（请选择在「设置 → 导出数据包」导出的 .json 文件）。")
            return None
        self.transfer_dialog = RestoreDialog(self.app, payload, path, on_done=self._on_transfer_done, kind="transfer")
        return self.transfer_dialog

    def _on_transfer_done(self, stats):
        self.app.apply_app_title(db.get_app_title())
        self.app.refresh_templates()
        self.app.refresh_badge()
        self.app.show_page("settings", _force=True)
