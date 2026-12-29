# -*- coding: utf-8 -*-
"""Tkinter 界面公共工具：配色、字体、控件、弹窗、提示、日历。"""
import calendar
import datetime
import os
import random
import re
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, font as tkfont, messagebox, filedialog

COLORS = {
    "bg": "#eef1f6", "panel": "#ffffff", "panel2": "#f6f8fb",
    "ink": "#16233a", "ink2": "#3a4a63", "ink3": "#68788f", "ink4": "#9aa6b8",
    "line": "#e2e8f1", "line2": "#eef2f7", "field": "#f3f5fa", "field_focus": "#ffffff",
    "primary": "#1f4e91", "primary_dark": "#163c73", "primary_soft": "#e9f0fa", "primary_line": "#bdd2ec",
    "success": "#17785a", "success_soft": "#e4f4ec", "warn": "#a8650b", "warn_soft": "#fbf1df",
    "danger": "#c43d32", "danger_dark": "#a43026", "danger_soft": "#faeae8", "danger_line": "#ecc6c1",
    "seal": "#b5372b", "seal_soft": "#f9e7e3",
    "sidebar": "#101f38", "sidebar_hover": "#182c4d", "sidebar_ink": "#c2d0e4",
    "sidebar_muted": "#7d90b0", "sidebar_active": "#1d3a66", "gold": "#d9a24a",
}

_FAMILY = "Microsoft YaHei"
_MONO = "Consolas"
_TOASTS = []


def f(size=10, bold=False):
    return (_FAMILY, size, "bold") if bold else (_FAMILY, size)


def mono(size=9, bold=False):
    """等宽数字字体（记录ID、时间、快捷键等数据感内容）。"""
    return (_MONO, size, "bold") if bold else (_MONO, size)


def pick_family(root):
    global _FAMILY, _MONO
    try:
        fams = set(tkfont.families(root))
    except Exception:
        fams = set()
    for name in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑", "SimHei", "SimSun",
                 "Noto Sans CJK SC", "Noto Sans CJK TC", "Source Han Sans CN", "WenQuanYi Micro Hei",
                 "WenQuanYi Zen Hei", "Droid Sans Fallback", "AR PL UMing CN", "DejaVu Sans"):
        if name in fams:
            _FAMILY = name
            break
    for name in ("Consolas", "DejaVu Sans Mono", "Noto Sans Mono CJK SC", "Liberation Mono", "WenQuanYi Micro Hei Mono"):
        if name in fams:
            _MONO = name
            break


def open_external_path(path):
    """用系统默认程序打开文件或文件夹（Windows: startfile；Linux/UOS: xdg-open / gio）。"""
    p = str(path or "")
    if not p:
        return False
    try:
        if sys.platform.startswith("win") and hasattr(os, "startfile"):
            os.startfile(p)
            return True
    except Exception:
        pass
    if sys.platform.startswith("win"):
        return False
    exe = shutil.which("xdg-open") or shutil.which("gio") or shutil.which("gvfs-open")
    if not exe:
        return False
    try:
        cmd = [exe, "open", p] if os.path.basename(exe) == "gio" else [exe, p]
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        return True
    except Exception:
        return False


