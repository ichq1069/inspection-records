# -*- coding: utf-8 -*-
"""单位信息字段控件：单位名称 + 单位地址 / 联系人 / 联系电话，名称与单位库联动，支持子项模式。"""
import tkinter as tk

import db
import tkutil as T


class UnitInfoControl(tk.Frame):
    """录入 / 编辑记录时的「单位信息」控件。

    子项处理方式（模板字段 unit_modes）：
    - both：显示，入单位库并写入记录表；
    - library_only：显示，入单位库但不入记录表（记录中隐藏保存）；
    - display_only：仅显示（从单位库带出参考，不入库也不入记录表）；
    - none：不显示、不入库、不入记录表。
    """

    def __init__(self, parent, field=None, value=None, bg=None, options=None):
        bg = bg or T.COLORS["panel"]
        tk.Frame.__init__(self, parent, bg=bg)
        self.field = field if isinstance(field, dict) else {}
        self.modes = db.unit_modes(self.field)
        self.bg = bg
        self._loading = False
        self._last_autofill = {"address": "", "contact": "", "phone": ""}
        self._allowed_names = None
        if options is not None:
            self._allowed_names = []
            for _o in options:
                _s = str(_o or "").strip()
                if _s and _s not in self._allowed_names:
                    self._allowed_names.append(_s)
        self._unit_names = []
        self._units_by_key = {}
        self.var_name = tk.StringVar()
        self.var_address = tk.StringVar()
        self.var_contact = tk.StringVar()
        self.var_phone = tk.StringVar()
        self.entries = {}
        self._load_units()
        grid = tk.Frame(self, bg=bg)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1, uniform="uf")
        grid.columnconfigure(1, weight=1, uniform="uf")

        def add_cell(key, label, var, row, col, span, padx=(0, 0), widget="entry"):
            cell = tk.Frame(grid, bg=bg)
            cell.grid(row=row, column=col, columnspan=span, sticky="ew", padx=padx, pady=(0, 8))
            cell.columnconfigure(0, weight=1)
            tk.Label(cell, text=label, bg=bg, fg=T.COLORS["ink2"], font=T.f(8, True), anchor="w").pack(fill="x")
            if widget == "combo":
                w = T.SearchableCombo(cell, options=self._unit_names, textvariable=var, bg=bg)
                w.pack(fill="x", pady=(3, 0))
                self.combo = w
            else:
                w = T.entry(cell, textvariable=var)
                w.pack(fill="x", ipady=4, pady=(3, 0))
            self.entries[key] = w
            return w

        add_cell("name", "单位名称", self.var_name, 0, 0, 2, widget="combo")
        row = 1
        show_addr = self.modes["address"] != "none"
        show_contact = self.modes["contact"] != "none"
        show_phone = self.modes["phone"] != "none"
        if show_addr:
            self.addr_entry = add_cell("address", "单位地址", self.var_address, row, 0, 2)
            row += 1
        if show_contact and show_phone:
            self.contact_entry = add_cell("contact", "单位联系人", self.var_contact, row, 0, 1, padx=(0, 5))
            self.phone_entry = add_cell("phone", "单位联系电话", self.var_phone, row, 1, 1, padx=(5, 0))
            row += 1
        elif show_contact:
            self.contact_entry = add_cell("contact", "单位联系人", self.var_contact, row, 0, 2)
            row += 1
        elif show_phone:
            self.phone_entry = add_cell("phone", "单位联系电话", self.var_phone, row, 0, 2)
            row += 1
        self.var_name.trace_add("write", self._on_name_changed)
        self.set_value(value)

    def _load_units(self):
        try:
            units = db.list_units()
        except Exception:
            units = []
        all_names = [u["name"] for u in units]
        self._unit_names = list(self._allowed_names) if self._allowed_names is not None else list(all_names)
        self._units_by_key = {str(u["name"]).strip().casefold(): u for u in units}

    def update_options(self, options):
        """更新单位下拉候选（例如配额校验后过滤已满单位）。"""
        self._allowed_names = []
        if options is not None:
            for _o in options:
                _s = str(_o or "").strip()
                if _s and _s not in self._allowed_names:
                    self._allowed_names.append(_s)
        self._load_units()
        try:
            if hasattr(self.combo, "refresh_options"):
                self.combo.refresh_options(list(self._unit_names))
        except Exception:
            pass

    def _visible_keys(self):
        return [k for k in ("address", "contact", "phone") if self.modes[k] != "none"]

    def _var_for(self, key):
        return {"address": self.var_address, "contact": self.var_contact, "phone": self.var_phone}[key]

    def _on_name_changed(self, *args):
        if self._loading:
            return
        name = self.var_name.get().strip()
        unit = self._units_by_key.get(name.casefold()) if name else None
        visible = self._visible_keys()
        if unit:
            for key in visible:
                val = str(unit.get(key) or "")
                self._var_for(key).set(val)
                self._last_autofill[key] = val
            for key in ("address", "contact", "phone"):
                if key not in visible:
                    self._last_autofill[key] = ""
        else:
            for key in visible:
                last = self._last_autofill.get(key) or ""
                var = self._var_for(key)
                if last and var.get().strip() == last:
                    var.set("")
            self._last_autofill = {"address": "", "contact": "", "phone": ""}

    def set_value(self, value):
        if isinstance(value, dict):
            name = str(value.get("name") or "")
            vals = {k: str(value.get(k) or "") for k in ("address", "contact", "phone")}
        elif isinstance(value, str):
            name = value
            vals = {"address": "", "contact": "", "phone": ""}
        else:
            name = ""
            vals = {"address": "", "contact": "", "phone": ""}
        visible = self._visible_keys()
        self._loading = True
        try:
            self.var_name.set(name)
            for key in ("address", "contact", "phone"):
                self._var_for(key).set(vals[key] if key in visible else "")
        finally:
            self._loading = False
        self._last_autofill = {"address": "", "contact": "", "phone": ""}
        # 「仅显示」子项不保存到记录，编辑时从单位库带出参考值
        unit = self._units_by_key.get(name.strip().casefold()) if name.strip() else None
        if unit:
            for key in visible:
                if self.modes[key] == "display_only" and not self._var_for(key).get().strip():
                    val = str(unit.get(key) or "")
                    self._var_for(key).set(val)
                    self._last_autofill[key] = val

    def get(self):
        out = {"name": self.var_name.get().strip()}
        visible = self._visible_keys()
        for key in ("address", "contact", "phone"):
            out[key] = self._var_for(key).get().strip() if key in visible else ""
        return out

    def focus_set(self):
        try:
            self.combo.focus_set()
        except Exception:
            pass
