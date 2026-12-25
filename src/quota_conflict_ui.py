# -*- coding: utf-8 -*-
"""配额冲突处理对话框：对比前期记录与本次强制推送的数据，选择合并、删除本次或删除前期记录并采用本次。"""
import tkinter as tk

import fill_store
import tkutil as T


def _empty(v):
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip() == ""
    if isinstance(v, (list, dict)):
        return len(v) == 0
    return False


def _fmt_val(field, v):
    t = (field or {}).get("type") or ""
    if _empty(v):
        return "（空）"
    if t == "unit":
        if isinstance(v, dict):
            parts = []
            if v.get("name"):
                parts.append(str(v.get("name")))
            for k, lab in (("address", "地址"), ("contact", "联系人"), ("phone", "电话")):
                if v.get(k):
                    parts.append("%s：%s" % (lab, v.get(k)))
            txt = " / ".join(parts)
        else:
            txt = str(v)
    elif t in ("image", "file"):
        arr = v if isinstance(v, list) else []
        names = []
        for it in arr:
            if isinstance(it, dict):
                names.append(str(it.get("name") or "未命名"))
            else:
                names.append(str(it))
        txt = ("%s %d 个：%s" % ("图片" if t == "image" else "附件", len(names), "、".join(names))) if names else "（空）"
    elif isinstance(v, list):
        txt = "、".join(str(x) for x in v)
    elif isinstance(v, dict):
        txt = "；".join("%s：%s" % (k, v.get(k)) for k in v.keys())
    else:
        txt = str(v)
    txt = txt.replace("\r", " ").replace("\n", " ").strip()
    if len(txt) > 160:
        txt = txt[:159] + "…"
    return txt or "（空）"


