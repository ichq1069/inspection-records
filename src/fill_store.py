# -*- coding: utf-8 -*-
"""队员填报表单数据层：表单发布快照与版本、队员/配对码/设备令牌、离线提交收件与入库。"""
import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import applog
import db

FILL_KIND = "xf-fill-form"
FILL_SCHEMA = 1
BUNDLE_KIND = "xf-fill-bundle"
BUNDLE_SCHEMA = 1
CLOUD_META_KEY = "fill_cloud"
CLOUD_LAST_KEY = "fill_cloud_last"
PAIR_CODE_TTL_SECONDS = 10 * 60
MAX_SUBMISSION_RECORDS = 10
MAX_BATCH_BYTES = 40 * 1024 * 1024
PAIR_LOCK_KEY = "__fill_pair__"
ONLINE_WINDOW = 25        # 最近心跳在这个秒数内算“在线”
PULL_TTL_SECONDS = 60     # 主程序拉取请求的有效等待时间（秒）


class FillReject(Exception):
    """收件校验不通过（转为 rejected 结果返回给队员端）。"""

    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code
        self.message = message


def iso_now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _sha(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _err(code, message):
    return {"ok": False, "code": code, "message": message}


# ---------------------------------------------------------------------------
# 单位库与表单发布
# ---------------------------------------------------------------------------

def units_snapshot():
    out = []
    for u in db.list_units():
        out.append({"name": u.get("name") or "", "address": u.get("address") or "",
                    "contact": u.get("contact") or "", "phone": u.get("phone") or "",
                    "license_code": u.get("license_code") or ""})
    out.sort(key=lambda x: x["name"])
    return out


def ingest_member_units(local_units):
    """把队员端手动新增的单位同步到主程序单位库：不存在则新增；已存在则只补齐空字段（不覆盖管理员已有内容）。"""
    added, updated = [], []
    if not isinstance(local_units, (list, tuple)):
        return {"added": added, "updated": updated}
    for it in list(local_units)[:300]:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()[:60]
        if not name:
            continue
        try:
            contact = str(it.get("contact") or "").strip()[:40]
            phone = str(it.get("phone") or "").strip()[:40]
            address = str(it.get("address") or "").strip()[:120]
            note = str(it.get("note") or "").strip()[:200]
            lic = str(it.get("license_code") or "").strip().replace(" ", "").upper()[:40]
            existing = db.get_unit_by_name(name)
            if existing is None:
                db.create_unit(name, contact, phone, address, note or "由队员端新增", tags=[], license_code=lic)
                added.append(name)
                continue
            nc = existing.get("contact") or ""
            np = existing.get("phone") or ""
            na = existing.get("address") or ""
            nl = existing.get("license_code") or ""
            changed = False
            if not nc and contact:
                nc = contact
                changed = True
            if not np and phone:
                np = phone
                changed = True
            if not na and address:
                na = address
                changed = True
            if not nl and lic:
                nl = lic
                changed = True
            if changed:
                db.update_unit(existing["id"], name, nc, np, na, existing.get("note") or "",
                               tags=existing.get("tags") or [], license_code=nl)
                updated.append(name)
        except Exception:
            continue
    return {"added": added, "updated": updated}


def units_minimal():
    """供 JSON / 公开仓库 bundle 分发的单位库最小信息：仅 id 与名称（不含联系人、电话、地址）。"""
    out = []
    for u in db.list_units():
        nm = str(u.get("name") or "").strip()
        if not nm:
            continue
        out.append({"id": u.get("id"), "name": nm})
    out.sort(key=lambda x: x["name"])
    return out


def units_hash():
    return "sha256:" + _sha(_canon(units_snapshot()))


def _units_if_changed(client_hash):
    cur = units_hash()
    if str(client_hash or "") == cur:
        return None, cur
    return units_snapshot(), cur


def _int_or(v, default):
    try:
        if v is None or v == "":
            return int(default)
        return int(v)
    except Exception:
        return int(default)


def _field_for_publish(f):
    """把主程序模板字段整理成发布给队员的快照字段（补齐队员端需要的默认限制）。"""
    ft = f.get("type")
    out = {
        "id": f["id"], "label": f["label"], "type": ft, "required": bool(f.get("required")),
        "options": list(f.get("options") or []),
        "placeholder": f.get("placeholder") or "", "help": f.get("help") or "",
        "default": f.get("default", ""), "source": f.get("source") or "options",
    }
    if ft == "unit":
        out["unit_modes"] = db.unit_modes(f)
    if ft == "number" and f.get("auto_count_from"):
        out["auto_count_from"] = str(f.get("auto_count_from") or "")[:64]
    if f.get("hidden"):
        out["hidden"] = True
    if ft == "text" and f.get("default_from") == "member":
        out["default_from"] = "member"
    if f.get("title_field") and ft not in ("image", "file"):
        out["title_field"] = True
    if ft in ("image", "file"):
        is_img = (ft == "image")
        max_count = max(1, min(20, _int_or(f.get("max_count"), 6 if is_img else 3)))
        min_count = _int_or(f.get("min_count"), 1 if out["required"] else 0)
        out["max_count"] = max_count
        out["min_count"] = max(0, min(max_count, min_count))
        out["max_mb"] = max(1, min(25 if is_img else 20, _int_or(f.get("max_mb"), 8 if is_img else 20)))
    return out


def _form_hash(name, description, fields):
    return "sha256:" + _sha(_canon({"name": name, "description": description, "fields": fields}))


def _make_package(fid, name, description, version, h, published_at, fields, auto_sync=True):
    return {
        "kind": FILL_KIND, "schema": FILL_SCHEMA, "exported_at": iso_now(), "station": db.get_app_title(),
        "form": {"id": fid, "name": name, "description": description, "version": version,
                 "hash": h, "published_at": published_at, "fields": fields, "auto_sync": bool(auto_sync)},
    }


def _template_quota(tpl):
    """模板级单位配额（表单设计页配置）；配置无效时回退未启用，避免阻断发布。"""
    try:
        return db.normalize_unit_quota(tpl.get("unit_quota") or {}, tpl.get("fields") or [])
    except Exception:
        return db.default_unit_quota()


def _uq_sql_cols(uq):
    return (1 if uq.get("enabled") else 0, max(1, int(uq.get("per_unit") or 1)),
            json.dumps(list(uq.get("units") or []), ensure_ascii=False),
            json.dumps(list(uq.get("tags") or []), ensure_ascii=False), str(uq.get("field_id") or ""))


def publish_form(template_id, apply_unit_quota=False):
    """发布 / 更新发布：生成不可变快照；内容 hash 未变且仍在发布中则不变更版本。

    apply_unit_quota=True（来自表单设计页保存）时把模板级单位配额同步到已发布表单；
    首次发布始终使用模板级单位配额作为初始配置。
    """
    tpl = db.get_template(template_id)
    name = str(tpl.get("name") or "").strip()[:60]
    desc = str(tpl.get("description") or "").strip()[:300]
    fields = [_field_for_publish(f) for f in (tpl.get("fields") or [])]
    if not fields:
        raise ValueError("该模板还没有字段，无法发布")
    tpl_uq = _template_quota(tpl)
    qu = _uq_sql_cols(tpl_uq)
    h = _form_hash(name, desc, fields)
    now = iso_now()
    with db.connect() as c:
        row = c.execute("SELECT * FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
        if row is None:
            fid = "f_" + secrets.token_hex(6)
            pkg = _make_package(fid, name, desc, 1, h, now, fields, auto_sync=True)
            pkg_text = json.dumps(pkg, ensure_ascii=False)
            c.execute("INSERT INTO fill_forms(id, template_id, name, version, hash, package_json, published, published_at, updated_at, unit_quota_enabled, unit_quota_per_unit, unit_quota_units, unit_quota_tags, unit_field_id) VALUES (?,?,?,?,?,?,1,?,?,?,?,?,?,?)",
                      (fid, template_id, name, 1, h, pkg_text, now, now, qu[0], qu[1], qu[2], qu[3], qu[4]))
            c.execute("INSERT OR REPLACE INTO fill_form_versions(form_id, version, hash, package_json, created_at) VALUES (?,?,?,?,?)",
                      (fid, 1, h, pkg_text, now))
            return {"ok": True, "form_id": fid, "version": 1, "changed": True, "created": True, "hash": h, "unit_quota": tpl_uq}
        fid = row["id"]
        prev_version = int(row["version"])
        quota_changed = False
        if apply_unit_quota:
            old_uq = _unit_quota_public(row)
            if old_uq != tpl_uq:
                c.execute("UPDATE fill_forms SET unit_quota_enabled=?, unit_quota_per_unit=?, unit_quota_units=?, unit_quota_tags=?, unit_field_id=?, updated_at=? WHERE id=?",
                          (qu[0], qu[1], qu[2], qu[3], qu[4], now, fid))
                quota_changed = True
        if row["hash"] == h and int(row["published"]) == 1:
            return {"ok": True, "form_id": fid, "version": prev_version, "changed": False, "created": False,
                    "hash": h, "unit_quota_updated": quota_changed}
        version = prev_version + 1
        try:
            keep_auto = bool(int(row["auto_sync"])) if "auto_sync" in row.keys() else True
        except Exception:
            keep_auto = True
        pkg = _make_package(fid, name, desc, version, h, now, fields, auto_sync=keep_auto)
        pkg_text = json.dumps(pkg, ensure_ascii=False)
        c.execute("UPDATE fill_forms SET name=?, version=?, hash=?, package_json=?, published=1, published_at=?, updated_at=? WHERE id=?",
                  (name, version, h, pkg_text, now, now, fid))
        c.execute("INSERT OR REPLACE INTO fill_form_versions(form_id, version, hash, package_json, created_at) VALUES (?,?,?,?,?)",
                  (fid, version, h, pkg_text, now))
        return {"ok": True, "form_id": fid, "version": version, "changed": True, "created": False,
                "hash": h, "unit_quota_updated": quota_changed}


def withdraw_form(template_id):
    """撤回发布：不再下发给队员，但继续接收该表单已离线填写的数据。"""
    with db.connect() as c:
        row = c.execute("SELECT id, published FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
        if not row or int(row["published"]) == 0:
            return False
        c.execute("UPDATE fill_forms SET published=0, updated_at=? WHERE id=?", (iso_now(), row["id"]))
        return True


def _row_val(row, key, default=None):
    try:
        if hasattr(row, "keys"):
            if key in row.keys():
                return row[key]
        elif isinstance(row, dict):
            return row.get(key, default)
    except Exception:
        pass
    return default


def _clean_unit_list(raw):
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "[]")
        except Exception:
            raw = []
    out = []
    if not isinstance(raw, list):
        return out
    for x in raw:
        s = str(x or "").strip()
        if s and s not in out:
            out.append(s[:60])
    return out


def _quota_field_id_for_form_row(row, uq=None):
    uq = uq if isinstance(uq, dict) else _unit_quota_public(row)
    qfid = str(uq.get("field_id") or "").strip()
    if qfid:
        return qfid
    try:
        form = json.loads(row["package_json"])["form"]
        for f in (form.get("fields") or []):
            if isinstance(f, dict) and f.get("type") == "unit":
                return str(f.get("id") or "")
    except Exception:
        pass
    return ""


def _unit_quota_public(row):
    """表单当前的单位配额设置（fill_forms 当前行，不依赖版本快照）。"""
    try:
        enabled = bool(int(_row_val(row, "unit_quota_enabled", 0) or 0))
    except Exception:
        enabled = False
    try:
        per_unit = int(_row_val(row, "unit_quota_per_unit", 1) or 1)
    except Exception:
        per_unit = 1
    per_unit = max(1, min(9999, per_unit))
    units = _clean_unit_list(_row_val(row, "unit_quota_units", "[]"))
    try:
        tags = db.parse_unit_tags(_row_val(row, "unit_quota_tags", "[]"))
    except Exception:
        tags = []
    field_id = str(_row_val(row, "unit_field_id", "") or "").strip()
    return {"enabled": enabled, "per_unit": per_unit, "field_id": field_id, "units": units, "tags": tags}


def _unit_quota_resolved(uq, units_list=None):
    """单位配额实际生效名单：显式单位名单 ∪ 带任一选中标签的单位（名单和标签都不选 = 整个单位库）。"""
    return db.unit_quota_resolve_units(uq, units_list)


def _unit_quota_public_for_export(row):
    """用于 JSON / 云端 bundle 的 unit_quota：选中标签时把匹配到的单位解析进 units，App 直接用名单限制选择。"""
    uq = _unit_quota_public(row)
    if not uq.get("enabled") or not uq.get("tags"):
        return uq
    resolved, _ = _unit_quota_resolved(uq)
    return {"enabled": True, "per_unit": uq["per_unit"], "field_id": uq["field_id"],
            "units": resolved, "tags": list(uq.get("tags") or [])}


def _form_public_from_row(row):
    pkg = json.loads(row["package_json"])
    form = pkg.get("form") or {}
    form["auto_sync"] = bool(int(_row_val(row, "auto_sync", 1) or 0))
    try:
        form["notify_members"] = bool(int(_row_val(row, "notify_members", 1) or 0))
    except Exception:
        form["notify_members"] = True
    form["unit_quota"] = _unit_quota_public_for_export(row)
    return form


def list_forms_admin():
    with db.connect() as c:
        rows = c.execute(
            "SELECT f.id, f.template_id, f.name, f.version, f.hash, f.published, f.published_at, f.updated_at, "
            "f.assign_all, f.member_ids, f.quota_per_member, f.auto_sync, f.notify_members, "
            "f.unit_quota_enabled, f.unit_quota_per_unit, f.unit_quota_units, f.unit_quota_tags, f.unit_field_id, "
            "t.name AS template_name FROM fill_forms f LEFT JOIN templates t ON t.id=f.template_id "
            "ORDER BY f.updated_at DESC").fetchall()
    return [dict(r) for r in rows]


def export_package(template_id):
    """导出给队员端导入的 JSON 表单包（含当前单位库快照、单位配额设置）。"""
    with db.connect() as c:
        row = c.execute("SELECT * FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
    if row is None:
        raise ValueError("该模板尚未发布，无法导出 JSON")
    pkg = json.loads(row["package_json"])
    pkg["exported_at"] = iso_now()
    pkg["station"] = db.get_app_title()
    pkg["form"] = _form_public_from_row(row)
    pkg["units"] = units_minimal()
    return pkg


def export_bundle():
    """导出云端 / 离线分发用的 bundle：所有已发布表单 + 当前单位库快照。"""
    with db.connect() as c:
        rows = c.execute("SELECT * FROM fill_forms WHERE published=1 ORDER BY updated_at DESC, id").fetchall()
    forms = [_form_public_from_row(r) for r in rows]
    return {"kind": BUNDLE_KIND, "schema": BUNDLE_SCHEMA, "exported_at": iso_now(),
            "station": db.get_app_title(), "app_version": db.APP_VERSION,
            "forms": forms, "units": units_minimal()}


def _member_can_fill(row, member_id):
    """表单是否下发给该队员：assign_all=1 时全员；否则仅 member_ids 中的队员。"""
    try:
        if int(row["assign_all"] if row["assign_all"] is not None else 1):
            return True
        ids = json.loads(row["member_ids"] or "[]")
        return int(member_id) in [int(x) for x in ids]
    except Exception:
        return True


def quota_used(member_id, form_id):
    with db.connect() as c:
        return int(c.execute("SELECT COUNT(*) FROM fill_submissions WHERE member_id=? AND form_id=? AND status='accepted'",
                             (int(member_id), form_id)).fetchone()[0])


def check_forms(have, client_units_hash, member=None, local_units=None):
    """队员端同步检查：按指定队员过滤表单；返回高于本地版本的表单、不可填表单 id、当前有效表单 id、
    每人配额用量（quotas）、单位配额名单与用量（unit_quotas）、单位库（变更时）及 units_hash。
    local_units：队员端手动新增的单位（会先导入主程序单位库，再返回更新后的单位库与哈希）。"""
    if not isinstance(have, dict):
        have = {}
    member_id = int(member["id"]) if member else 0
    forms, withdrawn, active, quotas, unit_quotas, notify_map = [], [], [], {}, {}, {}
    local_units_res = ingest_member_units(local_units) if local_units else {"added": [], "updated": []}
    all_units = db.list_units()
    db_unit_names = sorted([str(u.get("name") or "").strip() for u in all_units if str(u.get("name") or "").strip()])
    with db.connect() as c:
        rows = c.execute("SELECT * FROM fill_forms").fetchall()
        used_map = {}
        if member_id:
            for ur in c.execute("SELECT form_id, COUNT(*) AS n FROM fill_submissions WHERE member_id=? AND status='accepted' AND conflict=0 GROUP BY form_id", (member_id,)).fetchall():
                used_map[ur["form_id"]] = int(ur["n"])
        unit_used = {}
        for ur in c.execute("SELECT form_id, unit_name, COUNT(*) AS n FROM fill_submissions WHERE status='accepted' AND conflict=0 AND unit_name<>'' GROUP BY form_id, unit_name").fetchall():
            unit_used.setdefault(ur["form_id"], {})[ur["unit_name"]] = int(ur["n"])
    for r in rows:
        fid = r["id"]
        published = int(r["published"]) == 1
        assigned = _member_can_fill(r, member_id) if member_id else True
        if (not published) or (not assigned):
            withdrawn.append(fid)
            continue
        active.append(fid)
        try:
            _notify_ok = bool(int(r["notify_members"] or 0)) if "notify_members" in r.keys() else True
        except Exception:
            _notify_ok = True
        notify_map[fid] = _notify_ok
        qlim = int(r["quota_per_member"] or 0)
        if qlim > 0 and member_id:
            quotas[fid] = {"limit": qlim, "used": int(used_map.get(fid, 0))}
        uq = _unit_quota_public(r)
        u_enabled = bool(uq["enabled"] and uq["per_unit"] > 0)
        if u_enabled:
            u_units, _u_dyn = _unit_quota_resolved(uq, all_units)
            try:
                u_used = db.unit_quota_usage_map(r["template_id"], _quota_field_id_for_form_row(r, uq), form_id=fid)
            except Exception:
                u_used = dict(unit_used.get(fid, {}))
            unit_quotas[fid] = {"enabled": True, "field_id": uq["field_id"], "limit": uq["per_unit"],
                                "units": u_units, "used": u_used, "tags": list(uq.get("tags") or [])}
        else:
            unit_quotas[fid] = {"enabled": False}
        try:
            cv = int(have.get(fid, 0) or 0)
        except Exception:
            cv = 0
        if int(r["version"]) > cv:
            try:
                form = json.loads(r["package_json"])["form"]
            except Exception:
                continue
            form["auto_sync"] = bool(int(r["auto_sync"] or 0)) if "auto_sync" in r.keys() else True
            form["notify_members"] = _notify_ok
            form["quota_limit"] = qlim
            if u_enabled:
                form["unit_quota"] = {"enabled": True, "field_id": uq["field_id"], "per_unit": uq["per_unit"],
                                      "units": u_units, "used": u_used, "tags": list(uq.get("tags") or [])}
            else:
                form["unit_quota"] = {"enabled": False}
            forms.append(form)
    units, uh = _units_if_changed(client_units_hash)
    return {"ok": True, "forms": forms, "withdrawn": withdrawn, "active": active, "quotas": quotas,
            "unit_quotas": unit_quotas, "notify_members": notify_map, "forms_ver": forms_signature(member_id),
            "units": units, "units_hash": uh, "local_units": local_units_res}


def forms_signature(member_id):
    """表单下发状态签名（版本 / 是否可填 / 推送提醒开关 / 更新时间 / 生效的单位配额名单）：心跳与 forms/check 下发，
    队员端发现签名变化即自动同步，管理员推送、更新表单或调整单位标签 / 配额后能及时同步并提醒。"""
    parts = []
    try:
        all_units = db.list_units()
    except Exception:
        all_units = []
    with db.connect() as c:
        rows = c.execute("SELECT * FROM fill_forms ORDER BY id").fetchall()
    for r in rows:
        try:
            published = 1 if int(r["published"] or 0) == 1 else 0
        except Exception:
            published = 0
        try:
            assigned = 1 if _member_can_fill(r, member_id) else 0
        except Exception:
            assigned = 1
        try:
            nf = 1 if int(r["notify_members"] if r["notify_members"] is not None else 1) else 0
        except Exception:
            nf = 1
        active = 1 if (published and assigned) else 0
        q_sig = ""
        try:
            uq = _unit_quota_public(r)
            if active and uq.get("enabled"):
                resolved, dyn = _unit_quota_resolved(uq, all_units)
                q_sig = "q" + ("d" if dyn else "") + str(len(resolved)) + ":" + hashlib.sha1("|".join(resolved).encode("utf-8")).hexdigest()[:10]
        except Exception:
            q_sig = ""
        parts.append("%s:%s:%s:%s:%s:%s" % (r["id"], r["version"], active, nf, r["updated_at"] or "", q_sig))
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def update_form_settings(template_id, assign_all=True, member_ids=None, quota_per_member=0, auto_sync=True,
                         unit_quota_enabled=None, unit_quota_per_unit=None, unit_quota_units=None, unit_field_id=None,
                         notify_members=None, unit_quota_tags=None):
    """保存单个表单的填报设置：适用队员（全部 / 指定）、每人限填份数（0=不限）、是否自动同步、
    单位配额（受检单位字段 / 每个单位限填份数 / 单位名单 + 单位标签；名单和标签都不选=使用整个单位库动态名单）。
    新增参数为 None 时保留原值（兼容旧调用）；自动同步开关变化时自动把表单版本 +1，其他设置即时生效。"""
    try:
        q = max(0, min(9999, int(quota_per_member or 0)))
    except Exception:
        q = 0
    ids = []
    for x in (member_ids or []):
        try:
            v = int(x)
            if v not in ids:
                ids.append(v)
        except Exception:
            pass
    now = iso_now()
    with db.connect() as c:
        row = c.execute("SELECT * FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
        if row is None:
            raise ValueError("请先发布表单，再设置填报范围 / 配额 / 自动同步")
        old_uq = _unit_quota_public(row)
        u_enabled = old_uq["enabled"] if unit_quota_enabled is None else bool(unit_quota_enabled)
        if unit_quota_per_unit is None:
            u_per = old_uq["per_unit"]
        else:
            try:
                u_per = int(unit_quota_per_unit or 1)
            except Exception:
                raise ValueError("每个单位限填份数应为 1–9999 的整数")
        if u_per < 1 or u_per > 9999:
            raise ValueError("每个单位限填份数应为 1–9999 的整数")
        u_units = old_uq["units"] if unit_quota_units is None else _clean_unit_list(unit_quota_units)
        if len(u_units) > 5000:
            raise ValueError("单位名单最多 5000 个")
        if unit_quota_tags is None:
            u_tags = list(old_uq.get("tags") or [])
        else:
            u_tags = db.normalize_unit_tags(unit_quota_tags, max_count=100)
        u_field = old_uq["field_id"] if unit_field_id is None else str(unit_field_id or "").strip()
        if u_enabled:
            tpl = db.get_template(template_id) or {}
            unit_fields = [f for f in (tpl.get("fields") or []) if f.get("type") == "unit"]
            allowed_ids = [str(f.get("id")) for f in unit_fields]
            if not unit_fields:
                raise ValueError("该表单没有「单位信息」字段，无法启用单位配额")
            if not u_field or u_field not in allowed_ids:
                if len(unit_fields) == 1:
                    u_field = allowed_ids[0]
                else:
                    raise ValueError("请选择用于单位配额的「单位信息」字段")
        try:
            old_auto = bool(int(row["auto_sync"])) if "auto_sync" in row.keys() else True
        except Exception:
            old_auto = True
        try:
            old_notify = bool(int(row["notify_members"])) if "notify_members" in row.keys() else True
        except Exception:
            old_notify = True
        new_notify = old_notify if notify_members is None else bool(notify_members)
        new_auto = bool(auto_sync)
        c.execute("UPDATE fill_forms SET assign_all=?, member_ids=?, quota_per_member=?, auto_sync=?, notify_members=?, "
                  "unit_quota_enabled=?, unit_quota_per_unit=?, unit_quota_units=?, unit_quota_tags=?, unit_field_id=?, updated_at=? WHERE id=?",
                  (1 if assign_all else 0, json.dumps(ids), q, 1 if new_auto else 0, 1 if new_notify else 0,
                   1 if u_enabled else 0, u_per, json.dumps(u_units, ensure_ascii=False),
                   json.dumps(u_tags, ensure_ascii=False), u_field, now, row["id"]))
        ver = int(row["version"])
        uq_public = {"enabled": u_enabled, "per_unit": u_per, "field_id": u_field, "units": u_units, "tags": u_tags}
        if old_auto != new_auto:
            pkg = json.loads(row["package_json"])
            form = pkg.get("form") or {}
            ver += 1
            form["version"] = ver
            form["auto_sync"] = new_auto
            form["unit_quota"] = uq_public
            form["published_at"] = now
            pkg["form"] = form
            pkg["exported_at"] = now
            pkg_text = json.dumps(pkg, ensure_ascii=False)
            c.execute("UPDATE fill_forms SET version=?, package_json=?, published_at=?, updated_at=? WHERE id=?",
                      (ver, pkg_text, now, now, row["id"]))
            c.execute("INSERT OR REPLACE INTO fill_form_versions(form_id, version, hash, package_json, created_at) VALUES (?,?,?,?,?)",
                      (row["id"], ver, row["hash"], pkg_text, now))
            res_out = {"ok": True, "version_bumped": True, "version": ver, "unit_quota": uq_public, "notify_members": new_notify}
        else:
            res_out = {"ok": True, "version_bumped": False, "version": ver, "unit_quota": uq_public, "notify_members": new_notify}
    if any(x is not None for x in (unit_quota_enabled, unit_quota_per_unit, unit_quota_units, unit_quota_tags, unit_field_id)):
        try:
            db.update_template_unit_quota(template_id, uq_public)
        except Exception:
            pass
    return res_out


# ---------------------------------------------------------------------------
# 队员、配对码、设备令牌
# ---------------------------------------------------------------------------

def list_members():
    with db.connect() as c:
        rows = c.execute(
            "SELECT m.id, m.name, m.remark, m.enabled, m.created_at, m.last_sync_at, "
            "(SELECT COUNT(*) FROM fill_submissions s WHERE s.member_id=m.id AND s.status='accepted') AS submission_count "
            "FROM fill_members m ORDER BY m.id").fetchall()
    return [dict(r) for r in rows]


def get_member(mid):
    with db.connect() as c:
        r = c.execute("SELECT * FROM fill_members WHERE id=?", (mid,)).fetchone()
    return dict(r) if r else None


def add_member(name, remark=""):
    name = str(name or "").strip()
    if not name:
        raise ValueError("请填写队员姓名")
    if len(name) > 30:
        raise ValueError("队员姓名不能超过 30 个字")
    remark = str(remark or "").strip()[:100]
    with db.connect() as c:
        if c.execute("SELECT 1 FROM fill_members WHERE name=?", (name,)).fetchone():
            raise ValueError("已存在同名队员：%s" % name)
        cur = c.execute("INSERT INTO fill_members(name, remark, enabled, created_at) VALUES (?,?,1,?)",
                        (name, remark, db.now_str()))
        mid = cur.lastrowid
    return get_member(mid)


def update_member(mid, name=None, remark=None, enabled=None):
    with db.connect() as c:
        row = c.execute("SELECT * FROM fill_members WHERE id=?", (mid,)).fetchone()
        if not row:
            raise ValueError("队员不存在")
        new_name = row["name"] if name is None else str(name).strip()
        if not new_name:
            raise ValueError("请填写队员姓名")
        if len(new_name) > 30:
            raise ValueError("队员姓名不能超过 30 个字")
        if new_name != row["name"]:
            if c.execute("SELECT 1 FROM fill_members WHERE name=? AND id<>?", (new_name, mid)).fetchone():
                raise ValueError("已存在同名队员：%s" % new_name)
        new_remark = row["remark"] if remark is None else str(remark).strip()[:100]
        new_enabled = int(row["enabled"]) if enabled is None else (1 if enabled else 0)
        c.execute("UPDATE fill_members SET name=?, remark=?, enabled=? WHERE id=?",
                  (new_name, new_remark, new_enabled, mid))
        if enabled is not None and not new_enabled:
            c.execute("DELETE FROM fill_pair_codes WHERE member_id=?", (mid,))
    return get_member(mid)


def delete_member(mid):
    """删除队员（仅供自检清理等内部使用；历史收件记录保留）。"""
    with db.connect() as c:
        c.execute("DELETE FROM fill_pair_codes WHERE member_id=?", (mid,))
        c.execute("DELETE FROM fill_tokens WHERE member_id=?", (mid,))
        c.execute("DELETE FROM fill_members WHERE id=?", (mid,))


def generate_pair_code(member_id):
    """生成 6 位一次性配对码（10 分钟有效），只保存哈希。"""
    with db.connect() as c:
        m = c.execute("SELECT * FROM fill_members WHERE id=?", (member_id,)).fetchone()
        if not m:
            raise ValueError("队员不存在")
        if not int(m["enabled"]):
            raise ValueError("该队员已停用，请先启用后再生成配对码")
        code = "%06d" % secrets.randbelow(1000000)
        expires = int(time.time()) + PAIR_CODE_TTL_SECONDS
        c.execute("INSERT OR REPLACE INTO fill_pair_codes(member_id, code_hash, expires_at) VALUES (?,?,?)",
                  (member_id, _sha("fillpair:" + code), str(expires)))
    return {"code": code, "ttl": PAIR_CODE_TTL_SECONDS}


def pair_member(code, device_name="", platform="", app_version=""):
    """用配对码换取设备令牌：成功返回 {ok, token, member}；失败返回 {ok:False, code, message}。"""
    code = str(code or "").strip()
    if not (len(code) == 6 and code.isdigit()):
        return _err("PAIR_CODE_INVALID", "配对码应为 6 位数字")
    ch = _sha("fillpair:" + code)
    now = time.time()
    with db.connect() as c:
        rows = c.execute("SELECT pc.member_id, pc.code_hash, pc.expires_at, m.name, m.enabled FROM fill_pair_codes pc "
                         "JOIN fill_members m ON m.id=pc.member_id").fetchall()
        hit = None
        for r in rows:
            if hmac.compare_digest(r["code_hash"], ch):
                hit = r
                break
        if hit is None:
            return _err("PAIR_CODE_INVALID", "配对码不正确，请在主程序重新查看")
        if not int(hit["enabled"]):
            return _err("MEMBER_DISABLED", "该队员已停用，请联系管理员")
        try:
            exp = float(hit["expires_at"])
        except Exception:
            exp = 0.0
        if now > exp:
            c.execute("DELETE FROM fill_pair_codes WHERE member_id=?", (hit["member_id"],))
            return _err("PAIR_CODE_EXPIRED", "配对码已过期，请在主程序重新生成")
        token = secrets.token_hex(24)
        ts = db.now_str()
        c.execute("DELETE FROM fill_pair_codes WHERE member_id=?", (hit["member_id"],))
        c.execute("INSERT INTO fill_tokens(token_hash, member_id, device_name, platform, app_version, created_at, last_used_at, revoked) VALUES (?,?,?,?,?,?,?,0)",
                  (_sha("filltoken:" + token), hit["member_id"], str(device_name or "")[:60], str(platform or "")[:10],
                   str(app_version or "")[:20], ts, ts))
        return {"ok": True, "token": token, "member": {"id": int(hit["member_id"]), "name": hit["name"]}}


def authenticate_token(token):
    """校验 Bearer 令牌，返回 (member, error_code)。member 含 token_hash / platform / device_name。"""
    token = str(token or "").strip()
    if not token:
        return None, "UNAUTHORIZED"
    th = _sha("filltoken:" + token)
    with db.connect() as c:
        row = c.execute("SELECT t.member_id, t.revoked, t.platform, t.device_name, m.name, m.enabled FROM fill_tokens t "
                        "JOIN fill_members m ON m.id=t.member_id WHERE t.token_hash=?", (th,)).fetchone()
        if not row or int(row["revoked"]):
            return None, "UNAUTHORIZED"
        if not int(row["enabled"]):
            return None, "MEMBER_DISABLED"
        c.execute("UPDATE fill_tokens SET last_used_at=? WHERE token_hash=?", (db.now_str(), th))
        return {"id": int(row["member_id"]), "name": row["name"], "token_hash": th,
                "platform": row["platform"] or "", "device_name": row["device_name"] or ""}, None


def revoke_member_tokens(member_id):
    with db.connect() as c:
        c.execute("UPDATE fill_tokens SET revoked=1 WHERE member_id=?", (member_id,))
        c.execute("DELETE FROM fill_pair_codes WHERE member_id=?", (member_id,))


def touch_member_sync(member_id):
    with db.connect() as c:
        c.execute("UPDATE fill_members SET last_sync_at=? WHERE id=?", (db.now_str(), member_id))


def _expire_pulls(c, now_ts=None):
    now_ts = int(now_ts if now_ts is not None else time.time())
    c.execute("UPDATE fill_pull_requests SET status='expired' WHERE status='pending' AND CAST(expires_at AS INTEGER) < ?", (now_ts,))


def _pull_dict(r):
    if r is None:
        return None
    return {"id": int(r["id"]), "status": r["status"], "created_at": r["created_at"],
            "responded_at": r["responded_at"], "note": r["note"] or ""}


def touch_presence(token_hash, ip="", pending_count=None, platform="", device_name=""):
    """记录设备最近一次心跳（时间戳为 epoch 秒）、IP 与待同步条数。"""
    ts = str(int(time.time()))
    with db.connect() as c:
        row = c.execute("SELECT token_hash FROM fill_tokens WHERE token_hash=?", (token_hash,)).fetchone()
        if not row:
            return False
        if pending_count is None:
            c.execute("UPDATE fill_tokens SET last_seen_at=?, last_ip=? WHERE token_hash=?",
                      (ts, str(ip or "")[:64], token_hash))
        else:
            try:
                pc = max(0, min(99999, int(pending_count)))
            except Exception:
                pc = 0
            c.execute("UPDATE fill_tokens SET last_seen_at=?, last_ip=?, pending_count=? WHERE token_hash=?",
                      (ts, str(ip or "")[:64], pc, token_hash))
    return True


def create_pull_request(token_hash):
    """管理员对在线设备发起「拉取待同步」请求；设备下次心跳收到并在本机征求队员同意。"""
    ts = int(time.time())
    with db.connect() as c:
        _expire_pulls(c, ts)
        t = c.execute("SELECT t.token_hash, t.member_id, t.revoked, t.last_seen_at, m.enabled FROM fill_tokens t "
                      "JOIN fill_members m ON m.id=t.member_id WHERE t.token_hash=?", (token_hash,)).fetchone()
        if not t or int(t["revoked"]) or not int(t["enabled"]):
            return _err("DEVICE_UNAVAILABLE", "该设备已失效或队员已停用")
        try:
            last = float(t["last_seen_at"] or 0)
        except Exception:
            last = 0
        if ts - last > ONLINE_WINDOW:
            return _err("DEVICE_OFFLINE", "该设备当前不在线（未打开队员端或已断开）")
        c.execute("UPDATE fill_pull_requests SET status='canceled' WHERE token_hash=? AND status='pending'", (token_hash,))
        cur = c.execute("INSERT INTO fill_pull_requests(member_id, token_hash, created_at, expires_at, status) VALUES (?,?,?,?,'pending')",
                        (int(t["member_id"]), token_hash, iso_now(), str(ts + PULL_TTL_SECONDS)))
        rid = cur.lastrowid
    return {"ok": True, "id": int(rid), "expires_in": PULL_TTL_SECONDS}


def poll_pull_request(token_hash):
    """设备心跳时调用：返回待回应的最新拉取请求（等待队员同意），没有则 None。"""
    ts = int(time.time())
    with db.connect() as c:
        _expire_pulls(c, ts)
        r = c.execute("SELECT * FROM fill_pull_requests WHERE token_hash=? AND status='pending' ORDER BY id DESC LIMIT 1",
                      (token_hash,)).fetchone()
        if r is None:
            return None
        try:
            exp = int(r["expires_at"])
        except Exception:
            exp = ts
        return {"id": int(r["id"]), "created_at": r["created_at"], "expires_in": max(0, exp - ts)}


def respond_pull_request(member_id, token_hash, req_id, action, uploaded=0):
    """设备回应拉取请求：accept（同意）/ reject（拒绝）/ done（同意后同步完成）。"""
    ts = int(time.time())
    action = str(action or "")
    with db.connect() as c:
        _expire_pulls(c, ts)
        try:
            rid = int(req_id)
        except Exception:
            rid = 0
        r = c.execute("SELECT * FROM fill_pull_requests WHERE id=? AND member_id=? AND token_hash=?",
                      (rid, member_id, token_hash)).fetchone()
        if r is None:
            return _err("PULL_NOT_FOUND", "拉取请求不存在")
        st = r["status"]
        now_iso = iso_now()
        if action in ("accept", "reject"):
            if st != "pending":
                return _err("PULL_BAD_STATE", "该拉取请求已处理或已过期")
            if action == "accept":
                c.execute("UPDATE fill_pull_requests SET status='accepted', responded_at=? WHERE id=?", (now_iso, rid))
                return {"ok": True, "status": "accepted"}
            c.execute("UPDATE fill_pull_requests SET status='rejected', responded_at=?, note=? WHERE id=?",
                      (now_iso, "队员已拒绝", rid))
            return {"ok": True, "status": "rejected"}
        if action == "done":
            if st not in ("accepted", "pending"):
                return _err("PULL_BAD_STATE", "该拉取请求已处理或已过期")
            try:
                up = max(0, int(uploaded or 0))
            except Exception:
                up = 0
            c.execute("UPDATE fill_pull_requests SET status='done', responded_at=?, note=? WHERE id=?",
                      (now_iso, "已上传 %d 条" % up, rid))
            return {"ok": True, "status": "done", "uploaded": up}
        return _err("PULL_BAD_ACTION", "未知操作")


def list_devices():
    """主程序「在线设备」列表：每个未撤销令牌一行（在线状态、平台、设备、IP、待同步条数、最近拉取请求状态）。"""
    ts = int(time.time())
    with db.connect() as c:
        _expire_pulls(c, ts)
        rows = c.execute(
            "SELECT t.token_hash, t.member_id, t.device_name, t.platform, t.app_version, t.last_seen_at, t.last_ip, "
            "t.pending_count, t.revoked, m.name AS member_name, m.enabled AS member_enabled "
            "FROM fill_tokens t JOIN fill_members m ON m.id=t.member_id WHERE t.revoked=0 "
            "ORDER BY m.id, CAST(t.last_seen_at AS INTEGER) DESC").fetchall()
        latest = {}
        for rr in c.execute("SELECT * FROM fill_pull_requests ORDER BY id DESC LIMIT 300").fetchall():
            if rr["token_hash"] not in latest:
                latest[rr["token_hash"]] = rr
    out = []
    for r in rows:
        try:
            last = int(float(r["last_seen_at"] or 0))
        except Exception:
            last = 0
        out.append({
            "token_hash": r["token_hash"], "member_id": int(r["member_id"]), "member_name": r["member_name"] or "",
            "enabled": bool(int(r["member_enabled"])), "device_name": r["device_name"] or "",
            "platform": r["platform"] or "", "last_seen": last, "last_ip": r["last_ip"] or "",
            "pending_count": int(r["pending_count"] or 0), "online": (ts - last) <= ONLINE_WINDOW,
            "pull": _pull_dict(latest.get(r["token_hash"])),
        })
    return out


def get_auto_import():
    v = db.get_meta("fill_auto_import")
    return True if v is None else str(v) != "0"


def set_auto_import(enabled):
    db.set_meta("fill_auto_import", "1" if enabled else "0")


def get_fill_sync_enabled():
    """队员填报同步服务是否开启（与旧版「局域网访问」开关相互独立，共用同一个 HTTP 服务与端口）。"""
    return str(db.get_meta("fill_sync_enabled", "0")) == "1"


def set_fill_sync_enabled(enabled):
    db.set_meta("fill_sync_enabled", "1" if enabled else "0")


# ---------------------------------------------------------------------------
# 云端同步：主程序把全部已发布表单打包（bundle）推送到 GitHub 仓库，APK / 网页从仓库拉取
# ---------------------------------------------------------------------------

def _load_cloud_raw():
    try:
        cfg = json.loads(db.get_meta(CLOUD_META_KEY) or "{}")
    except Exception:
        cfg = {}
    return cfg if isinstance(cfg, dict) else {}


def _clean_cloud_cfg(repo, branch="main", directory="fill-forms", filename="bundle.json"):
    repo = str(repo or "").strip().strip("/")
    if repo.startswith("https://github.com/"):
        repo = repo[len("https://github.com/"):]
    if repo.endswith(".git"):
        repo = repo[:-4]
    parts = repo.split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError("请先设置云端仓库，格式为 owner/repo（例如 ichq1069/inspection-records）")
    ok_chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
    for p in parts:
        if p in (".", "..") or any(ch not in ok_chars for ch in p):
            raise ValueError("云端仓库名格式不正确：%s" % repo[:80])
    branch = str(branch or "main").strip() or "main"
    directory = str(directory if directory is not None else "fill-forms").strip().strip("/")
    filename = str(filename if filename is not None else "bundle.json").strip().strip("/")
    if "\\" in directory or "\\" in filename or ".." in directory.split("/") or ".." in filename.split("/"):
        raise ValueError("云端目录 / 文件名格式不正确")
    if any(ch in (directory + filename) for ch in " \t\r\n"):
        raise ValueError("云端目录 / 文件名不能包含空白字符")
    if not filename:
        raise ValueError("请填写云端文件名（例如 bundle.json）")
    if len(repo) > 140 or len(branch) > 80 or len(directory) > 120 or len(filename) > 80:
        raise ValueError("云端设置过长")
    if any(ch in branch for ch in " \t\r\n"):
        raise ValueError("分支名不能包含空白字符")
    return repo, branch, directory, filename


def _github_contents_url(repo, path, ref=None):
    qpath = "/".join(urllib.parse.quote(seg, safe="") for seg in str(path).split("/") if seg)
    url = "https://api.github.com/repos/%s/contents/%s" % (repo, qpath)
    if ref:
        url += "?ref=" + urllib.parse.quote(str(ref), safe="")
    return url


def _cloud_urls(cfg):
    repo = str(cfg.get("repo") or "").strip().strip("/")
    branch = str(cfg.get("branch") or "main").strip() or "main"
    directory = str(cfg.get("dir") if cfg.get("dir") is not None else "fill-forms").strip().strip("/")
    filename = str(cfg.get("file") or "bundle.json").strip().strip("/")
    path = "/".join([x for x in (directory, filename) if x])
    if not repo:
        return {"repo": "", "branch": branch, "dir": directory, "file": filename, "path": path, "raw_url": "", "api_url": ""}
    qpath = "/".join(urllib.parse.quote(seg, safe="") for seg in path.split("/") if seg)
    raw_url = "https://raw.githubusercontent.com/%s/%s/%s" % (repo, urllib.parse.quote(branch, safe=""), qpath)
    api_url = _github_contents_url(repo, path, ref=branch)
    return {"repo": repo, "branch": branch, "dir": directory, "file": filename, "path": path,
            "raw_url": raw_url, "api_url": api_url}


def get_cloud_settings():
    """云端设置（不返回令牌明文，只给 has_token）：用于主程序界面与下发给队员端的 station 信息。"""
    raw = _load_cloud_raw()
    repo = str(raw.get("repo") or "").strip()
    branch = str(raw.get("branch") or "main").strip() or "main"
    directory = str(raw.get("dir") if raw.get("dir") is not None else "fill-forms").strip().strip("/")
    filename = str(raw.get("file") or "bundle.json").strip().strip("/")
    token = str(raw.get("token") or "").strip()
    urls = _cloud_urls({"repo": repo.strip("/"), "branch": branch, "dir": directory, "file": filename})
    last = {}
    try:
        raw_last = db.get_meta(CLOUD_LAST_KEY)
        last = json.loads(raw_last) if raw_last else {}
    except Exception:
        last = {}
    if not isinstance(last, dict):
        last = {}
    return {"configured": bool(urls["repo"]), "repo": urls["repo"], "branch": urls["branch"],
            "dir": urls["dir"], "file": urls["file"], "path": urls["path"],
            "raw_url": urls["raw_url"], "api_url": urls["api_url"],
            "has_token": bool(token), "last_push": last,
            "notice_text": str(raw.get("notice_text") or ""),
            "notice_updated_at": str(raw.get("notice_updated_at") or "")}


def set_cloud_settings(repo, branch="main", dir="fill-forms", file="bundle.json", token=None, clear_token=False,
                       notice_text=None):
    """保存云端仓库设置。token=None 或留空表示保持原令牌不变；clear_token=True 清除令牌；
    notice_text 非 None 时保存云端公告（内容有变化才更新 notice_updated_at，随 bundle 推送给 App 弹窗提醒）。"""
    repo, branch, directory, filename = _clean_cloud_cfg(repo, branch, dir, file)
    raw = _load_cloud_raw()
    tok = str(raw.get("token") or "").strip()
    if clear_token:
        tok = ""
    elif token is not None and str(token).strip():
        tok = str(token).strip()
        if any(ch in tok for ch in " \t\r\n"):
            raise ValueError("令牌不能包含空白字符")
        if len(tok) > 300:
            raise ValueError("令牌过长")
    old_notice = str(raw.get("notice_text") or "")
    old_notice_at = str(raw.get("notice_updated_at") or "")
    if notice_text is None:
        ntext, ntime = old_notice, old_notice_at
    else:
        ntext = str(notice_text or "").strip()[:2000]
        ntime = iso_now() if ntext != old_notice else old_notice_at
        if not ntext:
            ntime = "" if not old_notice else old_notice_at
    cfg = {"repo": repo, "branch": branch, "dir": directory, "file": filename, "token": tok,
           "notice_text": ntext, "notice_updated_at": ntime}
    db.set_meta(CLOUD_META_KEY, json.dumps(cfg, ensure_ascii=False))
    return get_cloud_settings()


def _gh_api(url, method="GET", body=None, token="", allow_404=False):
    hdrs = {"Accept": "application/vnd.github+json",
            "User-Agent": "inspection-records/%s" % db.APP_VERSION,
            "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        hdrs["Authorization"] = "Bearer " + token
    data_bytes = None
    if body is not None:
        data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data_bytes, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read()
            try:
                data = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                data = {}
            return resp.status, data
    except urllib.error.HTTPError as e:
        if allow_404 and e.code == 404:
            return 404, {}
        detail = ""
        try:
            detail = json.loads(e.read().decode("utf-8") or "{}").get("message") or ""
        except Exception:
            detail = ""
        if e.code == 401:
            friendly = "GitHub 令牌无效或已过期，请重新填写令牌"
        elif e.code == 403:
            friendly = "GitHub 拒绝访问：令牌缺少仓库写入权限（细粒度 PAT 需 Contents: Read and write）或触发了限流"
        elif e.code == 404:
            friendly = "仓库 / 分支不存在，或令牌没有该仓库的访问权限"
        elif e.code == 409:
            friendly = "云端文件冲突，请稍后重试"
        elif e.code == 422:
            friendly = "GitHub 拒绝写入（请检查分支是否存在、文件路径是否合法）"
        else:
            friendly = "GitHub API 返回 %s" % e.code
        raise ValueError(friendly + ("：" + detail[:160] if detail else ""))
    except Exception as e:
        raise ValueError("连接 GitHub 失败：%s" % e)


def export_cloud_todos():
    """供云端 bundle 分发的待办通知：仅启用的待办（不含完成回执；指定队员用 member_ids 过滤）。"""
    with db.connect() as c:
        rows = c.execute("SELECT * FROM fill_todos WHERE enabled=1 ORDER BY id").fetchall()
    out = []
    for r in rows:
        try:
            ids = [int(x) for x in json.loads(r["member_ids"] or "[]")]
        except Exception:
            ids = []
        out.append({"id": int(r["id"]), "title": r["title"] or "", "content": r["content"] or "",
                    "due_at": r["due_at"] or "", "member_ids": ids, "all_members": len(ids) == 0,
                    "updated_at": r["updated_at"] or ""})
    return out


def push_bundle_to_cloud():
    """把当前全部已发布表单 + 单位库快照 + 云端公告 + 启用中的待办通知推送到 GitHub 仓库（Contents API 新建或更新文件）。"""
    raw = _load_cloud_raw()
    repo, branch, directory, filename = _clean_cloud_cfg(
        raw.get("repo"), raw.get("branch"), raw.get("dir", "fill-forms"), raw.get("file", "bundle.json"))
    token = str(raw.get("token") or "").strip()
    urls = _cloud_urls({"repo": repo, "branch": branch, "dir": directory, "file": filename})
    bundle = export_bundle()
    if not bundle["forms"]:
        raise ValueError("当前没有已发布的表单，请先发布至少一个表单再推送到云端")
    bundle["announcement"] = {"text": str(raw.get("notice_text") or "").strip(),
                              "updated_at": str(raw.get("notice_updated_at") or "")}
    bundle["todos"] = export_cloud_todos()
    text = json.dumps(bundle, ensure_ascii=False, indent=1)
    raw_bytes = text.encode("utf-8")
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise ValueError("bundle 超过 5 MB，请精简单位库后再推送")
    content_b64 = base64.b64encode(raw_bytes).decode("ascii")
    st, info = _gh_api(urls["api_url"], "GET", token=token, allow_404=True)
    sha = info.get("sha") if st == 200 else None
    put_url = _github_contents_url(repo, urls["path"])
    payload = {
        "message": "chore(fill): 更新队员填报表单 bundle（%s，%d 个表单）" % (time.strftime("%Y-%m-%d %H:%M"), len(bundle["forms"])),
        "content": content_b64,
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha
    st2, resp = _gh_api(put_url, "PUT", body=payload, token=token)
    if st2 not in (200, 201):
        raise ValueError("GitHub 写入失败（HTTP %s）" % st2)
    commit = str((resp.get("commit") or {}).get("sha") or "")
    html_url = str((resp.get("content") or {}).get("html_url") or "")
    last = {"time": iso_now(), "commit": commit[:40], "html_url": html_url,
            "raw_url": urls["raw_url"], "api_url": urls["api_url"],
            "forms": len(bundle["forms"]), "units": len(bundle["units"]),
            "todos": len(bundle["todos"]), "notice_updated_at": bundle["announcement"]["updated_at"],
            "size": len(raw_bytes)}
    db.set_meta(CLOUD_LAST_KEY, json.dumps(last, ensure_ascii=False))
    return {"ok": True, "repo": repo, "branch": branch, "path": urls["path"],
            "raw_url": urls["raw_url"], "api_url": urls["api_url"], "html_url": html_url,
            "commit": commit[:40], "forms": len(bundle["forms"]), "units": len(bundle["units"]),
            "todos": len(bundle["todos"]), "size": len(raw_bytes), "created": sha is None}


# ---------------------------------------------------------------------------
# 队员待办事项（主程序发布 / 队员端同步 + 完成回执）
# ---------------------------------------------------------------------------

def _todo_ids_json(member_ids):
    ids = []
    for x in (member_ids or []):
        try:
            v = int(x)
            if v not in ids:
                ids.append(v)
        except Exception:
            pass
    return ids


def _todo_public(row, done_at=None):
    try:
        ids = [int(x) for x in json.loads(row["member_ids"] or "[]")]
    except Exception:
        ids = []
    return {"id": int(row["id"]), "title": row["title"] or "", "content": row["content"] or "",
            "due_at": row["due_at"] or "", "member_ids": ids, "all_members": len(ids) == 0,
            "enabled": bool(int(row["enabled"] or 0)), "created_at": row["created_at"] or "",
            "updated_at": row["updated_at"] or "",
            "done": bool(done_at), "done_at": done_at or ""}


def _todo_assigned(row, member_id):
    try:
        ids = [int(x) for x in json.loads(row["member_ids"] or "[]")]
    except Exception:
        ids = []
    return (not ids) or (int(member_id) in ids)


def _todo_admin_by_id(todo_id):
    with db.connect() as c:
        row = c.execute("SELECT * FROM fill_todos WHERE id=?", (int(todo_id),)).fetchone()
        if row is None:
            return None
        members = {int(m["id"]): m["name"] for m in c.execute("SELECT id, name FROM fill_members").fetchall()}
        done_n = int(c.execute("SELECT COUNT(*) FROM fill_todo_receipts WHERE todo_id=? AND done_at<>''", (int(todo_id),)).fetchone()[0])
        enabled_members = int(c.execute("SELECT COUNT(*) FROM fill_members WHERE enabled=1").fetchone()[0])
    d = _todo_public(row)
    ids = d["member_ids"]
    d["member_names"] = "全部队员" if not ids else "、".join(members.get(i, "#%d" % i) for i in ids)
    d["assign_count"] = enabled_members if not ids else len(ids)
    d["done_count"] = done_n
    return d


def list_todos_admin():
    with db.connect() as c:
        rows = c.execute("SELECT * FROM fill_todos ORDER BY id DESC").fetchall()
        members = {int(m["id"]): m["name"] for m in c.execute("SELECT id, name FROM fill_members").fetchall()}
        done_map = {int(r["todo_id"]): int(r["n"]) for r in c.execute(
            "SELECT todo_id, COUNT(*) AS n FROM fill_todo_receipts WHERE done_at<>'' GROUP BY todo_id").fetchall()}
        enabled_members = int(c.execute("SELECT COUNT(*) FROM fill_members WHERE enabled=1").fetchone()[0])
    out = []
    for r in rows:
        d = _todo_public(r)
        ids = d["member_ids"]
        d["member_names"] = "全部队员" if not ids else "、".join(members.get(i, "#%d" % i) for i in ids)
        d["assign_count"] = enabled_members if not ids else len(ids)
        d["done_count"] = int(done_map.get(int(r["id"]), 0))
        out.append(d)
    return out


def _check_todo_due(due_at):
    due = str(due_at or "").strip()[:10]
    if due:
        try:
            datetime.strptime(due, "%Y-%m-%d")
        except Exception:
            raise ValueError("截止日期格式应为 YYYY-MM-DD（可留空）")
    return due


def create_todo(title, content="", due_at="", member_ids=None, enabled=True):
    title = str(title or "").strip()
    if not title:
        raise ValueError("请填写待办标题")
    if len(title) > 80:
        raise ValueError("待办标题不能超过 80 个字")
    content = str(content or "").strip()[:1000]
    due = _check_todo_due(due_at)
    ids = _todo_ids_json(member_ids)
    ts = iso_now()
    with db.connect() as c:
        cur = c.execute("INSERT INTO fill_todos(title, content, due_at, member_ids, enabled, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                        (title, content, due, json.dumps(ids), 1 if enabled else 0, ts, ts))
        tid = cur.lastrowid
    return _todo_admin_by_id(tid)


def update_todo(todo_id, title, content="", due_at="", member_ids=None, enabled=True):
    title = str(title or "").strip()
    if not title:
        raise ValueError("请填写待办标题")
    if len(title) > 80:
        raise ValueError("待办标题不能超过 80 个字")
    content = str(content or "").strip()[:1000]
    due = _check_todo_due(due_at)
    ids = _todo_ids_json(member_ids)
    ts = iso_now()
    with db.connect() as c:
        row = c.execute("SELECT id FROM fill_todos WHERE id=?", (int(todo_id),)).fetchone()
        if row is None:
            raise ValueError("待办事项不存在或已被删除")
        c.execute("UPDATE fill_todos SET title=?, content=?, due_at=?, member_ids=?, enabled=?, updated_at=? WHERE id=?",
                  (title, content, due, json.dumps(ids), 1 if enabled else 0, ts, int(todo_id)))
    return _todo_admin_by_id(todo_id)


def delete_todo(todo_id):
    try:
        tid = int(todo_id)
    except Exception:
        return False
    with db.connect() as c:
        c.execute("DELETE FROM fill_todo_receipts WHERE todo_id=?", (tid,))
        cur = c.execute("DELETE FROM fill_todos WHERE id=?", (tid,))
        return (cur.rowcount or 0) > 0


def todos_for_member(member_id):
    with db.connect() as c:
        rows = c.execute("SELECT * FROM fill_todos WHERE enabled=1").fetchall()
        receipts = {int(r["todo_id"]): (r["done_at"] or "") for r in c.execute(
            "SELECT todo_id, done_at FROM fill_todo_receipts WHERE member_id=?", (int(member_id),)).fetchall()}
    items = []
    for r in rows:
        if not _todo_assigned(r, member_id):
            continue
        d = _todo_public(r, receipts.get(int(r["id"]), ""))
        items.append(d)
    items.sort(key=lambda x: (1 if x["done"] else 0, x["due_at"] or "9999-12-31", -int(x["id"])))
    return items


def todos_signature(member_id):
    items = todos_for_member(member_id)
    slim = []
    for it in items:
        slim.append({"id": it["id"], "title": it["title"], "content": it["content"], "due_at": it["due_at"],
                     "updated_at": it["updated_at"], "done": it["done"], "done_at": it["done_at"]})
    return "sha256:" + _sha(_canon(slim))


def mark_todo_done(member_id, todo_id, done=True):
    try:
        tid = int(todo_id)
    except Exception:
        return _err("TODO_NOT_FOUND", "待办事项不存在")
    with db.connect() as c:
        row = c.execute("SELECT * FROM fill_todos WHERE id=?", (tid,)).fetchone()
        if row is None or not int(row["enabled"] or 0) or not _todo_assigned(row, member_id):
            return _err("TODO_NOT_FOUND", "待办事项不存在或未分配给该队员")
        if done:
            c.execute("INSERT OR REPLACE INTO fill_todo_receipts(todo_id, member_id, done_at) VALUES (?,?,?)",
                      (tid, int(member_id), iso_now()))
        else:
            c.execute("DELETE FROM fill_todo_receipts WHERE todo_id=? AND member_id=?", (tid, int(member_id)))
    items = todos_for_member(member_id)
    item = next((x for x in items if x["id"] == tid), None)
    return {"ok": True, "item": item, "ver": todos_signature(member_id)}


# ---------------------------------------------------------------------------
# 配额完成情况（主程序查看：单位配额 / 每人配额）
# ---------------------------------------------------------------------------

def quota_progress(template_id):
    with db.connect() as c:
        row = c.execute("SELECT * FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
        if row is None:
            raise ValueError("请先发布表单，再查看配额完成情况")
        fid = row["id"]
        uq = _unit_quota_public(row)
        db_units = db.list_units()
        _qp_fid = _quota_field_id_for_form_row(row, uq)
        subs = c.execute(
            "SELECT record_uid, member_id, member_name, unit_name, record_id, filled_at, received_at, revised_at "
            "FROM fill_submissions WHERE form_id=? AND status='accepted' ORDER BY received_at DESC, rowid DESC",
            (fid,)).fetchall()
        recs = c.execute(
            "SELECT id, data, created_at, updated_at FROM records WHERE template_id=? AND deleted_at IS NULL AND pending=0 ORDER BY id DESC",
            (template_id,)).fetchall()
    configured_names, qu_dynamic = _unit_quota_resolved(uq, db_units)
    try:
        _qp_usage = db.unit_quota_usage_map(template_id, _qp_fid, form_id=fid) if _qp_fid else {}
    except Exception:
        _qp_usage = {}
    stats = {}
    for nm in configured_names:
        if nm not in stats:
            stats[nm] = {"name": nm, "used": 0, "entries": []}
    _qp_entry_ids = set()
    with db.connect() as _qpc:
        _qp_deleted = set()
        for _dr in _qpc.execute("SELECT id FROM records WHERE template_id=? AND deleted_at IS NOT NULL", (template_id,)).fetchall():
            try:
                _qp_deleted.add(int(_dr["id"]))
            except Exception:
                pass
    for s in subs:
        un = str(s["unit_name"] or "").strip()
        if not un:
            continue
        if un not in stats:
            stats[un] = {"name": un, "used": 0, "entries": []}
        try:
            _srid = int(s["record_id"]) if s["record_id"] is not None else 0
        except Exception:
            _srid = 0
        if _srid and _srid in _qp_deleted:
            continue  # 对应记录已移入回收站：不占名额，也不展示为已完成
        stats[un]["entries"].append({"record_id": s["record_id"], "member_name": s["member_name"] or "",
                                     "filled_at": s["filled_at"] or "", "record_uid": s["record_uid"]})
        if _srid:
            _qp_entry_ids.add(_srid)
    for rr in recs:
        try:
            _rrid = int(rr["id"])
        except Exception:
            continue
        try:
            _rd = json.loads(rr["data"] or "{}")
        except Exception:
            _rd = {}
        _run = db.quota_unit_name_from_data(_qp_fid, _rd)
        if not _run:
            continue
        if _run not in stats:
            stats[_run] = {"name": _run, "used": 0, "entries": []}
        if _rrid not in _qp_entry_ids:
            stats[_run]["entries"].append({"record_id": _rrid, "member_name": "主程序",
                                            "filled_at": "", "record_uid": ""})
            _qp_entry_ids.add(_rrid)
    for _nm, _st in stats.items():
        _st["used"] = int(_qp_usage.get(_nm, 0)) if _qp_usage else len(_st["entries"])
    _qp_total = sum(int(v) for v in _qp_usage.values()) if _qp_usage else len(subs)
    per = int(uq["per_unit"] or 1) if uq["enabled"] else 0
    configured_set = set(configured_names)
    units = list(stats.values())
    for x in units:
        x["full"] = bool(uq["enabled"] and per > 0 and x["used"] >= per)
        x["in_list"] = x["name"] in configured_set
    units.sort(key=lambda x: (0 if x["used"] == 0 else 1, x["name"]))
    filled_configured = sum(1 for nm in configured_names if stats.get(nm, {}).get("used", 0) > 0)
    full_configured = sum(1 for nm in configured_names if per > 0 and stats.get(nm, {}).get("used", 0) >= per)
    all_members = {int(m["id"]): m for m in list_members()}
    try:
        assign_all = bool(int(row["assign_all"] if row["assign_all"] is not None else 1))
    except Exception:
        assign_all = True
    try:
        wanted = set(int(x) for x in json.loads(row["member_ids"] or "[]"))
    except Exception:
        wanted = set()
    used_by_member = {}
    for s in subs:
        try:
            mid = int(s["member_id"])
        except Exception:
            continue
        used_by_member[mid] = used_by_member.get(mid, 0) + 1
    qlim = int(row["quota_per_member"] or 0)
    member_stats = []
    for mid, m in all_members.items():
        if not assign_all and mid not in wanted:
            continue
        if not int(m.get("enabled") or 0) and mid not in used_by_member:
            continue
        used = int(used_by_member.get(mid, 0))
        member_stats.append({"member_id": mid, "name": m.get("name") or "", "used": used, "limit": qlim,
                             "full": bool(qlim > 0 and used >= qlim)})
    member_stats.sort(key=lambda x: (-x["used"], x["name"]))
    return {"form_id": fid, "template_id": int(template_id), "form_name": row["name"] or "",
            "version": int(row["version"] or 1), "published": bool(int(row["published"] or 0)),
            "unit_quota": {"enabled": bool(uq["enabled"]), "per_unit": per, "field_id": uq["field_id"],
                           "configured_units": uq["units"], "tags": list(uq.get("tags") or []), "dynamic": qu_dynamic},
            "units": units, "units_total": len(configured_names), "units_filled": filled_configured,
            "units_full": full_configured, "accepted_total": _qp_total,
            "member_quota": {"assign_all": assign_all, "quota_per_member": qlim},
            "members": member_stats}


def quota_stats(template_id):
    """配额统计表数据：按配额名单原顺序返回每个单位的已完成 / 未完成数与记录明细。

    返回 rows 顺序：先按配额名单原顺序（显式名单顺序 + 标签匹配单位），
    再追加名单外已填写的单位；未填写的单位也会占一行（entries 为空），便于导出对齐。
    """
    prog = quota_progress(template_id)
    uq = prog.get("unit_quota") or {}
    if not uq.get("enabled"):
        return {"enabled": False, "ok": True, "form_id": prog.get("form_id"), "template_id": prog.get("template_id"),
                "form_name": prog.get("form_name") or "", "version": prog.get("version") or 1,
                "published": bool(prog.get("published")), "unit_quota": uq, "fields": [], "unit_field_id": "",
                "summary": {"total_units": 0, "completed_units": 0, "unfinished_units": 0, "per_unit": 0,
                            "completed_count": 0, "unfinished_count": 0, "total_entries": 0, "extra_units": 0},
                "rows": []}
    try:
        tpl = db.get_template(template_id)
    except Exception:
        tpl = {"fields": []}
    fields = [dict(f) for f in (tpl.get("fields") or []) if isinstance(f, dict)]
    unit_fid = str(uq.get("field_id") or "").strip()
    if not unit_fid:
        try:
            unit_fid = str((db.unit_quota_field(tpl) or {}).get("id") or "")
        except Exception:
            unit_fid = ""
    per = max(1, int(uq.get("per_unit") or 1))
    cfg = {"enabled": True, "field_id": unit_fid, "per_unit": per,
           "units": list(uq.get("configured_units") or []), "tags": list(uq.get("tags") or [])}
    try:
        ordered_names, dynamic = db.unit_quota_resolve_units(cfg, db.list_units())
    except Exception:
        ordered_names, dynamic = list(uq.get("configured_units") or []), bool(uq.get("dynamic"))
    by_name = {}
    for u in (prog.get("units") or []):
        nm = str(u.get("name") or "").strip()
        if nm and nm not in by_name:
            by_name[nm] = u
    # 读取记录完整内容用于明细（已删除 / 回收站记录不参与）
    rec_map = {}
    try:
        with db.connect() as rc:
            for rr in rc.execute("SELECT id, data, created_at, updated_at FROM records WHERE template_id=? AND deleted_at IS NULL",
                                 (int(template_id),)).fetchall():
                try:
                    rid = int(rr["id"])
                except Exception:
                    continue
                try:
                    rd = json.loads(rr["data"] or "{}")
                except Exception:
                    rd = {}
                rec_map[rid] = {"data": rd if isinstance(rd, dict) else {},
                                "created_at": rr["created_at"] or "", "updated_at": rr["updated_at"] or ""}
    except Exception:
        rec_map = {}
    rows = []
    seen = set()

    def _build_row(nm, in_list):
        u = by_name.get(nm) or {"name": nm, "used": 0, "entries": []}
        used = int(u.get("used") or 0)
        entries_out = []
        for e in (u.get("entries") or []):
            ee = dict(e)
            try:
                rid = int(e.get("record_id")) if e.get("record_id") not in (None, "") else 0
            except Exception:
                rid = 0
            rm = rec_map.get(rid) if rid else None
            ee["record_id"] = rid or ee.get("record_id")
            ee["data"] = dict(rm["data"]) if rm else {}
            if not ee.get("filled_at") and rm:
                ee["filled_at"] = rm.get("created_at") or rm.get("updated_at") or ""
            ee["created_at"] = (rm or {}).get("created_at") or ""
            ee["updated_at"] = (rm or {}).get("updated_at") or ""
            entries_out.append(ee)
        full = bool(per > 0 and used >= per)
        unfinished = max(0, per - used) if per > 0 else 0
        if full:
            status = "已完成"
        elif used > 0:
            status = "部分完成"
        else:
            status = "未完成"
        if not in_list:
            status += "（名单外）"
        return {"name": nm, "in_list": bool(in_list), "used": used, "limit": per, "completed": full,
                "status": status, "unfinished_count": unfinished, "entries": entries_out}

    for nm in ordered_names:
        nm = str(nm or "").strip()
        if not nm or nm in seen:
            continue
        seen.add(nm)
        rows.append(_build_row(nm, True))
    for u in (prog.get("units") or []):
        nm = str(u.get("name") or "").strip()
        if not nm or nm in seen:
            continue
        seen.add(nm)
        rows.append(_build_row(nm, False))
    configured_rows = [r for r in rows if r["in_list"]]
    completed_units = sum(1 for r in configured_rows if r["completed"])
    unfinished_units = len(configured_rows) - completed_units
    completed_count = sum(int(r["used"]) for r in rows)
    unfinished_count = sum(int(r["unfinished_count"]) for r in configured_rows)
    total_entries = sum(len(r["entries"]) for r in rows)
    return {"enabled": True, "ok": True, "form_id": prog.get("form_id"), "template_id": prog.get("template_id"),
            "form_name": prog.get("form_name") or "", "version": prog.get("version") or 1,
            "published": bool(prog.get("published")),
            "unit_quota": {"enabled": True, "per_unit": per, "field_id": unit_fid,
                           "configured_units": list(uq.get("configured_units") or []),
                           "tags": list(uq.get("tags") or []), "dynamic": bool(dynamic)},
            "fields": fields, "unit_field_id": unit_fid,
            "summary": {"total_units": len(configured_rows), "completed_units": completed_units,
                        "unfinished_units": unfinished_units, "per_unit": per,
                        "completed_count": completed_count, "unfinished_count": unfinished_count,
                        "total_entries": total_entries,
                        "extra_units": sum(1 for r in rows if not r["in_list"])},
            "rows": rows}


def is_published(template_id):
    with db.connect() as c:
        return c.execute("SELECT 1 FROM fill_forms WHERE template_id=? AND published=1", (template_id,)).fetchone() is not None


def find_submission_by_record(record_id):
    try:
        rid = int(record_id)
    except Exception:
        return None
    with db.connect() as c:
        r = c.execute("SELECT record_uid, member_name, status FROM fill_submissions WHERE record_id=? AND status='accepted' ORDER BY received_at DESC LIMIT 1",
                      (rid,)).fetchone()
    return dict(r) if r else None


def return_pending_record(record_id, reason=""):
    """管理员在「待确认入库」拒绝一条队员同步记录：退回给该队员设备并附原因，供其修改后重新提交。"""
    reason = str(reason or "").strip()[:200] or "管理员未通过，请核对后修改并重新提交"
    ts = iso_now()
    try:
        rid = int(record_id)
    except Exception:
        return False
    with db.connect() as c:
        r = c.execute("SELECT record_uid FROM fill_submissions WHERE record_id=? AND status='accepted' ORDER BY received_at DESC LIMIT 1",
                      (rid,)).fetchone()
        if r is None:
            return False
        c.execute("UPDATE fill_submissions SET status='returned', return_reason=?, returned_at=?, return_seen=0 WHERE record_uid=?",
                  (reason, ts, r["record_uid"]))
        return True


def _attachment_meta_for_return(uid):
    try:
        m = db.get_attachment_meta(uid)
    except Exception:
        m = None
    if not m:
        return None
    return {"uid": m.get("uid") or uid, "name": m.get("filename") or m.get("name") or "附件",
            "mime": m.get("mime") or "", "size": int(m.get("size") or 0),
            "width": int(m.get("width") or 0), "height": int(m.get("height") or 0), "remote": True}


def returns_for_member(member_id):
    """设备同步时拉取「管理员退回、尚未送达设备」的记录：含退回原因、表单快照与可直接重提的 data。
    附件字段返回主程序已保存的附件元数据（带 remote 标记），设备修改重提时无需重新上传未改动的附件。"""
    with db.connect() as c:
        rows = c.execute("SELECT * FROM fill_submissions WHERE member_id=? AND status='returned' ORDER BY returned_at, received_at",
                         (member_id,)).fetchall()
    items = []
    for r in rows:
        form = None
        try:
            with db.connect() as cc:
                vrow = cc.execute("SELECT package_json FROM fill_form_versions WHERE form_id=? AND version=?",
                                  (r["form_id"], r["form_version"])).fetchone()
                if vrow is None:
                    vrow = cc.execute("SELECT package_json FROM fill_form_versions WHERE form_id=? ORDER BY version DESC LIMIT 1",
                                      (r["form_id"],)).fetchone()
            if vrow is not None:
                form = json.loads(vrow["package_json"]).get("form")
        except Exception:
            form = None
        data = {}
        try:
            if r["record_id"]:
                rec = db.get_record(int(r["record_id"]))
                rdata = rec.get("data") or {}
                fields = (form or {}).get("fields") or []
                for f in fields:
                    fid, ft = f.get("id"), f.get("type")
                    if fid not in rdata:
                        continue
                    v = rdata.get(fid)
                    if ft in ("image", "file"):
                        metas = []
                        if isinstance(v, list):
                            for uid in v:
                                m = _attachment_meta_for_return(str(uid))
                                if m:
                                    metas.append(m)
                        data[fid] = metas
                    else:
                        data[fid] = v
        except Exception:
            data = {}
        if not data:
            try:
                data = json.loads(r["data_json"] or "{}")
            except Exception:
                data = {}
        items.append({"record_uid": r["record_uid"], "form_id": r["form_id"], "form_version": int(r["form_version"]),
                      "form_name": r["form_name"] or "", "reason": r["return_reason"] or "",
                      "returned_at": r["returned_at"] or "", "filled_at": r["filled_at"] or "",
                      "data": data, "form": form})
    return items


def returns_unseen_count(member_id):
    """尚未送达设备（return_seen=0）的退回记录数：供心跳触发队员端拉取 / 提醒。"""
    with db.connect() as c:
        return int(c.execute("SELECT COUNT(*) FROM fill_submissions WHERE member_id=? AND status='returned' AND return_seen=0",
                             (int(member_id),)).fetchone()[0])


def _form_snapshot_for(form_id, version):
    """取指定版本的不可变表单快照；旧版本缺失时回退最新并返回 fallback 标记。"""
    with db.connect() as cc:
        vrow = cc.execute("SELECT package_json FROM fill_form_versions WHERE form_id=? AND version=?",
                          (form_id, version)).fetchone()
        fallback = False
        if vrow is None:
            vrow = cc.execute("SELECT package_json FROM fill_form_versions WHERE form_id=? ORDER BY version DESC LIMIT 1",
                              (form_id,)).fetchone()
            fallback = vrow is not None
    if vrow is None:
        return None, True
    try:
        return json.loads(vrow["package_json"]).get("form"), fallback
    except Exception:
        return None, True


def my_submissions(member_id, limit=500):
    """返回某队员已入库（accepted）的提交记录，供 App 重装 / 换机后经局域网拉回「我的记录」。
    附件字段转换为带 remote 标记的附件元数据（可查看文件名 / 大小，编辑时无需重新上传未改动附件）；
    若记录已被管理员移入回收站或彻底删除，仍返回最后一次接收的数据并标记 record_deleted。"""
    try:
        lim = max(1, min(1000, int(limit or 500)))
    except Exception:
        lim = 500
    with db.connect() as c:
        rows = c.execute(
            "SELECT s.*, r.data AS rec_data, r.updated_at AS rec_updated_at, r.pending AS rec_pending, "
            "r.deleted_at AS rec_deleted_at FROM fill_submissions s LEFT JOIN records r ON r.id = s.record_id "
            "WHERE s.member_id=? AND (s.status='accepted' OR s.conflict=2) "
            "ORDER BY COALESCE(NULLIF(s.revised_at,''), s.received_at) DESC, s.rowid DESC LIMIT ?",
            (int(member_id), lim)).fetchall()
    items = []
    for r in rows:
        fid_v = int(r["form_version"] or 0)
        form, fallback = _form_snapshot_for(r["form_id"], fid_v)
        fields = (form or {}).get("fields") or []
        rec_data = None
        if r["rec_data"] is not None:
            try:
                rec_data = json.loads(r["rec_data"] or "{}")
            except Exception:
                rec_data = None
        try:
            conflict_n = int(r["conflict"] or 0)
        except Exception:
            conflict_n = 0
        record_deleted = bool(r["rec_deleted_at"]) or (r["record_id"] is not None and rec_data is None) or conflict_n == 2
        data = {}
        if isinstance(rec_data, dict):
            data = dict(rec_data)
            for f in fields:
                f_id, f_type = f.get("id"), f.get("type")
                if f_type not in ("image", "file") or f_id not in data:
                    continue
                vals = data.get(f_id)
                if isinstance(vals, list):
                    metas = []
                    for uid in vals:
                        m = _attachment_meta_for_return(str(uid))
                        if m:
                            metas.append(m)
                    data[f_id] = metas
        if not data:
            try:
                data = json.loads(r["data_json"] or "{}")
            except Exception:
                data = {}
        items.append({
            "record_uid": r["record_uid"],
            "record_id": int(r["record_id"]) if r["record_id"] else None,
            "form_id": r["form_id"],
            "form_name": r["form_name"] or (form or {}).get("name") or "",
            "form_version": fid_v or 1,
            "filled_at": r["filled_at"] or "",
            "received_at": r["received_at"] or "",
            "revised_at": r["revised_at"] or "",
            "record_updated_at": r["rec_updated_at"] or "",
            "record_deleted": record_deleted,
            "pending": int(r["rec_pending"] or 0) if conflict_n != 2 else 0,
            "conflict": conflict_n,
            "quota_conflict": conflict_n == 1,
            "data": data,
            "form": form,
            "snapshot_fallback": bool(fallback),
        })
    return items


def ack_returns(member_id, record_uids):
    n = 0
    with db.connect() as c:
        for uid in record_uids or []:
            cur = c.execute("UPDATE fill_submissions SET return_seen=1 WHERE member_id=? AND record_uid=? AND status='returned'",
                            (member_id, str(uid)[:64]))
            n += cur.rowcount or 0
    return n


# ---------------------------------------------------------------------------
# 收件与入库
# ---------------------------------------------------------------------------

def list_submissions(limit=200):
    with db.connect() as c:
        rows = c.execute(
            "SELECT s.*, r.pending AS rec_pending, r.deleted_at AS rec_deleted FROM fill_submissions s "
            "LEFT JOIN records r ON r.id = s.record_id ORDER BY s.received_at DESC, s.rowid DESC LIMIT ?",
            (max(1, int(limit)),)).fetchall()
    return [dict(r) for r in rows]


def get_submission(record_uid):
    with db.connect() as c:
        r = c.execute("SELECT * FROM fill_submissions WHERE record_uid=?", (record_uid,)).fetchone()
    return dict(r) if r else None


def _attachments_meta(data):
    out = []
    if not isinstance(data, dict):
        return out
    for _k, v in data.items():
        if isinstance(v, list):
            for it in v:
                if isinstance(it, dict) and it.get("uid"):
                    out.append({"uid": str(it.get("uid"))[:40], "name": str(it.get("name") or "")[:120],
                                "size": it.get("size") or 0})
    return out


def _payload_hash(form_id, form_version, data, attachments_meta):
    return _sha(_canon({"form_id": form_id, "form_version": form_version, "data": data,
                        "attachments": attachments_meta}))


def _save_rejected(record_uid, member, form_id, form_name, form_version, data, attachments_meta, filled_at,
                   ph, platform, app_version, device_name, code, message, unit_name="", existing=False):
    ts_now = iso_now()
    text = ("[%s] %s" % (code, message))[:300]
    unit_name = str(unit_name or "").strip()[:60]
    with db.connect() as c:
        if existing and c.execute("SELECT 1 FROM fill_submissions WHERE record_uid=?", (record_uid,)).fetchone():
            c.execute("UPDATE fill_submissions SET status='rejected', record_id=NULL, conflict=0, message=?, unit_name=? WHERE record_uid=?",
                      (text, unit_name, record_uid))
        else:
            c.execute(
                "INSERT OR REPLACE INTO fill_submissions(record_uid, member_id, member_name, form_id, form_name, form_version, data_json, attachments_json, filled_at, received_at, platform, app_version, device_name, payload_hash, status, record_id, message, unit_name) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (record_uid, member.get("id"), member.get("name") or "", form_id, form_name, form_version,
                 json.dumps(data, ensure_ascii=False), json.dumps(attachments_meta, ensure_ascii=False),
                 filled_at, ts_now, platform[:10], app_version[:20], device_name[:60], ph, "rejected", None, text, unit_name))


def _guess_unit_name(fields, data):
    for f in fields:
        if f.get("type") == "unit":
            v = data.get(f["id"])
            if isinstance(v, dict) and str(v.get("name") or "").strip():
                return str(v["name"]).strip()[:60]
    for f in fields:
        lab = str(f.get("label") or "")
        if f.get("type") == "text" and any(k in lab for k in ("单位", "受检", "被检查")):
            v = data.get(f["id"])
            if isinstance(v, str) and v.strip():
                return v.strip()[:60]
    return ""


def _unit_name_from_data(fields, data, field_id=""):
    """按单位配额配置的单位字段取受检单位名称；配置字段不存在（模板被改）时回退到自动识别。"""
    if not isinstance(data, dict):
        return ""
    if field_id:
        target = None
        for f in (fields or []):
            if f.get("id") == field_id:
                target = f
                break
        if target is not None:
            v = data.get(target.get("id"))
            if isinstance(v, dict):
                return str(v.get("name") or "").strip()[:60]
            if isinstance(v, str):
                return v.strip()[:60]
            return ""
    return _guess_unit_name(fields, data)


def create_fill_record(tid, clean, fields, member_name, form_version, filled_at, pending=0):
    """把清洗后的队员记录写入 records，并写改动日志 / 单位库收录（与现有记录保存路径一致）。"""
    ts = db.now_str()
    is_pending = 1 if pending else 0
    when = str(filled_at or "")[:19].replace("T", " ") or ts
    with db.connect() as c:
        cur = c.execute("INSERT INTO records(template_id, data, created_at, updated_at, pending, owner_user_id, owner_name) VALUES (?,?,?,?,?,?,?)",
                        (tid, json.dumps(clean, ensure_ascii=False), ts, ts, is_pending, None, member_name or ""))
        rid = cur.lastrowid
        detail = "队员「%s」离线填报同步%s（表单 v%s，填报时间 %s），共 %d 个字段" % (
            member_name or "未知队员", "待确认" if is_pending else "入库", form_version, when, len(fields))
        db._log_change(c, rid, tid, "fill_pending" if is_pending else "fill_sync",
                       db.summarize(fields, clean, 80), detail, None, clean, ts)
        if not is_pending:
            db._ingest_units_from_record(c, fields, clean, ts)
    return db.get_record(rid)


def _cleanup_attachments(uids):
    if not uids:
        return
    try:
        db.delete_attachments_if_unreferenced(list(uids))
    except Exception:
        pass


def _collect_attachment_uids(obj, out=None):
    if out is None:
        out = set()
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_attachment_uids(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_attachment_uids(v, out)
    elif isinstance(obj, str):
        if db.ATTACHMENT_UID_RE.match(obj):
            out.add(obj)
    return out


def _conflict_form_fields(sub):
    fid_v = int(sub.get("form_version") or 0)
    form, fallback = _form_snapshot_for(sub.get("form_id"), fid_v)
    return (form or {}), ((form or {}).get("fields") or []), bool(fallback)


def _quota_conflict_prev_records(template_id, field_id, unit_name, exclude_rid):
    """查找同一表单、同一受检单位已入库的前期记录（非待确认、未删除）。"""
    out = []
    target = str(unit_name or "").strip()
    with db.connect() as c:
        rows = c.execute("SELECT id, data, created_at, updated_at, owner_name FROM records "
                         "WHERE template_id=? AND deleted_at IS NULL AND pending=0 ORDER BY id DESC",
                         (template_id,)).fetchall()
    for r in rows:
        try:
            rid = int(r["id"])
            if exclude_rid and rid == int(exclude_rid):
                continue
            d = json.loads(r["data"] or "{}")
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        if target:
            nm = db.quota_unit_name_from_data(field_id, d) if field_id else ""
            if str(nm or "").strip() != target:
                continue
        out.append({"id": rid, "data": d, "owner_name": r["owner_name"] or "",
                    "created_at": r["created_at"] or "", "updated_at": r["updated_at"] or ""})
    return out


def get_quota_conflict_context(record_uid):
    """配额冲突处理对话框所需数据：本次提交（待确认记录）与同单位前期记录列表。"""
    s = get_submission(record_uid)
    if not s:
        raise ValueError("收件记录不存在")
    if int(s.get("conflict") or 0) != 1:
        raise ValueError("该提交不是待处理的配额冲突，可能已处理")
    new_rid = int(s.get("record_id") or 0)
    new_data = {}
    if new_rid:
        try:
            nr = db.get_record(new_rid)
            new_data = nr.get("data") or {}
        except Exception:
            new_data = {}
    form, fields, fallback = _conflict_form_fields(s)
    with db.connect() as c:
        frow = c.execute("SELECT * FROM fill_forms WHERE id=?", (s.get("form_id"),)).fetchone()
    if frow is None:
        raise ValueError("表单不存在或已删除")
    uq = _unit_quota_public(frow)
    field_id = _quota_field_id_for_form_row(frow, uq)
    prev_records = _quota_conflict_prev_records(frow["template_id"], field_id, s.get("unit_name") or "", new_rid)
    return {"submission": s, "form": form, "fields": fields, "snapshot_fallback": fallback,
            "template_id": frow["template_id"], "unit_quota": uq, "unit_field_id": field_id,
            "unit_name": s.get("unit_name") or "", "new_record_id": new_rid, "new_data": new_data,
            "prev_records": prev_records}


def _merge_conflict_value(field, prev_v, new_v, pick):
    t = field.get("type")
    empty_val = [] if t in ("image", "file", "checkbox", "multiselect") else ""
    if pick == "prev":
        return prev_v if prev_v is not None else empty_val
    if pick == "new":
        return new_v if new_v is not None else empty_val

    def is_empty(v):
        if v is None:
            return True
        if isinstance(v, str):
            return v.strip() == ""
        if isinstance(v, (list, dict)):
            return len(v) == 0
        return False

    if not is_empty(new_v):
        return new_v
    if prev_v is not None:
        return prev_v
    return empty_val


def resolve_quota_conflict(record_uid, action, existing_record_id=None, choices=None):
    """处理强制推送产生的配额冲突。

    action = "merge"        按 choices（字段 id → "prev" / "new"）合并为一条，更新前期记录并删除本次待确认记录；
             "delete_new"   删除本次提交，保留前期数据；
             "replace_prev" 删除前期记录（移入回收站）并采用本次提交入库。
    返回 {"ok": True, "action", "record_id", "record_uid"}；失败抛 ValueError。
    """
    action = str(action or "").strip()
    s = get_submission(record_uid)
    if not s:
        raise ValueError("收件记录不存在")
    if int(s.get("conflict") or 0) != 1:
        raise ValueError("该提交不是待处理的配额冲突，可能已处理")
    if s.get("status") != "accepted" or not s.get("record_id"):
        raise ValueError("该提交状态异常，无法处理")
    new_rid = int(s["record_id"])
    try:
        nr = db.get_record(new_rid)
    except Exception:
        raise ValueError("本次提交对应的待确认记录不存在")
    form, fields, _fb = _conflict_form_fields(s)
    with db.connect() as c:
        frow = c.execute("SELECT * FROM fill_forms WHERE id=?", (s.get("form_id"),)).fetchone()
    if frow is None:
        raise ValueError("表单不存在或已删除")
    template_id = frow["template_id"]
    uq = _unit_quota_public(frow)
    field_id = _quota_field_id_for_form_row(frow, uq)
    unit_name = s.get("unit_name") or ""
    prev_list = _quota_conflict_prev_records(template_id, field_id, unit_name, new_rid)
    ts = db.now_str()
    ts_iso = iso_now()
    if action == "delete_new":
        db.purge_records([new_rid])
        with db.connect() as c:
            c.execute("UPDATE fill_submissions SET status='rejected', conflict=2, record_id=NULL, message=? WHERE record_uid=?",
                      ("[QUOTA_CONFLICT_DELETED] 配额冲突：管理员删除本次提交，保留前期数据", record_uid))
        return {"ok": True, "action": action, "record_id": None, "record_uid": record_uid}
    if not prev_list and action == "merge":
        raise ValueError("未找到前期记录（可能已被删除），请选择「删除本次提交」或「删除前期记录并采用本次」")
    target_id = None
    if prev_list:
        if existing_record_id is not None:
            try:
                target_id = int(existing_record_id)
            except Exception:
                target_id = None
        if target_id is None or not any(int(p["id"]) == target_id for p in prev_list):
            target_id = int(prev_list[0]["id"])
    if action == "merge":
        target = next(p for p in prev_list if int(p["id"]) == target_id)
        prev_data = target.get("data") or {}
        new_data = nr.get("data") or {}
        choices = choices if isinstance(choices, dict) else {}
        merged = {}
        field_ids = set()
        for f in fields:
            if not isinstance(f, dict) or not f.get("id"):
                continue
            fid = str(f.get("id"))
            field_ids.add(fid)
            pick = choices.get(fid)
            merged[fid] = _merge_conflict_value(f, prev_data.get(fid), new_data.get(fid), pick)
        for k, v in (prev_data or {}).items():
            if k not in field_ids:
                merged[k] = v
        for k, v in (new_data or {}).items():
            if k not in field_ids and k not in merged:
                merged[k] = v
        try:
            clean = db.clean_record_data({"id": template_id, "name": s.get("form_name") or "", "fields": fields}, merged)
        except Exception as e:
            raise ValueError("合并后的数据校验失败：%s" % str(e)[:120])
        old_clean = prev_data if isinstance(prev_data, dict) else {}
        with db.connect() as c:
            c.execute("UPDATE records SET data=?, updated_at=?, owner_name=CASE WHEN owner_name IS NULL OR owner_name='' THEN ? ELSE owner_name END WHERE id=?",
                      (json.dumps(clean, ensure_ascii=False), ts, s.get("member_name") or "", target_id))
            detail = "配额冲突合并：管理员将队员「%s」强制推送的数据合并到前期记录（表单 %s，受检单位 %s）" % (
                s.get("member_name") or "未知队员", s.get("form_name") or "", unit_name or "-")
            db._log_change(c, target_id, template_id, "fill_edit", db.summarize(fields, clean, 80),
                           detail, old_clean, clean, ts)
            db._ingest_units_from_record(c, fields, clean, ts)
            c.execute("UPDATE fill_submissions SET record_id=?, conflict=0, message=?, data_json=?, attachments_json=?, revised_at=? WHERE record_uid=?",
                      (target_id, "配额冲突：已合并到前期记录 #%d" % target_id,
                       json.dumps(clean, ensure_ascii=False), json.dumps(_attachments_meta(clean), ensure_ascii=False),
                       ts_iso, record_uid))
        db.purge_records([new_rid])
        return {"ok": True, "action": action, "record_id": target_id, "record_uid": record_uid}
    if action == "replace_prev":
        old_ids = [int(p["id"]) for p in prev_list] if prev_list else []
        if old_ids:
            db.soft_delete_records(old_ids)
        with db.connect() as c:
            row = c.execute("SELECT * FROM records WHERE id=? AND deleted_at IS NULL", (new_rid,)).fetchone()
            if row is None:
                raise ValueError("本次提交记录不存在，无法入库")
            try:
                rec_d = json.loads(row["data"] or "{}")
            except Exception:
                rec_d = {}
            c.execute("UPDATE records SET pending=0, updated_at=? WHERE id=?", (ts, new_rid))
            db._log_change(c, new_rid, template_id, "confirm", db.summarize(fields, rec_d, 80),
                           "配额冲突处理：管理员删除前期记录并采用本次提交（表单 %s，受检单位 %s）" % (
                               s.get("form_name") or "", unit_name or "-"),
                           rec_d, rec_d, ts)
            db._ingest_units_from_record(c, fields, rec_d, ts)
            c.execute("UPDATE fill_submissions SET conflict=0, message=?, record_id=?, revised_at=? WHERE record_uid=?",
                      ("配额冲突：已删除前期记录并采用本次提交", new_rid, ts_iso, record_uid))
        return {"ok": True, "action": action, "record_id": new_rid, "record_uid": record_uid}
    raise ValueError("不支持的冲突处理方式：%s" % action)


def _enrich_units_from_library(fields, data):
    """同步入库时按单位名称从主程序单位库补全缺失的地址 / 联系人 / 电话（JSON 单位库已脱敏为仅 id+名称）。"""
    out = dict(data) if isinstance(data, dict) else {}
    try:
        rows = db.list_units()
    except Exception:
        rows = []
    by_name = {}
    for u in rows:
        nm = str(u.get("name") or "").strip()
        if nm:
            by_name[nm] = u
    if not by_name:
        return out
    for f in (fields or []):
        if f.get("type") != "unit":
            continue
        fid = f.get("id")
        v = out.get(fid)
        if isinstance(v, str):
            v = {"name": v}
            out[fid] = v
        if not isinstance(v, dict):
            continue
        nm = str(v.get("name") or "").strip()
        if not nm or nm not in by_name:
            continue
        u = by_name[nm]
        nv = dict(v)
        for k in ("address", "contact", "phone"):
            if not str(nv.get(k) or "").strip() and str(u.get(k) or "").strip():
                nv[k] = u.get(k)
        out[fid] = nv
    return out


def receive_record(member, rec, uploads=None, auto_import=None, platform="", app_version="", device_name=""):
    """处理一条提交记录：幂等去重 / 修改已同步记录（revise）→ 按提交版本快照校验 → 存附件 → 入库/更新；返回单条回执。"""
    uploads = uploads or {}
    if not isinstance(rec, dict):
        return {"record_uid": "", "status": "rejected", "code": "INVALID_DATA", "message": "记录格式不正确"}
    record_uid = str(rec.get("record_uid") or "").strip()[:64]
    form_id = str(rec.get("form_id") or "").strip()[:80]
    force_quota = bool(rec.get("force_quota"))
    if not record_uid or not form_id:
        return {"record_uid": record_uid, "status": "rejected", "code": "INVALID_DATA",
                "message": "缺少 record_uid 或 form_id"}
    form_version = _int_or(rec.get("form_version"), 0)
    filled_at = str(rec.get("filled_at") or "").strip()[:40]
    data = rec.get("data")
    if not isinstance(data, dict):
        return {"record_uid": record_uid, "status": "rejected", "code": "INVALID_DATA", "message": "data 应为对象"}
    if len(json.dumps(data, ensure_ascii=False)) > 1024 * 1024:
        return {"record_uid": record_uid, "status": "rejected", "code": "INVALID_DATA", "message": "记录内容过大"}
    attachments_meta = _attachments_meta(data)
    ph = _payload_hash(form_id, form_version, data, attachments_meta)
    revise_requested = bool(rec.get("revise"))
    base_stamp = str(rec.get("base_stamp") or "").strip()[:40]

    # 1) 幂等 / 修订：已接收过的 record_uid 普通提交直接回执；revise=True 且为同一队员则进入更新流程
    revising = False
    existing = None
    prev_returned = None
    with db.connect() as c:
        ex = c.execute("SELECT * FROM fill_submissions WHERE record_uid=?", (record_uid,)).fetchone()
        if ex is not None and ex["status"] == "accepted":
            if not revise_requested:
                _dup_stamp = ""
                if ex["record_id"]:
                    _dr = c.execute("SELECT updated_at FROM records WHERE id=?", (ex["record_id"],)).fetchone()
                    if _dr is not None:
                        _dup_stamp = _dr["updated_at"] or ""
                return {"record_uid": record_uid, "status": "duplicate", "record_id": ex["record_id"],
                        "record_updated_at": _dup_stamp,
                        "content_mismatch": bool(ex["payload_hash"] and ex["payload_hash"] != ph)}
            if int(ex["member_id"] or 0) != int(member.get("id") or 0):
                return {"record_uid": record_uid, "status": "rejected", "code": "FORBIDDEN",
                        "message": "只能修改自己提交的记录"}
            revising = True
            existing = dict(ex)
            if existing.get("payload_hash") == ph and int(existing.get("form_version") or 0) == form_version:
                _nc_stamp = ""
                if existing.get("record_id"):
                    _nr = c.execute("SELECT updated_at FROM records WHERE id=?", (existing.get("record_id"),)).fetchone()
                    if _nr is not None:
                        _nc_stamp = _nr["updated_at"] or ""
                return {"record_uid": record_uid, "status": "updated", "record_id": existing.get("record_id"),
                        "record_updated_at": _nc_stamp,
                        "revised_at": existing.get("revised_at") or "", "nochange": True}
        elif ex is not None:
            if revise_requested and int(ex["member_id"] or 0) != int(member.get("id") or 0):
                return {"record_uid": record_uid, "status": "rejected", "code": "FORBIDDEN",
                        "message": "只能修改自己提交的记录"}
            if ex["status"] == "returned" and not revise_requested:
                # 管理员退回后重提：先保留退回行；校验为原样未修改时拒绝（不破坏退回状态），修改后才替换成新提交
                prev_returned = dict(ex)
                if ex["payload_hash"] and ex["payload_hash"] == ph and int(ex["form_version"] or 0) == form_version:
                    return {"record_uid": record_uid, "status": "rejected", "code": "NOT_MODIFIED",
                            "message": "该记录已被管理员退回，请按退回原因修改后再提交"}
            else:
                c.execute("DELETE FROM fill_submissions WHERE record_uid=?", (record_uid,))

    # 2) 表单与版本快照（优先按提交携带的 form_version；缺省回退最新快照）
    with db.connect() as c:
        frow = c.execute("SELECT * FROM fill_forms WHERE id=?", (form_id,)).fetchone()
        vrow = None
        if frow is not None:
            vrow = c.execute("SELECT * FROM fill_form_versions WHERE form_id=? AND version=?", (form_id, form_version)).fetchone()
            if vrow is None:
                vrow = c.execute("SELECT * FROM fill_form_versions WHERE form_id=? ORDER BY version DESC LIMIT 1", (form_id,)).fetchone()
    if frow is None or vrow is None:
        msg = "表单不存在或从未发布"
        if not revising and prev_returned is None:
            _save_rejected(record_uid, member, form_id, "", form_version, data, attachments_meta, filled_at, ph,
                           platform, app_version, device_name, "FORM_UNKNOWN", msg)
        return {"record_uid": record_uid, "status": "rejected", "code": "FORM_UNKNOWN", "message": msg}

    form = json.loads(vrow["package_json"]).get("form") or {}
    fields = form.get("fields") or []
    form_name = frow["name"] or form.get("name") or ""
    unit_cfg = _unit_quota_public(frow)
    unit_name_pre = _unit_name_from_data(fields, data, unit_cfg.get("field_id") or "")
    quota_conflict = False

    def _reject(code, msg, unit_name=""):
        if revising or prev_returned is not None:
            return {"record_uid": record_uid, "status": "rejected", "code": code, "message": msg}
        _save_rejected(record_uid, member, form_id, form_name, form_version, data, attachments_meta, filled_at,
                       ph, platform, app_version, device_name, code, msg, unit_name=unit_name)
        return {"record_uid": record_uid, "status": "rejected", "code": code, "message": msg}

    # 2.2) 修改已同步记录：原记录必须仍存在、未被删除，且自设备上次同步后未被管理员 / 其他设备修改
    old_record = None
    if revising:
        try:
            _rid0 = int(existing.get("record_id"))
        except Exception:
            _rid0 = 0
        if _rid0 > 0:
            with db.connect() as c:
                rr = c.execute("SELECT * FROM records WHERE id=?", (_rid0,)).fetchone()
            old_record = dict(rr) if rr is not None else None
        if old_record is None or old_record.get("deleted_at"):
            return _reject("RECORD_DELETED", "原记录已被管理员移入回收站或删除，无法修改；请重新填写一条新记录")
        if base_stamp and str(old_record.get("updated_at") or "") != base_stamp:
            return _reject("STALE_RECORD", "原记录已被管理员或其他设备修改，请先同步最新记录后再编辑")

    # 2.5) 每人限填份数（配额）：只统计 accepted 的提交（退回 / 拒收不占名额；修改自身时排除自身）
    try:
        _quota = int(frow["quota_per_member"] or 0) if "quota_per_member" in frow.keys() else 0
    except Exception:
        _quota = 0
    if _quota > 0:
        with db.connect() as c:
            _used = int(c.execute("SELECT COUNT(*) FROM fill_submissions WHERE member_id=? AND form_id=? AND status='accepted' AND record_uid<>?",
                                  (member.get("id"), form_id, record_uid)).fetchone()[0])
        if _used >= _quota:
            _qmsg = "该表单每人最多填报 %d 份，你已提交 %d 份" % (_quota, _used)
            return _reject("QUOTA_EXCEEDED", _qmsg)

    # 2.6) 单位配额（如辖区酒店每家限填 1 份）：只统计 accepted 且按 unit_name 计数；退回 / 拒收不占名额
    if unit_cfg.get("enabled"):
        _uper = int(unit_cfg.get("per_unit") or 1)
        _uname = unit_name_pre
        if not _uname:
            return _reject("UNIT_REQUIRED", "该表单按受检单位控制名额，请填写受检单位", unit_name="")
        if unit_cfg.get("units") or unit_cfg.get("tags"):
            _allowed, _ = _unit_quota_resolved(unit_cfg)
        else:
            try:
                _allowed = [u.get("name") or "" for u in units_snapshot() if (u.get("name") or "").strip()]
            except Exception:
                _allowed = []
        if _uname not in set(_allowed):
            return _reject("UNIT_NOT_IN_LIST", "「%s」不在本次可填报的单位名单中" % _uname, unit_name=_uname)
        try:
            _q_excl_rid = None
            if revising and old_record:
                _q_excl_rid = old_record.get("id")
            elif existing:
                _q_excl_rid = existing.get("record_id")
            _qfid_enforce = unit_cfg.get("field_id") or ""
            if not _qfid_enforce:
                for _f in fields:
                    if isinstance(_f, dict) and _f.get("type") == "unit":
                        _qfid_enforce = str(_f.get("id") or "")
                        break
            _uused = db.unit_quota_usage_count(frow["template_id"], _qfid_enforce, _uname,
                                               exclude_record_id=_q_excl_rid, form_id=form_id, exclude_record_uid=record_uid)
        except Exception:
            _uused = 0
        if _uused >= _uper:
            if _uper == 1:
                _umsg = "「%s」已填报，每个单位最多填报 1 份" % _uname
            else:
                _umsg = "「%s」最多填报 %d 份，已提交 %d 份" % (_uname, _uper, _uused)
            if force_quota and not revising:
                # 队员确认强制推送：不拒收，转为待确认记录并标记配额冲突，由管理员对比前期数据后合并或删除
                quota_conflict = True
            else:
                return _reject("UNIT_QUOTA_EXCEEDED", _umsg, unit_name=_uname)

    # 3) 单位信息补全（按名称匹配主程序单位库）+ 附件落库 + 按快照字段清洗校验
    new_data = _enrich_units_from_library(fields, data)
    created_uids = []
    try:
        unit_name = unit_name_pre or _guess_unit_name(fields, data)
        for f in fields:
            ft = f.get("type")
            if ft not in ("image", "file"):
                continue
            fid, label = f["id"], f.get("label") or f["id"]
            raw_list = data.get(fid)
            if raw_list is None or raw_list == "":
                raw_list = []
            if not isinstance(raw_list, list):
                raise FillReject("INVALID_DATA", "「%s」格式不正确" % label)
            max_count = _int_or(f.get("max_count"), 6 if ft == "image" else 3)
            if len(raw_list) > max_count:
                raise FillReject("INVALID_DATA", "「%s」最多允许 %d 个" % (label, max_count))
            max_mb = _int_or(f.get("max_mb"), 8 if ft == "image" else 20)
            out_uids = []
            for idx, it in enumerate(raw_list):
                if not isinstance(it, dict):
                    raise FillReject("INVALID_DATA", "「%s」附件格式不正确" % label)
                uid = str(it.get("uid") or "")
                if not db.ATTACHMENT_UID_RE.match(uid):
                    raise FillReject("INVALID_DATA", "「%s」存在无效的附件编号" % label)
                up = uploads.get(uid)
                if not up or not up.get("data"):
                    # 管理员退回 / 修改已同步记录：附件仍在主程序（沿用原附件 uid），无需设备重新上传
                    try:
                        _ex = db.get_attachment_meta(uid)
                    except Exception:
                        _ex = None
                    if _ex is not None and str(_ex.get("kind") or ft) == ft:
                        out_uids.append(uid)
                        continue
                    raise FillReject("INVALID_DATA", "「%s」缺少附件文件" % label)
                raw = up["data"]
                if len(raw) > max_mb * 1024 * 1024:
                    raise FillReject("INVALID_DATA", "「%s」单个%s不能超过 %d MB" % (label, "图片" if ft == "image" else "附件", max_mb))
                fn = str(it.get("name") or up.get("filename") or ("%s-%d" % (label, idx + 1)))[:120]
                ctx = {"template_name": form_name, "unit_name": unit_name, "field_label": label,
                       "date": (filled_at or iso_now())[:10]}
                meta = db.add_attachment(ft, fn, raw, mime=str(it.get("mime") or up.get("content_type") or ""),
                                         context=ctx, seq=idx + 1)
                created_uids.append(meta["uid"])
                out_uids.append(meta["uid"])
            new_data[fid] = out_uids
        clean = db.clean_record_data({"id": frow["template_id"], "name": form_name, "fields": fields}, new_data)
    except FillReject as e:
        _cleanup_attachments(created_uids)
        return _reject(e.code, e.message, unit_name=unit_name_pre)
    except ValueError as e:
        _cleanup_attachments(created_uids)
        return _reject("INVALID_DATA", str(e)[:200], unit_name=unit_name_pre)
    except Exception as e:
        applog.log_error("fill receive validate", e)
        _cleanup_attachments(created_uids)
        return _reject("SERVER_ERROR", "主程序校验数据失败，请稍后重试", unit_name=unit_name_pre)

    # 3.5) 管理员退回后的重提：与退回前记录内容相同则拒绝（保持退回状态与原因不变）；有修改才替换旧收件行
    if prev_returned is not None:
        _old_data = None
        try:
            _rid_ret = int(prev_returned.get("record_id"))
            with db.connect() as _cc:
                _rr_ret = _cc.execute("SELECT data FROM records WHERE id=?", (_rid_ret,)).fetchone()
            if _rr_ret is not None:
                _old_data = json.loads(_rr_ret["data"] or "{}")
        except Exception:
            _old_data = None
        if isinstance(_old_data, dict) and int(prev_returned.get("form_version") or 0) == form_version \
                and _canon(_old_data) == _canon(clean):
            _cleanup_attachments(created_uids)
            return {"record_uid": record_uid, "status": "rejected", "code": "NOT_MODIFIED",
                    "message": "该记录已被管理员退回，请按退回原因修改后再提交"}
        with db.connect() as c:
            c.execute("DELETE FROM fill_submissions WHERE record_uid=?", (record_uid,))

    # 4) 修改已同步记录：更新原 records 行并写改动日志，保留 record_id；清理不再引用的旧附件
    if revising:
        rid = int(old_record["id"])
        try:
            old_clean = json.loads(old_record.get("data") or "{}")
        except Exception:
            old_clean = {}
        pending = int(old_record.get("pending") or 0)
        ts = db.now_str()
        ts_iso = iso_now()
        try:
            with db.connect() as c:
                c.execute("UPDATE records SET template_id=?, data=?, updated_at=?, owner_name=? WHERE id=?",
                          (frow["template_id"], json.dumps(clean, ensure_ascii=False), ts, member.get("name") or "", rid))
                detail = "队员「%s」修改已同步记录（表单 v%s，填报时间 %s），共 %d 个字段" % (
                    member.get("name") or "未知队员", form_version, (filled_at or existing.get("filled_at") or ts)[:19], len(fields))
                db._log_change(c, rid, frow["template_id"], "fill_edit", db.summarize(fields, clean, 80), detail, old_clean, clean, ts)
                if not pending:
                    db._ingest_units_from_record(c, fields, clean, ts)
                c.execute(
                    "UPDATE fill_submissions SET form_name=?, form_version=?, data_json=?, attachments_json=?, filled_at=?, payload_hash=?, message='', unit_name=?, revised_at=? WHERE record_uid=?",
                    (form_name, form_version, json.dumps(data, ensure_ascii=False), json.dumps(attachments_meta, ensure_ascii=False),
                     filled_at or (existing.get("filled_at") or ""), ph, unit_name_pre, ts_iso, record_uid))
        except Exception as e:
            applog.log_error("fill receive revise_record", e)
            _cleanup_attachments(created_uids)
            return {"record_uid": record_uid, "status": "rejected", "code": "SERVER_ERROR", "message": "主程序修改记录失败，请稍后重试"}
        old_uids = _collect_attachment_uids(old_clean)
        new_uids = _collect_attachment_uids(clean)
        removed = old_uids - new_uids
        if removed:
            _cleanup_attachments(removed)
        return {"record_uid": record_uid, "status": "updated", "record_id": rid, "revised_at": ts_iso,
                "record_updated_at": ts}

    # 4b) 新记录：写收件行（占位 accepted），再入库；配额冲突强制推送一律先进入待确认（pending=1）
    pending = 1 if quota_conflict else (0 if (get_auto_import() if auto_import is None else bool(auto_import)) else 1)
    try:
        with db.connect() as c:
            c.execute(
                "INSERT INTO fill_submissions(record_uid, member_id, member_name, form_id, form_name, form_version, data_json, attachments_json, filled_at, received_at, platform, app_version, device_name, payload_hash, status, record_id, message, unit_name) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (record_uid, member.get("id"), member.get("name") or "", form_id, form_name, form_version,
                 json.dumps(data, ensure_ascii=False), json.dumps(attachments_meta, ensure_ascii=False),
                 filled_at, iso_now(), platform[:10], app_version[:20], device_name[:60], ph, "accepted", None, "", unit_name_pre))
    except sqlite3.IntegrityError:
        _cleanup_attachments(created_uids)
        with db.connect() as c:
            ex = c.execute("SELECT * FROM fill_submissions WHERE record_uid=?", (record_uid,)).fetchone()
        if ex is not None and ex["status"] == "accepted":
            return {"record_uid": record_uid, "status": "duplicate", "record_id": ex["record_id"], "content_mismatch": True}
        return {"record_uid": record_uid, "status": "rejected", "code": "SERVER_ERROR", "message": "收件冲突，请重试"}

    try:
        rec_row = create_fill_record(frow["template_id"], clean, fields, member.get("name") or "", form_version,
                                     filled_at, pending)
        rid = int(rec_row["id"])
        with db.connect() as c:
            if quota_conflict:
                c.execute("UPDATE fill_submissions SET record_id=?, conflict=1, message=? WHERE record_uid=?",
                          (rid, "配额冲突：该单位已有前期数据，等待管理员对比前期数据后合并或删除", record_uid))
            else:
                c.execute("UPDATE fill_submissions SET record_id=? WHERE record_uid=?", (rid, record_uid))
        res_ok = {"record_uid": record_uid, "status": "accepted", "record_id": rid,
                  "record_updated_at": rec_row.get("updated_at") or ""}
        if quota_conflict:
            res_ok.update({"quota_conflict": True, "pending": True,
                           "message": "该单位已有前期数据，已强制推送到主程序，等待管理员对比后合并或删除"})
        return res_ok
    except Exception as e:
        applog.log_error("fill receive create_record", e)
        _cleanup_attachments(created_uids)
        _save_rejected(record_uid, member, form_id, form_name, form_version, data, attachments_meta, filled_at,
                       ph, platform, app_version, device_name, "SERVER_ERROR", "主程序入库失败，请稍后重试", existing=True)
        return {"record_uid": record_uid, "status": "rejected", "code": "SERVER_ERROR", "message": "主程序入库失败，请稍后重试"}