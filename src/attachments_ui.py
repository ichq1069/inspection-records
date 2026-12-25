# -*- coding: utf-8 -*-
"""图片 / 附件界面组件：上传列表、拖拽/粘贴接入、重命名、只读展示与预览窗口。"""
import datetime
import io
import os
import tempfile
import tkinter as tk
from tkinter import filedialog

import db
import tkutil as T

try:
    from PIL import Image, ImageTk
except Exception:
    Image = None
    ImageTk = None


def _photo_from_bytes(raw, max_w, max_h):
    if not raw or Image is None or ImageTk is None:
        return None
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        im.thumbnail((max_w, max_h), Image.LANCZOS)
        return ImageTk.PhotoImage(im)
    except Exception:
        return None


def _kind_cn(kind):
    return "图片" if kind == "image" else "附件"


def _clipboard_items():
    """读取 Windows 剪贴板：文件列表（list）、PIL 图片对象，或 None（无图片/文件）。"""
    try:
        from PIL import ImageGrab
        return ImageGrab.grabclipboard()
    except Exception:
        return None


class AttachmentPicker(tk.Frame):
    """图片 / 附件列表控件。

    - 可编辑模式（默认）：添加图片 / 附件、粘贴（按钮或 Ctrl+V）、拖拽文件、查看、改名、移除；
    - 只读模式（readonly=True）：用于记录详情、归档详情，仅展示缩略图 / 文件与查看按钮。
    """

    def __init__(self, parent, field, values=None, bg=None, readonly=False, on_change=None, compact=False,
                 on_activate=None, context_provider=None):
        bg = bg or T.COLORS["panel"]
        tk.Frame.__init__(self, parent, bg=bg)
        self.field = field if isinstance(field, dict) else {}
        self.kind = self.field.get("type") if self.field.get("type") in db.ATTACHMENT_TYPES else "file"
        self.bg = bg
        self.readonly = bool(readonly)
        self.compact = bool(compact)
        self.on_change = on_change
        self.on_activate = on_activate
        self.context_provider = context_provider
        self.uids = []
        self.initial_uids = set()
        self.created_uids = set()
        self._photos = []
        self.list_frame = tk.Frame(self, bg=bg)
        self.list_frame.pack(fill="x")
        self.btn_add = None
        self.btn_paste = None
        self.note_label = None
        if not self.readonly:
            bar = tk.Frame(self, bg=bg)
            bar.pack(fill="x", pady=(4, 0))
            self.btn_add = T.button(
                bar, "＋ 添加图片…" if self.kind == "image" else "＋ 添加附件…",
                self.choose_files, small=True)
            self.btn_add.pack(side="left")
            self.btn_paste = T.button(bar, "粘贴", self.paste_from_button, small=True)
            self.btn_paste.pack(side="left", padx=(6, 0))
            if self.kind == "image":
                note = ("可拖拽图片到此处；复制图片或文件后点「粘贴」或按 Ctrl+V。支持 jpg / png / bmp 等，自动压缩保存；"
                        "单张不超过 %s，最多 %d 张" % (db.format_size(db.MAX_IMAGE_BYTES), db.MAX_FIELD_ATTACHMENTS))
            else:
                note = ("可拖拽文件到此处；复制文件后点「粘贴」或按 Ctrl+V。支持 PDF / Word / Excel / 压缩包等；"
                        "单个不超过 %s，最多 %d 个" % (db.format_size(db.MAX_FILE_BYTES), db.MAX_FIELD_ATTACHMENTS))
            self.note_label = tk.Label(self, text=note, bg=bg, fg=T.COLORS["ink4"], font=T.f(8),
                                       anchor="w", justify="left", wraplength=max(260, 620 if not compact else 420))
            self.note_label.pack(fill="x", pady=(3, 0))
        self._bind_activate(self)
        self._bind_activate(self.list_frame)
        self._bind_activate(bar if not self.readonly else self)
        for _w in (self.btn_add, self.btn_paste, self.note_label):
            self._bind_activate(_w)
        self.set_values(values or [])

    # --------------------------------------------------------------- active / bind
    def _activate(self, event=None):
        if self.on_activate is not None:
            try:
                self.on_activate(self)
            except Exception:
                pass
        return None

    def _bind_activate(self, widget):
        if widget is None or self.on_activate is None:
            return
        for seq in ("<Button-1>", "<Enter>"):
            try:
                widget.bind(seq, self._activate, add="+")
            except Exception:
                pass

    def _bind_tree(self, widget):
        if widget is None or self.on_activate is None:
            return
        self._bind_activate(widget)
        try:
            for ch in widget.winfo_children():
                self._bind_tree(ch)
        except Exception:
            pass

    # ------------------------------------------------------------- values IO
    def set_values(self, values, reset_baseline=True):
        if values is None:
            values = []
        if isinstance(values, str):
            values = [values]
        if not isinstance(values, list):
            values = []
        metas = db.attachment_metas(values, kind=self.kind)
        self.uids = [m["uid"] for m in metas]
        if reset_baseline:
            self.initial_uids = set(self.uids)
            self.created_uids = set()
        self._render()

    def get(self):
        return list(self.uids)

    def touched_uids(self):
        return set(self.initial_uids) | set(self.created_uids)

    def _notify(self):
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:
                pass

    def _add_context(self, seq=None):
        """添加附件时传给数据库的命名上下文（表单名称 / 单位名称 / 字段名称 / 序号）。"""
        ctx = {}
        if self.context_provider is not None:
            try:
                ctx = dict(self.context_provider() or {})
            except Exception:
                ctx = {}
        if not ctx.get("field_label"):
            ctx["field_label"] = str(self.field.get("label") or "")
        if seq is not None:
            ctx["seq"] = seq
        return ctx

    # --------------------------------------------------------------- actions
    def choose_files(self):
        if self.readonly:
            return []
        self._activate()
        if self.kind == "image":
            fts = [("图片文件", "*.jpg *.jpeg *.png *.bmp *.gif *.webp *.tif *.tiff"), ("所有文件", "*.*")]
            title = "选择图片（可多选）"
        else:
            fts = [("所有文件", "*.*")]
            title = "选择附件（可多选）"
        try:
            paths = filedialog.askopenfilenames(parent=self.winfo_toplevel(), title=title, filetypes=fts)
        except Exception:
            paths = ()
        paths = [p for p in (paths or []) if p]
        if not paths:
            return []
        errors = self.add_files(paths)
        if errors:
            T.show_warning(self.winfo_toplevel(), "部分文件未能添加", "\n".join(errors[:8]))
        return errors

    def add_files(self, paths):
        """添加本机文件（按钮、拖拽、粘贴与自检共用），返回错误信息列表。"""
        if self.readonly:
            return []
        errors = []
        changed = False
        for path in paths or []:
            if len(self.uids) >= db.MAX_FIELD_ATTACHMENTS:
                errors.append("最多添加 %d 个%s" % (db.MAX_FIELD_ATTACHMENTS, _kind_cn(self.kind)))
                break
            try:
                path = str(path)
                if os.path.isdir(path):
                    errors.append("暂不支持添加文件夹：%s" % os.path.basename(path))
                    continue
                if not os.path.isfile(path):
                    errors.append("文件不存在：%s" % os.path.basename(path))
                    continue
                with open(path, "rb") as fh:
                    raw = fh.read()
                _seq = len(self.uids) + 1
                meta = db.add_attachment(self.kind, os.path.basename(path), raw,
                                         context=self._add_context(_seq), seq=_seq)
            except ValueError as e:
                errors.append(str(e))
                continue
            except Exception as e:
                errors.append("无法读取文件「%s」：%s" % (os.path.basename(str(path)), e))
                continue
            uid = meta["uid"]
            if uid not in self.uids:
                self.uids.append(uid)
                self.created_uids.add(uid)
                changed = True
        if changed:
            self._render()
            self._notify()
        return errors

    def add_raw_bytes(self, raw, filename):
        """直接添加一段图片 / 文件内容（例如剪贴板中的图片），返回附件元数据。"""
        if self.readonly:
            return None
        if len(self.uids) >= db.MAX_FIELD_ATTACHMENTS:
            raise ValueError("最多添加 %d 个%s" % (db.MAX_FIELD_ATTACHMENTS, _kind_cn(self.kind)))
        _seq = len(self.uids) + 1
        meta = db.add_attachment(self.kind, filename, raw, context=self._add_context(_seq), seq=_seq)
        self.uids.append(meta["uid"])
        self.created_uids.add(meta["uid"])
        self._render()
        self._notify()
        return meta

    def paste_from_button(self):
        self._activate()
        handled = self.paste_clipboard()
        if not handled:
            T.show_warning(self.winfo_toplevel(), "无法粘贴",
                           "剪贴板中没有可粘贴的图片或文件。\n请先复制文件（资源管理器 Ctrl+C），或复制 / 截图一张图片后再试。")

    def paste_clipboard(self):
        """把剪贴板中的文件或图片粘贴到本字段。返回是否已处理（剪贴板为纯文本时返回 False）。"""
        if self.readonly:
            return False
        self._activate()
        data = _clipboard_items()
        if data is None:
            return False
        if isinstance(data, (list, tuple)):
            paths = [str(p) for p in data if p and os.path.exists(str(p))]
            if not paths:
                return False
            errors = self.add_files(paths)
            if errors:
                T.show_warning(self.winfo_toplevel(), "部分文件未能粘贴", "\n".join(errors[:8]))
            return True
        if hasattr(data, "save"):
            if self.kind != "image":
                T.show_warning(self.winfo_toplevel(), "无法粘贴",
                               "剪贴板中是图片，但当前字段是「附件」。\n请复制文件后粘贴，或点击「添加附件…」。")
                return True
            try:
                im = data
                try:
                    if getattr(im, "mode", "") not in ("RGB", "RGBA"):
                        im = im.convert("RGBA")
                except Exception:
                    pass
                bio = io.BytesIO()
                im.save(bio, format="PNG")
                fn = "粘贴图片_%s.png" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                self.add_raw_bytes(bio.getvalue(), fn)
            except ValueError as e:
                T.show_warning(self.winfo_toplevel(), "无法粘贴图片", str(e))
            except Exception as e:
                T.show_warning(self.winfo_toplevel(), "无法粘贴图片", "无法读取剪贴板图片：%s" % e)
            return True
        return False

    def remove(self, uid):
        if self.readonly:
            return
        if uid in self.uids:
            self.uids = [u for u in self.uids if u != uid]
            self._render()
            self._notify()

    def apply_rename(self, uid, new_name):
        meta = db.rename_attachment(uid, new_name)
        self._render()
        self._notify()
        return meta

    def rename(self, uid):
        if self.readonly:
            return None
        meta = db.get_attachment_meta(uid)
        if not meta:
            T.show_warning(self.winfo_toplevel(), "无法重命名", "图片或附件不存在，可能已被清理。")
            return None
        self._activate()
        return show_rename_dialog(self, meta, lambda name: self.apply_rename(uid, name))

    # ---------------------------------------------------------------- render
    def _render(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        self._photos = []
        metas = db.get_attachments_meta(self.uids, kind=self.kind)
        self.uids = [m["uid"] for m in metas]
        if not metas:
            txt = "—" if self.readonly else ("暂未添加图片（可拖拽或粘贴到此处）" if self.kind == "image" else "暂未添加附件（可拖拽或粘贴到此处）")
            lbl = tk.Label(self.list_frame, text=txt, bg=self.bg,
                           fg=(T.COLORS["ink4"] if self.readonly else T.COLORS["ink3"]), font=T.f(9), anchor="w")
            lbl.pack(fill="x")
            self._bind_tree(lbl)
        else:
            for m in metas:
                self._render_row(m)
        for btn in (self.btn_add, self.btn_paste):
            if btn is not None:
                try:
                    T.set_enabled(btn, len(self.uids) < db.MAX_FIELD_ATTACHMENTS)
                except Exception:
                    pass

    def _render_row(self, m):
        uid = m["uid"]
        row = tk.Frame(self.list_frame, bg=self.bg)
        row.pack(fill="x", pady=(2, 2))
        if self.kind == "image":
            thumb = db.get_attachment_thumb(uid)
            photo = _photo_from_bytes(thumb, 56, 56)
            if photo is not None:
                self._photos.append(photo)
                tk.Label(row, image=photo, bg=self.bg, bd=0).pack(side="left", padx=(0, 8))
            else:
                tk.Label(row, text="图片", bg=T.COLORS["primary_soft"], fg=T.COLORS["primary"], font=T.f(8, True),
                         width=7, height=2).pack(side="left", padx=(0, 8))
        else:
            tk.Label(row, text="附件", bg=T.COLORS["primary_soft"], fg=T.COLORS["primary"], font=T.f(8, True),
                     width=5, height=2).pack(side="left", padx=(0, 8))
        info = tk.Frame(row, bg=self.bg)
        info.pack(side="left", fill="x", expand=True)
        name_lbl = tk.Label(info, text=T.truncate(m.get("filename") or "未命名文件", 32), bg=self.bg, fg=T.COLORS["ink"],
                            font=T.f(9), anchor="w")
        name_lbl.pack(fill="x")
        if not self.readonly:
            name_lbl.configure(cursor="hand2")
            name_lbl.bind("<Double-1>", lambda e, u=uid: self.rename(u))
        extra = db.format_size(m.get("size"))
        if self.kind == "image" and m.get("width") and m.get("height"):
            extra = "%d×%d · %s" % (int(m["width"]), int(m["height"]), extra)
        tk.Label(info, text=extra, bg=self.bg, fg=T.COLORS["ink4"], font=T.f(8), anchor="w").pack(fill="x")
        if not self.readonly:
            T.button(row, "移除", lambda u=uid: self.remove(u), kind="danger_ghost", small=True).pack(side="right", padx=(4, 0))
            T.button(row, "改名", lambda u=uid: self.rename(u), small=True).pack(side="right", padx=(4, 0))
        T.button(row, "查看", lambda u=uid: open_attachment_preview(self, u), small=True).pack(side="right")
        self._bind_tree(row)


def show_rename_dialog(parent, meta, on_renamed):
    """重命名图片 / 附件文件名的对话框。on_renamed(new_name) 需返回更新后的元数据或抛出 ValueError。"""
    win = T.make_dialog(parent, "重命名文件", 460, 300)
    win.minsize(400, 280)
    panel = T.COLORS["panel"]
    head = tk.Frame(win, bg=panel)
    head.pack(fill="x")
    hp = tk.Frame(head, bg=panel)
    hp.pack(fill="x", padx=20, pady=12)
    tk.Label(hp, text="重命名" + ("图片" if meta.get("kind") == "image" else "附件"), bg=panel, fg=T.COLORS["ink"],
             font=T.f(12, True)).pack(anchor="w")
    tk.Label(hp, text="当前名称：%s" % T.truncate(meta.get("filename") or "", 42), bg=panel, fg=T.COLORS["ink3"],
             font=T.f(8)).pack(anchor="w", pady=(3, 0))
    tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")
    foot = tk.Frame(win, bg=panel)
    fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
    fp = tk.Frame(foot, bg=panel)
    fp.pack(fill="x", padx=16, pady=10)
    foot.pack(side="bottom", fill="x")
    fsep.pack(side="bottom", fill="x")
    body = tk.Frame(win, bg=panel)
    body.pack(fill="both", expand=True, padx=20, pady=12)
    tk.Label(body, text="新文件名", bg=panel, fg=T.COLORS["ink3"], font=T.f(9, True), anchor="w").pack(fill="x")
    var = tk.StringVar(value=meta.get("filename") or "")
    entry = T.entry(body, textvariable=var)
    entry.pack(fill="x", ipady=5, pady=(4, 0))
    err = tk.Label(body, text="", bg=panel, fg=T.COLORS["danger"], font=T.f(8), anchor="w", justify="left")
    err.pack(fill="x", pady=(4, 0))
    tk.Label(body, text="不填写扩展名时会自动保留原扩展名；仅修改显示与下载名称，不改变文件内容。",
             bg=panel, fg=T.COLORS["ink4"], font=T.f(8), anchor="w", justify="left", wraplength=410).pack(fill="x", pady=(2, 0))

    def _ok(event=None):
        try:
            on_renamed(var.get())
        except ValueError as e:
            err.configure(text="！ " + str(e)[:80])
            entry.focus_set()
            return "break"
        except Exception as e:
            err.configure(text="保存失败：%s" % str(e)[:80])
            return "break"
        try:
            win.grab_release()
        except Exception:
            pass
        win.destroy()
        return "break"

    T.button(fp, "保存", _ok, kind="primary").pack(side="right")
    T.button(fp, "取消", win.destroy).pack(side="right", padx=(0, 8))
    entry.bind("<Return>", _ok)
    win.bind("<Escape>", lambda e: win.destroy())
    try:
        win.after(60, lambda: (entry.focus_set(), entry.selection_range(0, "end")))
    except Exception:
        pass
    return win


def _save_attachment_as(parent, att):
    fn = att.get("filename") or "附件"
    if att.get("kind") == "image":
        fn = (os.path.splitext(fn)[0] or "图片") + ".jpg"
        ext = ".jpg"
        fts = [("JPEG 图片", "*.jpg"), ("所有文件", "*.*")]
    else:
        ext = os.path.splitext(fn)[1] or ""
        fts = [("所有文件", "*.*")]
    try:
        path = filedialog.asksaveasfilename(parent=parent, title="保存附件", initialfile=fn,
                                            defaultextension=ext, filetypes=fts)
    except Exception:
        path = ""
    if not path:
        return None
    try:
        with open(path, "wb") as fh:
            fh.write(att.get("data") or b"")
    except Exception as e:
        T.show_error(parent, "保存失败", "无法写入文件：\n%s\n%s" % (path, e))
        return None
    T.toast(parent, "已保存：%s" % os.path.basename(path), "success")
    return path


def _open_with_default_app(parent, att):
    fn = db._safe_filename(att.get("filename"))
    try:
        folder = os.path.join(tempfile.gettempdir(), "inspection_attachments")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "%s_%s" % (str(att.get("uid") or "att")[:8], fn))
        with open(path, "wb") as fh:
            fh.write(att.get("data") or b"")
        if hasattr(os, "startfile"):
            os.startfile(path)
        else:
            T.show_warning(parent, "无法打开", "当前系统不支持直接调用默认程序，请使用「另存为…」。")
    except Exception as e:
        T.show_error(parent, "无法打开", "无法调用默认程序打开附件：\n%s" % e)