def setup_theme(root):
    pick_family(root)
    root.option_add("*Font", f(10))
    root.option_add("*TCombobox*Listbox.font", f(10))
    root.option_add("*TCombobox*Listbox.background", "#ffffff")
    root.option_add("*TCombobox*Listbox.foreground", COLORS["ink"])
    root.option_add("*TCombobox*Listbox.selectBackground", COLORS["primary_soft"])
    root.option_add("*TCombobox*Listbox.selectForeground", COLORS["ink"])
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", background=COLORS["bg"], foreground=COLORS["ink"], font=f(10))
    try:
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    except Exception:
        pass
    style.configure("Treeview", background="#ffffff", fieldbackground="#ffffff", foreground=COLORS["ink"],
                    rowheight=33, font=f(10), borderwidth=0, relief="flat")
    style.map("Treeview", background=[("selected", "#dce8f8")], foreground=[("selected", COLORS["ink"])])
    style.configure("Treeview.Heading", background="#f4f7fb", foreground=COLORS["ink3"], font=f(9, True),
                    relief="flat", padding=(11, 8), borderwidth=0, lightcolor="#f4f7fb", darkcolor="#f4f7fb")
    style.map("Treeview.Heading", background=[("active", "#eaf0f8")])
    style.configure("TCombobox", fieldbackground=COLORS["field"], background=COLORS["field"], foreground=COLORS["ink"],
                    arrowcolor=COLORS["ink3"], padding=(10, 5), bordercolor=COLORS["field"],
                    lightcolor=COLORS["field"], darkcolor=COLORS["field"], borderwidth=0, relief="flat")
    style.map("TCombobox",
              fieldbackground=[("readonly", COLORS["field"]), ("disabled", "#eef1f6")],
              background=[("readonly", COLORS["field"]), ("disabled", "#eef1f6")],
              foreground=[("readonly", COLORS["ink"]), ("disabled", COLORS["ink4"])],
              bordercolor=[("readonly", COLORS["field"]), ("focus", COLORS["primary_line"])],
              selectbackground=[("readonly", COLORS["field"])],
              selectforeground=[("readonly", COLORS["ink"])])
    # 细滚动条（去掉箭头、柔和配色）
    for nm, trough in (("Slim", COLORS["panel"]), ("Page", COLORS["bg"])):
        thumb = "#cbd6e5"
        style.layout("%s.Vertical.TScrollbar" % nm, [
            ("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
                ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.layout("%s.Horizontal.TScrollbar" % nm, [
            ("Horizontal.Scrollbar.trough", {"sticky": "ew", "children": [
                ("Horizontal.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        for orient in ("Vertical", "Horizontal"):
            st = "%s.%s.TScrollbar" % (nm, orient)
            style.configure(st, background=thumb, troughcolor=trough, bordercolor=trough, lightcolor=thumb,
                            darkcolor=thumb, relief="flat", borderwidth=0, gripcount=0, arrowsize=0, sliderlength=44)
            style.map(st, background=[("active", "#afc0d8"), ("pressed", "#9cb0cb")])


# ---------------------------------------------------------------------------
# 基础控件
# ---------------------------------------------------------------------------

_BTN_STYLE = {
    "default": ("#eef2f8", COLORS["ink2"], "#e2e9f3", "#eef2f8"),
    "primary": (COLORS["primary"], "#ffffff", COLORS["primary_dark"], COLORS["primary"]),
    "seal": (COLORS["seal"], "#ffffff", "#9c2f25", COLORS["seal"]),
    "danger": (COLORS["danger"], "#ffffff", COLORS["danger_dark"], COLORS["danger"]),
    "danger_ghost": (COLORS["danger_soft"], COLORS["danger"], "#f6dfdc", COLORS["danger_soft"]),
    "ghost": (COLORS["panel"], COLORS["ink3"], "#eef2f8", COLORS["panel"]),
}


def button(parent, text, command=None, kind="default", small=False, **kw):
    bg, fg, hover, border = _BTN_STYLE.get(kind, _BTN_STYLE["default"])
    opts = dict(text=text, command=command, bg=bg, fg=fg, activebackground=hover, activeforeground=fg,
                disabledforeground="#9aa7ba", relief="flat", bd=0, highlightthickness=0,
                font=f(9) if small else f(10), cursor="hand2",
                padx=10 if small else 16, pady=4 if small else 6)
    opts.update(kw)
    b = tk.Button(parent, **opts)

    def on_enter(e):
        if str(b["state"]) != "disabled":
            b.configure(bg=hover)

    def on_leave(e):
        if str(b["state"]) != "disabled":
            b.configure(bg=bg)

    b.bind("<Enter>", on_enter, add="+")
    b.bind("<Leave>", on_leave, add="+")
    return b


def set_enabled(btn, enabled):
    try:
        btn.configure(state="normal" if enabled else "disabled")
    except Exception:
        pass


def entry(parent, textvariable=None, width=None, **kw):
    opts = dict(relief="flat", bd=0, highlightthickness=1, highlightbackground=COLORS["field"],
                highlightcolor=COLORS["primary_line"], bg=COLORS["field"], fg=COLORS["ink"],
                insertbackground=COLORS["ink"], disabledbackground="#eef1f6",
                selectbackground=COLORS["primary_soft"], selectforeground=COLORS["ink"], font=f(10))
    if textvariable is not None:
        opts["textvariable"] = textvariable
    if width is not None:
        opts["width"] = width
    opts.update(kw)
    return tk.Entry(parent, **opts)


def text_area(parent, height=4, **kw):
    opts = dict(height=height, relief="flat", bd=0, highlightthickness=1, highlightbackground=COLORS["field"],
                highlightcolor=COLORS["primary_line"], bg=COLORS["field"], fg=COLORS["ink"],
                insertbackground=COLORS["ink"], selectbackground=COLORS["primary_soft"], selectforeground=COLORS["ink"],
                font=f(10), wrap="word", padx=9, pady=7, undo=True)
    opts.update(kw)
    return tk.Text(parent, **opts)


def combo(parent, values=None, width=18, state="readonly", textvariable=None, **kw):
    opts = dict(values=values or [], width=width, state=state, font=f(10))
    if textvariable is not None:
        opts["textvariable"] = textvariable
    opts.update(kw)
    return ttk.Combobox(parent, **opts)


def card(parent, **kw):
    return tk.Frame(parent, bg=COLORS["panel"], highlightbackground=COLORS["line"], highlightthickness=1, bd=0, **kw)


def label(parent, text="", size=10, bold=False, fg=None, bg=None, **kw):
    return tk.Label(parent, text=text, font=f(size, bold), fg=fg or COLORS["ink"], bg=bg or COLORS["bg"], **kw)


def hover_highlight(card, normal=None, hover=None):
    """给卡片及其子控件绑定悬停描边高亮（移动经过卡片时不闪烁）。"""
    normal = normal or COLORS["line"]
    hover = hover or COLORS["primary_line"]

    def enter(e=None):
        try:
            card.configure(highlightbackground=hover)
        except Exception:
            pass

    def leave(e=None):
        try:
            x, y = card.winfo_pointerxy()
            w = card.winfo_containing(x, y)
            cur = w
            while cur is not None:
                if cur is card:
                    return
                cur = getattr(cur, "master", None)
        except Exception:
            pass
        try:
            card.configure(highlightbackground=normal)
        except Exception:
            pass

    def rec(w):
        try:
            w.bind("<Enter>", enter, add="+")
            w.bind("<Leave>", leave, add="+")
        except Exception:
            pass
        for c in w.winfo_children():
            rec(c)

    rec(card)


def make_tree(parent, columns, headings, widths=None, anchors=None, height=10, selectmode="extended", stretch=True):
    frame = tk.Frame(parent, bg=COLORS["panel"], highlightbackground=COLORS["line2"], highlightthickness=1, bd=0)
    tree = ttk.Treeview(frame, columns=columns, show="headings", height=height, selectmode=selectmode)
    ysb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview, style="Slim.Vertical.TScrollbar")
    xsb = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview, style="Slim.Horizontal.TScrollbar")
    tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    ysb.grid(row=0, column=1, sticky="ns")
    xsb.grid(row=1, column=0, sticky="ew")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    for i, c in enumerate(columns):
        tree.heading(c, text=headings[i], anchor="w")
        tree.column(c, width=(widths[i] if widths else 130), minwidth=56,
                    anchor=(anchors[i] if anchors else "w"), stretch=stretch)

    def _sync_xbar(event=None):
        try:
            _st, en = tree.xview()
            if en < 0.999:
                xsb.grid(row=1, column=0, sticky="ew")
            else:
                xsb.grid_remove()
        except Exception:
            pass

    def _on_tree_conf(e=None):
        try:
            tree.after_idle(_sync_xbar)
        except Exception:
            pass

    tree.bind("<Configure>", _on_tree_conf, add="+")
    try:
        tree.after(60, _sync_xbar)
    except Exception:
        pass
    return frame, tree


def center_window(win, width, height, parent=None):
    win.update_idletasks()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    width = min(width, max(400, sw - 40))
    height = min(height, max(300, sh - 80))
    if parent is not None:
        try:
            top = parent.winfo_toplevel()
            if top.winfo_viewable():
                px, py = top.winfo_rootx(), top.winfo_rooty()
                pw, ph = top.winfo_width(), top.winfo_height()
                x = px + (pw - width) // 2
                y = py + (ph - height) // 2
                x = max(4, min(x, sw - width - 8))
                y = max(4, min(y, sh - height - 48))
                win.geometry("%dx%d+%d+%d" % (width, height, x, y))
                return
        except Exception:
            pass
    win.geometry("%dx%d+%d+%d" % (width, height, max(0, (sw - width) // 2), max(0, (sh - height - 40) // 2)))


def make_dialog(parent, title, width, height, resizable=True):
    win = tk.Toplevel(parent)
    win.title(title)
    win.configure(bg=COLORS["bg"])
    # 仅当父窗口可见时才设为 transient：主窗口隐藏到托盘后（快速录入）对话框仍需正常显示
    try:
        top = parent.winfo_toplevel()
        if top.winfo_viewable():
            win.transient(top)
    except Exception:
        pass
    center_window(win, width, height, parent)
    win.resizable(resizable, resizable)
    if SILENT:
        try:
            win.withdraw()
        except Exception:
            pass
    return win


# ---------------------------------------------------------------------------
# 值展示
# ---------------------------------------------------------------------------

def plain_value(field, raw):
    if raw is None:
        return ""
    if isinstance(field, dict) and field.get("type") in ("image", "file", "unit"):
        try:
            import db
            if field.get("type") == "unit":
                return db.format_unit_value(raw, multiline=True, field=field)
            return db.attachment_display(field, raw)
        except Exception:
            pass
    if isinstance(raw, list):
        return "、".join(str(x) for x in raw)
    return str(raw)


def truncate(s, n=34):
    s = str(s).replace("\r", " ").replace("\n", " ")
    if len(s) <= n:
        return s
    return s[:max(1, n - 1)] + "…"


def fmt_time(s):
    if not s:
        return ""
    s = str(s)
    return s[:16] if len(s) >= 16 else s


def gen_id():
    return "f_" + "".join(random.choice("abcdef0123456789") for _ in range(10))


def type_label(t):
    import field_types
    return field_types.type_label(t)


# ---------------------------------------------------------------------------
# 可滚动容器 + 全局滚轮分发
# ---------------------------------------------------------------------------

class Scrollable(tk.Frame):
    def __init__(self, parent, bg=None, **kw):
        bg = bg or COLORS["bg"]
        tk.Frame.__init__(self, parent, bg=bg, **kw)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0, yscrollincrement=20)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Page.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        try:
            self.canvas.bindtags((str(self.canvas), "all"))
        except Exception:
            pass

    def _on_inner(self, e=None):
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
            self._update_bar()
        except Exception:
            pass

    def _on_canvas(self, e):
        try:
            self.canvas.itemconfigure(self._win, width=e.width)
            self._update_bar()
        except Exception:
            pass

    def _update_bar(self):
        try:
            need = self.inner.winfo_reqheight() > self.canvas.winfo_height() + 2
            if need:
                self.vbar.pack(side="right", fill="y")
            else:
                self.vbar.pack_forget()
        except Exception:
            pass

    def scroll(self, delta):
        """按像素步进平滑滚动（每格滚轮约 60 像素，支持触控板小步长）。"""
        try:
            if self.inner.winfo_reqheight() <= self.canvas.winfo_height() + 2:
                return
            try:
                d = float(delta)
            except Exception:
                d = 0.0
            if d == 0:
                return
            units = -d / 40.0
            if units > -1.0 and units < 1.0:
                units = -1.0 if d > 0 else 1.0
            self.canvas.yview_scroll(int(round(units)), "units")
        except Exception:
            pass


def _inner_can_scroll(widget, delta):
    """内部可滚动控件（Text / Listbox / Treeview）当前方向是否还有可滚动内容。"""
    try:
        if isinstance(widget, tk.Text):
            first, last = widget.yview()
        elif isinstance(widget, tk.Listbox):
            first, last = widget.yview()
        elif isinstance(widget, ttk.Treeview):
            first, last = widget.yview()
        else:
            return False
    except Exception:
        return False
    if delta > 0:
        return first > 0.0001
    if delta < 0:
        return last < 0.9999
    return False


def wheel_delta(event):
    """取滚轮方向增量：Windows/macOS 用 delta（上正下负），Linux/UOS X11 用 Button-4（上）/Button-5（下）。"""
    num = getattr(event, "num", None)
    if num in (4, 5):
        return 120.0 if num == 4 else -120.0
    try:
        delta = float(getattr(event, "delta", 0) or 0)
    except Exception:
        delta = 0.0
    if delta != 0 and abs(delta) < 2.0:
        delta = 120.0 if delta > 0 else -120.0
    return delta


def on_mousewheel(event):
    """全局滚轮分发：优先滚动指针下方可滚动的控件，否则滚动外层 Scrollable。"""
    try:
        w = event.widget.winfo_containing(event.x_root, event.y_root)
        if w is None:
            w = event.widget
    except Exception:
        return
    delta = wheel_delta(event)
    if delta == 0:
        return
    cur = w
    while cur is not None:
        if isinstance(cur, (tk.Text, tk.Listbox, ttk.Treeview)):
            if _inner_can_scroll(cur, delta):
                try:
                    if isinstance(cur, tk.Text):
                        step = int(round(-delta / 120.0 * 3))
                        if step == 0:
                            step = -1 if delta > 0 else 1
                        cur.yview_scroll(step, "units")
                    else:
                        cur.yview_scroll(-1 if delta > 0 else 1, "units")
                except Exception:
                    pass
                return "break"
            # 内部已经滚到边界或内容不足以滚动：继续向外层 Scrollable 传递
        if isinstance(cur, Scrollable):
            cur.scroll(delta)
            return "break"
        cur = getattr(cur, "master", None)


def ensure_wheel_binding(widget):
    """确保当前 Tk 解释器已绑定全局鼠标滚轮事件（幂等，可用于主窗口和独立对话框）。"""
    try:
        root = widget._root()
    except Exception:
        root = widget
    try:
        if getattr(root, "_wheel_bound", False):
            return
        root._wheel_bound = True
        root.bind_all("<MouseWheel>", on_mousewheel, add="+")
        # Linux / UOS X11 的滚轮是 Button-4 / Button-5，必须单独绑定才能滚动
        root.bind_all("<Button-4>", on_mousewheel, add="+")
        root.bind_all("<Button-5>", on_mousewheel, add="+")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 轻提示与对话框封装（测试时可替换）
# ---------------------------------------------------------------------------

def _top(widget):
    try:
        return widget.winfo_toplevel()
    except Exception:
        return widget


SILENT = False


def toast(parent, message, kind="info", duration=2600):
    if SILENT:
        return
    try:
        root = parent.winfo_toplevel()
        bg = {"info": "#16274a", "success": "#0e7c5a", "error": "#b92c2c"}.get(kind, "#16274a")
        mark = {"success": "✓ ", "error": "！ ", "info": "i  "}.get(kind, "")
        alive = []
        for t in list(_TOASTS):
            try:
                if t.winfo_exists():
                    alive.append(t)
            except Exception:
                pass
        _TOASTS[:] = alive
        tw = tk.Toplevel(root)
        tw.overrideredirect(True)
        tw.configure(bg=bg)
        tk.Label(tw, text=mark + message, bg=bg, fg="#ffffff", font=f(10), padx=16, pady=8).pack()
        tw.update_idletasks()
        w = tw.winfo_reqwidth()
        rx = root.winfo_rootx() + max(0, (root.winfo_width() - w) // 2)
        ry = root.winfo_rooty() + 16 + 42 * len(alive)
        try:
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            rx = max(0, min(rx, sw - w - 8))
            ry = max(0, min(ry, sh - 80))
        except Exception:
            pass
        tw.geometry("+%d+%d" % (rx, ry))
        try:
            tw.lift()
        except Exception:
            pass
        _TOASTS.append(tw)

        def _close():
            try:
                if tw in _TOASTS:
                    _TOASTS.remove(tw)
                tw.destroy()
            except Exception:
                pass

        tw.after(duration, _close)
    except Exception:
        pass


def dismiss_toasts():
    for t in list(_TOASTS):
        try:
            t.destroy()
        except Exception:
            pass
    _TOASTS[:] = []


def ask_confirm(parent, title, message, danger=False):
    return bool(messagebox.askokcancel(title, message, parent=_top(parent), icon="warning" if danger else "question"))


def ask_ok(parent, title, message):
    try:
        messagebox.showinfo(title, message, parent=_top(parent))
    except Exception:
        pass


def show_warning(parent, title, message):
    try:
        messagebox.showwarning(title, message, parent=_top(parent))
    except Exception:
        pass


def show_error(parent, title, message):
    try:
        messagebox.showerror(title, message, parent=_top(parent))
    except Exception:
        pass


def ask_save_path(parent, title, initialfile, ext):
    fts = {"xlsx": [("Excel 工作簿", "*.xlsx")], "csv": [("CSV 文件（逗号分隔）", "*.csv")],
           "json": [("JSON 备份文件", "*.json")]}.get(ext, [("所有文件", "*.*")])
    try:
        path = filedialog.asksaveasfilename(parent=_top(parent), title=title, initialfile=initialfile,
                                            defaultextension="." + ext, filetypes=fts)
    except Exception:
        path = ""
    return path or ""


def ask_open_path(parent, title, exts):
    fts = []
    if "sheets" in exts:
        fts.append(("Excel / CSV 表格文件", "*.xlsx *.xlsm *.xls *.csv *.txt"))
    if "xlsx" in exts:
        fts.append(("Excel / CSV 文件", "*.xlsx *.xlsm *.csv *.txt"))
    if "json_data" in exts:
        fts.append(("JSON / 文本 / Word 文件", "*.json *.txt *.docx"))
    if "json" in exts:
        fts.append(("JSON 备份文件", "*.json"))
    fts.append(("所有文件", "*.*"))
    try:
        path = filedialog.askopenfilename(parent=_top(parent), title=title, filetypes=fts)
    except Exception:
        path = ""
    return path or ""


# ---------------------------------------------------------------------------
# 日期：可手动输入（自动规范）也可点日历选择
# ---------------------------------------------------------------------------

def normalize_date_text(s):
    """把常见日期写法规范为 YYYY-MM-DD；无法识别时原样返回。"""
    raw = str(s if s is not None else "").strip()
    if not raw:
        return ""
    m = re.match(r"^(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?(?:[ T].*)?$", raw)
    if not m:
        m = re.match(r"^(\d{4})(\d{2})(\d{2})$", raw)
    if not m:
        return raw
    try:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        datetime.date(y, mo, d)
        return "%04d-%02d-%02d" % (y, mo, d)
    except Exception:
        return raw


def open_calendar(parent, entry_widget):
    win = tk.Toplevel(parent)
    win.title("选择日期")
    win.configure(bg=COLORS["panel"])
    try:
        win.transient(_top(parent))
    except Exception:
        pass
    win.resizable(False, False)
    today = datetime.date.today()
    cur = {"y": today.year, "m": today.month}
    selected = None
    try:
        s = normalize_date_text(entry_widget.get() or "")
        d = datetime.datetime.strptime(s, "%Y-%m-%d").date()
        cur["y"], cur["m"] = d.year, d.month
        selected = d
    except Exception:
        pass

    head = tk.Frame(win, bg=COLORS["panel"])
    head.pack(fill="x", padx=10, pady=(10, 4))
    body = tk.Frame(win, bg=COLORS["panel"])
    body.pack(padx=10, pady=4)
    foot = tk.Frame(win, bg=COLORS["panel"])
    foot.pack(fill="x", padx=10, pady=(4, 10))

    def pick(dval):
        try:
            entry_widget.delete(0, "end")
            entry_widget.insert(0, dval.strftime("%Y-%m-%d"))
        except Exception:
            pass
        win.destroy()

    lbl = tk.Label(head, text="", bg=COLORS["panel"], fg=COLORS["ink"], font=f(10, True))
    hint = tk.Label(win, text="提示：可直接在分段输入框填写 4 位年份、2 位月份、2 位日期，也可点日历选择", bg=COLORS["panel"], fg=COLORS["ink4"], font=f(8))

    def render():
        for w in body.winfo_children():
            w.destroy()
        lbl.configure(text="%d 年 %d 月" % (cur["y"], cur["m"]))
        for i, wd in enumerate(["一", "二", "三", "四", "五", "六", "日"]):
            tk.Label(body, text=wd, width=4, bg=COLORS["panel"], fg=COLORS["ink3"], font=f(9)).grid(row=0, column=i, pady=(0, 3))
        weeks = calendar.Calendar(firstweekday=0).monthdayscalendar(cur["y"], cur["m"])
        for ri, week in enumerate(weeks, start=1):
            for ci, day in enumerate(week):
                if day == 0:
                    tk.Label(body, text="", width=4, bg=COLORS["panel"]).grid(row=ri, column=ci, padx=1, pady=1)
                else:
                    d = datetime.date(cur["y"], cur["m"], day)
                    is_today = (d == today)
                    is_sel = (selected is not None and d == selected)
                    if is_today:
                        bgc, fgc = COLORS["primary"], "#ffffff"
                    elif is_sel:
                        bgc, fgc = COLORS["primary_soft"], COLORS["primary"]
                    else:
                        bgc, fgc = COLORS["panel"], COLORS["ink"]
                    b = tk.Button(body, text=str(day), width=3, relief="flat", bd=0, font=f(9, is_today or is_sel),
                                  cursor="hand2", padx=2, pady=2, bg=bgc, fg=fgc,
                                  activebackground=COLORS["primary_soft"], activeforeground=COLORS["primary"],
                                  command=lambda dd=d: pick(dd))
                    b.grid(row=ri, column=ci, padx=1, pady=1)

    def shift_month(delta):
        cur["m"] += delta
        while cur["m"] < 1:
            cur["m"] += 12
            cur["y"] -= 1
        while cur["m"] > 12:
            cur["m"] -= 12
            cur["y"] += 1
        render()

    def shift_year(delta):
        cur["y"] += delta
        render()

    button(head, "«", lambda: shift_year(-1), small=True, padx=4).pack(side="left")
    button(head, "‹", lambda: shift_month(-1), small=True, padx=4).pack(side="left", padx=(3, 0))
    button(head, "›", lambda: shift_month(1), small=True, padx=4).pack(side="right")
    button(head, "»", lambda: shift_year(1), small=True, padx=4).pack(side="right", padx=(0, 3))
    lbl.pack(side="left", expand=True)
    button(foot, "今天", lambda: pick(today), small=True).pack(side="left")
    button(foot, "关闭", win.destroy, kind="ghost", small=True).pack(side="right")
    button(foot, "清空", lambda: (entry_widget.delete(0, "end"), win.destroy()), small=True).pack(side="right", padx=(0, 6))
    hint.pack(fill="x", padx=10, pady=(0, 8))
    render()
    win.update_idletasks()
    try:
        x = entry_widget.winfo_rootx()
        y = entry_widget.winfo_rooty() + entry_widget.winfo_height() + 2
        ww, hh = win.winfo_reqwidth(), win.winfo_reqheight()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        x = max(0, min(x, sw - ww - 10))
        if y + hh > sh - 40:
            y = max(0, entry_widget.winfo_rooty() - hh - 2)
        win.geometry("+%d+%d" % (x, y))
        win.bind("<Escape>", lambda e: win.destroy())
        win.grab_set()
        win.focus_set()
    except Exception:
        pass


class DateMaskInput(tk.Frame):
    """分段日期输入掩码：年(4位) - 月(2位) - 日(2位)，自动跳段并同步到 StringVar。

    支持：直接键入数字自动前进、退格回退上一段、左右方向键切段、粘贴完整日期、
    离开/回车自动补齐 01–09 月日并规范为 YYYY-MM-DD（外部写入变量也会拆分显示）。
    同时保留 get()/delete()/insert() 方法，可供日历弹窗直接设置日期。
    """

    def __init__(self, parent, textvariable, bg=None):
        tk.Frame.__init__(self, parent, bg=bg or COLORS["panel"])
        self.bg = bg or COLORS["panel"]
        self.var = textvariable
        self._loading = False
        self._internal = False
        self._vars = [tk.StringVar(), tk.StringVar(), tk.StringVar()]
        self._max = (4, 2, 2)
        self._hint_text = ("YYYY", "MM", "DD")
        self.entries = []
        self._hints = []
        self._frames = []
        self._vcmd = (self.register(self._validate), "%P", "%d", "%i", "%S")
        for i in range(3):
            seg = tk.Frame(self, bg=self.bg)
            e = tk.Entry(seg, textvariable=self._vars[i], width=self._max[i], justify="center",
                         font=f(10), relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=COLORS["field"], highlightcolor=COLORS["primary_line"],
                         bg=COLORS["field"], fg=COLORS["ink"], insertbackground=COLORS["ink"],
                         selectbackground=COLORS["primary_soft"], selectforeground=COLORS["ink"],
                         disabledbackground="#eef1f6")
            e.pack(side="left", ipady=5)
            e.configure(validate="key", validatecommand=(self._vcmd[0], "%P", "%d", str(i), "%S"))
            hint = tk.Label(seg, text=self._hint_text[i], bg=COLORS["field"], fg=COLORS["ink4"],
                            font=f(9), cursor="xterm")
            hint.bind("<Button-1>", lambda ev, ent=e: self._focus_entry(ent))
            e.bind("<FocusIn>", lambda ev, idx=i: self._on_focus_in(idx))
            e.bind("<FocusOut>", lambda ev, idx=i: self._on_focus_out(idx))
            e.bind("<KeyRelease>", lambda ev, idx=i: self._on_key_release(ev, idx))
            e.bind("<BackSpace>", lambda ev, idx=i: self._on_backspace(ev, idx))
            e.bind("<Left>", lambda ev, idx=i: self._on_left(ev, idx))
            e.bind("<Right>", lambda ev, idx=i: self._on_right(ev, idx))
            e.bind("<Control-v>", lambda ev, idx=i: self._on_paste(ev, idx))
            e.bind("<Control-V>", lambda ev, idx=i: self._on_paste(ev, idx))
            e.bind("<Return>", self._on_return)
            seg.pack(side="left")
            self._frames.append(seg)
            self.entries.append(e)
            self._hints.append(hint)
            if i < 2:
                tk.Label(self, text="-", bg=self.bg, fg=COLORS["ink3"], font=f(11, True)).pack(side="left", padx=2)
        for i, sv in enumerate(self._vars):
            sv.trace_add("write", lambda *a, idx=i: self._on_seg_write(idx))
        try:
            self.var.trace_add("write", self._on_var_write)
        except Exception:
            pass
        self.entry = self.entries[0]
        self._apply_external(self.var.get())
        self._show_hints()

    # ------------------------------------------------------------ 校验/同步
    def _validate(self, proposed, action, idx, chars=""):
        try:
            idx = int(idx)
        except Exception:
            return True
        if action == "0":
            return True
        if len(proposed) > self._max[idx]:
            return False
        return proposed == "" or proposed.isdigit()

    def _focus_entry(self, ent):
        try:
            ent.focus_set()
            ent.icursor("end")
        except Exception:
            pass

    def _show_hints(self):
        try:
            focused = self.focus_get()
        except Exception:
            focused = None
        for i, hint in enumerate(self._hints):
            try:
                if self._vars[i].get() == "" and focused is not self.entries[i]:
                    hint.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
                    hint.lift()
                else:
                    hint.place_forget()
            except Exception:
                pass

    def _schedule_hints(self):
        try:
            self.after(15, self._show_hints)
        except Exception:
            pass

    def _on_seg_write(self, idx):
        if self._loading:
            return
        try:
            v = self._vars[idx].get()
            if not v.isdigit() and v != "":
                s = "".join(ch for ch in v if ch.isdigit())[:self._max[idx]]
                self._loading = True
                try:
                    self._vars[idx].set(s)
                finally:
                    self._loading = False
        except Exception:
            pass
        self._sync_var_from_segments()

    def _set_var(self, value):
        value = "" if value is None else str(value)
        try:
            if self.var.get() == value:
                return
        except Exception:
            pass
        self._internal = True
        try:
            self.var.set(value)
        except Exception:
            pass
        finally:
            self._internal = False

    def _sync_var_from_segments(self):
        y, m, d = [v.get().strip() for v in self._vars]
        if not (y or m or d):
            combined = ""
        elif y and m and d:
            combined = "%s-%s-%s" % (y, m, d)
        else:
            combined = "-".join(p for p in (y, m, d) if p)
        self._set_var(combined)
        self._schedule_hints()

    def _apply_external(self, value):
        raw = str(value if value is not None else "").strip()
        parts = ["", "", ""]
        canon = ""
        if raw:
            norm = normalize_date_text(raw)
            m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", norm)
            if m:
                parts = [m.group(1), m.group(2).zfill(2), m.group(3).zfill(2)]
                canon = "%s-%s-%s" % tuple(parts)
            else:
                digits = re.sub(r"\D", "", raw)
                if len(digits) == 8:
                    parts = [digits[:4], digits[4:6], digits[6:8]]
        self._loading = True
        try:
            for i in range(3):
                self._vars[i].set(parts[i][:self._max[i]])
        finally:
            self._loading = False
        if canon and self.var.get() != canon:
            self._set_var(canon)
        self._show_hints()

    def _on_var_write(self, *args):
        if self._internal:
            return
        self._apply_external(self.var.get())

    # ------------------------------------------------------------ 焦点/按键
    def _on_focus_in(self, idx):
        try:
            e = self.entries[idx]
            self._show_hints()
            if e.get():
                e.select_range(0, "end")
                e.icursor("end")
        except Exception:
            pass

    def _on_focus_out(self, idx):
        self._pad_segment(idx)
        self.commit()
        self._schedule_hints()

    def _pad_segment(self, idx):
        if idx not in (1, 2):
            return
        v = self._vars[idx].get().strip()
        if len(v) == 1 and v.isdigit():
            self._loading = True
            try:
                self._vars[idx].set("0" + v)
            finally:
                self._loading = False

    def commit(self, event=None):
        """补齐不足 2 位的月/日并规范为 YYYY-MM-DD（完整有效时）。"""
        self._pad_segment(1)
        self._pad_segment(2)
        y, m, d = [v.get().strip() for v in self._vars]
        if len(y) == 4 and len(m) == 2 and len(d) == 2:
            norm = normalize_date_text("%s-%s-%s" % (y, m, d))
            mm = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", norm)
            if mm:
                self._loading = True
                try:
                    self._vars[0].set(mm.group(1))
                    self._vars[1].set(mm.group(2))
                    self._vars[2].set(mm.group(3))
                finally:
                    self._loading = False
                self._set_var(norm)
                return norm
        self._sync_var_from_segments()
        return self.var.get()

    def _on_return(self, event=None):
        self.commit()
        return None

    def _on_key_release(self, event, idx):
        keysym = getattr(event, "keysym", "") if event is not None else ""
        try:
            state = int(getattr(event, "state", 0) or 0)
        except Exception:
            state = 0
        if state & 0x0004:
            return
        if keysym in ("Left", "Right", "Up", "Down", "Return", "Escape", "Tab", "ISO_Left_Tab",
                      "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"):
            return
        try:
            cur = self.entries[idx]
            v = self._vars[idx].get()
            if len(v) >= self._max[idx] and cur.focus_get() is cur and idx < 2:
                nxt = self.entries[idx + 1]
                nxt.focus_set()
                nxt.icursor("end")
        except Exception:
            pass

    def _on_backspace(self, event, idx):
        try:
            cur = self.entries[idx]
            if cur.get() == "" and idx > 0:
                prev = self.entries[idx - 1]
                prev.focus_set()
                pv = prev.get()
                if pv:
                    prev.delete(len(pv) - 1, "end")
                prev.icursor("end")
                return "break"
        except Exception:
            pass
        return None

    def _on_left(self, event, idx):
        try:
            cur = self.entries[idx]
            if idx > 0 and cur.index("insert") == 0:
                prev = self.entries[idx - 1]
                prev.focus_set()
                prev.icursor("end")
                return "break"
        except Exception:
            pass
        return None

    def _on_right(self, event, idx):
        try:
            cur = self.entries[idx]
            if idx < 2 and cur.index("insert") >= len(cur.get()):
                nxt = self.entries[idx + 1]
                nxt.focus_set()
                nxt.icursor(0)
                return "break"
        except Exception:
            pass
        return None

    def _on_paste(self, event, idx):
        try:
            text = self.clipboard_get()
        except Exception:
            return "break"
        self.set(text)
        return "break"

    # ------------------------------------------------------------ 类 Entry 接口
    def get(self):
        y, m, d = [v.get().strip() for v in self._vars]
        if y and m and d:
            return "%s-%s-%s" % (y, m, d)
        return "-".join(p for p in (y, m, d) if p)

    def set(self, value):
        self._apply_external(value)
        y, m, d = [v.get().strip() for v in self._vars]
        if len(y) == 4 and len(m) == 2 and len(d) == 2:
            norm = normalize_date_text("%s-%s-%s" % (y, m, d))
            if re.match(r"^\d{4}-\d{2}-\d{2}$", norm):
                self._set_var(norm)
                return norm
        self._sync_var_from_segments()
        return self.var.get()

    def delete(self, *args):
        self._loading = True
        try:
            for v in self._vars:
                v.set("")
        finally:
            self._loading = False
        self._set_var("")
        self._show_hints()

    def insert(self, index, text):
        return self.set(text)

    def focus_set(self):
        self._focus_entry(self.entries[0])


def date_input(parent, textvariable, bg=None, entry_width=13, width=None):
    """日期输入控件：年(4位)-月(2位)-日(2位) 分段掩码输入，自动跳段，也可点「日历」选择。"""
    fr = DateMaskInput(parent, textvariable, bg=bg or COLORS["panel"])
    b = button(fr, "日历", lambda: open_calendar(fr, fr), small=True)
    b.pack(side="left", padx=(6, 0))
    fr.entry = fr.entries[0]
    return fr, fr


# ---------------------------------------------------------------------------
# 下拉多选（可搜索）
# ---------------------------------------------------------------------------

class MultiSelectPopup(tk.Toplevel):
    def __init__(self, anchor_widget, options, selected, on_apply):
        tk.Toplevel.__init__(self, anchor_widget)
        self.anchor = anchor_widget
        self.on_apply = on_apply
        self.all_options = list(options)
        self.sel = set(selected or [])
        self._pop_w = 300
        self._pop_h = 300
        self.overrideredirect(True)
        self.configure(bg=COLORS["line"])
        inner = tk.Frame(self, bg=COLORS["panel"])
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        top = tk.Frame(inner, bg=COLORS["panel"])
        top.pack(fill="x", padx=8, pady=(8, 4))
        self.search_var = tk.StringVar()
        self.search_entry = entry(top, textvariable=self.search_var)
        self.search_entry.pack(fill="x", ipady=4)
        self.search_entry.bind("<Return>", self._on_enter)
        self.search_var.trace_add("write", lambda *a: self._render_list())
        holder = tk.Frame(inner, bg=COLORS["panel"], height=self._pop_h - 106)
        holder.pack(fill="both", expand=True, padx=6)
        holder.pack_propagate(False)
        self.sc = Scrollable(holder, bg=COLORS["panel"])
        self.sc.pack(fill="both", expand=True)
        self.list_frame = self.sc.inner
        self.vars = {}
        self._render_list()
        foot = tk.Frame(inner, bg=COLORS["panel"])
        foot.pack(fill="x", padx=8, pady=(4, 8))
        button(foot, "全选当前", self._sel_all, small=True).pack(side="left")
        button(foot, "清空", self._clear_all, small=True).pack(side="left", padx=(5, 0))
        button(foot, "完成", self._done, kind="primary", small=True).pack(side="right")
        self.update_idletasks()
        try:
            w = max(self._pop_w, anchor_widget.winfo_width())
            x = anchor_widget.winfo_rootx()
            y = anchor_widget.winfo_rooty() + anchor_widget.winfo_height() + 2
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            x = max(0, min(x, sw - w - 8))
            if y + self._pop_h > sh - 50:
                y = max(8, anchor_widget.winfo_rooty() - self._pop_h - 2)
            self.geometry("%dx%d+%d+%d" % (w, self._pop_h, x, y))
        except Exception:
            pass
        self.bind("<Escape>", lambda e: self._done())
        self.bind("<Button-1>", self._maybe_outside)
        self._prev_grab = None
        try:
            self._prev_grab = self.grab_current()
        except Exception:
            self._prev_grab = None
        self.update_idletasks()
        try:
            self.grab_set()
            self.focus_set()
            self.search_entry.focus_set()
        except Exception:
            pass

    def _maybe_outside(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except Exception:
            w = None
        cur = w
        while cur is not None:
            if cur is self:
                return
            cur = getattr(cur, "master", None)
        self._done()

    def _filtered(self):
        q = self.search_var.get().strip().lower()
        if not q:
            return list(self.all_options)
        return [o for o in self.all_options if q in o.lower()]

    def _render_list(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        self.vars = {}
        filtered = self._filtered()
        if not filtered:
            tk.Label(self.list_frame, text="没有匹配的选项", bg=COLORS["panel"], fg=COLORS["ink3"], font=f(9)).pack(pady=14)
            return
        for o in filtered:
            bv = tk.BooleanVar(value=(o in self.sel))
            cb = tk.Checkbutton(self.list_frame, text=o, variable=bv, bg=COLORS["panel"], activebackground=COLORS["panel"],
                                selectcolor="#ffffff", font=f(9), anchor="w", highlightthickness=0, bd=0, cursor="hand2",
                                command=lambda opt=o, var=bv: self._toggle(opt, var))
            cb.pack(fill="x", anchor="w", padx=4, pady=1)
            self.vars[o] = bv

    def _toggle(self, opt, var):
        if var.get():
            self.sel.add(opt)
        else:
            self.sel.discard(opt)

    def _on_enter(self, e=None):
        filtered = self._filtered()
        if len(filtered) == 1:
            o = filtered[0]
            if o in self.sel:
                self.sel.discard(o)
            else:
                self.sel.add(o)
            self._render_list()
            self.search_entry.focus_set()

    def _sel_all(self):
        for o in self._filtered():
            self.sel.add(o)
        self._render_list()

    def _clear_all(self):
        self.sel.clear()
        self._render_list()

    def _done(self):
        try:
            self.grab_release()
        except Exception:
            pass
        values = [o for o in self.all_options if o in self.sel]
        try:
            self.anchor.popup = None
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
        prev = getattr(self, "_prev_grab", None)
        if prev is not None:
            try:
                if prev.winfo_exists():
                    prev.grab_set()
            except Exception:
                pass
        if self.on_apply:
            self.on_apply(values)


class SearchableMultiSelect(tk.Frame):
    """可搜索的下拉多选控件：显示已选内容，点击弹出带搜索框的多选列表。"""

    def __init__(self, parent, options, selected=None, bg=None, width=34, on_change=None):
        tk.Frame.__init__(self, parent, bg=bg or COLORS["panel"])
        self.bg = bg or COLORS["panel"]
        self.all_options = [str(o) for o in (options or [])]
        self.selected = []
        self.on_change = on_change
        self.popup = None
        self._var = tk.StringVar()
        self.entry = tk.Entry(self, textvariable=self._var, state="readonly", readonlybackground=COLORS["field"], fg=COLORS["ink"],
                              relief="flat", bd=0, highlightthickness=1, highlightbackground=COLORS["field"],
                              highlightcolor=COLORS["primary_line"], font=f(10), cursor="hand2", width=width)
        self.entry.pack(side="left", fill="x", expand=True, ipady=5)
        self.entry.bind("<Button-1>", lambda e: self.open_popup())
        self.btn = button(self, "▾ 选择", self.open_popup, small=True, bg=self.bg)
        self.btn.pack(side="left", padx=(5, 0))
        self.set(selected or [])

    def _refresh_text(self):
        if not self.all_options:
            self._var.set("（暂无可选项，请先到「单位库」或选项里添加）")
            return
        if self.selected:
            txt = "、".join(self.selected)
            if len(txt) > 46:
                txt = txt[:45] + "…"
            self._var.set("已选 %d 项：%s" % (len(self.selected), txt))
        else:
            self._var.set("请选择（可多选，点击后可直接输入搜索）")

    def get(self):
        return [o for o in self.all_options if o in self.selected]

    def set(self, values):
        if isinstance(values, str):
            values = [x.strip() for x in re.split(r"[,，、;；]", values) if x.strip()]
        vals = [str(v) for v in (values or [])]
        self.selected = [v for v in self.all_options if v in vals]
        self._refresh_text()

    def _apply(self, values):
        self.selected = list(values)
        self._refresh_text()
        if self.on_change:
            self.on_change()

    def open_popup(self):
        if not self.all_options or self.popup is not None:
            return
        self.popup = MultiSelectPopup(self, self.all_options, list(self.selected), self._apply)


class SearchableCombo(tk.Frame):
    """可输入并实时匹配选项的下拉组合框（用于单位相关字段）。

    - 点击右侧箭头可从单位库下拉选择；
    - 直接输入文字时在下方弹出不抢焦点的匹配列表，可继续输入；
    - 支持上下键选择、回车确认、Esc 关闭列表；
    - 输入内容不在单位库时保留自由文本，保存记录时会自动收录进单位库。
    """

    def __init__(self, parent, options=None, textvariable=None, width=30, **kw):
        bg = kw.pop("bg", COLORS["panel"])
        tk.Frame.__init__(self, parent, bg=bg)
        self.bg = bg
        self.all_options = [str(o) for o in (options or []) if str(o).strip()]
        self._filtered = list(self.all_options)
        self.var = textvariable if textvariable is not None else tk.StringVar()
        self.popup = None
        self._pop_list = None
        self._shown = []
        self._sel_idx = -1
        self._prev_grab = None
        self._hide_job = None
        self.entry = tk.Entry(self, textvariable=self.var, width=width, relief="flat", bd=0,
                              highlightthickness=1, highlightbackground=COLORS["field"],
                              highlightcolor=COLORS["primary_line"], bg=COLORS["field"],
                              fg=COLORS["ink"], insertbackground=COLORS["ink"],
                              selectbackground=COLORS["primary_soft"], selectforeground=COLORS["ink"],
                              font=f(10))
        self.entry.pack(side="left", fill="x", expand=True, ipady=5)
        self.btn = button(self, "▾", self.toggle_popup, small=True, bg=bg)
        self.btn.pack(side="left", padx=(5, 0))
        self.entry.bind("<KeyRelease>", self._on_key, add="+")
        self.entry.bind("<Down>", self._on_down, add="+")
        self.entry.bind("<Up>", self._on_up, add="+")
        self.entry.bind("<Return>", self._on_return, add="+")
        self.entry.bind("<Escape>", self._on_escape, add="+")
        self.entry.bind("<FocusOut>", self._on_focus_out, add="+")
        self.entry.bind("<<Paste>>", self._after_paste, add="+")
        self.bind("<Destroy>", self._on_destroy, add="+")

    # ------------------------------------------------------------ 类 Entry 接口
    def get(self):
        return self.var.get()

    def set(self, value):
        self.var.set("" if value is None else str(value))

    def focus_set(self):
        try:
            self.entry.focus_set()
            self.entry.icursor("end")
        except Exception:
            pass

    # ------------------------------------------------------------ 选项与过滤
    def refresh_options(self, options):
        self.all_options = [str(o) for o in (options or []) if str(o).strip()]
        self._hide_popup()
        self._reset_values()

    def filtered(self):
        return list(self._filtered)

    def _reset_values(self):
        self._filtered = list(self.all_options)
        if self.popup is not None:
            self._hide_popup()

    def _filter(self, query=None):
        q = str(self.var.get() if query is None else query).strip().lower()
        if not q:
            vals = list(self.all_options)
        else:
            vals = [o for o in self.all_options if q in o.lower()]
        self._filtered = list(vals)
        return vals

    def _is_entry_focused(self):
        try:
            return self.entry.focus_get() is self.entry
        except Exception:
            return False

    def _canonicalize(self):
        try:
            raw = str(self.var.get() or "")
            q = raw.strip()
            if not q:
                return
            for o in self.all_options:
                if o.lower() == q.lower():
                    if o != raw:
                        self.var.set(o)
                    break
        except Exception:
            pass

    # ------------------------------------------------------------ 弹出列表
    def _cancel_hide(self):
        job = self._hide_job
        self._hide_job = None
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass

    def _show_popup(self, rows, selected=None):
        rows = [str(x) for x in (rows or [])]
        if not rows:
            self._hide_popup()
            return
        try:
            if not self.entry.winfo_viewable():
                return
        except Exception:
            return
        self._cancel_hide()
        win = self.popup
        if win is None:
            win = tk.Toplevel(self)
            win.withdraw()
            win.overrideredirect(True)
            win.configure(bg=COLORS["line"])
            outer = tk.Frame(win, bg=COLORS["panel"])
            outer.pack(fill="both", expand=True, padx=1, pady=1)
            lb = tk.Listbox(outer, relief="flat", bd=0, highlightthickness=0, font=f(10),
                            bg="#ffffff", fg=COLORS["ink"], selectbackground=COLORS["primary_soft"],
                            selectforeground=COLORS["ink"], activestyle="none", exportselection=False,
                            height=1)
            lb.pack(fill="both", expand=True, padx=3, pady=3)
            lb.bind("<Button-1>", self._on_list_click)
            lb.bind("<MouseWheel>", self._on_list_wheel)
            win.bind("<Button-1>", self._maybe_outside)
            self._prev_grab = None
            try:
                self._prev_grab = self.grab_current()
            except Exception:
                self._prev_grab = None
            self.popup = win
            self._pop_list = lb
            try:
                lb.bind("<Motion>", lambda e: None)
            except Exception:
                pass
        lb = self._pop_list
        try:
            lb.delete(0, "end")
            for o in rows:
                lb.insert("end", o)
            lb.configure(height=min(8, max(1, len(rows))))
        except Exception:
            return
        self._shown = list(rows)
        if selected is None:
            q = str(self.var.get() or "").strip().lower()
            idx = next((i for i, o in enumerate(rows) if o.lower() == q), 0)
        elif selected == -1:
            idx = -1
        else:
            idx = max(0, min(int(selected), len(rows) - 1))
        self._sel_idx = idx
        try:
            lb.selection_clear(0, "end")
            if idx >= 0:
                lb.selection_set(idx)
                lb.activate(idx)
                lb.see(idx)
        except Exception:
            pass
        try:
            win.update_idletasks()
            w = max(int(self.winfo_width()), 240, int(win.winfo_reqwidth()))
            h = max(1, int(win.winfo_reqheight()))
            x = int(self.winfo_rootx())
            y = int(self.winfo_rooty()) + int(self.winfo_height()) + 2
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            x = max(0, min(x, sw - w - 8))
            if y + h > sh - 40:
                y = max(8, int(self.winfo_rooty()) - h - 2)
            win.geometry("%dx%d+%d+%d" % (w, h, x, y))
            if win.state() == "withdrawn":
                win.deiconify()
            try:
                top = self.winfo_toplevel()
                if int(top.attributes("-topmost") or 0):
                    win.attributes("-topmost", True)
            except Exception:
                pass
            try:
                win.lift()
            except Exception:
                pass
            try:
                if self.grab_current() is not win:
                    win.grab_set()
            except Exception:
                pass
        except Exception:
            pass

    def _hide_popup(self):
        self._cancel_hide()
        win = self.popup
        self.popup = None
        self._pop_list = None
        self._shown = []
        self._sel_idx = -1
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        prev = self._prev_grab
        self._prev_grab = None
        if prev is not None:
            try:
                if prev.winfo_exists():
                    prev.grab_set()
            except Exception:
                pass

    def _maybe_outside(self, event=None):
        win = self.popup
        if win is None or event is None:
            return
        try:
            x0, y0 = win.winfo_rootx(), win.winfo_rooty()
            w, h = win.winfo_width(), win.winfo_height()
            if not (x0 <= event.x_root < x0 + w and y0 <= event.y_root < y0 + h):
                self._hide_popup()
        except Exception:
            pass

    def _on_list_click(self, event=None):
        try:
            if event is not None and self._pop_list is not None:
                idx = self._pop_list.nearest(event.y)
                if 0 <= idx < len(self._shown):
                    self._pick(self._shown[idx])
        except Exception:
            pass
        return "break"

    def _on_list_wheel(self, event=None):
        try:
            if event is not None and self._pop_list is not None:
                delta = wheel_delta(event)
                self._pop_list.yview_scroll(-1 if delta > 0 else 1, "units")
        except Exception:
            pass
        return "break"

    def _pick(self, option):
        self.var.set(option)
        self._filtered = list(self.all_options)
        self._hide_popup()
        try:
            self.entry.focus_set()
            self.entry.icursor("end")
        except Exception:
            pass

    # ------------------------------------------------------------ 键盘交互
    def _on_key(self, event=None):
        keysym = getattr(event, "keysym", "") if event is not None else ""
        try:
            state = int(getattr(event, "state", 0) or 0)
        except Exception:
            state = 0
        if state & 0x0004:
            return
        if keysym in ("Up", "Down", "Left", "Right", "Return", "Escape", "Tab", "ISO_Left_Tab",
                      "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"):
            return
        q = str(self.var.get() or "").strip()
        vals = self._filter(q)
        if not self._is_entry_focused():
            return
        try:
            if not self.entry.winfo_viewable():
                return
        except Exception:
            return
        if q:
            if vals:
                self._show_popup(vals, selected=0)
            else:
                self._hide_popup()
        elif self.popup is not None:
            self._show_popup(vals, selected=0)

    def _after_paste(self, event=None):
        def later():
            try:
                if not self._is_entry_focused():
                    return
                q = str(self.var.get() or "").strip()
                vals = self._filter(q)
                if q:
                    if vals:
                        self._show_popup(vals, selected=0)
                    else:
                        self._hide_popup()
                elif self.popup is not None:
                    self._show_popup(vals, selected=0)
            except Exception:
                pass
        try:
            self.after_idle(later)
        except Exception:
            pass

    def _move_sel(self, delta):
        if not self._shown:
            return
        idx = self._sel_idx
        if idx < 0:
            idx = 0 if delta > 0 else len(self._shown) - 1
        else:
            idx = max(0, min(len(self._shown) - 1, idx + delta))
        self._sel_idx = idx
        try:
            lb = self._pop_list
            lb.selection_clear(0, "end")
            lb.selection_set(idx)
            lb.activate(idx)
            lb.see(idx)
        except Exception:
            pass

    def _on_down(self, event=None):
        try:
            if self.popup is None:
                vals = list(self.all_options)
                self._filter("")
                if vals:
                    self._show_popup(vals, selected=None)
            else:
                self._move_sel(1)
        except Exception:
            pass
        return "break"

    def _on_up(self, event=None):
        try:
            if self.popup is None:
                vals = list(self.all_options)
                self._filter("")
                if vals:
                    self._show_popup(vals, selected=None)
            else:
                self._move_sel(-1)
        except Exception:
            pass
        return "break"

    def _on_return(self, event=None):
        if self.popup is not None and self._shown and 0 <= self._sel_idx < len(self._shown):
            self._pick(self._shown[self._sel_idx])
            return "break"
        self._canonicalize()
        self._hide_popup()
        return None

    def _on_escape(self, event=None):
        if self.popup is not None:
            self._hide_popup()
            return "break"
        return None

    def _on_focus_out(self, event=None):
        self._canonicalize()
        self._cancel_hide()
        try:
            self._hide_job = self.after(140, self._hide_popup)
        except Exception:
            self._hide_job = None

    def toggle_popup(self):
        self._cancel_hide()
        if self.popup is not None:
            self._hide_popup()
            return
        vals = list(self.all_options)
        self._filter("")
        if vals:
            self._show_popup(vals, selected=None)
        self.focus_set()

    def _on_destroy(self, event=None):
        try:
            if event is not None and event.widget is not self:
                return
        except Exception:
            pass
        win = self.popup
        self.popup = None
        self._pop_list = None
        self._hide_job = None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
