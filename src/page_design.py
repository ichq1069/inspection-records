# -*- coding: utf-8 -*-
"""表单设计页：模板切换、字段列表、属性面板、保存。"""
import copy
import json
import os
import tkinter as tk

import db
import json_template
import ops
import quota_import_ui
import quick_access
import sheet_import_ui
import tkutil as T

import field_types

TYPE_VALUES = list(field_types.FIELD_TYPES)
CHOICE = tuple(field_types.CHOICE_TYPES)
LAST_TID = {"id": 0}


def _clean_options(raw):
    out = []
    for o in raw or []:
        s = str(o).strip()
        if s and s not in out:
            out.append(s)
    return out


class NewTemplateDialog:
    def __init__(self, app, on_created=None):
        self.app = app
        self.on_created = on_created
        self.created = None
        win = T.make_dialog(app.root, "新建表单模板", 590, 400)
        win.minsize(540, 340)
        self.win = win
        bg = T.COLORS["bg"]
        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=22, pady=(16, 8))
        tk.Label(body, text="模板名称  *", bg=bg, fg=T.COLORS["ink2"], font=T.f(9, True)).pack(anchor="w")
        self.name_var = tk.StringVar()
        self.name_entry = T.entry(body, textvariable=self.name_var)
        self.name_entry.pack(fill="x", ipady=5, pady=(4, 12))
        tk.Label(body, text="模板说明", bg=bg, fg=T.COLORS["ink2"], font=T.f(9, True)).pack(anchor="w")
        self.desc_var = tk.StringVar()
        T.entry(body, textvariable=self.desc_var).pack(fill="x", ipady=5, pady=(4, 12))
        tk.Label(body, text="初始字段", bg=bg, fg=T.COLORS["ink2"], font=T.f(9, True)).pack(anchor="w")
        self.preset_var = tk.StringVar(value="blank")
        rb1 = tk.Radiobutton(body, text="空白模板", value="blank", variable=self.preset_var, bg=bg, activebackground=bg,
                             selectcolor="#ffffff", font=T.f(10), anchor="w", highlightthickness=0, bd=0, cursor="hand2")
        rb1.pack(anchor="w", pady=(6, 0))
        tk.Label(body, text="从零开始添加字段", bg=bg, fg=T.COLORS["ink3"], font=T.f(8)).pack(anchor="w", padx=(24, 0))
        rb2 = tk.Radiobutton(body, text="使用「通用检查记录」默认字段", value="default", variable=self.preset_var, bg=bg,
                             activebackground=bg, selectcolor="#ffffff", font=T.f(10), anchor="w", highlightthickness=0,
                             bd=0, cursor="hand2")
        rb2.pack(anchor="w", pady=(8, 0))
        tk.Label(body, text="包含检查日期、检查地点/单位、检查人、检查类别、检查内容、检查结果等 13 个字段，可继续修改",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(8), justify="left", wraplength=420).pack(anchor="w", padx=(24, 0))
        foot = tk.Frame(win, bg=T.COLORS["panel"])
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=T.COLORS["panel"])
        fp.pack(fill="x", padx=22, pady=12)
        T.button(fp, "从 JSON 转换创建…", self.from_json, kind="ghost").pack(side="left")
        T.button(fp, "从表格表头创建…", self.from_headers, kind="ghost").pack(side="left", padx=(8, 0))
        T.button(fp, "创建模板", self.create, kind="primary").pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Return>", lambda e: self.create())
        win.bind("<Escape>", lambda e: self.close())
        try:
            win.grab_set()
            win.focus_set()
        except Exception:
            pass
        win.after(50, lambda: self.name_entry.focus_set())
        app.last_dialog = self

    def close(self):
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass

    def from_json(self):
        """关闭新建模板对话框，打开 JSON 转 Excel 表单模板窗口。"""
        self.close()
        self.json_dialog = json_template.JsonToExcelTemplateDialog(self.app, on_created=self.on_created)
        return self.json_dialog

    def from_headers(self):
        """关闭新建模板对话框，打开从表格表头（xlsx / xls / csv）导入表单模板窗口。"""
        self.close()
        self.sheet_dialog = sheet_import_ui.SheetHeaderTemplateDialog(self.app, on_created=self.on_created)
        return self.sheet_dialog

    def create(self):
        name = self.name_var.get().strip()
        if not name:
            T.show_warning(self.win, "提示", "请填写模板名称")
            return None
        fields = db.default_fields() if self.preset_var.get() == "default" else []
        try:
            tpl = db.create_template(name, self.desc_var.get().strip(), fields)
        except ValueError as e:
            T.show_warning(self.win, "无法创建", str(e))
            return None
        self.created = tpl
        self.close()
        T.toast(self.app.root, "模板已创建", "success")
        if self.on_created:
            self.on_created(tpl)
        return tpl


class ExportTemplatePackageDialog:
    """导出模板包：选择是否连同记录一起打包。"""

    def __init__(self, app, tpl, on_done=None):
        self.app = app
        self.tpl = tpl
        self.on_done = on_done
        self.path = None
        self.closed = False
        win = T.make_dialog(app.root, "导出模板包", 520, 370)
        win.minsize(460, 300)
        self.win = win
        bg = T.COLORS["bg"]
        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=22, pady=(16, 8))
        tk.Label(body, text="导出模板包", bg=bg, fg=T.COLORS["ink"], font=T.f(12, True), anchor="w").pack(fill="x")
        nf = len(tpl.get("fields") or [])
        rc = tpl.get("record_count", 0)
        tk.Label(body, text="模板「%s」：%d 个字段、%d 条记录。模板包为 .json 文件，可在其他电脑的「表单设计 → 导入模板包」中导入。" % (tpl["name"], nf, rc),
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=450).pack(fill="x", pady=(6, 10))
        tk.Label(body, text="导出内容", bg=bg, fg=T.COLORS["ink2"], font=T.f(9, True), anchor="w").pack(fill="x")
        self.inc_var = tk.StringVar(value="fields")
        panel = T.COLORS["panel"]
        box = tk.Frame(body, bg=panel, highlightbackground=T.COLORS["line"], highlightthickness=1)
        box.pack(fill="x", pady=(6, 0))
        tk.Radiobutton(box, text="仅模板结构（字段、选项与默认值）", value="fields", variable=self.inc_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(10), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=12, pady=(9, 6))
        tk.Radiobutton(box, text="模板结构 + 模板下的全部记录（%d 条）" % rc, value="records", variable=self.inc_var, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(10), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=12, pady=(0, 9))
        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=22, pady=12)
        self.btn_ok = T.button(fp, "导出模板包…", self.do_export, kind="primary")
        self.btn_ok.pack(side="right")
        T.button(fp, "取消", self.close).pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self

    def do_export(self, path=None):
        payload = db.export_template_package(self.tpl["id"], include_records=(self.inc_var.get() == "records"))
        data = json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8")
        if path is None:
            fname = "%s_模板包_%s.json" % (ops.safe_name(self.tpl["name"]), ops._ts())
            path = T.ask_save_path(self.app.root, "导出模板包", fname, "json")
        if not path:
            return None
        try:
            ops.write_bytes(path, data)
        except Exception as e:
            T.show_error(self.win, "保存失败", "无法写入文件：\n%s\n%s" % (path, e))
            return None
        self.path = path
        self.close()
        T.toast(self.app.root, "已导出模板包：%s" % os.path.basename(path), "success")
        if self.on_done:
            self.on_done(path)
        return path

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