def open_attachment_preview(parent, uid):
    """查看图片（大图）或附件详情；返回窗口对象。"""
    att = db.get_attachment(uid)
    if not att:
        T.show_warning(parent, "无法查看", "图片或附件不存在，可能已被清理。")
        return None
    kind = att.get("kind") if att.get("kind") in db.ATTACHMENT_TYPES else "file"
    title = ("查看图片 · " if kind == "image" else "附件详情 · ") + T.truncate(att.get("filename") or "", 24)
    if kind == "image":
        win = T.make_dialog(parent, title, 860, 720)
        win.minsize(560, 420)
        body = tk.Frame(win, bg="#101f38")
        body.pack(fill="both", expand=True)
        photo = _photo_from_bytes(att.get("data"), 840, 590)
        if photo is not None:
            win._photo = photo
            tk.Label(body, image=photo, bg="#101f38", bd=0).pack(expand=True, pady=10)
        else:
            tk.Label(body, text="无法预览该图片", bg="#101f38", fg="#c2d0e4", font=T.f(10)).pack(expand=True, pady=30)
        foot = tk.Frame(win, bg=T.COLORS["panel"])
        foot.pack(fill="x", side="bottom")
        meta = "%s  ·  %d×%d  ·  %s" % (att.get("filename") or "", int(att.get("width") or 0),
                                       int(att.get("height") or 0), db.format_size(att.get("size")))
        tk.Label(foot, text=meta, bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(8), anchor="w").pack(
            side="left", padx=14, pady=10)
        T.button(foot, "关闭", win.destroy, kind="primary").pack(side="right", padx=(6, 12), pady=8)
        T.button(foot, "另存为…", lambda: _save_attachment_as(win, att)).pack(side="right", pady=8)
    else:
        win = T.make_dialog(parent, title, 560, 320)
        win.minsize(460, 280)
        head = tk.Frame(win, bg=T.COLORS["panel"])
        head.pack(fill="x")
        hp = tk.Frame(head, bg=T.COLORS["panel"])
        hp.pack(fill="x", padx=20, pady=14)
        tk.Label(hp, text="附件详情", bg=T.COLORS["panel"], fg=T.COLORS["ink"], font=T.f(13, True)).pack(anchor="w")
        tk.Label(hp, text=att.get("filename") or "未命名文件", bg=T.COLORS["panel"], fg=T.COLORS["ink2"],
                 font=T.f(10), wraplength=490, justify="left").pack(anchor="w", pady=(4, 0))
        tk.Frame(win, bg=T.COLORS["line"], height=1).pack(fill="x")
        info = tk.Frame(win, bg=T.COLORS["panel"])
        info.pack(fill="x", padx=20, pady=12)
        rows = [("文件类型", att.get("mime") or "未知"), ("文件大小", db.format_size(att.get("size"))),
                ("上传时间", att.get("created_at") or "")]
        for k, v in rows:
            rf = tk.Frame(info, bg=T.COLORS["panel"])
            rf.pack(fill="x", pady=3)
            tk.Label(rf, text=k, bg=T.COLORS["panel"], fg=T.COLORS["ink3"], font=T.f(9), width=10, anchor="w").pack(side="left")
            tk.Label(rf, text=v, bg=T.COLORS["panel"], fg=T.COLORS["ink"], font=T.f(9), anchor="w").pack(side="left")
        foot = tk.Frame(win, bg=T.COLORS["panel"])
        fsep = tk.Frame(win, bg=T.COLORS["line"], height=1)
        fp = tk.Frame(foot, bg=T.COLORS["panel"])
        fp.pack(fill="x", padx=16, pady=10)
        T.button(fp, "关闭", win.destroy, kind="primary").pack(side="right")
        T.button(fp, "另存为…", lambda: _save_attachment_as(win, att)).pack(side="right", padx=(0, 6))
        T.button(fp, "用默认程序打开", lambda: _open_with_default_app(win, att)).pack(side="left")
        foot.pack(side="bottom", fill="x")
        fsep.pack(side="bottom", fill="x")
    win._att = att
    try:
        win.bind("<Escape>", lambda e: win.destroy())
    except Exception:
        pass
    return win
