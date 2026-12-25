# -*- coding: utf-8 -*-
"""队员填报表单数据层：表单发布快照与版本、队员/配对码/设备令牌、离线提交收件与入库。"""
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from datetime import datetime

import applog
import db

FILL_KIND = "xf-fill-form"
FILL_SCHEMA = 1
PAIR_CODE_TTL_SECONDS = 10 * 60
MAX_SUBMISSION_RECORDS = 10
MAX_BATCH_BYTES = 40 * 1024 * 1024
PAIR_LOCK_KEY = "__fill_pair__"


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
                    "contact": u.get("contact") or "", "phone": u.get("phone") or ""})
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
    if ft == "text" and f.get("default_from") == "member":
        out["default_from"] = "member"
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


def _make_package(fid, name, description, version, h, published_at, fields):
    return {
        "kind": FILL_KIND, "schema": FILL_SCHEMA, "exported_at": iso_now(), "station": db.get_app_title(),
        "form": {"id": fid, "name": name, "description": description, "version": version,
                 "hash": h, "published_at": published_at, "fields": fields},
    }


def publish_form(template_id):
    """发布 / 更新发布：生成不可变快照；内容 hash 未变且仍在发布中则不变更版本。"""
    tpl = db.get_template(template_id)
    name = str(tpl.get("name") or "").strip()[:60]
    desc = str(tpl.get("description") or "").strip()[:300]
    fields = [_field_for_publish(f) for f in (tpl.get("fields") or [])]
    if not fields:
        raise ValueError("该模板还没有字段，无法发布")
    h = _form_hash(name, desc, fields)
    now = iso_now()
    with db.connect() as c:
        row = c.execute("SELECT * FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
        if row is None:
            fid = "f_" + secrets.token_hex(6)
            form = {"id": fid, "name": name, "description": desc, "version": 1, "hash": h,
                    "published_at": now, "fields": fields}
            pkg = _make_package(fid, name, desc, 1, h, now, fields)
            pkg_text = json.dumps(pkg, ensure_ascii=False)
            c.execute("INSERT INTO fill_forms(id, template_id, name, version, hash, package_json, published, published_at, updated_at) VALUES (?,?,?,?,?,?,1,?,?)",
                      (fid, template_id, name, 1, h, pkg_text, now, now))
            c.execute("INSERT OR REPLACE INTO fill_form_versions(form_id, version, hash, package_json, created_at) VALUES (?,?,?,?,?)",
                      (fid, 1, h, pkg_text, now))
            return {"ok": True, "form_id": fid, "version": 1, "changed": True, "created": True, "hash": h}
        fid = row["id"]
        prev_version = int(row["version"])
        if row["hash"] == h and int(row["published"]) == 1:
            return {"ok": True, "form_id": fid, "version": prev_version, "changed": False, "created": False, "hash": h}
        version = prev_version + 1
        pkg = _make_package(fid, name, desc, version, h, now, fields)
        pkg_text = json.dumps(pkg, ensure_ascii=False)
        c.execute("UPDATE fill_forms SET name=?, version=?, hash=?, package_json=?, published=1, published_at=?, updated_at=? WHERE id=?",
                  (name, version, h, pkg_text, now, now, fid))
        c.execute("INSERT OR REPLACE INTO fill_form_versions(form_id, version, hash, package_json, created_at) VALUES (?,?,?,?,?)",
                  (fid, version, h, pkg_text, now))
        return {"ok": True, "form_id": fid, "version": version, "changed": True, "created": False, "hash": h}


def withdraw_form(template_id):
    """撤回发布：不再下发给队员，但继续接收该表单已离线填写的数据。"""
    with db.connect() as c:
        row = c.execute("SELECT id, published FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
        if not row or int(row["published"]) == 0:
            return False
        c.execute("UPDATE fill_forms SET published=0, updated_at=? WHERE id=?", (iso_now(), row["id"]))
        return True


def list_forms_admin():
    with db.connect() as c:
        rows = c.execute(
            "SELECT f.id, f.template_id, f.name, f.version, f.hash, f.published, f.published_at, f.updated_at, "
            "t.name AS template_name FROM fill_forms f LEFT JOIN templates t ON t.id=f.template_id "
            "ORDER BY f.updated_at DESC").fetchall()
    return [dict(r) for r in rows]


def export_package(template_id):
    """导出给队员端导入的 JSON 表单包（含当前单位库快照）。"""
    with db.connect() as c:
        row = c.execute("SELECT package_json FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
    if row is None:
        raise ValueError("该模板尚未发布，无法导出 JSON")
    pkg = json.loads(row["package_json"])
    pkg["exported_at"] = iso_now()
    pkg["station"] = db.get_app_title()
    pkg["units"] = units_snapshot()
    return pkg


def check_forms(have, client_units_hash):
    """队员端同步检查：返回高于本地版本的表单、已撤回表单 id、单位库（变更时）及当前 units_hash。"""
    if not isinstance(have, dict):
        have = {}
    forms, withdrawn = [], []
    with db.connect() as c:
        rows = c.execute("SELECT id, version, published, package_json FROM fill_forms").fetchall()
    for r in rows:
        fid = r["id"]
        if int(r["published"]) == 0:
            withdrawn.append(fid)
            continue
        try:
            cv = int(have.get(fid, 0) or 0)
        except Exception:
            cv = 0
        if int(r["version"]) > cv:
            try:
                form = json.loads(r["package_json"])["form"]
            except Exception:
                continue
            forms.append(form)
    units, uh = _units_if_changed(client_units_hash)
    return {"ok": True, "forms": forms, "withdrawn": withdrawn, "units": units, "units_hash": uh}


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
    """校验 Bearer 令牌，返回 (member, error_code)。"""
    token = str(token or "").strip()
    if not token:
        return None, "UNAUTHORIZED"
    th = _sha("filltoken:" + token)
    with db.connect() as c:
        row = c.execute("SELECT t.member_id, t.revoked, m.name, m.enabled FROM fill_tokens t "
                        "JOIN fill_members m ON m.id=t.member_id WHERE t.token_hash=?", (th,)).fetchone()
        if not row or int(row["revoked"]):
            return None, "UNAUTHORIZED"
        if not int(row["enabled"]):
            return None, "MEMBER_DISABLED"
        c.execute("UPDATE fill_tokens SET last_used_at=? WHERE token_hash=?", (db.now_str(), th))
        return {"id": int(row["member_id"]), "name": row["name"]}, None


def revoke_member_tokens(member_id):
    with db.connect() as c:
        c.execute("UPDATE fill_tokens SET revoked=1 WHERE member_id=?", (member_id,))
        c.execute("DELETE FROM fill_pair_codes WHERE member_id=?", (member_id,))


def touch_member_sync(member_id):
    with db.connect() as c:
        c.execute("UPDATE fill_members SET last_sync_at=? WHERE id=?", (db.now_str(), member_id))


def get_auto_import():
    v = db.get_meta("fill_auto_import")
    return True if v is None else str(v) != "0"


def set_auto_import(enabled):
    db.set_meta("fill_auto_import", "1" if enabled else "0")


# ---------------------------------------------------------------------------
# 收件与入库
# ---------------------------------------------------------------------------

def list_submissions(limit=200):
    with db.connect() as c:
        rows = c.execute("SELECT * FROM fill_submissions ORDER BY received_at DESC, rowid DESC LIMIT ?",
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
                   ph, platform, app_version, device_name, code, message, existing=False):
    ts_now = iso_now()
    text = ("[%s] %s" % (code, message))[:300]
    with db.connect() as c:
        if existing and c.execute("SELECT 1 FROM fill_submissions WHERE record_uid=?", (record_uid,)).fetchone():
            c.execute("UPDATE fill_submissions SET status='rejected', record_id=NULL, message=? WHERE record_uid=?",
                      (text, record_uid))
        else:
            c.execute(
                "INSERT OR REPLACE INTO fill_submissions(record_uid, member_id, member_name, form_id, form_name, form_version, data_json, attachments_json, filled_at, received_at, platform, app_version, device_name, payload_hash, status, record_id, message) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (record_uid, member.get("id"), member.get("name") or "", form_id, form_name, form_version,
                 json.dumps(data, ensure_ascii=False), json.dumps(attachments_meta, ensure_ascii=False),
                 filled_at, ts_now, platform[:10], app_version[:20], device_name[:60], ph, "rejected", None, text))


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


def receive_record(member, rec, uploads=None, auto_import=None, platform="", app_version="", device_name=""):
    """处理一条提交记录：幂等去重 → 按提交版本快照校验 → 存附件 → 入库/待确认；返回单条回执。"""
    uploads = uploads or {}
    if not isinstance(rec, dict):
        return {"record_uid": "", "status": "rejected", "code": "INVALID_DATA", "message": "记录格式不正确"}
    record_uid = str(rec.get("record_uid") or "").strip()[:64]
    form_id = str(rec.get("form_id") or "").strip()[:80]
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

    # 1) 幂等：已接收过的 record_uid 直接回执；此前被拒收的重新评估
    with db.connect() as c:
        ex = c.execute("SELECT * FROM fill_submissions WHERE record_uid=?", (record_uid,)).fetchone()
        if ex is not None and ex["status"] == "accepted":
            return {"record_uid": record_uid, "status": "duplicate", "record_id": ex["record_id"],
                    "content_mismatch": bool(ex["payload_hash"] and ex["payload_hash"] != ph)}
        if ex is not None:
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
        _save_rejected(record_uid, member, form_id, "", form_version, data, attachments_meta, filled_at, ph,
                       platform, app_version, device_name, "FORM_UNKNOWN", msg)
        return {"record_uid": record_uid, "status": "rejected", "code": "FORM_UNKNOWN", "message": msg}

    form = json.loads(vrow["package_json"]).get("form") or {}
    fields = form.get("fields") or []
    form_name = frow["name"] or form.get("name") or ""

    # 3) 附件落库 + 按快照字段清洗校验
    new_data = dict(data)
    created_uids = []
    try:
        unit_name = _guess_unit_name(fields, data)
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
        _save_rejected(record_uid, member, form_id, form_name, form_version, data, attachments_meta, filled_at,
                       ph, platform, app_version, device_name, e.code, e.message)
        return {"record_uid": record_uid, "status": "rejected", "code": e.code, "message": e.message}
    except ValueError as e:
        _cleanup_attachments(created_uids)
        _save_rejected(record_uid, member, form_id, form_name, form_version, data, attachments_meta, filled_at,
                       ph, platform, app_version, device_name, "INVALID_DATA", str(e)[:200])
        return {"record_uid": record_uid, "status": "rejected", "code": "INVALID_DATA", "message": str(e)[:200]}
    except Exception as e:
        applog.log_error("fill receive validate", e)
        _cleanup_attachments(created_uids)
        _save_rejected(record_uid, member, form_id, form_name, form_version, data, attachments_meta, filled_at,
                       ph, platform, app_version, device_name, "SERVER_ERROR", "主程序校验数据失败，请稍后重试")
        return {"record_uid": record_uid, "status": "rejected", "code": "SERVER_ERROR", "message": "主程序校验数据失败，请稍后重试"}

    # 4) 写收件行（占位 accepted），再入库
    pending = 0 if (get_auto_import() if auto_import is None else bool(auto_import)) else 1
    try:
        with db.connect() as c:
            c.execute(
                "INSERT INTO fill_submissions(record_uid, member_id, member_name, form_id, form_name, form_version, data_json, attachments_json, filled_at, received_at, platform, app_version, device_name, payload_hash, status, record_id, message) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (record_uid, member.get("id"), member.get("name") or "", form_id, form_name, form_version,
                 json.dumps(data, ensure_ascii=False), json.dumps(attachments_meta, ensure_ascii=False),
                 filled_at, iso_now(), platform[:10], app_version[:20], device_name[:60], ph, "accepted", None, ""))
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
            c.execute("UPDATE fill_submissions SET record_id=? WHERE record_uid=?", (rid, record_uid))
        return {"record_uid": record_uid, "status": "accepted", "record_id": rid}
    except Exception as e:
        applog.log_error("fill receive create_record", e)
        _cleanup_attachments(created_uids)
        _save_rejected(record_uid, member, form_id, form_name, form_version, data, attachments_meta, filled_at,
                       ph, platform, app_version, device_name, "SERVER_ERROR", "主程序入库失败，请稍后重试", existing=True)
        return {"record_uid": record_uid, "status": "rejected", "code": "SERVER_ERROR", "message": "主程序入库失败，请稍后重试"}
