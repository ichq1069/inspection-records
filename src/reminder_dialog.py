# -*- coding: utf-8 -*-
"""到期提醒对话框：列出已逾期与即将到期的记录。"""
import tkinter as tk

import db
import tkutil as T


def status_text(item):
    if item.get("status") == "overdue":
        return "已逾期 %d 天" % item.get("over", 0)
    if int(item.get("left", 0)) == 0:
        return "今天到期"
    return "剩 %d 天" % int(item.get("left", 0))


class ReminderDialog:
    def __init__(self, app, items=None, on_close=None):
        self.app = app
        self.items = list(items) if items is not None else db.get_due_reminders()
        self.on_close = on_close
        self.days = db.get_remind_days()
        self.closed = False
        self.tree = None
        win = T.make_dialog(app.root, "到期提醒", 780, 520)
        win.minsize(620, 380)
        self.win = win
        bg = T.COLORS["bg"]
        panel = T.COLORS["panel"]
        head = tk.Frame(win, bg=panel)
        head.pack(fill="x")
        hp = tk.Frame(head, bg=panel)
        hp.pack(fill="x", padx=20, pady=(12, 10))
        tk.Label(hp, text="到期提醒", bg=panel, fg=T.COLORS["ink"], font=T.f(13, True)).pack(anchor="w")
        over = len([x for x in self.items if x.get("status") == "overdue"])
        due = len(self.items) - over
        if self.items:
            sub = "共 %d 条记录需要注意：已逾期 %d 条，未来 %d 天内到期 %d 条。" % (len(self.items), over, self.days, due)
        else:
            sub = "近期没有已逾期或即将到期的记录（提前 %d 天提醒）。" % self.days
        tk.Label(hp, text=sub, bg=panel, fg=T.COLORS["ink3"], font=T.f(9)).pack(anchor="w", pady=(3, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")

        foot = tk.Frame(win, bg=panel)
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=panel)
        fp.pack(fill="x", padx=20, pady=12)
        T.button(fp, "刷新", self.reload, small=True).pack(side="left")
        T.button(fp, "查看所属表单", self.open_records, kind="primary").pack(side="right")
        T.button(fp, "知道了", self.close).pack(side="right", padx=(0, 8))

        body = tk.Frame(win, bg=bg)
        body.pack(fill="both", expand=True, padx=18, pady=12)
        self.body = body
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")

        self._render()
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())
        if not T.SILENT:
            try:
                win.grab_set()
                win.focus_set()
            except Exception:
                pass
        app.last_dialog = self

    def _render(self):
        for w in self.body.winfo_children():
            w.destroy()
        self.tree = None
        if not self.items:
            box = tk.Frame(self.body, bg=T.COLORS["panel"], highlightbackground=T.COLORS["line"], highlightthickness=1)
            box.pack(fill="both", expand=True)
            tk.Label(box, text="暂无到期提醒", bg=T.COLORS["panel"], fg=T.COLORS["ink2"], font=T.f(11, True)).pack(pady=(46, 4))
            tk.Label(box, text="提示：在「表单设计」中把某个日期字段设为「到期提醒字段」后，该字段临近到期的记录会显示在这里。",
                     bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9), justify="center", wraplength=430).pack(padx=20)
            return
        frame, tree = T.make_tree(self.body, ("status", "tpl", "summary", "date", "field"),
                                  ("状态", "所属表单", "记录摘要", "到期日期", "期限字段"),
                                  widths=(104, 130, 250, 100, 100), height=10, selectmode="browse")
        frame.pack(fill="both", expand=True)
        self.tree = tree
        for it in self.items:
            iid = "%d|%s" % (it["id"], it["field_id"])
            st = status_text(it)
            tree.insert("", "end", iid=iid, values=(st, it["template_name"], T.truncate(it.get("summary") or "（空记录）", 40),
                                                     it.get("date", ""), it.get("field_label", "")))
            if it.get("status") == "overdue":
                tree.item(iid, tags=("overdue",))
        try:
            tree.tag_configure("overdue", foreground=T.COLORS["danger"])
        except Exception:
            pass
        tree.bind("<Double-1>", lambda e: self.open_records())

    def reload(self):
        self.items = db.get_due_reminders()
        self.days = db.get_remind_days()
        self._render()

    def open_records(self):
        if not self.items:
            return None
        sel = []
        try:
            sel = list(self.tree.selection()) if self.tree is not None else []
        except Exception:
            sel = []
        item = None
        if sel:
            try:
                rid = int(sel[0].split("|")[0])
                item = next((x for x in self.items if x["id"] == rid), None)
            except Exception:
                item = None
        item = item or self.items[0]
        self.close()
        self.app.show_page("records", template_id=item["template_id"], _force=True)
        return item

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
        if self.on_close:
            try:
                self.on_close()
            except Exception:
                pass