class DesignPage:
    def __init__(self, app, template_id=None):
        self.app = app
        self.host = app.page_host
        app.refresh_templates()
        self.templates = app.templates
        self.draft = None
        self.dirty = False
        self.selected_id = None
        self._loading = False
        self._tree_busy = False
        self.tree = None
        self.form = {}
        self._build(template_id)

    # ------------------------------------------------------------------ build
    def _build(self, template_id):
        bg = T.COLORS["bg"]
        ink = T.COLORS["ink"]
        self.frame = tk.Frame(self.host, bg=bg)
        self.frame.pack(fill="both", expand=True)
        self.view_mode = "list"
        self._list_tree = None
        if template_id is None or template_id == 0 or not self.templates:
            self._build_list_view()
            return
        if not any(t["id"] == template_id for t in self.templates):
            self._build_list_view()
            return
        self.view_mode = "editor"
        hdr = tk.Frame(self.frame, bg=bg)
        hdr.pack(fill="x", pady=(0, 14))
        left = tk.Frame(hdr, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="表单设计", bg=bg, fg=ink, font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="自定义字段、选项与默认值，保存后立即生效", bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        act = tk.Frame(hdr, bg=bg)
        act.pack(side="right", anchor="n")
        T.button(act, "← 表单列表", self.on_back_to_list, small=True).pack(side="left", padx=(0, 6))
        T.button(act, "新建模板", self.on_new_template, small=True).pack(side="left")
        T.button(act, "复制模板", self.on_duplicate_template, small=True).pack(side="left", padx=(5, 0))
        T.button(act, "导入模板包", self.on_import_template_package, small=True).pack(side="left", padx=(5, 0))
        T.button(act, "导出模板包", self.on_export_template_package, small=True).pack(side="left", padx=(5, 0))
        T.button(act, "删除模板", self.on_delete_template, kind="danger_ghost", small=True).pack(side="left", padx=(5, 0))
        self.btn_save = T.button(act, "保存模板", self.save_template, kind="primary")
        self.btn_save.pack(side="left", padx=(6, 0))
        T.set_enabled(self.btn_save, False)

        if not self.templates:
            LAST_TID["id"] = 0
            c = T.card(self.frame)
            c.pack(fill="x")
            box = tk.Frame(c, bg=T.COLORS["panel"])
            box.pack(pady=34)
            tk.Label(box, text="还没有表单模板", bg=T.COLORS["panel"], fg=T.COLORS["ink2"], font=T.f(11, True)).pack()
            tk.Label(box, text="创建第一个表单模板，可以从空白开始，也可以直接使用内置的「通用检查记录」模板字段。",
                     bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9)).pack(pady=(4, 12))
            T.button(box, "＋ 新建模板", self.on_new_template, kind="primary").pack()
            return

        via = None
        if template_id:
            via = next((t for t in self.templates if t["id"] == template_id), None)
        if via is None:
            via = next((t for t in self.templates if t["id"] == LAST_TID["id"]), None) or self.templates[0]
        self._load_template(via["id"])
        self._build_workspace()
        self._render_all()
        self.app.set_guard(self._guard)

    # ------------------------------------------------------------------ 表单列表页
    def _build_list_view(self):
        bg = T.COLORS["bg"]
        ink = T.COLORS["ink"]
        panel = T.COLORS["panel"]
        self.draft = None
        self.selected_id = None
        self.dirty = False
        self.tree = None
        self._list_tree = None
        try:
            self.app.set_guard(None)
        except Exception:
            pass
        hdr = tk.Frame(self.frame, bg=bg)
        hdr.pack(fill="x", pady=(0, 14))
        left = tk.Frame(hdr, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="表单设计", bg=bg, fg=ink, font=T.f(18, True)).pack(anchor="w")
        tk.Label(left, text="表单列表：搜索并选择要编辑的表单模板；表单较多时请使用列表页和搜索，不再依赖下拉框查找",
                 bg=bg, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        act = tk.Frame(hdr, bg=bg)
        act.pack(side="right", anchor="n")
        T.button(act, "新建模板", self.on_new_template, small=True).pack(side="left")
        T.button(act, "导入模板包", self.on_import_template_package, small=True).pack(side="left", padx=(6, 0))
        T.button(act, "刷新列表", self.on_refresh_list, small=True).pack(side="left", padx=(6, 0))
        if not self.templates:
            c = T.card(self.frame)
            c.pack(fill="x")
            box = tk.Frame(c, bg=panel)
            box.pack(pady=34)
            tk.Label(box, text="还没有表单模板", bg=panel, fg=T.COLORS["ink2"], font=T.f(11, True)).pack()
            tk.Label(box, text="创建第一个表单模板，可以从空白开始，也可以直接使用内置的「通用检查记录」模板字段。",
                     bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(pady=(4, 12))
            T.button(box, "＋ 新建模板", self.on_new_template, kind="primary").pack()
            return
        # 搜索栏
        scard = T.card(self.frame)
        scard.pack(fill="x", pady=(0, 10))
        sbar = tk.Frame(scard, bg=panel)
        sbar.pack(fill="x", padx=14, pady=10)
        tk.Label(sbar, text="搜索表单", bg=panel, fg=T.COLORS["ink3"], font=T.f(9, True)).pack(side="left")
        self.list_search_var = tk.StringVar(value="")
        self.list_search_entry = T.entry(sbar, textvariable=self.list_search_var, width=32)
        self.list_search_entry.pack(side="left", padx=(8, 8), ipady=4)
        T.button(sbar, "清除搜索", self.on_clear_list_search, small=True).pack(side="left")
        self.list_count_label = tk.Label(sbar, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(9))
        self.list_count_label.pack(side="right")
        self.list_search_var.trace_add("write", lambda *a: self._refresh_list_rows())
        # 表单列表
        lcard = T.card(self.frame)
        lcard.pack(fill="both", expand=True)
        self._list_tree_frame, self._list_tree = T.make_tree(
            lcard, ("name", "fields", "records", "quota", "published", "updated", "desc"),
            ("表单名称", "字段数", "记录数", "单位配额", "队员端", "最近更新", "说明"),
            widths=(250, 64, 64, 92, 96, 142, 250), height=14, selectmode="browse")
        self._list_tree_frame.pack(fill="both", expand=True, padx=14, pady=(10, 8))
        self._list_tree.bind("<<TreeviewSelect>>", lambda e: self._update_list_buttons())
        self._list_tree.bind("<Double-1>", self.on_open_list_selected)
        self._list_tree.bind("<Return>", self.on_open_list_selected)
        btns = tk.Frame(lcard, bg=panel)
        btns.pack(fill="x", padx=14, pady=(0, 12))
        self.btn_list_open = T.button(btns, "打开设计", self.on_open_list_selected, kind="primary", small=True)
        self.btn_list_open.pack(side="left")
        self.btn_list_dup = T.button(btns, "复制模板", self.on_duplicate_list_template, small=True)
        self.btn_list_dup.pack(side="left", padx=(6, 0))
        self.btn_list_del = T.button(btns, "删除模板", self.on_delete_list_template, kind="danger_ghost", small=True)
        self.btn_list_del.pack(side="left", padx=(6, 0))
        tk.Label(btns, text="双击某一行或选中后点「打开设计」进入字段设计；支持按表单名称 / 说明搜索",
                 bg=panel, fg=T.COLORS["ink4"], font=T.f(8)).pack(side="right")
        self._refresh_list_rows()

    def _refresh_list_rows(self):
        tree = getattr(self, "_list_tree", None)
        if tree is None:
            return
        q = ""
        try:
            q = str(self.list_search_var.get() or "").strip().lower()
        except Exception:
            pass
        try:
            self.app.refresh_templates()
            self.templates = self.app.templates
        except Exception:
            pass
        try:
            import fill_store as _fs
            pub_map = {}
            for row in (_fs.list_forms_admin() or []):
                try:
                    if int(row.get("published") or 0):
                        pub_map[int(row.get("template_id"))] = row
                except Exception:
                    continue
        except Exception:
            pub_map = {}
        try:
            tree.delete(*tree.get_children())
        except Exception:
            pass
        shown = 0
        for t in self.templates:
            name = str(t.get("name") or "")
            desc = str(t.get("description") or "")
            if q and q not in name.lower() and q not in desc.lower():
                continue
            uq = t.get("unit_quota") or {}
            quota_txt = "已启用" if uq.get("enabled") else "—"
            pub = pub_map.get(int(t.get("id") or 0))
            pub_txt = ("已发布 v%s" % pub.get("version")) if pub else "未发布"
            vals = (name, len(t.get("fields") or []), int(t.get("record_count") or 0), quota_txt, pub_txt,
                    str(t.get("updated_at") or "")[:16], desc or "—")
            tree.insert("", "end", iid=str(t["id"]), values=vals)
            shown += 1
        try:
            self.list_count_label.configure(text="共 %d 个表单（显示 %d 个）" % (len(self.templates), shown))
        except Exception:
            pass
        self._update_list_buttons()

    def _update_list_buttons(self):
        tree = getattr(self, "_list_tree", None)
        has = bool(tree is not None and tree.selection())
        for btn in (getattr(self, "btn_list_open", None), getattr(self, "btn_list_dup", None), getattr(self, "btn_list_del", None)):
            if btn is not None:
                T.set_enabled(btn, has)

    def _selected_list_template(self):
        tree = getattr(self, "_list_tree", None)
        sel = tree.selection() if tree is not None else ()
        if not sel:
            return None
        try:
            tid = int(sel[0])
        except Exception:
            return None
        return next((t for t in self.templates if t["id"] == tid), None)

    def on_clear_list_search(self):
        try:
            self.list_search_var.set("")
        except Exception:
            pass
        return True

    def on_refresh_list(self):
        try:
            self.app.refresh_templates()
            self.templates = self.app.templates
        except Exception:
            pass
        for w in self.frame.winfo_children():
            w.destroy()
        self._build_list_view()
        return True

    def on_back_to_list(self):
        if self.draft is not None and self.dirty:
            if not self._guard():
                return None
        self.dirty = False
        self.app.show_page("design", _force=True)
        return True

    def on_open_list_selected(self, event=None):
        tpl = self._selected_list_template()
        if tpl is None:
            T.show_warning(self.app.root, "提示", "请先在列表中选择一个表单模板。")
            return None
        return self._goto_template(tpl["id"])

    def on_duplicate_list_template(self):
        tpl = self._selected_list_template()
        if tpl is None:
            return None
        try:
            created = db.duplicate_template(tpl["id"])
        except ValueError as e:
            T.show_error(self.app.root, "复制失败", str(e))
            return None
        T.toast(self.app.root, "已复制为「%s」" % created["name"], "success")
        self.on_refresh_list()
        try:
            if getattr(self, "_list_tree", None) is not None and self._list_tree.exists(str(created["id"])):
                self._list_tree.selection_set(str(created["id"]))
                self._list_tree.see(str(created["id"]))
                self._update_list_buttons()
        except Exception:
            pass
        return created

    def on_delete_list_template(self):
        tpl = self._selected_list_template()
        if tpl is None:
            return False
        rc = int(tpl.get("record_count") or 0)
        msg = "确定删除模板「%s」吗？\n" % (tpl.get("name") or "未命名模板")
        if rc > 0:
            msg += "该模板下的 %d 条记录（含回收站 / 待确认记录）会自动移入「归档」保存，避免直接永久删除；\n可在左侧「归档」页查看、搜索或导出。\n" % rc
        else:
            msg += "该模板暂无记录。\n"
        msg += "模板本身删除后不可恢复，是否继续？"
        if not T.ask_confirm(self.app.root, "删除模板（记录自动归档）", msg, danger=True):
            return False
        try:
            del_res = db.delete_template(tpl["id"])
        except ValueError as e:
            T.show_error(self.app.root, "删除失败", str(e))
            return False
        if LAST_TID["id"] == tpl["id"]:
            LAST_TID["id"] = 0
        archived = int((del_res or {}).get("records_archived") or 0)
        if archived > 0:
            T.toast(self.app.root, "模板已删除，%d 条记录已移入归档" % archived, "success")
        else:
            T.toast(self.app.root, "模板已删除", "success")
        self.on_refresh_list()
        return True

    def _load_template(self, tid):
        t = next((x for x in self.templates if x["id"] == tid), self.templates[0])
        uq = t.get("unit_quota") or db.default_unit_quota()
        self.draft = {"id": t["id"], "name": t["name"], "description": t.get("description") or "",
                      "fields": copy.deepcopy(t.get("fields") or []),
                      "unit_quota": copy.deepcopy(uq)}
        self._orig_quota = copy.deepcopy(uq)
        self.selected_id = None
        self.dirty = False
        LAST_TID["id"] = t["id"]

    def _build_workspace(self):
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        # 基础信息卡
        basic = T.card(self.frame)
        basic.pack(fill="x", pady=(0, 12))
        bi = tk.Frame(basic, bg=panel)
        bi.pack(fill="x", padx=16, pady=11)
        bi.columnconfigure(0, weight=0)
        bi.columnconfigure(1, weight=1)
        bi.columnconfigure(2, weight=1)
        tk.Label(bi, text="当前模板", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.switch_var = tk.StringVar(value=self.draft["name"])
        self.switch_combo = T.combo(bi, values=[t["name"] for t in self.templates], width=18, textvariable=self.switch_var)
        self.switch_combo.grid(row=1, column=0, sticky="w", padx=(0, 10))
        self.switch_combo.bind("<<ComboboxSelected>>", self._on_switch)
        tk.Label(bi, text="模板名称  *", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).grid(row=0, column=1, sticky="w")
        self.name_var = tk.StringVar()
        self.name_entry = T.entry(bi, textvariable=self.name_var)
        self.name_entry.grid(row=1, column=1, sticky="ew", padx=(0, 10), ipady=4)
        tk.Label(bi, text="模板说明", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).grid(row=0, column=2, sticky="w")
        self.desc_var = tk.StringVar()
        T.entry(bi, textvariable=self.desc_var).grid(row=1, column=2, sticky="ew", ipady=4)
        self.name_var.trace_add("write", self._on_basic_change)
        self.desc_var.trace_add("write", self._on_basic_change)
        qrow = tk.Frame(basic, bg=panel)
        qrow.pack(fill="x", padx=16, pady=(0, 11))
        tk.Label(qrow, text="单位配额", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(side="left")
        self.quota_label = tk.Label(qrow, text="", bg=panel, fg=T.COLORS["ink2"], font=T.f(9), anchor="w")
        self.quota_label.pack(side="left", padx=(10, 0))
        self.btn_quota = T.button(qrow, "单位配额设置…", self.on_edit_unit_quota, small=True)
        self.btn_quota.pack(side="right")

        # 主体：左字段列表 + 右属性面板
        self.main = tk.Frame(self.frame, bg=bg)
        self.main.pack(fill="both", expand=True)
        self.main.columnconfigure(0, weight=1)
        self.main.columnconfigure(1, weight=0, minsize=346)
        self.main.rowconfigure(0, weight=1)
        left = T.card(self.main)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        right = T.card(self.main)
        right.grid(row=0, column=1, sticky="nsew")

        # 左：字段列表
        lhead = tk.Frame(left, bg=panel)
        lhead.pack(fill="x", padx=14, pady=(10, 8))
        self.count_label = tk.Label(lhead, text="字段列表", bg=panel, fg=T.COLORS["ink"], font=T.f(10, True))
        self.count_label.pack(side="left")
        T.button(lhead, "＋ 添加字段", self.on_add_field, kind="primary", small=True).pack(side="right")
        self.btn_quick = T.button(lhead, "快速录入设置", self.on_quick_access, kind="ghost", small=True)
        self.btn_quick.pack(side="right", padx=(0, 6))
        self.btn_json = T.button(lhead, "JSON→Excel", self.on_json_template, kind="ghost", small=True)
        self.btn_json.pack(side="right", padx=(0, 6))
        self.btn_sheet = T.button(lhead, "表头导入", self.on_import_headers, kind="ghost", small=True)
        self.btn_sheet.pack(side="right", padx=(0, 6))
        self.tree_frame, self.tree = T.make_tree(left, ("label", "type", "flags"), ("字段名称", "类型", "标记"),
                                                 widths=(160, 96, 120), height=12, selectmode="browse")
        self.tree_frame.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        ops_row = tk.Frame(left, bg=panel)
        ops_row.pack(fill="x", padx=14, pady=(0, 12))
        self.btn_up = T.button(ops_row, "↑ 上移", lambda: self.move_field(-1), small=True)
        self.btn_up.pack(side="left")
        self.btn_down = T.button(ops_row, "↓ 下移", lambda: self.move_field(1), small=True)
        self.btn_down.pack(side="left", padx=(6, 0))
        T.button(ops_row, "复制字段", self.on_duplicate_field, small=True).pack(side="left", padx=(6, 0))
        T.button(ops_row, "删除字段", self.on_delete_field, kind="danger_ghost", small=True).pack(side="right")

        # 右：属性面板
        rhead = tk.Frame(right, bg=panel)
        rhead.pack(fill="x", padx=14, pady=(10, 8))
        tk.Label(rhead, text="字段属性", bg=panel, fg=T.COLORS["ink"], font=T.f(10, True)).pack(side="left")
        self.insp_type_label = tk.Label(rhead, text="", bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(8))
        self.insp_type_label.pack(side="right")
        tk.Frame(right, bg=T.COLORS["line2"], height=1).pack(fill="x")
        self.insp_scroll = T.Scrollable(right, bg=panel)
        self.insp_scroll.pack(fill="both", expand=True)
        self.insp = tk.Frame(self.insp_scroll.inner, bg=panel)
        self.insp.pack(fill="both", expand=True, padx=14, pady=12)

    def _render_all(self):
        self._loading = True
        self.name_var.set(self.draft["name"])
        self.desc_var.set(self.draft["description"])
        self.switch_var.set(self.draft["name"])
        self.switch_combo["values"] = [t["name"] for t in self.templates]
        self._loading = False
        if self.selected_id not in [f["id"] for f in self.draft["fields"]]:
            self.selected_id = self.draft["fields"][0]["id"] if self.draft["fields"] else None
        self._refresh_tree_all()
        self._render_inspector()
        self._render_quota_label()
        T.set_enabled(self.btn_save, self.dirty)

    # ------------------------------------------------------------------ 单位配额（模板级）
    def _quota_desc(self, uq=None):
        uq = uq if uq is not None else (self.draft.get("unit_quota") if self.draft else None) or db.default_unit_quota()
        if not uq.get("enabled"):
            return "未启用（启用后按受检单位控制名额，如辖区酒店每家限填 1 份）"
        fields = (self.draft or {}).get("fields") or []
        fmap = dict((str(f.get("id")), f.get("label") or f.get("id")) for f in fields)
        fname = fmap.get(str(uq.get("field_id") or ""), uq.get("field_id") or "未选择")
        units = uq.get("units") or []
        tags = uq.get("tags") or []
        if not units and not tags:
            ulist = "全部单位库（动态）"
        else:
            _parts = []
            if units:
                _parts.append("指定 %d 家单位" % len(units))
            if tags:
                _parts.append("标签：%s" % ("、".join(tags[:4]) + ("…" if len(tags) > 4 else "")))
            ulist = " + ".join(_parts)
        return "已启用 · 受检单位字段「%s」· 每单位限填 %d 份 · %s" % (fname, int(uq.get("per_unit") or 1), ulist)

    def _render_quota_label(self):
        try:
            if getattr(self, "quota_label", None) is not None:
                self.quota_label.configure(text=self._quota_desc())
        except Exception:
            pass

    def on_edit_unit_quota(self):
        if self.draft is None:
            return
        panel = T.COLORS["panel"]
        top = tk.Toplevel(self.app.root)
        top.title("单位配额设置 — %s" % (self.draft.get("name") or ""))
        top.configure(bg=panel)
        top.transient(self.app.root)
        top.resizable(False, False)
        wrap = tk.Frame(top, bg=panel)
        wrap.pack(padx=18, pady=14, fill="both", expand=True)
        tk.Label(wrap, text="模板：%s（随模板保存；已发布表单保存后自动同步）" % (self.draft.get("name") or "未命名模板"),
                 bg=panel, fg=T.COLORS["ink"], font=T.f(10, True), anchor="w").pack(anchor="w")
        tk.Label(wrap, text="按受检单位控制填报名额（例如辖区酒店检查表，每家酒店限填 1 份）；可选单位名单或单位标签（取并集，按标签动态匹配单位库）；都不选 = 使用整个单位库动态名单。退回 / 拒收的记录不占名额。",
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=470).pack(anchor="w", pady=(3, 8))
        uq = self.draft.get("unit_quota") or db.default_unit_quota()
        unit_fields = [f for f in (self.draft.get("fields") or []) if f.get("type") == "unit"]
        uvar = tk.BooleanVar(value=bool(uq.get("enabled") and unit_fields))
        tk.Checkbutton(wrap, text="启用单位配额", variable=uvar, bg=panel, activebackground=panel,
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0).pack(anchor="w")
        if not unit_fields:
            tk.Label(wrap, text="当前设计还没有「单位信息」类型字段，请先在字段列表添加一个「单位信息」字段再启用单位配额。",
                     bg=panel, fg="#b45309", font=T.f(8), anchor="w", justify="left", wraplength=470).pack(anchor="w", pady=(2, 6))
        urow = tk.Frame(wrap, bg=panel)
        urow.pack(fill="x", pady=(6, 0))
        tk.Label(urow, text="受检单位字段", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(side="left")
        uf_labels, ufmap, ufvar = [], {}, tk.StringVar()
        for f in unit_fields:
            key = "%s（%s）" % (f.get("label") or f.get("id"), f.get("id"))
            uf_labels.append(key)
            ufmap[key] = str(f.get("id"))
            if str(f.get("id")) == str(uq.get("field_id") or ""):
                ufvar.set(key)
        if not uf_labels:
            uf_labels = ["（无单位信息字段）"]
        elif not ufvar.get():
            ufvar.set(uf_labels[0])
        T.combo(urow, values=uf_labels, textvariable=ufvar, width=24).pack(side="left", padx=(8, 0))
        tk.Label(urow, text="每单位限填份数", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(side="left", padx=(14, 0))
        upervar = tk.StringVar(value=str(int(uq.get("per_unit") or 1)))
        T.entry(urow, textvariable=upervar, width=6).pack(side="left", padx=(6, 0), ipady=3)
        tk.Label(wrap, text="单位名单（可按住 Ctrl 多选；与下方标签取并集；名单和标签都不选 = 使用整个单位库（动态名单））", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(anchor="w", pady=(8, 0))
        utf, utree = T.make_tree(wrap, ("name", "extra"), ("单位名称", "地址 / 联系人"), widths=(190, 200), height=5, selectmode="extended")
        utf.pack(fill="x", pady=(4, 0))
        try:
            _db_units = db.list_units()
        except Exception:
            _db_units = []
        _unit_by_name = {}
        for u in _db_units:
            nm = str(u.get("name") or "").strip()
            if nm and nm not in _unit_by_name:
                _unit_by_name[nm] = u
        u_iid_name = {}
        for idx, nm in enumerate(sorted(_unit_by_name.keys())):
            iid = "u%d" % idx
            u_iid_name[iid] = nm
            u = _unit_by_name.get(nm) or {}
            extra = " / ".join([x for x in [str(u.get("address") or "").strip(), str(u.get("contact") or "").strip()] if x])
            utree.insert("", "end", iid=iid, values=(nm, T.truncate(extra, 32) if extra else "-"))
        quota_order = list(uq.get("units") or [])
        old_units = set(quota_order)
        pre = [iid for iid, nm in u_iid_name.items() if nm in old_units]
        if pre:
            try:
                utree.selection_set(pre)
            except Exception:
                pass
        missing = [x for x in (uq.get("units") or []) if x not in _unit_by_name]
        if missing:
            tk.Label(wrap, text="原名单中以下单位已不在单位库：" + "、".join(missing[:6]) + ("…" if len(missing) > 6 else "") + "（保存后会移除）",
                     bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=470).pack(anchor="w", pady=(2, 0))
        tk.Label(wrap, text="单位标签（可按住 Ctrl 多选；自动包含单位库中带这些标签的全部单位）", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True)).pack(anchor="w", pady=(6, 0))
        old_tags = list(uq.get("tags") or [])
        try:
            _db_tags = db.list_unit_tags()
        except Exception:
            _db_tags = []
        _tag_iid_name = {}
        if _db_tags:
            ttf, ttree = T.make_tree(wrap, ("tag", "cnt"), ("标签", "单位数"), widths=(320, 80), height=3, selectmode="extended")
            ttf.pack(fill="x", pady=(4, 0))
            for _idx, _tg in enumerate(_db_tags):
                _tiid = "t%d" % _idx
                _tag_iid_name[_tiid] = _tg["tag"]
                ttree.insert("", "end", iid=_tiid, values=(_tg["tag"], str(_tg["count"])))
            _pre_t = [_tiid for _tiid, _tgname in _tag_iid_name.items() if _tgname in set(old_tags)]
            if _pre_t:
                try:
                    ttree.selection_set(_pre_t)
                except Exception:
                    pass
            _missing_t = [x for x in old_tags if x not in set(_tag_iid_name.values())]
            if _missing_t:
                tk.Label(wrap, text="原标签已没有任何单位：" + "、".join(_missing_t[:6]) + ("（保存后会移除）" if len(_missing_t) <= 6 else "…（保存后会移除）"),
                         bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=470).pack(anchor="w", pady=(2, 0))
        else:
            ttree = None
            tk.Label(wrap, text="单位库还没有标签，可先到「单位库」编辑单位为它添加标签。", bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=470).pack(anchor="w", pady=(3, 0))
        btns = tk.Frame(wrap, bg=panel)
        btns.pack(fill="x", pady=(12, 0))

        def _rebuild_unit_tree(selected_names):
            try:
                fresh = db.list_units()
            except Exception:
                fresh = []
            byname = {}
            for u in fresh:
                nm = str(u.get("name") or "").strip()
                if nm and nm not in byname:
                    byname[nm] = u
            try:
                utree.delete(*utree.get_children())
            except Exception:
                pass
            u_iid_name.clear()
            for idx2, nm in enumerate(sorted(byname.keys())):
                iid = "u%d" % idx2
                u_iid_name[iid] = nm
                u = byname.get(nm) or {}
                extra = " / ".join([x for x in [str(u.get("address") or "").strip(), str(u.get("contact") or "").strip()] if x])
                utree.insert("", "end", iid=iid, values=(nm, T.truncate(extra, 32) if extra else "-"))
            pre2 = [iid for iid, nm in u_iid_name.items() if nm in set(selected_names or [])]
            if pre2:
                try:
                    utree.selection_set(pre2)
                except Exception:
                    pass

        def apply_import(final_names):
            quota_order[:] = list(final_names)
            _rebuild_unit_tree(final_names)

        def import_quota():
            sel_now = set(u_iid_name[x] for x in utree.selection() if x in u_iid_name)
            cur = [x for x in quota_order if x in sel_now] + [nm for iid, nm in u_iid_name.items() if nm in sel_now and nm not in quota_order]
            quota_import_ui.open_quota_import_dialog(self.app, top, cur, apply_import)

        def save_q(*a):
            try:
                uper = int(str(upervar.get() or "1").strip() or "1")
            except Exception:
                T.show_warning(top, "提示", "每个单位限填份数应为 1–9999 的整数")
                return
            if uper < 1 or uper > 9999:
                T.show_warning(top, "提示", "每个单位限填份数应为 1–9999 的整数")
                return
            u_on = bool(uvar.get())
            if u_on and not unit_fields:
                T.show_warning(top, "提示", "请先在字段列表添加「单位信息」类型的字段，再启用单位配额。")
                return
            u_field_sel = ufmap.get(ufvar.get(), "")
            if u_on and not u_field_sel:
                T.show_warning(top, "提示", "请选择用于单位配额的受检单位字段。")
                return
            _sel_set = set(u_iid_name[x] for x in utree.selection() if x in u_iid_name)
            u_sel = [x for x in quota_order if x in _sel_set] + [nm for iid, nm in u_iid_name.items() if nm in _sel_set and nm not in quota_order]
            u_tags = [x for x in ([_tag_iid_name[y] for y in ttree.selection() if y in _tag_iid_name] if ttree is not None else []) if x]
            try:
                uq_new = db.normalize_unit_quota({
                    "enabled": u_on, "per_unit": uper, "field_id": (u_field_sel or str(uq.get("field_id") or "")),
                    "units": u_sel, "tags": u_tags
                }, self.draft.get("fields") or [])
            except ValueError as e:
                T.show_warning(top, "提示", str(e))
                return
            self.draft["unit_quota"] = uq_new
            self._render_quota_label()
            self._mark_dirty()
            top.destroy()

        T.button(btns, "导入配额名单…", import_quota, small=True).pack(side="left")
        T.button(btns, "取消", top.destroy, small=True).pack(side="right")
        T.button(btns, "确定", save_q, kind="primary", small=True).pack(side="right", padx=(0, 6))
        top.bind("<Escape>", lambda e: top.destroy())
        top.update_idletasks()
        try:
            x = self.app.root.winfo_rootx() + (self.app.root.winfo_width() - top.winfo_width()) // 2
            y = self.app.root.winfo_rooty() + (self.app.root.winfo_height() - top.winfo_height()) // 3
            top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        except Exception:
            pass
        top.grab_set()

    # ------------------------------------------------------------------ guard / dirty
    def _guard(self):
        if not self.dirty:
            return True
        return T.ask_confirm(self.app.root, "放弃未保存的修改？",
                             "当前模板有尚未保存的修改（字段或名称变更），离开后这些修改会丢失。", danger=True)

    def _mark_dirty(self):
        if not self.dirty:
            self.dirty = True
            T.set_enabled(self.btn_save, True)

    def _current(self):
        if not self.draft or not self.selected_id:
            return None
        return next((f for f in self.draft["fields"] if f["id"] == self.selected_id), None)

    # ------------------------------------------------------------------ 基础信息
    def _on_basic_change(self, *args):
        if self._loading or self.draft is None:
            return
        self.draft["name"] = self.name_var.get()
        self.draft["description"] = self.desc_var.get()
        self._mark_dirty()
        self.switch_var.set(self.draft["name"])

    def _on_switch(self, e=None):
        name = self.switch_var.get()
        tpl = next((t for t in self.templates if t["name"] == name), None)
        if not tpl:
            return
        if self.draft and tpl["id"] == self.draft["id"]:
            self.switch_var.set(self.draft["name"])
            return
        if not self._guard():
            self.switch_var.set(self.draft["name"])
            return
        self.dirty = False
        self.app.show_page("design", template_id=tpl["id"], _force=True)

    # ------------------------------------------------------------------ 字段列表
    def _row_values(self, f):
        flags = []
        if f.get("required"):
            flags.append("必填")
        if f.get("show_in_list"):
            flags.append("列表")
        if f.get("type") in ("select", "multiselect") and f.get("source") == "units":
            flags.append("单位库")
        if f.get("type") == "date" and f.get("remind"):
            flags.append("到期提醒")
        if f.get("title_field") and f.get("type") not in ("image", "file"):
            flags.append("标题")
        if f.get("hidden"):
            flags.append("隐藏")
        return (f.get("label") or "未命名字段", T.type_label(f.get("type")), " / ".join(flags) if flags else "—")

    def _refresh_tree_all(self):
        if self.tree is None:
            return
        self._tree_busy = True
        try:
            self.tree.delete(*self.tree.get_children())
            for f in self.draft["fields"]:
                self.tree.insert("", "end", iid=f["id"], values=self._row_values(f))
            self.count_label.configure(text="字段列表（%d）" % len(self.draft["fields"]))
            if self.selected_id and self.tree.exists(self.selected_id):
                self.tree.selection_set(self.selected_id)
                self.tree.focus(self.selected_id)
        finally:
            self._tree_busy = False

    def _refresh_tree_row(self, f):
        if self.tree is not None and self.tree.exists(f["id"]):
            self.tree.item(f["id"], values=self._row_values(f))

    def _on_tree_select(self, e=None):
        if self._tree_busy or self.tree is None:
            return
        sel = self.tree.selection()
        fid = sel[0] if sel else None
        if fid != self.selected_id:
            self.selected_id = fid
            self._render_inspector()

    def select_field(self, fid):
        self.selected_id = fid
        if self.tree is not None and self.tree.exists(fid):
            self._tree_busy = True
            self.tree.selection_set(fid)
            self.tree.focus(fid)
            self._tree_busy = False
        self._render_inspector()

    def _unique_label(self, base):
        base = str(base)[:36]
        labels = set(f.get("label") for f in self.draft["fields"])
        if base not in labels:
            return base
        i = 2
        while True:
            cand = ("%s %d" % (base, i))[:40]
            if cand not in labels:
                return cand
            i += 1

    def on_add_field(self):
        if self.draft is None:
            return None
        f = {"id": T.gen_id(), "label": self._unique_label("新字段"), "type": "text", "required": False,
             "options": [], "placeholder": "", "help": "", "default": "", "show_in_list": True,
             "source": "options", "remind": False}
        self.draft["fields"].append(f)
        self.selected_id = f["id"]
        self._mark_dirty()
        self._refresh_tree_all()
        self._render_inspector()
        try:
            self.tree.see(f["id"])
            self.insp_scroll.canvas.yview_moveto(0.0)
        except Exception:
            pass
        try:
            self.app.root.after(40, self._focus_name)
        except Exception:
            pass
        return f

    def _focus_name(self):
        e = self.form.get("name_entry")
        if e is not None and not getattr(self, "_destroyed", False):
            try:
                e.focus_set()
                e.selection_range(0, "end")
            except Exception:
                pass

    def on_duplicate_field(self):
        f = self._current()
        if f is None:
            return None
        idx = self.draft["fields"].index(f)
        cp = copy.deepcopy(f)
        cp["id"] = T.gen_id()
        cp["label"] = self._unique_label(str(f.get("label") or "字段") + " 副本")
        self.draft["fields"].insert(idx + 1, cp)
        self.selected_id = cp["id"]
        self._mark_dirty()
        self._refresh_tree_all()
        self._render_inspector()
        try:
            self.tree.see(cp["id"])
        except Exception:
            pass
        return cp

    def on_delete_field(self):
        f = self._current()
        if f is None:
            return False
        if not T.ask_confirm(self.app.root, "删除字段",
                             "确定删除字段「%s」吗？\n保存模板后，已有记录中该字段的内容将不再显示，也不会出现在导出结果中。" % (f.get("label") or "未命名字段"),
                             danger=True):
            return False
        idx = self.draft["fields"].index(f)
        self.draft["fields"].pop(idx)
        remaining = self.draft["fields"]
        if remaining:
            self.selected_id = remaining[min(idx, len(remaining) - 1)]["id"]
        else:
            self.selected_id = None
        self._mark_dirty()
        self._refresh_tree_all()
        self._render_inspector()
        return True

    def move_field(self, delta):
        f = self._current()
        if f is None:
            return False
        idx = self.draft["fields"].index(f)
        ni = idx + delta
        if ni < 0 or ni >= len(self.draft["fields"]):
            return False
        fs = self.draft["fields"]
        fs[idx], fs[ni] = fs[ni], fs[idx]
        self._mark_dirty()
        self._refresh_tree_all()
        try:
            self.tree.see(f["id"])
        except Exception:
            pass
        return True

    # ------------------------------------------------------------------ 属性面板
    def _render_inspector(self):
        for w in self.insp.winfo_children():
            w.destroy()
        self.form = {}
        panel = T.COLORS["panel"]
        f = self._current()
        if f is None:
            self.insp_type_label.configure(text="")
            inner = tk.Frame(self.insp, bg=panel)
            inner.pack(anchor="n", pady=34)
            tk.Label(inner, text="点击左侧字段查看和修改属性\n或点击「添加字段」新增一个录入项", bg=panel, fg=T.COLORS["ink3"],
                     font=T.f(9), justify="center").pack()
            return
        self.insp_type_label.configure(text=T.type_label(f["type"]))
        self._loading = True

        # 字段名称
        tk.Label(self.insp, text="字段名称  *", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x")
        nv = tk.StringVar(value=f.get("label") or "")
        ne = T.entry(self.insp, textvariable=nv)
        ne.pack(fill="x", ipady=4, pady=(4, 0))
        self.form["name_var"] = nv
        self.form["name_entry"] = ne
        nv.trace_add("write", self._on_insp_name)

        # 字段类型
        tk.Label(self.insp, text="字段类型", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
        tv = tk.StringVar(value=T.type_label(f["type"]))
        tc = T.combo(self.insp, values=[T.type_label(x) for x in TYPE_VALUES], textvariable=tv)
        tc.pack(fill="x", pady=(4, 0))
        tc.bind("<<ComboboxSelected>>", self._on_insp_type)
        self.form["type_var"] = tv
        self.form["type_combo"] = tc

        # 开关
        sw = tk.Frame(self.insp, bg=T.COLORS["panel2"], highlightbackground=T.COLORS["line2"], highlightthickness=1)
        sw.pack(fill="x", pady=(12, 0))
        rv = tk.BooleanVar(value=bool(f.get("required")))
        sv = tk.BooleanVar(value=bool(f.get("show_in_list")))
        hv = tk.BooleanVar(value=bool(f.get("hidden")))
        self.form["req_var"] = rv
        self.form["show_var"] = sv
        self.form["hidden_var"] = hv
        tk.Checkbutton(sw, text="必填项", variable=rv, bg=T.COLORS["panel2"], activebackground=T.COLORS["panel2"],
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=10, pady=(7, 2))
        tk.Checkbutton(sw, text="在记录列表中显示为一列", variable=sv, bg=T.COLORS["panel2"], activebackground=T.COLORS["panel2"],
                       selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=10, pady=(2, 2))
        tk.Checkbutton(sw, text="隐藏字段（填写时不在主程序 / 队员端 / 手机网页显示）", variable=hv, bg=T.COLORS["panel2"],
                       activebackground=T.COLORS["panel2"], selectcolor="#ffffff", font=T.f(9), anchor="w",
                       highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=10, pady=(2, 7))
        rv.trace_add("write", lambda *a: self._on_insp_flag("required", rv))
        sv.trace_add("write", lambda *a: self._on_insp_flag("show_in_list", sv))
        hv.trace_add("write", lambda *a: self._on_insp_flag("hidden", hv))
        tk.Label(self.insp, text="隐藏字段：录入表单不显示，必填校验自动豁免，历史数据保留；记录详情与导出仍可见。", bg=panel,
                 fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=280).pack(fill="x", pady=(3, 0))

        # 选项来源（下拉单选 / 下拉多选可选「手动选项」或「引用单位库」）
        if f["type"] in ("select", "multiselect"):
            tk.Label(self.insp, text="选项来源", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
            sf = tk.Frame(self.insp, bg=T.COLORS["panel2"], highlightbackground=T.COLORS["line2"], highlightthickness=1)
            sf.pack(fill="x", pady=(4, 0))
            src_var = tk.StringVar(value=("units" if f.get("source") == "units" else "options"))
            self.form["source_var"] = src_var
            tk.Radiobutton(sf, text="手动填写选项", value="options", variable=src_var, command=lambda: self._on_insp_source("options"),
                           bg=T.COLORS["panel2"], activebackground=T.COLORS["panel2"], selectcolor="#ffffff", font=T.f(9), anchor="w",
                           highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=10, pady=(6, 1))
            tk.Radiobutton(sf, text="引用单位库（自动同步单位库）", value="units", variable=src_var, command=lambda: self._on_insp_source("units"),
                           bg=T.COLORS["panel2"], activebackground=T.COLORS["panel2"], selectcolor="#ffffff", font=T.f(9), anchor="w",
                           highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=10, pady=(1, 6))

        # 选项设置
        if f["type"] in CHOICE and not (f["type"] in ("select", "multiselect") and f.get("source") == "units"):
            tk.Label(self.insp, text="选项设置  *（每行一个选项）", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
            ot = T.text_area(self.insp, height=4)
            ot.insert("1.0", "\n".join(str(x) for x in (f.get("options") or [])))
            ot.pack(fill="x", pady=(4, 0))
            ot.bind("<KeyRelease>", lambda e: self._on_options_changed())
            ot.bind("<FocusOut>", lambda e: self._on_options_changed())
            self.form["opt_text"] = ot
            tk.Label(self.insp, text="至少填写 1 个选项；保存时会自动去掉空选项和重复项。", bg=panel, fg=T.COLORS["ink4"],
                     font=T.f(8), anchor="w", justify="left", wraplength=290).pack(fill="x", pady=(3, 0))
        elif f["type"] in ("select", "multiselect") and f.get("source") == "units":
            note = tk.Frame(self.insp, bg=T.COLORS["panel2"], highlightbackground=T.COLORS["line2"], highlightthickness=1)
            note.pack(fill="x", pady=(10, 0))
            try:
                unit_count = len(db.list_unit_names())
            except Exception:
                unit_count = 0
            tk.Label(note, text="选项来自「单位库」（当前 %d 个单位），新增或修改单位后自动生效，无需在此维护选项列表。" % unit_count,
                     bg=T.COLORS["panel2"], fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=280).pack(fill="x", padx=10, pady=(7, 4))
            T.button(note, "打开单位库维护", self._open_units, kind="ghost", small=True).pack(anchor="w", padx=6, pady=(0, 6))

        # 默认值（动态区域）
        self.form["default_wrap"] = tk.Frame(self.insp, bg=panel)
        self.form["default_wrap"].pack(fill="x")
        self._render_default_control(f)

        # 单位信息子项处理方式
        if f["type"] == "unit":
            tk.Label(self.insp, text="子项设置（单位名称始终显示并保存）", bg=panel, fg=T.COLORS["ink3"],
                     font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
            _modes = db.unit_modes(f)
            f["unit_modes"] = _modes
            self.form["unit_mode_vars"] = {}
            _labels = [lab for _code, lab in db.UNIT_MODE_LABELS]
            for _key, _cn in (("address", "单位地址"), ("contact", "单位联系人"), ("phone", "单位联系电话")):
                _row = tk.Frame(self.insp, bg=panel)
                _row.pack(fill="x", pady=(7, 0))
                tk.Label(_row, text=_cn, bg=panel, fg=T.COLORS["ink2"], font=T.f(8, True), anchor="w").pack(fill="x")
                _mv = tk.StringVar(value=db.UNIT_MODE_LABEL_MAP.get(_modes.get(_key, "both"), _labels[0]))
                _cb = T.combo(_row, values=_labels, textvariable=_mv)
                _cb.pack(fill="x", pady=(3, 0))
                _cb.bind("<<ComboboxSelected>>", lambda e, k=_key, v=_mv: self._on_unit_mode(k, v))
                self.form["unit_mode_vars"][_key] = _mv
            tk.Label(self.insp, text="入单位库不入记录表：录入时可填写并更新单位库，但记录列表 / 详情 / 导出只显示单位名称；仅显示：只在录入表单带出参考，不保存；都不入：不显示也不保存。",
                     bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=280).pack(fill="x", pady=(5, 0))

        # 到期提醒（仅日期字段）
        if f["type"] == "date":
            tk.Label(self.insp, text="到期提醒", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
            rmind = tk.Frame(self.insp, bg=T.COLORS["panel2"], highlightbackground=T.COLORS["line2"], highlightthickness=1)
            rmind.pack(fill="x", pady=(4, 0))
            rmv = tk.BooleanVar(value=bool(f.get("remind")))
            self.form["remind_var"] = rmv
            tk.Checkbutton(rmind, text="作为到期提醒日期（临近到期时提醒）", variable=rmv, bg=T.COLORS["panel2"], activebackground=T.COLORS["panel2"],
                           selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=10, pady=7)
            rmv.trace_add("write", lambda *a: self._on_insp_flag("remind", rmv))

        # 队员填报属性（v2.2.0）：默认填入当前队员 / 图片附件数量与大小限制（仅对发布给队员的表单生效）
        if f["type"] == "text":
            tk.Label(self.insp, text="队员填报", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
            dfr = tk.Frame(self.insp, bg=T.COLORS["panel2"], highlightbackground=T.COLORS["line2"], highlightthickness=1)
            dfr.pack(fill="x", pady=(4, 0))
            dfv = tk.BooleanVar(value=(f.get("default_from") == "member"))
            self.form["default_from_var"] = dfv
            tk.Checkbutton(dfr, text="默认填入当前填报队员姓名", variable=dfv, bg=T.COLORS["panel2"], activebackground=T.COLORS["panel2"],
                           selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=10, pady=7)
            dfv.trace_add("write", lambda *a: self._on_insp_default_from(dfv))
            tk.Label(self.insp, text="仅对发布给队员的表单生效；队员端会自动带入当前队员姓名，仍可修改。", bg=panel, fg=T.COLORS["ink4"],
                     font=T.f(8), anchor="w", justify="left", wraplength=280).pack(fill="x", pady=(3, 0))
        if f["type"] not in ("image", "file"):
            tk.Label(self.insp, text="记录标题（App 记录列表）", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
            tfr = tk.Frame(self.insp, bg=T.COLORS["panel2"], highlightbackground=T.COLORS["line2"], highlightthickness=1)
            tfr.pack(fill="x", pady=(4, 0))
            tfv = tk.BooleanVar(value=bool(f.get("title_field")))
            self.form["title_field_var"] = tfv
            tk.Checkbutton(tfr, text="用该字段内容作为记录标题（可多选，按字段顺序优先）", variable=tfv, bg=T.COLORS["panel2"], activebackground=T.COLORS["panel2"],
                           selectcolor="#ffffff", font=T.f(9), anchor="w", justify="left", wraplength=260, highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", padx=10, pady=7)
            tfv.trace_add("write", lambda *a: self._on_insp_flag("title_field", tfv))
            tk.Label(self.insp, text="App 记录列表标题优先级：单位名称 > 指定标题字段 > 表单第一个有内容的字段；仅对发布给队员的表单生效。", bg=panel, fg=T.COLORS["ink4"],
                     font=T.f(8), anchor="w", justify="left", wraplength=280).pack(fill="x", pady=(3, 0))
        if f["type"] in ("image", "file"):
            is_img = (f["type"] == "image")
            tk.Label(self.insp, text="队员填报（队员端限制）", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
            af = tk.Frame(self.insp, bg=panel)
            af.pack(fill="x", pady=(4, 0))
            def _ival(key, default):
                v = f.get(key)
                try:
                    return int(v) if v not in (None, "") else default
                except Exception:
                    return default
            _defs = (("min_count", "最少数量", (1 if f.get("required") else 0)),
                     ("max_count", "最多数量", (6 if is_img else 3)),
                     ("max_mb", "单文件上限(MB)", (8 if is_img else 20)))
            a_vars = {}
            for _ci, (_k, _lab, _dv) in enumerate(_defs):
                _cell = tk.Frame(af, bg=panel)
                _cell.pack(side="left", fill="x", expand=True, padx=((0 if _ci == 0 else 6), 0))
                tk.Label(_cell, text=_lab, bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w").pack(fill="x")
                _v = tk.StringVar(value=str(_ival(_k, _dv)))
                _e = T.entry(_cell, textvariable=_v, width=6)
                _e.pack(fill="x", ipady=3, pady=(2, 0))
                a_vars[_k] = _v
                _v.trace_add("write", lambda *a, k=_k, var=_v: self._on_insp_fill_num(k, var))
            self.form["fill_num_vars"] = a_vars
            tk.Label(self.insp, text=("图片会先在手机上压缩（最长边 1600px、JPEG 0.8）；必填时至少 1 个。" if is_img else "附件不压缩，按原文件上传；必填时至少 1 个。"),
                     bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=280).pack(fill="x", pady=(4, 0))

        # 输入提示
        if f["type"] in ("text", "textarea", "number"):
            tk.Label(self.insp, text="输入提示（placeholder）", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
            pv = tk.StringVar(value=f.get("placeholder") or "")
            T.entry(self.insp, textvariable=pv).pack(fill="x", ipady=4, pady=(4, 0))
            self.form["ph_var"] = pv
            pv.trace_add("write", lambda *a: self._on_insp_attr("placeholder", pv))

        # 填写说明
        tk.Label(self.insp, text="填写说明", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
        hv = tk.StringVar(value=f.get("help") or "")
        T.entry(self.insp, textvariable=hv).pack(fill="x", ipady=4, pady=(4, 0))
        self.form["help_var"] = hv
        hv.trace_add("write", lambda *a: self._on_insp_attr("help", hv))

        # 删除按钮
        T.button(self.insp, "删除该字段", self.on_delete_field, kind="danger_ghost", small=True).pack(anchor="w", pady=(16, 0))
        self._loading = False
        try:
            self.insp_scroll.canvas.yview_moveto(0.0)
        except Exception:
            pass

    def _render_default_control(self, f=None):
        f = f or self._current()
        wrap = self.form.get("default_wrap")
        if f is None or wrap is None:
            return
        for w in wrap.winfo_children():
            w.destroy()
        panel = T.COLORS["panel"]
        t = f["type"]
        was_loading = self._loading
        self._loading = True
        try:
            if t in ("text", "textarea"):
                tk.Label(wrap, text="默认值", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
                d = f.get("default")
                d = "" if (d is None or isinstance(d, list) or d == "@today") else str(d)
                dv = tk.StringVar(value=d)
                T.entry(wrap, textvariable=dv).pack(fill="x", ipady=4, pady=(4, 0))
                self.form["default_var"] = dv
                dv.trace_add("write", lambda *a: self._on_insp_attr("default", dv))
            elif t == "number":
                tk.Label(wrap, text="自动计数来源", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
                _srcs = []
                _seen_lab = set()
                for _sf in ((self.draft or {}).get("fields") or []):
                    if _sf.get("id") == f.get("id") or _sf.get("type") not in ("text", "textarea"):
                        continue
                    _slab = str(_sf.get("label") or "").strip() or "（未命名字段）"
                    if _slab in _seen_lab:
                        continue
                    _seen_lab.add(_slab)
                    _srcs.append((_slab, _sf.get("id")))
                _smap = {lab: sid for lab, sid in _srcs}
                _cur_src = str(f.get("auto_count_from") or "")
                _cur_lab = next((lab for lab, sid in _srcs if sid == _cur_src), "不自动计数")
                av = tk.StringVar(value=_cur_lab)
                ab = T.combo(wrap, values=["不自动计数"] + [lab for lab, _sid in _srcs], textvariable=av)
                ab.pack(fill="x", pady=(4, 0))
                ab.bind("<<ComboboxSelected>>", self._on_insp_auto_from)
                self.form["auto_from_var"] = av
                self.form["auto_from_map"] = _smap
                tk.Label(wrap, text="启用后该字段只读，按来源文本的条数自动计算（每条一行、分号分隔，或按 1. 2. 3. 编号；空或“无”=0），不能再手动填写，默认值失效。", bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w",
                         justify="left", wraplength=280).pack(fill="x", pady=(3, 0))
                if _cur_src and _cur_lab != "不自动计数":
                    d = ""
                else:
                    d = f.get("default")
                    d = "" if (d is None or isinstance(d, list) or d == "@today") else str(d)
                tk.Label(wrap, text="默认值", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
                dv = tk.StringVar(value=d)
                T.entry(wrap, textvariable=dv).pack(fill="x", ipady=4, pady=(4, 0))
                self.form["default_var"] = dv
                dv.trace_add("write", lambda *a: self._on_insp_attr("default", dv))
            elif t == "date":
                tk.Label(wrap, text="默认值", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
                bv = tk.BooleanVar(value=(f.get("default") == "@today"))
                tk.Checkbutton(wrap, text="新增记录时默认填入当天日期", variable=bv, bg=panel, activebackground=panel,
                               selectcolor="#ffffff", font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(anchor="w", pady=(4, 0))
                self.form["default_today_var"] = bv
                bv.trace_add("write", lambda *a: self._on_insp_default_today(bv))
            elif t in ("select", "radio"):
                tk.Label(wrap, text="默认值", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
                if t == "select" and f.get("source") == "units":
                    try:
                        opts = list(db.list_unit_names())
                    except Exception:
                        opts = []
                else:
                    opts = _clean_options(f.get("options"))
                cur = f.get("default") if isinstance(f.get("default"), str) else ""
                if cur and cur not in opts:
                    opts = opts + [cur]
                disp = cur if cur in opts else "不设置"
                dv = tk.StringVar(value=disp)
                cb = T.combo(wrap, values=["不设置"] + opts, textvariable=dv)
                cb.pack(fill="x", pady=(4, 0))
                cb.bind("<<ComboboxSelected>>", self._on_insp_default_select)
                self.form["default_var"] = dv
                self.form["default_combo"] = cb
            elif t == "checkbox":
                tk.Label(wrap, text="默认选中", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
                opts = _clean_options(f.get("options"))
                cur = f.get("default") if isinstance(f.get("default"), list) else []
                pairs = []
                cf = tk.Frame(wrap, bg=panel)
                cf.pack(fill="x", pady=(4, 0))
                for i, o in enumerate(opts):
                    bv = tk.BooleanVar(value=(o in cur))
                    tk.Checkbutton(cf, text=o, variable=bv, bg=panel, activebackground=panel, selectcolor="#ffffff",
                                   font=T.f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2").grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 12), pady=2)
                    pairs.append((o, bv))
                if not opts:
                    tk.Label(cf, text="请先添加选项", bg=panel, fg=T.COLORS["ink4"], font=T.f(8)).pack(anchor="w")
                self.form["default_check_vars"] = pairs
                for o, bv in pairs:
                    bv.trace_add("write", lambda *a: self._on_insp_default_checks())
            elif t in ("image", "file", "unit"):
                tk.Label(wrap, text="录入方式", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
                if t == "image":
                    _note = "录入 / 编辑记录时可从电脑选择多张图片（手机端可拍照或从相册选择）；保存时自动压缩为最长边 1600px 的 JPEG 并生成缩略图，用于佐证照片。"
                elif t == "unit":
                    _note = "包含单位名称、单位地址、单位联系人、单位联系电话四项。录入时可从单位库选择单位名称，地址 / 联系人 / 电话自动带出并可修改；也可直接输入新单位，保存后自动收录到单位库。"
                else:
                    _note = "录入 / 编辑记录时可上传多个附件（PDF / Word / Excel / 压缩包等）；手机端同样支持上传与下载。"
                tk.Label(wrap, text=_note, bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w",
                         justify="left", wraplength=280).pack(fill="x", pady=(4, 0))
            elif t == "multiselect":
                tk.Label(wrap, text="默认选中", bg=panel, fg=T.COLORS["ink3"], font=T.f(8, True), anchor="w").pack(fill="x", pady=(12, 0))
                if f.get("source") == "units":
                    try:
                        opts = list(db.list_unit_names())
                    except Exception:
                        opts = []
                else:
                    opts = _clean_options(f.get("options"))
                cur = f.get("default") if isinstance(f.get("default"), list) else []
                ws = T.SearchableMultiSelect(wrap, opts, selected=[x for x in cur if x in opts], width=24,
                                             on_change=self._on_insp_default_multi)
                ws.pack(fill="x", pady=(4, 0))
                self.form["default_multi"] = ws
                if not opts:
                    tk.Label(wrap, text="暂无可选项（可在单位库添加单位或切换为手动选项）", bg=panel, fg=T.COLORS["ink4"],
                             font=T.f(8), anchor="w", justify="left", wraplength=280).pack(fill="x", pady=(3, 0))
        finally:
            self._loading = was_loading

    def _on_insp_name(self, *args):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        f["label"] = self.form["name_var"].get()
        self._mark_dirty()
        self._refresh_tree_row(f)

    def _on_unit_mode(self, key, var):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        code = "both"
        for c, lab in db.UNIT_MODE_LABELS:
            if lab == var.get():
                code = c
                break
        modes = db.unit_modes(f)
        modes[key] = code
        f["unit_modes"] = modes
        self._mark_dirty()

    def _on_insp_attr(self, key, var):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        f[key] = var.get()
        self._mark_dirty()

    def _on_insp_flag(self, key, var):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        f[key] = bool(var.get())
        self._mark_dirty()
        self._refresh_tree_row(f)

    def _on_insp_default_from(self, var):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        if var.get():
            f["default_from"] = "member"
        else:
            f.pop("default_from", None)
        self._mark_dirty()

    def _on_insp_fill_num(self, key, var):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        s = str(var.get() or "").strip()
        if s == "":
            f.pop(key, None)
        else:
            try:
                v = int(s)
            except Exception:
                return
            if key == "max_mb":
                lo, hi = 1, 25
            elif key == "max_count":
                lo, hi = 1, 20
            else:
                lo, hi = 0, 20
            f[key] = max(lo, min(hi, v))
        self._mark_dirty()

    def _on_insp_auto_from(self, e=None):
        if self._loading:
            return
        f = self._current()
        if f is None or f.get("type") != "number":
            return
        v = self.form.get("auto_from_var").get() if self.form.get("auto_from_var") is not None else ""
        src = (self.form.get("auto_from_map") or {}).get(v)
        if src:
            f["auto_count_from"] = src
            f["default"] = ""
        else:
            f.pop("auto_count_from", None)
        self._mark_dirty()
        self._render_default_control(f)

    def _on_insp_default_today(self, var):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        f["default"] = "@today" if var.get() else ""
        self._mark_dirty()

    def _on_insp_default_select(self, e=None):
        f = self._current()
        if f is None:
            return
        v = self.form["default_var"].get()
        f["default"] = "" if v == "不设置" else v
        self._mark_dirty()

    def _on_insp_default_checks(self):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        pairs = self.form.get("default_check_vars") or []
        f["default"] = [o for o, bv in pairs if bv.get()]
        self._mark_dirty()

    def _on_insp_default_multi(self):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        w = self.form.get("default_multi")
        if w is None:
            return
        f["default"] = list(w.get())
        self._mark_dirty()

    def _on_insp_source(self, src):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        f["source"] = "units" if src == "units" else "options"
        if f.get("type") == "multiselect":
            d = f.get("default")
            if isinstance(d, list):
                if f["source"] == "options":
                    opts = _clean_options(f.get("options"))
                    f["default"] = [x for x in d if x in opts]
                else:
                    f["default"] = [str(x).strip() for x in d if str(x).strip()]
        else:
            d = f.get("default")
            if f["source"] == "options":
                opts = _clean_options(f.get("options"))
                f["default"] = d if isinstance(d, str) and d in opts else ""
        self._mark_dirty()
        self._render_inspector()

    def _open_units(self):
        if not self._guard():
            return
        self.dirty = False
        self.app.show_page("units")

    def _on_options_changed(self):
        if self._loading:
            return
        f = self._current()
        if f is None:
            return
        ot = self.form.get("opt_text")
        if ot is None:
            return
        raw = ot.get("1.0", "end-1c").splitlines()
        f["options"] = [s.strip() for s in raw]
        self._mark_dirty()
        self._render_default_control(f)

    def _on_insp_type(self, e=None):
        f = self._current()
        if f is None:
            return
        label = self.form["type_var"].get()
        nt = next((k for k in TYPE_VALUES if T.type_label(k) == label), None)
        if not nt or nt == f["type"]:
            return
        self._change_type(f, nt)
        self._mark_dirty()
        self._refresh_tree_row(f)
        self._render_inspector()

    def _change_type(self, f, nt):
        f["type"] = nt
        if nt in ("select", "multiselect"):
            if not isinstance(f.get("options"), list):
                f["options"] = []
            if str(f.get("source") or "options") not in ("units", "options"):
                f["source"] = "options"
            if f.get("source") != "units" and not _clean_options(f.get("options")):
                f["options"] = ["选项一", "选项二", "选项三"]
        else:
            f["source"] = "options"
        opts = _clean_options(f.get("options"))
        units_src = (f.get("source") == "units")
        if nt in CHOICE:
            d = f.get("default")
            if nt in ("checkbox", "multiselect"):
                if isinstance(d, str):
                    dl = [d] if d else []
                elif isinstance(d, list):
                    dl = d
                else:
                    dl = []
                if units_src and nt == "multiselect":
                    f["default"] = [str(x).strip() for x in dl if str(x).strip()]
                else:
                    f["default"] = [x for x in dl if x in opts]
            else:
                if isinstance(d, list):
                    d = next((x for x in d if x), "")
                s = d if isinstance(d, str) else ""
                if units_src and nt == "select":
                    f["default"] = s
                else:
                    f["default"] = s if s in opts else ""
        else:
            f["options"] = []
            d = f.get("default")
            if nt == "date":
                f["default"] = "@today" if d == "@today" else ""
            elif nt == "number":
                s = "" if isinstance(d, list) else str("" if d in (None, "@today") else d).strip()
                ok = False
                if s != "":
                    try:
                        float(s)
                        ok = True
                    except Exception:
                        ok = False
                f["default"] = s if ok else ""
            elif nt in ("image", "file", "unit"):
                f["default"] = ""
            else:
                if isinstance(d, list) or d is None or d == "@today":
                    f["default"] = ""
                else:
                    f["default"] = str(d)
        if nt == "unit":
            f["unit_modes"] = db.unit_modes(f)
        if nt != "date":
            f["remind"] = False
        if nt != "number":
            f.pop("auto_count_from", None)

    # ------------------------------------------------------------------ JSON 转 Excel 模板
    def on_json_template(self):
        if self.draft is not None and self.dirty:
            if not T.ask_confirm(self.app.root, "JSON 转 Excel 模板", "当前模板有未保存的修改，创建新模板后将离开当前页面。是否继续？"):
                return None
        self.json_dialog = json_template.JsonToExcelTemplateDialog(
            self.app, on_created=lambda tpl: self._goto_template(tpl["id"]))
        return self.json_dialog

    # ------------------------------------------------------------------ 从表格表头导入模板
    def on_import_headers(self):
        self.sheet_dialog = sheet_import_ui.SheetHeaderTemplateDialog(
            self.app, on_created=lambda tpl: self._goto_template(tpl["id"]),
            on_append=self.append_fields_from_headers,
            on_before_new=self._confirm_leave_for_headers,
            current_template_id=(self.draft or {}).get("id"))
        return self.sheet_dialog

    def _confirm_leave_for_headers(self):
        if self.draft is not None and self.dirty:
            return bool(T.ask_confirm(self.app.root, "从表格表头导入表单模板",
                                      "当前模板有未保存的修改，创建新模板后将离开当前页面，未保存的修改会丢失。是否继续创建新模板？"))
        return True

    def append_fields_from_headers(self, fields):
        """把表格表头解析出的字段追加到当前模板草稿（重名字段自动编号，需点击「保存模板」保存）。"""
        if self.draft is None or not fields:
            return 0
        added = []
        for f in fields:
            label = str((f or {}).get("label") or "").strip()
            if not label:
                continue
            nf = dict(f)
            nf["id"] = T.gen_id()
            nf["label"] = self._unique_label(label)
            nf["type"] = nf.get("type") if nf.get("type") in TYPE_VALUES else "text"
            nf["required"] = bool(nf.get("required"))
            nf["options"] = list(nf.get("options") or [])
            nf["default"] = nf.get("default", "")
            nf["show_in_list"] = bool(nf.get("show_in_list", nf["type"] in ("text", "number", "date")))
            nf["source"] = "options"
            nf["placeholder"] = str(nf.get("placeholder") or "")
            nf["help"] = str(nf.get("help") or "")
            nf["remind"] = bool(nf.get("remind")) if nf["type"] == "date" else False
            self.draft["fields"].append(nf)
            added.append(nf)
        if not added:
            return 0
        self.selected_id = added[-1]["id"]
        self._mark_dirty()
        self._refresh_tree_all()
        self._render_inspector()
        try:
            self.tree.see(added[-1]["id"])
            self.insp_scroll.canvas.yview_moveto(0.0)
        except Exception:
            pass
        return len(added)

    # ------------------------------------------------------------------ 快速录入
    def on_quick_access(self):
        if self.draft is None:
            return None
        if self.dirty:
            if not T.ask_confirm(self.app.root, "快速录入设置", "当前模板有未保存的修改，快速录入设置将针对上次保存的版本。是否继续？"):
                return None
        self.quick_dialog = quick_access.QuickAccessDialog(self.app, template_id=self.draft["id"])
        return self.quick_dialog

    # ------------------------------------------------------------------ 模板包
    def on_export_template_package(self):
        if self.draft is None:
            return None
        tpl = next((t for t in self.templates if t["id"] == self.draft["id"]), None)
        if tpl is None:
            T.show_warning(self.app.root, "提示", "请先保存模板后再导出模板包。")
            return None
        if self.dirty:
            if not T.ask_confirm(self.app.root, "导出模板包", "当前模板有未保存的修改，导出的是上次保存的版本（不含未保存的修改）。是否继续？"):
                return None
        self.pkg_dialog = ExportTemplatePackageDialog(self.app, tpl)
        return self.pkg_dialog

    def on_import_template_package(self):
        if self.draft is not None and not self._guard():
            return None
        path = T.ask_open_path(self.app.root, "选择模板包文件（.json）", ["json"])
        if not path:
            return None
        return self.import_template_package(path)

    def import_template_package(self, path):
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
            payload = json.loads(raw.decode("utf-8-sig"))
            stats = db.import_template_package(payload)
        except ValueError as e:
            T.show_error(self.app.root, "导入模板包失败", str(e))
            return None
        except Exception:
            T.show_error(self.app.root, "无法读取模板包", "无法解析模板包文件，请确认是本程序导出的模板包 .json 文件。")
            return None
        self.dirty = False
        self.app.refresh_templates()
        self.templates = self.app.templates
        msg = "已导入模板「%s」（%d 个字段" % (stats["template_name"], stats["field_count"])
        if stats["records_imported"] or stats["records_skipped"]:
            msg += "，%d 条记录" % stats["records_imported"]
            if stats.get("attachments_imported"):
                msg += "（含 %d 个图片/附件）" % stats["attachments_imported"]
            if stats["records_skipped"]:
                msg += "，跳过 %d 条无效记录" % stats["records_skipped"]
        msg += "）。"
        if stats["renamed"]:
            msg += "\n已存在同名模板，导入的模板已自动重命名为「%s」。" % stats["template_name"]
        T.toast(self.app.root, "已导入模板「%s」" % stats["template_name"], "success")
        if stats["renamed"] or stats["records_skipped"]:
            T.ask_ok(self.app.root, "导入模板包完成", msg)
        self._goto_template(stats["template_id"])
        return stats

    # ------------------------------------------------------------------ 保存 / 模板操作
    def save_template(self):
        if self.draft is None:
            return False
        name = (self.draft.get("name") or "").strip()
        if not name:
            T.show_warning(self.app.root, "提示", "请填写模板名称")
            self.name_entry.focus_set()
            return False
        clean = []
        labels = set()
        _auto_src_ids = set(str(x.get("id")) for x in (self.draft.get("fields") or []) if x.get("type") in ("text", "textarea"))
        for i, f in enumerate(self.draft["fields"]):
            label = str(f.get("label") or "").strip()
            if not label:
                self.select_field(f["id"])
                T.show_warning(self.app.root, "提示", "第 %d 个字段还没有名称，请先填写字段名称。" % (i + 1))
                self._focus_name()
                return False
            if label in labels:
                self.select_field(f["id"])
                T.show_warning(self.app.root, "提示", "字段名称重复：%s\n请修改为不重复的名称。" % label)
                self._focus_name()
                return False
            labels.add(label)
            ft = f.get("type")
            is_units = (ft in ("select", "multiselect") and f.get("source") == "units")
            nf = {"id": f["id"], "label": label, "type": ft, "required": bool(f.get("required")),
                  "options": [], "placeholder": str(f.get("placeholder") or "").strip(),
                  "help": str(f.get("help") or "").strip(), "default": "", "show_in_list": bool(f.get("show_in_list")),
                  "source": ("units" if is_units else "options"), "remind": bool(f.get("remind")) if ft == "date" else False}
            if ft == "unit":
                nf["unit_modes"] = db.unit_modes(f)
            if ft == "text" and f.get("default_from") == "member":
                nf["default_from"] = "member"
            if f.get("title_field") and ft not in ("image", "file"):
                nf["title_field"] = True
            if f.get("hidden"):
                nf["hidden"] = True
            if ft in ("image", "file"):
                for _k in ("min_count", "max_count", "max_mb"):
                    _v = f.get(_k)
                    if _v not in (None, ""):
                        try:
                            nf[_k] = int(_v)
                        except Exception:
                            pass
            if ft in CHOICE:
                opts = _clean_options(f.get("options"))
                if not is_units and not opts:
                    self.select_field(f["id"])
                    T.show_warning(self.app.root, "提示", "字段「%s」至少需要一个选项。" % label)
                    return False
                nf["options"] = opts
                d = f.get("default")
                if ft in ("checkbox", "multiselect"):
                    dl = d if isinstance(d, list) else ([d] if d else [])
                    if is_units:
                        nf["default"] = [str(x).strip() for x in dl if str(x).strip()]
                    else:
                        nf["default"] = [o for o in opts if o in dl]
                else:
                    sd = d if isinstance(d, str) else ""
                    if is_units:
                        nf["default"] = sd.strip()[:60]
                    else:
                        nf["default"] = sd if sd in opts else ""
            elif ft == "date":
                nf["default"] = "@today" if f.get("default") == "@today" else ""
            elif ft == "number":
                nd = f.get("default")
                nd = "" if isinstance(nd, list) or nd in (None, "@today") else str(nd).strip()
                ok = False
                if nd != "":
                    try:
                        float(nd)
                        ok = True
                    except Exception:
                        ok = False
                nf["default"] = nd if ok else ""
                _acf = str(f.get("auto_count_from") or "").strip()
                if _acf and _acf in _auto_src_ids:
                    nf["auto_count_from"] = _acf
                    nf["default"] = ""
            else:
                d = f.get("default")
                nf["default"] = "" if (isinstance(d, list) or d is None or d == "@today") else str(d)
            clean.append(nf)
        old_q = copy.deepcopy(getattr(self, "_orig_quota", None) or db.default_unit_quota())
        try:
            saved = db.update_template(self.draft["id"], name, (self.draft.get("description") or "").strip(), clean,
                                       unit_quota=self.draft.get("unit_quota") or db.default_unit_quota())
        except ValueError as e:
            T.show_warning(self.app.root, "保存失败", str(e))
            return False
        except Exception as e:
            T.show_error(self.app.root, "保存失败", "保存模板时发生错误：%s" % e)
            return False
        new_q = saved.get("unit_quota") or db.default_unit_quota()
        quota_changed = (old_q != new_q)
        # 已发布给队员的表单：保存模板后自动更新发布（版本号 +1），保持队员端与主程序一致；
        # 单位配额在模板设计页发生变更时同步到已发布表单（未改动配额则保留填报设置页的覆盖配置）。
        _fill_pub = None
        try:
            import fill_store as _fs
            if _fs.is_published(saved["id"]):
                _fill_pub = _fs.publish_form(saved["id"], apply_unit_quota=quota_changed)
        except Exception:
            _fill_pub = None
        self.app.refresh_templates()
        self.templates = self.app.templates
        for i, t in enumerate(self.templates):
            if t["id"] == saved["id"]:
                self.templates[i] = saved
        keep = self.selected_id
        self.draft = {"id": saved["id"], "name": saved["name"], "description": saved.get("description") or "",
                      "fields": copy.deepcopy(saved.get("fields") or []),
                      "unit_quota": copy.deepcopy(new_q)}
        self._orig_quota = copy.deepcopy(new_q)
        self.selected_id = keep if any(f["id"] == keep for f in self.draft["fields"]) else (self.draft["fields"][0]["id"] if self.draft["fields"] else None)
        self.dirty = False
        LAST_TID["id"] = saved["id"]
        self._loading = True
        self.switch_combo["values"] = [t["name"] for t in self.templates]
        self.switch_var.set(saved["name"])
        self._loading = False
        self._refresh_tree_all()
        self._render_inspector()
        self._render_quota_label()
        T.set_enabled(self.btn_save, False)
        if _fill_pub and _fill_pub.get("changed"):
            T.toast(self.app.root, "模板已保存，并同步更新队员端表单 v%s" % _fill_pub.get("version"), "success")
        elif _fill_pub and _fill_pub.get("unit_quota_updated"):
            T.toast(self.app.root, "模板已保存，单位配额已同步到已发布表单", "success")
        else:
            T.toast(self.app.root, "模板已保存", "success")
        return True

    def _goto_template(self, tid):
        self.dirty = False
        self.app.refresh_templates()
        self.templates = self.app.templates
        LAST_TID["id"] = tid
        self.app.show_page("design", template_id=tid, _force=True)

    def on_new_template(self):
        if self.draft is not None and not self._guard():
            return None
        self.dirty = False
        return NewTemplateDialog(self.app, on_created=lambda tpl: self._goto_template(tpl["id"]))

    def on_duplicate_template(self):
        if self.draft is None:
            return None
        if self.dirty:
            if not T.ask_confirm(self.app.root, "复制模板", "当前模板有未保存的修改，复制将基于上次保存的内容（不含未保存的修改）。是否继续？"):
                return None
        try:
            created = db.duplicate_template(self.draft["id"])
        except ValueError as e:
            T.show_error(self.app.root, "复制失败", str(e))
            return None
        self.dirty = False
        T.toast(self.app.root, "已复制为「%s」" % created["name"], "success")
        self._goto_template(created["id"])
        return created

    def on_delete_template(self):
        if self.draft is None:
            return False
        cur = next((t for t in self.templates if t["id"] == self.draft["id"]), {})
        rc = cur.get("record_count", 0)
        msg = "确定删除模板「%s」吗？\n" % (self.draft.get("name") or "未命名模板")
        if rc > 0:
            msg += "该模板下的 %d 条记录（含回收站 / 待确认记录）会自动移入「归档」保存，避免直接永久删除；\n可在左侧「归档」页查看、搜索或导出。\n" % rc
        else:
            msg += "该模板暂无记录。\n"
        msg += "模板本身删除后不可恢复，是否继续？"
        if not T.ask_confirm(self.app.root, "删除模板（记录自动归档）", msg, danger=True):
            return False
        try:
            del_res = db.delete_template(self.draft["id"])
        except ValueError as e:
            T.show_error(self.app.root, "删除失败", str(e))
            return False
        self.dirty = False
        LAST_TID["id"] = 0
        self.app.refresh_templates()
        archived = int((del_res or {}).get("records_archived") or 0)
        if archived > 0:
            T.toast(self.app.root, "模板已删除，%d 条记录已移入归档" % archived, "success")
        else:
            T.toast(self.app.root, "模板已删除", "success")
        self.app.show_page("design", template_id=0, _force=True)
        return True