class QuotaConflictDialog:
    def __init__(self, app, record_uid, on_done=None):
        self.app = app
        self.record_uid = str(record_uid or "")
        self.on_done = on_done
        self.closed = False
        self.result = None
        self.ctx = fill_store.get_quota_conflict_context(self.record_uid)
        self.fields = list(self.ctx.get("fields") or [])
        self.prev_records = list(self.ctx.get("prev_records") or [])
        self.rows = []
        self.prev_index = 0

        sub = self.ctx.get("submission") or {}
        unit_name = self.ctx.get("unit_name") or "（未填写单位）"
        win = T.make_dialog(app.root, "配额冲突处理", 980, 760)
        win.minsize(880, 640)
        win.resizable(True, True)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]

        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=24, pady=11)
        tk.Label(hp, text="队员填报 · 同步收件", bg=panel, fg=T.COLORS["seal"], font=T.f(8, True), anchor="w").pack(fill="x")
        tk.Label(hp, text="配额冲突处理 — %s" % unit_name, bg=panel, fg=T.COLORS["ink"], font=T.f(15, True), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(hp, text="该表单按受检单位控制名额，「%s」已有前期数据。请对比前期数据与本次强制推送的数据：可逐字段选择后合并为一条，也可删除本次提交（保留前期），或删除前期记录并采用本次。" % unit_name,
                 bg=panel, fg=T.COLORS["ink3"], font=T.f(9), anchor="w", justify="left", wraplength=900).pack(fill="x", pady=(4, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=24, pady=12)
        tk.Label(fp, text="合并 / 删除均写入改动日志；删除前期记录会移入回收站，可在回收站恢复。", bg=panel, fg=T.COLORS["ink3"], font=T.f(8)).pack(side="left")
        T.button(fp, "取消", self.close).pack(side="right")
        self.btn_merge = T.button(fp, "合并为一条（更新前期记录）", self.do_merge, kind="primary")
        self.btn_merge.pack(side="right", padx=(0, 8))
        self.btn_del_new = T.button(fp, "删除本次提交", self.do_delete_new, kind="danger_ghost")
        self.btn_del_new.pack(side="right", padx=(0, 8))
        self.btn_replace = T.button(fp, "删除前期记录并采用本次", self.do_replace_prev, kind="danger_ghost")
        self.btn_replace.pack(side="right", padx=(0, 8))
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")

        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=22, pady=12)

        # 1) 本次提交 / 前期记录
        c1 = T.card(body)
        c1.pack(fill="x", pady=(0, 10))
        b1 = tk.Frame(c1, bg=panel)
        b1.pack(fill="x", padx=16, pady=10)
        sub_txt = "本次提交：队员 %s · 填报时间 %s · 接收时间 %s · 表单 %s v%s" % (
            sub.get("member_name") or "-", T.fmt_time((sub.get("filled_at") or "").replace("T", " ")) or "-",
            T.fmt_time((sub.get("received_at") or "").replace("T", " ")) or "-",
            sub.get("form_name") or "-", sub.get("form_version") or "-")
        tk.Label(b1, text=sub_txt, bg=panel, fg=T.COLORS["ink2"], font=T.f(9), anchor="w", justify="left", wraplength=900).pack(fill="x")
        prow = tk.Frame(b1, bg=panel)
        prow.pack(fill="x", pady=(7, 0))
        tk.Label(prow, text="前期记录", bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(side="left")
        self.prev_var = tk.StringVar()
        vals = []
        for i, p in enumerate(self.prev_records):
            who = p.get("owner_name") or "主程序录入"
            vals.append("#%s · %s · %s" % (p.get("id"), T.fmt_time((p.get("created_at") or "").replace("T", " ")) or "-", who))
        if not vals:
            vals = ["（未找到同单位前期记录）"]
        self.prev_combo = T.combo(prow, values=vals, width=40, textvariable=self.prev_var)
        self.prev_combo.pack(side="left", padx=(8, 10))
        self.prev_combo.bind("<<ComboboxSelected>>", lambda e: self._on_prev_change())
        if not self.prev_records:
            try:
                self.prev_combo.configure(state="disabled")
            except Exception:
                pass
            try:
                self.btn_merge.configure(state="disabled")
                self.btn_replace.configure(text="采用本次提交入库")
            except Exception:
                pass
        self.prev_var.set(vals[0])
        self.prev_meta = tk.Label(prow, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w")
        self.prev_meta.pack(side="left", padx=(4, 0))

        # 2) 逐字段对比
        c2 = T.card(body)
        c2.pack(fill="both", expand=True, pady=(0, 4))
        b2 = tk.Frame(c2, bg=panel)
        b2.pack(fill="both", expand=True, padx=16, pady=10)
        tbar = tk.Frame(b2, bg=panel)
        tbar.pack(fill="x", pady=(0, 6))
        tk.Label(tbar, text="对比前期数据与本次提交（双击某行可切换合并时采用「前期数据 / 本次提交」）", bg=panel, fg=T.COLORS["ink"], font=T.f(10, True)).pack(side="left")
        T.button(tbar, "全部采用前期", lambda: self.set_all("prev"), small=True).pack(side="right")
        T.button(tbar, "全部采用本次", lambda: self.set_all("new"), small=True).pack(side="right", padx=(0, 6))
        tf, tree = T.make_tree(b2, ("field", "prev", "new", "pick"),
                               ("字段", "前期数据", "本次提交", "合并时采用"),
                               widths=(150, 320, 320, 100), height=11, selectmode="browse")
        tf.pack(fill="both", expand=True)
        self.tree = tree
        tree.bind("<Double-1>", self._on_double_click)
        tree.bind("<Return>", lambda e: self._toggle_selected())
        self.note = tk.Label(b2, text="", bg=panel, fg=T.COLORS["ink3"], font=T.f(8), anchor="w", justify="left", wraplength=900)
        self.note.pack(fill="x", pady=(6, 0))

        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self
        self._build_rows()

    # ------------------------------------------------------------------ 数据
    def _on_prev_change(self):
        names = [str(self.prev_var.get() or "")]
        idx = 0
        for i, p in enumerate(self.prev_records):
            who = p.get("owner_name") or "主程序录入"
            label = "#%s · %s · %s" % (p.get("id"), T.fmt_time((p.get("created_at") or "").replace("T", " ")) or "-", who)
            if label == names[0]:
                idx = i
                break
        self.prev_index = idx
        self._build_rows()

    def _build_rows(self):
        self.rows = []
        prev_data = {}
        if self.prev_records:
            try:
                prev_data = self.prev_records[self.prev_index].get("data") or {}
            except Exception:
                prev_data = {}
        new_data = self.ctx.get("new_data") or {}
        for f in self.fields:
            if not isinstance(f, dict) or not f.get("id"):
                continue
            fid = str(f.get("id"))
            pv = prev_data.get(fid)
            nv = new_data.get(fid)
            if _empty(pv) and _empty(nv):
                continue
            pick = "new" if not _empty(nv) else "prev"
            self.rows.append({"fid": fid, "field": f, "label": f.get("label") or fid, "prev": pv, "new": nv, "pick": pick})
        if not self.rows:
            for f in self.fields:
                if isinstance(f, dict) and f.get("id"):
                    fid = str(f.get("id"))
                    self.rows.append({"fid": fid, "field": f, "label": f.get("label") or fid,
                                      "prev": prev_data.get(fid), "new": new_data.get(fid), "pick": "prev"})
        self._paint_tree()
        self._paint_meta()

    def _paint_meta(self):
        try:
            if self.prev_records:
                p = self.prev_records[self.prev_index]
                meta = "前期记录 #%s · %s · %s" % (p.get("id"), p.get("owner_name") or "主程序录入",
                                                 (p.get("updated_at") or p.get("created_at") or "").replace("T", " "))
                self.prev_meta.configure(text="当前对比：" + meta)
            else:
                self.prev_meta.configure(text="无前期记录：可「删除本次提交」或「采用本次提交入库」")
            notes = []
            if self.ctx.get("snapshot_fallback"):
                notes.append("缺少该版本表单快照，合并将按最新可用字段结构校验")
            notes.append("共 %d 个有内容字段；合并时点击/双击可切换采用前期数据或本次提交，确认合并后只保留前期记录（已更新）并删除本次待确认记录" % len(self.rows))
            self.note.configure(text="；".join(notes))
        except Exception:
            pass

    def _paint_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=(r["label"], _fmt_val(r["field"], r["prev"]),
                                                           _fmt_val(r["field"], r["new"]),
                                                           "本次提交" if r["pick"] == "new" else "前期数据"))

    def toggle_row(self, idx, force=None):
        if idx < 0 or idx >= len(self.rows):
            return False
        r = self.rows[idx]
        if force in ("prev", "new"):
            r["pick"] = force
        else:
            r["pick"] = "prev" if r["pick"] == "new" else "new"
        try:
            self.tree.item(str(idx), values=(r["label"], _fmt_val(r["field"], r["prev"]), _fmt_val(r["field"], r["new"]),
                                             "本次提交" if r["pick"] == "new" else "前期数据"))
        except Exception:
            pass
        return True

    def set_all(self, pick):
        for i in range(len(self.rows)):
            self.toggle_row(i, force=pick)

    def _on_double_click(self, event):
        try:
            iid = self.tree.identify_row(event.y)
            if iid not in (None, ""):
                self.toggle_row(int(iid))
        except Exception:
            pass

    def _toggle_selected(self):
        try:
            sel = self.tree.selection()
            if sel:
                self.toggle_row(int(sel[0]))
        except Exception:
            pass

    # ------------------------------------------------------------------ 操作
    def _choices(self):
        return {r["fid"]: r["pick"] for r in self.rows}

    def _current_prev_id(self):
        if not self.prev_records:
            return None
        try:
            return int(self.prev_records[self.prev_index].get("id"))
        except Exception:
            return None

    def _finish(self, res, msg):
        self.result = res
        T.toast(self.app.root, msg, "success")
        self.close()
        if self.on_done is not None:
            try:
                self.on_done(res)
            except Exception:
                pass

    def do_merge(self, confirm=True):
        if self.closed:
            return None
        prev_id = self._current_prev_id()
        if prev_id is None:
            msg = "未找到可合并的前期记录"
            if not T.SILENT:
                T.show_warning(self.win, "无法合并", msg)
            return None
        if confirm and not T.ask_confirm(self.app.root, "合并为一条记录",
                                         "确定把本次提交与前期记录 #%s 合并为一条吗？\n\n合并后：前期记录 #%s 内容按所选字段更新，本次待确认记录将被删除，只保留一条记录。" % (prev_id, prev_id)):
            return None
        try:
            res = fill_store.resolve_quota_conflict(self.record_uid, "merge", existing_record_id=prev_id, choices=self._choices())
        except ValueError as e:
            if not T.SILENT:
                T.show_warning(self.win, "合并失败", str(e))
            return None
        self._finish(res, "已合并为一条：前期记录 #%s 已更新" % res.get("record_id"))
        return res

    def do_delete_new(self, confirm=True):
        if self.closed:
            return None
        if confirm and not T.ask_confirm(self.app.root, "删除本次提交",
                                         "确定删除本次提交吗？\n\n将彻底删除本次待确认记录及未被引用的附件，保留前期数据不变；队员端下次同步会看到该记录已删除。", danger=True):
            return None
        try:
            res = fill_store.resolve_quota_conflict(self.record_uid, "delete_new")
        except ValueError as e:
            if not T.SILENT:
                T.show_warning(self.win, "删除失败", str(e))
            return None
        self._finish(res, "已删除本次提交，保留前期数据")
        return res

    def do_replace_prev(self, confirm=True):
        if self.closed:
            return None
        prev_id = self._current_prev_id()
        if prev_id is not None:
            if confirm and not T.ask_confirm(self.app.root, "删除前期记录并采用本次提交",
                                             "确定删除前期记录 #%s 并采用本次提交吗？\n\n前期记录会移入回收站（可在回收站恢复）；本次提交转为正式记录入库。" % prev_id, danger=True):
                return None
        try:
            res = fill_store.resolve_quota_conflict(self.record_uid, "replace_prev", existing_record_id=prev_id)
        except ValueError as e:
            if not T.SILENT:
                T.show_warning(self.win, "处理失败", str(e))
            return None
        self._finish(res, "已采用本次提交（记录 #%s）" % res.get("record_id"))
        return res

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
