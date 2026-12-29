# -*- coding: utf-8 -*-
"""SQLite 数据层：表单模板、检查记录、回收站与整库备份。"""
import base64
import hashlib
import hmac
import io
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta

import field_types

APP_NAME = "检查记录管理"
APP_VERSION = "2.2.22"
FIELD_TYPES = list(field_types.FIELD_TYPES)
CHOICE_TYPES = tuple(field_types.CHOICE_TYPES)
ATTACHMENT_TYPES = tuple(field_types.ATTACHMENT_TYPES)
UNIT_MODES = ("both", "library_only", "display_only", "none")
UNIT_MODE_LABELS = [
    ("both", "入单位库同时入记录表（显示）"),
    ("library_only", "入单位库不入记录表（显示）"),
    ("display_only", "仅显示（不入库、不入记录表）"),
    ("none", "都不入（不显示）"),
]
UNIT_MODE_LABEL_MAP = dict(UNIT_MODE_LABELS)
ATTACHMENT_UID_RE = re.compile(r"^a[0-9a-f]{32}$")
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FIELD_ATTACHMENTS = 20
IMAGE_MAX_SIDE = 1600
THUMB_MAX_SIDE = 320
DEFAULT_ATTACHMENT_NAME_TEMPLATE = "{表单名称}-{单位名称}-{字段名称}"
ATTACHMENT_TEMPLATE_PLACEHOLDERS = ("表单名称", "单位名称", "字段名称", "原文件名", "序号", "日期")
ATTACHMENT_NAME_MAX = 90
_ATT_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
_PENDING_ATT_DELETES = {}
LOG_KEEP = 5
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID_RE = re.compile(r"^[A-Za-z0-9_]{1,40}$")


def unit_modes(field):
    """返回单位信息字段三个子项的处理方式：both / library_only / display_only / none。"""
    raw = field.get("unit_modes") if isinstance(field, dict) else None
    out = {}
    for k in ("address", "contact", "phone"):
        v = raw.get(k) if isinstance(raw, dict) else None
        out[k] = v if v in UNIT_MODES else "both"
    return out


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def _writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_test_%d" % os.getpid())
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def resolve_data_dir():
    env = os.environ.get("INSPECTION_DATA_DIR")
    if env:
        path = os.path.abspath(env)
        os.makedirs(path, exist_ok=True)
        return path
    if getattr(sys, "frozen", False):
        portable = os.path.join(os.path.dirname(sys.executable), "data")
    else:
        portable = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data"))
    if _writable(portable):
        return portable
    if os.environ.get("APPDATA"):
        _fb_root = os.environ.get("APPDATA")
    elif sys.platform.startswith("win"):
        _fb_root = os.path.expanduser("~")
    else:
        _fb_root = os.path.join(os.path.expanduser("~"), ".local", "share")
    fallback = os.path.join(_fb_root, "InspectionRecords", "data")
    os.makedirs(fallback, exist_ok=True)
    return fallback


DATA_DIR = resolve_data_dir()
DB_PATH = os.path.join(DATA_DIR, "inspection.db")


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    key = id(conn)
    _PENDING_ATT_DELETES[key] = []
    ok = False
    try:
        yield conn
        conn.commit()
        ok = True
    except Exception:
        conn.rollback()
        raise
    finally:
        pending = _PENDING_ATT_DELETES.pop(key, []) if ok else []
        conn.close()
        for rel in pending:
            _remove_attachment_file(rel)


# ---------------------------------------------------------------------------
# 默认模板
# ---------------------------------------------------------------------------

def _f(fid, label, ftype, required=False, options=None, default="", show=True, placeholder="", help_text="", remind=False, source="options"):
    return {"id": fid, "label": label, "type": ftype, "required": required, "options": options or [],
            "default": default, "show_in_list": show, "placeholder": placeholder, "help": help_text,
            "remind": bool(remind), "source": source}


def default_fields():
    return [
        _f("f_date", "检查日期", "date", True, default="@today"),
        _f("f_place", "检查地点/单位", "text", True, placeholder="请输入被检查的单位或场所名称"),
        _f("f_person", "检查人", "text", True, placeholder="请输入检查人姓名"),
        _f("f_companion", "陪同人", "text", show=False, placeholder="选填"),
        _f("f_category", "检查类别", "select", False, ["日常检查", "专项检查", "综合检查", "其他"], default="日常检查"),
        _f("f_content", "检查内容", "textarea", show=False, placeholder="本次检查的主要内容和范围"),
        _f("f_situation", "检查情况", "textarea", show=False, placeholder="记录现场检查的实际情况"),
        _f("f_problem", "存在问题", "textarea", show=False, placeholder="列出发现的问题；没有问题可填“无”"),
        _f("f_rectify", "整改要求", "textarea", show=False, placeholder="针对问题提出的整改意见和措施"),
        _f("f_result", "检查结果", "radio", True, ["合格", "基本合格", "不合格"]),
        _f("f_deadline", "整改期限", "date", show=False, remind=True),
        _f("f_recheck", "复查情况", "textarea", show=False, placeholder="复查时间、复查人及整改完成情况"),
        _f("f_remark", "备注", "textarea", show=False),
    ]


def default_template_payload():
    return {"name": "通用检查记录",
            "description": "通用检查记录模板：包含检查日期、地点、检查人、检查情况、存在问题、整改要求、检查结果等字段，可在「表单设计」中自由增删修改。",
            "fields": default_fields()}


def init_db():
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("""CREATE TABLE IF NOT EXISTS templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            fields TEXT NOT NULL DEFAULT '[]',
            unit_quota_enabled INTEGER NOT NULL DEFAULT 0,
            unit_quota_per_unit INTEGER NOT NULL DEFAULT 1,
            unit_quota_units TEXT NOT NULL DEFAULT '[]',
            unit_quota_tags TEXT NOT NULL DEFAULT '[]',
            unit_field_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        _tpl_cols = [r["name"] for r in c.execute("PRAGMA table_info(templates)").fetchall()]
        for _col, _ddl in (("unit_quota_enabled", "INTEGER NOT NULL DEFAULT 0"),
                           ("unit_quota_per_unit", "INTEGER NOT NULL DEFAULT 1"),
                           ("unit_quota_units", "TEXT NOT NULL DEFAULT '[]'"),
                           ("unit_quota_tags", "TEXT NOT NULL DEFAULT '[]'"),
                           ("unit_field_id", "TEXT NOT NULL DEFAULT ''")):
            if _col not in _tpl_cols:
                c.execute("ALTER TABLE templates ADD COLUMN %s %s" % (_col, _ddl))
        c.execute("""CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            template_id INTEGER NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
            data TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT,
            pending INTEGER NOT NULL DEFAULT 0
        )""")
        cols = [r["name"] for r in c.execute("PRAGMA table_info(records)").fetchall()]
        for _col, _ddl in (("pending", "INTEGER NOT NULL DEFAULT 0"),
                           ("owner_user_id", "INTEGER"),
                           ("owner_name", "TEXT NOT NULL DEFAULT ''"),
                           ("delete_pending", "INTEGER NOT NULL DEFAULT 0")):
            if _col not in cols:
                c.execute("ALTER TABLE records ADD COLUMN %s %s" % (_col, _ddl))
        c.execute("CREATE INDEX IF NOT EXISTS idx_records_tpl ON records(template_id, deleted_at)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_records_owner ON records(owner_user_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_records_list ON records(template_id, deleted_at, pending, created_at)")
        c.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        c.execute("""CREATE TABLE IF NOT EXISTS units (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            contact TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '[]',
            license_code TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        _unit_cols = [r["name"] for r in c.execute("PRAGMA table_info(units)").fetchall()]
        if "tags" not in _unit_cols:
            c.execute("ALTER TABLE units ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")
        if "license_code" not in _unit_cols:
            c.execute("ALTER TABLE units ADD COLUMN license_code TEXT NOT NULL DEFAULT ''")
        c.execute("""CREATE TABLE IF NOT EXISTS change_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER NOT NULL,
            template_id INTEGER,
            template_name TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '',
            before_json TEXT,
            after_json TEXT,
            created_at TEXT NOT NULL
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_logs_record ON change_logs(record_id)")
        c.execute("""CREATE TABLE IF NOT EXISTS archive_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_template_id INTEGER,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            fields TEXT NOT NULL DEFAULT '[]',
            archived_at TEXT NOT NULL,
            archived_by TEXT NOT NULL DEFAULT ''
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS archive_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            archive_template_id INTEGER NOT NULL REFERENCES archive_templates(id) ON DELETE CASCADE,
            original_record_id INTEGER,
            data TEXT NOT NULL DEFAULT '{}',
            created_at TEXT,
            updated_at TEXT,
            deleted_at TEXT,
            pending INTEGER NOT NULL DEFAULT 0,
            owner_user_id INTEGER,
            owner_name TEXT NOT NULL DEFAULT '',
            delete_pending INTEGER NOT NULL DEFAULT 0,
            archived_at TEXT NOT NULL
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_archive_records_tpl ON archive_records(archive_template_id)")
        _acols = [r["name"] for r in c.execute("PRAGMA table_info(archive_records)").fetchall()]
        for _col, _ddl in (("owner_user_id", "INTEGER"), ("owner_name", "TEXT NOT NULL DEFAULT ''"), ("delete_pending", "INTEGER NOT NULL DEFAULT 0")):
            if _col not in _acols:
                c.execute("ALTER TABLE archive_records ADD COLUMN %s %s" % (_col, _ddl))
        c.execute("""CREATE TABLE IF NOT EXISTS lan_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            display_name TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            salt TEXT NOT NULL,
            iterations INTEGER NOT NULL,
            pw_hash TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_lan_users_name ON lan_users(username COLLATE NOCASE)")
        c.execute("""CREATE TABLE IF NOT EXISTS attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL DEFAULT 'file',
            filename TEXT NOT NULL DEFAULT '',
            mime TEXT NOT NULL DEFAULT '',
            size INTEGER NOT NULL DEFAULT 0,
            orig_size INTEGER NOT NULL DEFAULT 0,
            width INTEGER NOT NULL DEFAULT 0,
            height INTEGER NOT NULL DEFAULT 0,
            sha256 TEXT NOT NULL DEFAULT '',
            data BLOB NOT NULL,
            thumb BLOB,
            created_at TEXT NOT NULL
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_attachments_kind ON attachments(kind)")
        _att_cols = [r["name"] for r in c.execute("PRAGMA table_info(attachments)").fetchall()]
        if "path" not in _att_cols:
            c.execute("ALTER TABLE attachments ADD COLUMN path TEXT NOT NULL DEFAULT ''")
        seeded = c.execute("SELECT value FROM meta WHERE key='seeded'").fetchone()
        is_new_install = False
        if not seeded:
            count = c.execute("SELECT COUNT(*) FROM templates").fetchone()[0]
            is_new_install = (count == 0)
            if count == 0:
                payload = default_template_payload()
                ts = now_str()
                c.execute("INSERT INTO templates(name, description, fields, created_at, updated_at) VALUES (?,?,?,?,?)",
                          (payload["name"], payload["description"],
                           json.dumps(normalize_fields(payload["fields"]), ensure_ascii=False), ts, ts))
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded', '1')")
        # 新安装默认关闭局域网访问（需用户在设置页手动开启）；旧版本升级保留原有默认行为
        if is_new_install and c.execute("SELECT 1 FROM meta WHERE key='lan_enabled'").fetchone() is None:
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('lan_enabled', '0')")
        # 升级时把现有正式记录中的单位名称补录进单位库（每个版本只补录一次，之后删除单位不会被重新加回）
        _backfill_units_once(c, "units_backfill_v1")
        _backfill_units_once(c, "units_backfill_v2")
        # 旧版附件以 BLOB 保存在数据库内，升级后迁移到附件目录（data\attachments）
        try:
            _migrate_attachments_to_dir(c)
        except Exception:
            pass
        # 队员填报（v2.2.0）：发布表单与版本快照、队员、配对码、设备令牌、收件记录
        c.execute("""CREATE TABLE IF NOT EXISTS fill_forms (
            id TEXT PRIMARY KEY,
            template_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            hash TEXT NOT NULL,
            package_json TEXT NOT NULL,
            published INTEGER NOT NULL DEFAULT 1,
            published_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_fill_forms_tpl ON fill_forms(template_id)")
        c.execute("""CREATE TABLE IF NOT EXISTS fill_form_versions (
            form_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            hash TEXT NOT NULL,
            package_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (form_id, version)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS fill_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            remark TEXT NOT NULL DEFAULT '',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            last_sync_at TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS fill_pair_codes (
            member_id INTEGER PRIMARY KEY,
            code_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS fill_tokens (
            token_hash TEXT PRIMARY KEY,
            member_id INTEGER NOT NULL,
            device_name TEXT NOT NULL DEFAULT '',
            platform TEXT NOT NULL DEFAULT '',
            app_version TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            last_used_at TEXT,
            revoked INTEGER NOT NULL DEFAULT 0
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_fill_tokens_member ON fill_tokens(member_id)")
        c.execute("""CREATE TABLE IF NOT EXISTS fill_submissions (
            record_uid TEXT PRIMARY KEY,
            member_id INTEGER,
            member_name TEXT NOT NULL DEFAULT '',
            form_id TEXT NOT NULL,
            form_name TEXT NOT NULL DEFAULT '',
            form_version INTEGER NOT NULL,
            data_json TEXT NOT NULL,
            attachments_json TEXT NOT NULL DEFAULT '[]',
            filled_at TEXT NOT NULL,
            received_at TEXT NOT NULL,
            platform TEXT NOT NULL DEFAULT '',
            app_version TEXT NOT NULL DEFAULT '',
            device_name TEXT NOT NULL DEFAULT '',
            payload_hash TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'accepted',
            record_id INTEGER,
            message TEXT NOT NULL DEFAULT ''
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_fill_subs_form ON fill_submissions(form_id, received_at)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_fill_subs_member ON fill_submissions(member_id, received_at)")
        # v2.2 在线状态 / 主动拉取：设备令牌补充最近心跳、IP、待同步条数；拉取请求表
        _fill_tok_cols = [r["name"] for r in c.execute("PRAGMA table_info(fill_tokens)").fetchall()]
        for _col, _ddl in (("last_seen_at", "TEXT NOT NULL DEFAULT ''"), ("last_ip", "TEXT NOT NULL DEFAULT ''"),
                           ("pending_count", "INTEGER NOT NULL DEFAULT 0")):
            if _col not in _fill_tok_cols:
                c.execute("ALTER TABLE fill_tokens ADD COLUMN %s %s" % (_col, _ddl))
        c.execute("""CREATE TABLE IF NOT EXISTS fill_pull_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            token_hash TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            responded_at TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT ''
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_fill_pull_member ON fill_pull_requests(member_id, status)")
        # 队员待办事项（主程序发布，队员端同步 / 完成回执）
        c.execute("""CREATE TABLE IF NOT EXISTS fill_todos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            due_at TEXT NOT NULL DEFAULT '',
            member_ids TEXT NOT NULL DEFAULT '[]',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS fill_todo_receipts (
            todo_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            done_at TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (todo_id, member_id)
        )""")
        # 指定队员填报 / 配额 / 单表单自动同步
        _fill_form_cols = [r["name"] for r in c.execute("PRAGMA table_info(fill_forms)").fetchall()]
        for _col, _ddl in (("assign_all", "INTEGER NOT NULL DEFAULT 1"), ("member_ids", "TEXT NOT NULL DEFAULT '[]'"),
                           ("quota_per_member", "INTEGER NOT NULL DEFAULT 0"), ("auto_sync", "INTEGER NOT NULL DEFAULT 1"),
                           ("unit_quota_enabled", "INTEGER NOT NULL DEFAULT 0"), ("unit_quota_per_unit", "INTEGER NOT NULL DEFAULT 1"),
                           ("unit_quota_units", "TEXT NOT NULL DEFAULT '[]'"), ("unit_quota_tags", "TEXT NOT NULL DEFAULT '[]'"),
                           ("unit_field_id", "TEXT NOT NULL DEFAULT ''"), ("notify_members", "INTEGER NOT NULL DEFAULT 1")):
            if _col not in _fill_form_cols:
                c.execute("ALTER TABLE fill_forms ADD COLUMN %s %s" % (_col, _ddl))
        # 管理员退回：收件表补充退回原因 / 时间 / 是否已送达设备；单位配额：记录提交的受检单位名
        _fill_sub_cols = [r["name"] for r in c.execute("PRAGMA table_info(fill_submissions)").fetchall()]
        for _col, _ddl in (("return_reason", "TEXT NOT NULL DEFAULT ''"), ("returned_at", "TEXT NOT NULL DEFAULT ''"),
                           ("return_seen", "INTEGER NOT NULL DEFAULT 0"), ("unit_name", "TEXT NOT NULL DEFAULT ''"),
                           ("revised_at", "TEXT NOT NULL DEFAULT ''"), ("conflict", "INTEGER NOT NULL DEFAULT 0")):
            if _col not in _fill_sub_cols:
                c.execute("ALTER TABLE fill_submissions ADD COLUMN %s %s" % (_col, _ddl))
        c.execute("CREATE INDEX IF NOT EXISTS idx_fill_subs_unit ON fill_submissions(form_id, unit_name)")


# ---------------------------------------------------------------------------
# 字段定义规范化
# ---------------------------------------------------------------------------

_NO_HAZARD_WORDS = {"无", "暂无", "无隐患", "暂无隐患", "无问题", "无异常", "没有", "/", "—", "-", "0"}


def count_items_from_text(text):
    """把「具体隐患 / 整改具体隐患」等文本按条数计数：支持每条一行、1. 2. 3. 编号、或 1.xx 2.xx 同排编号。
    空值或“无 / 暂无 / 无隐患 / —”等视为 0 条。"""
    s = str(text or "").replace("\u3000", " ").strip()
    if not s:
        return 0

    def _norm_no(x):
        return re.sub(r"[\s。．.，,；;：:]+", "", str(x or ""))

    if _norm_no(s) in _NO_HAZARD_WORDS:
        return 0
    parts = [p.strip() for p in re.split(r"[\r\n；;]+", s) if p.strip()]
    parts = [p for p in parts if _norm_no(p) not in _NO_HAZARD_WORDS]
    if not parts:
        return 0
    base = len(parts)
    pos = 0
    seq = 0
    for n in range(1, 200):
        m = re.search(r"(?:^|[\s\r\n；;])\s*%d\s*[.、．)）]" % n, s[pos:])
        if not m:
            break
        seq += 1
        pos += m.end()
    markers = 0
    for ln in re.split(r"\r?\n", s):
        if re.match(r"^\s*\d{1,2}\s*[.、．)）]\s*\S", ln):
            markers += 1
    return max(base, seq, markers)


def normalize_fields(raw):
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise ValueError("字段格式不正确")
    out, labels, ids = [], set(), set()
    for i, f in enumerate(raw):
        if not isinstance(f, dict):
            raise ValueError("第 %d 个字段格式不正确" % (i + 1))
        label = str(f.get("label", "")).strip()
        if not label:
            raise ValueError("第 %d 个字段缺少名称" % (i + 1))
        if len(label) > 40:
            raise ValueError("字段名称过长：%s（最多 40 字）" % label[:20])
        if label in labels:
            raise ValueError("字段名称重复：%s" % label)
        labels.add(label)
        ftype = str(f.get("type", "text"))
        if ftype not in FIELD_TYPES:
            raise ValueError("字段「%s」的类型不支持" % label)
        raw_id = str(f.get("id") or "").strip()
        fid = raw_id if (ID_RE.match(raw_id) and raw_id not in ids) else ("f_" + uuid.uuid4().hex[:10])
        ids.add(fid)
        source = "options"
        if ftype in ("select", "multiselect") and str(f.get("source") or "options") == "units":
            source = "units"
        options = []
        if ftype in CHOICE_TYPES:
            raw_opts = f.get("options") or []
            if isinstance(raw_opts, str):
                raw_opts = raw_opts.splitlines()
            if not isinstance(raw_opts, list):
                raw_opts = []
            for o in raw_opts:
                s = str(o).strip()
                if s and s not in options:
                    options.append(s[:60])
            if source != "units" and not options:
                raise ValueError("字段「%s」至少需要一个选项" % label)
        is_multi = ftype in ("checkbox", "multiselect")
        default = f.get("default", "")
        if is_multi:
            if isinstance(default, str):
                default = [s.strip() for s in re.split(r"[,，、;；]", default) if s.strip()]
            if not isinstance(default, list):
                default = []
            if source == "units":
                default = [str(d).strip()[:60] for d in default if str(d).strip()]
            else:
                default = [str(d).strip() for d in default if str(d).strip() in options]
            seen = set()
            default = [d for d in default if not (d in seen or seen.add(d))]
        else:
            default = "" if default is None else str(default).strip()
            if ftype in ("select", "radio"):
                if source == "units":
                    default = default[:60]
                elif default not in options:
                    default = ""
            elif ftype == "date":
                if default != "@today":
                    ok = bool(DATE_RE.match(default))
                    if ok:
                        try:
                            datetime.strptime(default, "%Y-%m-%d")
                        except Exception:
                            ok = False
                    if not ok:
                        default = ""
            elif ftype == "number":
                if default != "":
                    try:
                        float(default)
                    except Exception:
                        default = ""
            elif ftype in ATTACHMENT_TYPES or ftype == "unit":
                default = ""
            elif len(default) > 500:
                default = default[:500]
        rec = {
            "id": fid,
            "label": label,
            "type": ftype,
            "required": bool(f.get("required")),
            "options": options,
            "placeholder": str(f.get("placeholder") or "")[:120],
            "help": str(f.get("help") or "")[:200],
            "default": default,
            "show_in_list": bool(f.get("show_in_list", False)),
            "source": source,
            "remind": bool(f.get("remind")) if ftype == "date" else False,
        }
        if ftype == "unit":
            rec["unit_modes"] = unit_modes(f)
        if ftype == "text" and str(f.get("default_from") or "") == "member":
            rec["default_from"] = "member"
        if f.get("title_field") and ftype not in ATTACHMENT_TYPES:
            rec["title_field"] = True
        if ftype == "number":
            _acf = str(f.get("auto_count_from") or "").strip()[:64]
            if _acf:
                rec["auto_count_from"] = _acf
        if f.get("hidden"):
            rec["hidden"] = True
        if ftype in ATTACHMENT_TYPES:
            for _k, _lo, _hi in (("min_count", 0, MAX_FIELD_ATTACHMENTS), ("max_count", 1, MAX_FIELD_ATTACHMENTS), ("max_mb", 1, 25)):
                if f.get(_k) not in (None, ""):
                    try:
                        _v = int(f.get(_k))
                    except Exception:
                        continue
                    rec[_k] = max(_lo, min(_hi, _v))
        out.append(rec)
    # 校验自动计数来源：必须是本模板内的文本 / 多行文本字段
    _by_id = {x["id"]: x for x in out}
    for x in out:
        _acf = x.get("auto_count_from")
        if not _acf:
            continue
        _src = _by_id.get(_acf)
        if x.get("type") != "number" or _src is None or _src["id"] == x["id"] or _src.get("type") not in ("text", "textarea"):
            x.pop("auto_count_from", None)
    return out


# ---------------------------------------------------------------------------
# 模板
# ---------------------------------------------------------------------------

def _raw_tag_tokens(raw):
    """把标签输入（列表或逗号 / 顿号 / 分号 / 换行分隔的文本，或 JSON 数组文本）拆成原始标签列表。"""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        seq = list(raw)
    elif isinstance(raw, str):
        s = raw.strip()
        if not s:
            return []
        if s[0] in "[{":
            try:
                j = json.loads(s)
                if isinstance(j, list):
                    seq = j
                elif isinstance(j, str):
                    seq = [j]
                else:
                    seq = []
            except Exception:
                seq = [s]
        else:
            t = s
            for sep in ("，", ",", "、", "；", ";", "\n", "\r", "\t", "|"):
                t = t.replace(sep, "\x00")
            seq = t.split("\x00")
    else:
        return []
    out = []
    for x in seq:
        tag = str(x if x is not None else "").replace("\r", " ").replace("\n", " ").strip()
        if tag:
            out.append(tag)
    return out


def parse_unit_tags(raw):
    """从数据库 / 文本安全解析标签（截断到 20 字，去重，最多 100 个）。"""
    out = []
    for tag in _raw_tag_tokens(raw):
        tag = tag[:20]
        if tag and tag not in out:
            out.append(tag)
    return out[:100]


def normalize_unit_tags(raw, max_count=30):
    """校验并规范化单位标签（单个最多 20 字，最多 max_count 个）。"""
    out = []
    for tag in _raw_tag_tokens(raw):
        if len(tag) > 20:
            raise ValueError("单位标签不能超过 20 个字：%s" % tag[:20])
        if tag not in out:
            out.append(tag)
    if len(out) > max_count:
        raise ValueError("标签数量过多（最多 %d 个）" % max_count)
    return out


def default_unit_quota():
    return {"enabled": False, "per_unit": 1, "field_id": "", "units": [], "tags": []}


def normalize_unit_quota(raw, fields=None):
    """规范化单位配额配置 {enabled, per_unit, field_id, units}；fields 给出时校验单位字段。"""
    if not isinstance(raw, dict):
        raw = {}
    enabled = bool(raw.get("enabled"))
    try:
        per_unit = int(raw.get("per_unit") if raw.get("per_unit") not in (None, "") else 1)
    except Exception:
        raise ValueError("每个单位限填份数应为 1–9999 的整数")
    if per_unit < 1 or per_unit > 9999:
        raise ValueError("每个单位限填份数应为 1–9999 的整数")
    raw_units = raw.get("units")
    if isinstance(raw_units, str):
        try:
            raw_units = json.loads(raw_units or "[]")
        except Exception:
            raw_units = []
    units = []
    if isinstance(raw_units, list):
        for x in raw_units:
            s = str(x or "").strip()
            if s and s not in units:
                units.append(s[:60])
    if len(units) > 5000:
        raise ValueError("单位名单最多 5000 个")
    tags = normalize_unit_tags(raw.get("tags"), max_count=100)
    field_id = str(raw.get("field_id") or "").strip()
    if fields is not None:
        unit_fields = [f for f in (fields or []) if f.get("type") == "unit"]
        ids = [str(f.get("id")) for f in unit_fields]
        if enabled:
            if not unit_fields:
                raise ValueError("该表单没有「单位信息」字段，无法启用单位配额")
            if not field_id or field_id not in ids:
                if len(unit_fields) == 1:
                    field_id = ids[0]
                else:
                    raise ValueError("请选择用于单位配额的「受检单位」字段")
        elif field_id and field_id not in ids:
            field_id = ""
    return {"enabled": enabled, "per_unit": per_unit, "field_id": field_id, "units": units, "tags": tags}


def _unit_quota_from_row(row):
    try:
        enabled = bool(int(row["unit_quota_enabled"] or 0))
    except Exception:
        enabled = False
    try:
        per_unit = int(row["unit_quota_per_unit"] or 1)
    except Exception:
        per_unit = 1
    per_unit = max(1, min(9999, per_unit))
    units = []
    try:
        raw = json.loads(row["unit_quota_units"] or "[]")
    except Exception:
        raw = []
    if isinstance(raw, list):
        for x in raw:
            s = str(x or "").strip()[:60]
            if s and s not in units:
                units.append(s)
    tags = []
    try:
        if "unit_quota_tags" in row.keys():
            tags = parse_unit_tags(row["unit_quota_tags"])
    except Exception:
        tags = []
    return {"enabled": enabled, "per_unit": per_unit,
            "field_id": str(row["unit_field_id"] or "").strip(), "units": units, "tags": tags}


def unit_quota_resolve_units(uq, units_list=None):
    """返回 (实际生效的单位名单, 是否整个单位库动态名单)。

    规则：显式单位名单 ∪ 带任一选中标签的单位（按单位库当前标签动态计算）；
    名单和标签都不选 = 整个单位库动态名单（按名称排序）。
    """
    explicit = [str(x or "").strip()[:60] for x in (uq.get("units") or []) if str(x or "").strip()]
    tags = set(parse_unit_tags(uq.get("tags") or []))
    if units_list is None:
        units_list = list_units()
    names = []
    if not explicit and not tags:
        for u in units_list:
            nm = str(u.get("name") or "").strip()
            if nm and nm not in names:
                names.append(nm)
        names.sort()
        return names, True
    out = []
    for x in explicit:
        if x not in out:
            out.append(x)
    if tags:
        matched = []
        for u in units_list:
            nm = str(u.get("name") or "").strip()
            if not nm or nm in out:
                continue
            utags = set(u.get("tags") or [])
            if utags & tags and nm not in matched:
                matched.append(nm)
        matched.sort()
        out.extend(matched)
    return out, False


def quota_unit_name_from_data(field_id, data):
    """从记录数据中取单位配额字段的受检单位名称。"""
    if not field_id or not isinstance(data, dict):
        return ""
    v = data.get(field_id)
    if isinstance(v, dict):
        return str(v.get("name") or "").strip()
    if isinstance(v, str):
        return v.strip()
    return ""


def _quota_cfg_of(tpl):
    uq = tpl.get("unit_quota") if isinstance(tpl, dict) else None
    if isinstance(uq, dict):
        return uq
    try:
        return _unit_quota_from_row(tpl)
    except Exception:
        return default_unit_quota()


def unit_quota_field(tpl):
    """模板单位配额实际对应的「受检单位」字段（unit 类型）。"""
    fields = (tpl or {}).get("fields") or []
    uq = _quota_cfg_of(tpl or {})
    fid = str(uq.get("field_id") or "").strip()
    ufs = [f for f in fields if isinstance(f, dict) and f.get("type") == "unit"]
    if fid:
        for f in ufs:
            if str(f.get("id")) == fid:
                return f
    return ufs[0] if ufs else None


def unit_quota_usage_map(template_id, field_id, form_id=None, exclude_record_id=None, exclude_record_uid=None):
    """单位配额已填统计：records 表未删除记录 + 已接收但未对应有效记录的 fill_submissions。

    主程序录入与 App 提交共用同一统计口径：已接收并入库的记录只算一次；
    管理端直接新增的记录与 App 提交都会计入；已删除 / 退回 / 拒收不占名额。
    """
    out = {}
    if not field_id:
        return out
    with connect() as c:
        rows = c.execute("SELECT id, data, pending, deleted_at FROM records WHERE template_id=?", (template_id,)).fetchall()
        rec_state = {}
        for r in rows:
            try:
                rid = int(r["id"])
            except Exception:
                continue
            rec_state[rid] = {"deleted": bool(r["deleted_at"]), "pending": bool(int(r["pending"] or 0))}
            if r["deleted_at"] or int(r["pending"] or 0):
                continue  # 回收站 / 已删除 / 待确认不入库记录不占名额
            if exclude_record_id is not None and rid == int(exclude_record_id):
                continue
            try:
                d = json.loads(r["data"] or "{}")
            except Exception:
                continue
            nm = quota_unit_name_from_data(field_id, d)
            if nm:
                out[nm] = out.get(nm, 0) + 1
        if form_id is None:
            try:
                fr = c.execute("SELECT id FROM fill_forms WHERE template_id=?", (template_id,)).fetchone()
                form_id = fr["id"] if fr else None
            except Exception:
                form_id = None
        if form_id:
            try:
                subs = c.execute("SELECT record_uid, record_id, unit_name, conflict FROM fill_submissions WHERE form_id=? AND status='accepted'", (form_id,)).fetchall()
            except Exception:
                subs = []
            for s in subs:
                try:
                    if int(s["conflict"] or 0):
                        continue  # 配额冲突记录待管理员合并 / 删除，处理前不占配额名额
                except Exception:
                    pass
                if exclude_record_uid is not None and str(s["record_uid"] or "") == str(exclude_record_uid):
                    continue
                rid = s["record_id"]
                try:
                    rid_i = int(rid) if rid is not None else 0
                except Exception:
                    rid_i = 0
                if exclude_record_id is not None and rid_i and rid_i == int(exclude_record_id):
                    continue
                if rid_i and rid_i in rec_state:
                    st = rec_state[rid_i]
                    if st["deleted"]:
                        continue  # 记录已删除：名额释放，不再按已接收提交重复计入
                    if not st["pending"]:
                        continue  # 已入库记录已在 records 统计过
                nm = str(s["unit_name"] or "").strip()
                if nm:
                    out[nm] = out.get(nm, 0) + 1
    return out


def unit_quota_usage_count(template_id, field_id, unit_name, exclude_record_id=None, form_id=None, exclude_record_uid=None):
    target = str(unit_name or "").strip().casefold()
    if not target or not field_id:
        return 0
    mp = unit_quota_usage_map(template_id, field_id, form_id=form_id, exclude_record_id=exclude_record_id, exclude_record_uid=exclude_record_uid)
    n = 0
    for k, v in mp.items():
        if str(k).strip().casefold() == target:
            n += int(v or 0)
    return n


def unit_quota_validate(template, data, exclude_record_id=None, original_data=None):
    """主程序新增 / 编辑记录时的单位配额校验。

    返回 (错误信息, 配额字段 id)；通过或未启用返回 ("", field_id)。
    编辑记录时若受检单位未更换则不占用新名额（也不因配额调整锁死历史记录）。
    """
    tpl = template if isinstance(template, dict) else {}
    uq = _quota_cfg_of(tpl)
    if not uq.get("enabled"):
        return "", ""
    fields = tpl.get("fields") or []
    fid_cfg = str(uq.get("field_id") or "").strip()
    ufs = [f for f in fields if isinstance(f, dict) and f.get("type") == "unit"]
    fld = None
    if fid_cfg:
        fld = next((f for f in ufs if str(f.get("id")) == fid_cfg), None)
    if fld is None and ufs:
        fld = ufs[0]
    if fld is None:
        return "", ""
    qfid = str(fld.get("id") or "")
    uname = quota_unit_name_from_data(qfid, data)
    label = str(fld.get("label") or "受检单位")
    if not uname:
        return "该表单按受检单位控制名额，请填写「%s」" % label, qfid
    orig_name = quota_unit_name_from_data(qfid, original_data) if isinstance(original_data, dict) else ""
    if original_data is not None and orig_name and uname.casefold() == orig_name.casefold():
        return "", qfid
    allowed, _dyn = unit_quota_resolve_units(uq)
    allowed_keys = set(str(x).strip().casefold() for x in allowed if str(x).strip())
    if uname.casefold() not in allowed_keys:
        return "「%s」不在本次可填报的单位名单中" % uname, qfid
    per = max(1, int(uq.get("per_unit") or 1))
    used = unit_quota_usage_count(tpl.get("id"), qfid, uname, exclude_record_id=exclude_record_id)
    if used >= per:
        if per == 1:
            return "「%s」已填报，每个单位最多填报 1 份" % uname, qfid
        return "「%s」最多填报 %d 份，已填报 %d 份" % (uname, per, used), qfid
    return "", qfid


def _unit_quota_sql(uq):
    return (1 if uq["enabled"] else 0, uq["per_unit"], json.dumps(uq["units"], ensure_ascii=False),
            json.dumps(uq.get("tags") or [], ensure_ascii=False), uq["field_id"])


def list_templates():
    with connect() as c:
        rows = c.execute(
            """SELECT t.id, t.name, t.description, t.fields, t.created_at, t.updated_at,
                      t.unit_quota_enabled, t.unit_quota_per_unit, t.unit_quota_units, t.unit_quota_tags, t.unit_field_id,
                      (SELECT COUNT(*) FROM records r WHERE r.template_id = t.id AND r.deleted_at IS NULL AND r.pending = 0) AS record_count
               FROM templates t ORDER BY t.id""").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["fields"] = json.loads(d["fields"] or "[]")
        except Exception:
            d["fields"] = []
        d["unit_quota"] = _unit_quota_from_row(d)
        out.append(d)
    return out


def _template_row(c, tid):
    r = c.execute("SELECT * FROM templates WHERE id=?", (tid,)).fetchone()
    if not r:
        raise ValueError("模板不存在或已被删除")
    return dict(r)


def _check_template_name(c, name, exclude_id=None):
    name = (name or "").strip()
    if not name:
        raise ValueError("请输入模板名称")
    if len(name) > 40:
        raise ValueError("模板名称不能超过 40 个字")
    row = c.execute("SELECT id FROM templates WHERE name=?", (name,)).fetchone()
    if row and row["id"] != exclude_id:
        raise ValueError("已存在同名模板：%s" % name)
    return name


def create_template(name, description="", fields=None, unit_quota=None):
    fields = normalize_fields(fields if fields is not None else [])
    uq = normalize_unit_quota(unit_quota if unit_quota is not None else {}, fields)
    qc = _unit_quota_sql(uq)
    ts = now_str()
    with connect() as c:
        name = _check_template_name(c, name)
        cur = c.execute(
            "INSERT INTO templates(name, description, fields, unit_quota_enabled, unit_quota_per_unit, unit_quota_units, unit_quota_tags, unit_field_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (name, (description or "").strip()[:300], json.dumps(fields, ensure_ascii=False), qc[0], qc[1], qc[2], qc[3], qc[4], ts, ts))
        tid = cur.lastrowid
    return get_template(tid)


def get_template(tid):
    with connect() as c:
        d = _template_row(c, tid)
        d["record_count"] = c.execute("SELECT COUNT(*) FROM records WHERE template_id=? AND deleted_at IS NULL AND pending=0", (tid,)).fetchone()[0]
    try:
        d["fields"] = json.loads(d["fields"] or "[]")
    except Exception:
        d["fields"] = []
    d["unit_quota"] = _unit_quota_from_row(d)
    return d


def update_template(tid, name, description="", fields=None, unit_quota=None):
    fields = normalize_fields(fields if fields is not None else [])
    ts = now_str()
    with connect() as c:
        row = _template_row(c, tid)
        raw_q = _unit_quota_from_row(row) if unit_quota is None else unit_quota
        uq = normalize_unit_quota(raw_q, fields)
        qc = _unit_quota_sql(uq)
        name = _check_template_name(c, name, exclude_id=tid)
        c.execute("UPDATE templates SET name=?, description=?, fields=?, unit_quota_enabled=?, unit_quota_per_unit=?, unit_quota_units=?, unit_quota_tags=?, unit_field_id=?, updated_at=? WHERE id=?",
                  (name, (description or "").strip()[:300], json.dumps(fields, ensure_ascii=False), qc[0], qc[1], qc[2], qc[3], qc[4], ts, tid))
    return get_template(tid)


def update_template_unit_quota(tid, unit_quota):
    """仅更新模板的单位配额配置（表单设计页 / 填报设置页双向同步用）。"""
    with connect() as c:
        row = _template_row(c, tid)
        try:
            fields = json.loads(row["fields"] or "[]")
        except Exception:
            fields = []
        uq = normalize_unit_quota(unit_quota, fields)
        qc = _unit_quota_sql(uq)
        c.execute("UPDATE templates SET unit_quota_enabled=?, unit_quota_per_unit=?, unit_quota_units=?, unit_quota_tags=?, unit_field_id=?, updated_at=? WHERE id=?",
                  (qc[0], qc[1], qc[2], qc[3], qc[4], now_str(), tid))
    return uq


def delete_template(tid, archive=True):
    """删除表单模板。

    archive=True（默认）：模板下的记录会先完整移入「归档」，再从原模板删除，避免直接永久丢失；
    archive=False：彻底删除（仅供内部自检清理等特殊场景使用）。
    """
    with connect() as c:
        row = _template_row(c, tid)
        if archive and c.execute("SELECT 1 FROM fill_forms WHERE template_id=?", (tid,)).fetchone():
            raise ValueError("该模板已发布给队员填报，不能删除；请先在「队员填报」页撤回（已发布过的模板只能撤回，保证队员离线记录仍可入库）。")
        cnt = c.execute("SELECT COUNT(*) FROM records WHERE template_id=?", (tid,)).fetchone()[0]
        archived = 0
        archive_id = None
        _att_cand = set()
        for _r in c.execute("SELECT data FROM records WHERE template_id=?", (tid,)).fetchall():
            try:
                _collect_data_uids(json.loads(_r["data"] or "{}"), _att_cand)
            except Exception:
                pass
        if archive and cnt > 0:
            ts = now_str()
            cur = c.execute(
                "INSERT INTO archive_templates(original_template_id, name, description, fields, archived_at, archived_by) VALUES (?,?,?,?,?,?)",
                (tid, row["name"], row["description"] or "", row["fields"] or "[]", ts, "删除模板自动归档"))
            archive_id = cur.lastrowid
            recs = c.execute("SELECT * FROM records WHERE template_id=? ORDER BY id", (tid,)).fetchall()
            for r in recs:
                c.execute(
                    "INSERT INTO archive_records(archive_template_id, original_record_id, data, created_at, updated_at, deleted_at, pending, owner_user_id, owner_name, delete_pending, archived_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (archive_id, r["id"], r["data"], r["created_at"], r["updated_at"], r["deleted_at"], r["pending"], r["owner_user_id"], r["owner_name"], r["delete_pending"], ts))
            archived = len(recs)
        c.execute("DELETE FROM fill_form_versions WHERE form_id IN (SELECT id FROM fill_forms WHERE template_id=?)", (tid,))
        c.execute("DELETE FROM fill_forms WHERE template_id=?", (tid,))
        c.execute("DELETE FROM change_logs WHERE template_id=?", (tid,))
        c.execute("DELETE FROM templates WHERE id=?", (tid,))
        try:
            row = c.execute("SELECT value FROM meta WHERE key='quick_hotkeys'").fetchone()
            if row:
                d = json.loads(row["value"] or "{}")
                if isinstance(d, dict) and str(tid) in d:
                    del d[str(tid)]
                    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('quick_hotkeys', ?)",
                              (json.dumps(d, ensure_ascii=False),))
        except Exception:
            pass
        if _att_cand:
            _delete_unreferenced_in_conn(c, _att_cand)
    return {"deleted": True, "records_deleted": cnt, "records_archived": archived, "archive_id": archive_id}


def list_archive_templates():
    with connect() as c:
        rows = c.execute(
            """SELECT a.*, (SELECT COUNT(*) FROM archive_records r WHERE r.archive_template_id=a.id) AS record_count
               FROM archive_templates a ORDER BY a.id DESC""").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["fields"] = json.loads(d.get("fields") or "[]")
        except Exception:
            d["fields"] = []
        out.append(d)
    return out


def get_archive_template(aid):
    with connect() as c:
        r = c.execute("SELECT * FROM archive_templates WHERE id=?", (aid,)).fetchone()
        if not r:
            raise ValueError("归档模板不存在或已被彻底删除")
        cnt = c.execute("SELECT COUNT(*) FROM archive_records WHERE archive_template_id=?", (aid,)).fetchone()[0]
    d = dict(r)
    try:
        d["fields"] = json.loads(d.get("fields") or "[]")
    except Exception:
        d["fields"] = []
    d["record_count"] = cnt
    return d


def list_archive_records(aid, q=""):
    with connect() as c:
        trow = c.execute("SELECT fields FROM archive_templates WHERE id=?", (aid,)).fetchone()
        if not trow:
            raise ValueError("归档模板不存在或已被彻底删除")
        rows = c.execute("SELECT * FROM archive_records WHERE archive_template_id=? ORDER BY id", (aid,)).fetchall()
    try:
        fields = json.loads(trow["fields"] or "[]")
    except Exception:
        fields = []
    qs = str(q or "").strip().lower()
    out = []
    for r in rows:
        d = dict(r)
        try:
            data = json.loads(d.get("data") or "{}")
        except Exception:
            data = {}
        d["data"] = data
        if qs:
            parts = [str(d.get("original_record_id") or ""), str(d.get("created_at") or "")]
            for f in fields:
                v = data.get(f.get("id"))
                if f.get("type") in ATTACHMENT_TYPES:
                    parts.append(attachment_display(f, v, max_names=20, limit=400))
                elif isinstance(v, list):
                    parts.append("、".join(str(x) for x in v))
                elif isinstance(v, dict):
                    parts.extend(str(x) for x in v.values() if x is not None)
                elif v is not None:
                    parts.append(str(v))
            if qs not in " ".join(parts).lower():
                continue
        out.append(d)
    return out


def get_archive_record(aid, rid):
    with connect() as c:
        r = c.execute("SELECT * FROM archive_records WHERE archive_template_id=? AND id=?", (aid, rid)).fetchone()
        if not r:
            raise ValueError("归档记录不存在")
    d = dict(r)
    try:
        d["data"] = json.loads(d.get("data") or "{}")
    except Exception:
        d["data"] = {}
    return d


def delete_archive_template(aid):
    with connect() as c:
        cand = set()
        for _r in c.execute("SELECT data FROM archive_records WHERE archive_template_id=?", (aid,)).fetchall():
            try:
                _collect_data_uids(json.loads(_r["data"] or "{}"), cand)
            except Exception:
                pass
        n = c.execute("DELETE FROM archive_templates WHERE id=?", (aid,)).rowcount
        if not n:
            raise ValueError("归档模板不存在或已被彻底删除")
        if cand:
            _delete_unreferenced_in_conn(c, cand)
    return {"deleted": True}


def duplicate_template(tid):
    with connect() as c:
        src = _template_row(c, tid)
        name = src["name"] + "（副本）"
        i = 2
        while c.execute("SELECT 1 FROM templates WHERE name=?", (name,)).fetchone():
            name = "%s（副本%d）" % (src["name"], i)
            i += 1
        fields = normalize_fields(json.loads(src["fields"] or "[]"))
        id_map = {}
        for f in fields:
            old_id = f["id"]
            new_id = "f_" + uuid.uuid4().hex[:10]
            id_map[old_id] = new_id
            f["id"] = new_id
        uq_raw = _unit_quota_from_row(src)
        if uq_raw.get("field_id"):
            uq_raw["field_id"] = id_map.get(uq_raw["field_id"], "")
        try:
            uq = normalize_unit_quota(uq_raw, fields)
        except ValueError:
            uq = default_unit_quota()
        qc = _unit_quota_sql(uq)
        ts = now_str()
        cur = c.execute(
            "INSERT INTO templates(name, description, fields, unit_quota_enabled, unit_quota_per_unit, unit_quota_units, unit_quota_tags, unit_field_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (name[:40], src["description"], json.dumps(fields, ensure_ascii=False), qc[0], qc[1], qc[2], qc[3], qc[4], ts, ts))
        nid = cur.lastrowid
    return get_template(nid)


# ---------------------------------------------------------------------------
# 记录
# ---------------------------------------------------------------------------

def clean_record_data(template, data):
    if not isinstance(data, dict):
        raise ValueError("数据格式不正确")
    out = {}
    _fields = template.get("fields") or []
    _field_by_id = {x.get("id"): x for x in _fields if isinstance(x, dict) and x.get("id")}
    for f in _fields:
        fid, label, ftype = f["id"], f["label"], f["type"]
        v = data.get(fid)
        _req = bool(f.get("required")) and not f.get("hidden")
        if ftype == "unit":
            if v is None:
                v = {}
            if isinstance(v, str):
                v = {"name": v}
            if not isinstance(v, dict):
                raise ValueError("「%s」的格式不正确" % label)
            def _uval(key, max_len, cn):
                s = str(v.get(key) if v.get(key) is not None else "").replace("\r", " ").replace("\n", " ").strip()
                if len(s) > max_len:
                    raise ValueError("「%s」的%s不能超过 %d 个字" % (label, cn, max_len))
                return s
            u_name = _uval("name", 60, "单位名称")
            u_addr = _uval("address", 120, "单位地址")
            u_contact = _uval("contact", 40, "单位联系人")
            u_phone = _uval("phone", 40, "单位联系电话")
            if _req and not u_name:
                raise ValueError("「%s」为必填项，请填写单位名称" % label)
            _modes = unit_modes(f)
            out[fid] = {
                "name": u_name,
                "address": u_addr if _modes["address"] in ("both", "library_only") else "",
                "contact": u_contact if _modes["contact"] in ("both", "library_only") else "",
                "phone": u_phone if _modes["phone"] in ("both", "library_only") else "",
            }
            continue
        if ftype in ATTACHMENT_TYPES:
            if v is None or v == "":
                v = []
            if isinstance(v, str):
                v = [v]
            if not isinstance(v, list):
                raise ValueError("「%s」的格式不正确" % label)
            vals = []
            for x in v:
                if isinstance(x, dict):
                    x = x.get("uid") or x.get("id") or ""
                s = str(x).strip()
                if not s or not ATTACHMENT_UID_RE.match(s):
                    continue
                if s not in vals:
                    vals.append(s)
                if len(vals) >= MAX_FIELD_ATTACHMENTS:
                    break
            if _req and not vals:
                raise ValueError("「%s」为必填项，请至少上传%s" % (label, "一张图片" if ftype == "image" else "一个附件"))
            out[fid] = vals
            continue
        if ftype in ("checkbox", "multiselect"):
            if v is None or v == "":
                v = []
            if isinstance(v, str):
                v = [s.strip() for s in re.split(r"[,，、;；\n]", v) if s.strip()]
            if not isinstance(v, list):
                raise ValueError("「%s」的格式不正确" % label)
            vals = []
            units_src = (f.get("source") == "units")
            for x in v:
                s = str(x).strip()[:60]
                if not s:
                    continue
                if not units_src and s not in f["options"]:
                    raise ValueError("「%s」包含无效选项：%s（可选：%s）" % (label, s[:20], "、".join(f["options"])))
                if s not in vals:
                    vals.append(s)
            if _req and not vals:
                raise ValueError("「%s」为必填项" % label)
            out[fid] = vals
            continue
        if v is None:
            s = ""
        elif isinstance(v, float) and v.is_integer():
            s = str(int(v))
        else:
            s = str(v).strip()
        if ftype == "number":
            _acf = str(f.get("auto_count_from") or "").strip()
            if _acf:
                _src_f = _field_by_id.get(_acf)
                if _src_f is not None and _src_f.get("type") in ("text", "textarea") and _acf != fid:
                    out[fid] = count_items_from_text(data.get(_acf, ""))
                    continue
            if s == "":
                if _req:
                    raise ValueError("「%s」为必填项" % label)
                out[fid] = ""
                continue
            try:
                num = float(s.replace(",", "").replace("，", ""))
            except Exception:
                raise ValueError("「%s」必须是数字：%s" % (label, s[:20]))
            if num != num or num in (float("inf"), float("-inf")):
                raise ValueError("「%s」不是有效数字" % label)
            out[fid] = int(num) if num.is_integer() else round(num, 6)
            continue
        if len(s) > 50000:
            raise ValueError("「%s」内容过长" % label)
        if _req and s == "":
            raise ValueError("「%s」为必填项" % label)
        if s != "":
            if ftype == "date":
                ok = bool(DATE_RE.match(s))
                if ok:
                    try:
                        datetime.strptime(s, "%Y-%m-%d")
                    except Exception:
                        ok = False
                if not ok:
                    raise ValueError("「%s」日期格式不正确（应为 YYYY-MM-DD）：%s" % (label, s[:20]))
            elif ftype in ("select", "radio"):
                if f.get("source") != "units" and s not in f["options"]:
                    raise ValueError("「%s」的选项无效：%s（可选：%s）" % (label, s[:20], "、".join(f["options"])))
            elif ftype == "date" and len(s) == 10:
                pass
        out[fid] = s
    return out


def _record_row(c, rid):
    r = c.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
    if not r:
        raise ValueError("记录不存在或已被彻底删除")
    return dict(r)


def _fmt_record(row, template_name=None):
    try:
        data = json.loads(row["data"] or "{}")
    except Exception:
        data = {}
    try:
        pending_val = row["pending"]
    except Exception:
        pending_val = 0
    d = {"id": row["id"], "template_id": row["template_id"], "data": data,
         "created_at": row["created_at"], "updated_at": row["updated_at"], "deleted_at": row["deleted_at"],
         "pending": int(pending_val or 0)}
    for _k, _default in (("owner_user_id", None), ("owner_name", ""), ("delete_pending", 0)):
        try:
            _v = row[_k]
        except Exception:
            _v = _default
        d[_k] = (int(_v or 0) if _k == "delete_pending" else (_v if _k != "owner_name" else str(_v or "")))
        if _k == "owner_user_id" and _v not in (None, ""):
            try:
                d[_k] = int(_v)
            except Exception:
                d[_k] = _v
    if template_name is not None:
        d["template_name"] = template_name
    return d


# ---------------------------------------------------------------------------
# 图片 / 附件（二进制内容保存在 SQLite attachments 表，记录字段保存附件 UID 列表）
# ---------------------------------------------------------------------------

def _safe_filename(name):
    s = str(name or "").replace("\\", "/").split("/")[-1]
    s = re.sub(r"[\x00-\x1f\x7f]", "", s).strip()
    if not s:
        s = "未命名文件"
    if len(s) > 120:
        root, ext = os.path.splitext(s)
        ext = ext[:20]
        s = root[:120 - len(ext)] + ext
    return s


def format_size(n):
    try:
        n = float(n)
    except Exception:
        return ""
    if n < 1024:
        return "%d B" % int(n)
    if n < 1024 * 1024:
        return "%.1f KB" % (n / 1024.0)
    return "%.1f MB" % (n / 1048576.0)


def _to_int(v, default=0):
    try:
        return int(v)
    except Exception:
        return default


def _process_image_bytes(raw, filename):
    try:
        from PIL import Image, ImageOps
    except Exception:
        raise ValueError("当前环境缺少图片处理组件（Pillow），无法添加图片")
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        try:
            im = ImageOps.exif_transpose(im)
        except Exception:
            pass
        if getattr(im, "is_animated", False):
            try:
                im.seek(0)
            except Exception:
                pass
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        w, h = im.size
        if max(w, h) > IMAGE_MAX_SIDE:
            im.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, format="JPEG", quality=82, optimize=True)
        data = out.getvalue()
        tw, th = im.size
        tim = im.copy()
        tim.thumbnail((THUMB_MAX_SIDE, THUMB_MAX_SIDE), Image.LANCZOS)
        tout = io.BytesIO()
        tim.save(tout, format="JPEG", quality=72, optimize=True)
        thumb = tout.getvalue()
        return data, thumb, tw, th
    except Exception:
        raise ValueError("无法读取图片「%s」：不是受支持的图片格式" % filename)


_ATT_META_COLS = "uid, kind, filename, mime, size, orig_size, width, height, sha256, path, created_at"


# ---------------------------------------------------------------------------
# 附件目录存储与命名规则
# 附件文件保存在 data\attachments；attachments 表保存元数据与相对文件名 path。
# 目录内文件名由后台命名规则生成，默认 {表单名称}-{单位名称}-{字段名称}。
# 旧版本保存在 attachments.data 中的 BLOB 在启动时自动迁移到目录，文件缺失时回退读取 BLOB。
# ---------------------------------------------------------------------------

def attachments_dir():
    """图片 / 附件文件存放目录（data\\attachments），不存在时自动创建。"""
    path = os.path.join(DATA_DIR, "attachments")
    os.makedirs(path, exist_ok=True)
    return path


def _attachment_file_path(rel):
    rel = str(rel or "").strip()
    if not rel:
        return None
    base = os.path.abspath(attachments_dir())
    full = os.path.abspath(os.path.join(base, rel))
    if not full.startswith(base + os.sep):
        return None
    return full


def _read_attachment_file(rel):
    full = _attachment_file_path(rel)
    if not full or not os.path.isfile(full):
        return None
    try:
        with open(full, "rb") as fh:
            return fh.read()
    except Exception:
        return None


def _remove_attachment_file(rel):
    full = _attachment_file_path(rel)
    if not full:
        return False
    try:
        if os.path.isfile(full):
            os.remove(full)
            return True
    except Exception:
        pass
    return False


def _attachment_data(d):
    """读取附件内容：优先附件目录中的文件，文件缺失时回退数据库 BLOB。"""
    if isinstance(d, dict):
        raw = _read_attachment_file(d.get("path"))
        if raw is not None:
            return raw
        data = d.get("data")
    else:
        data = d
    if not data:
        return b""
    return bytes(data)


def _attachment_template_in_conn(c):
    try:
        row = c.execute("SELECT value FROM meta WHERE key='attachment_name_template'").fetchone()
    except Exception:
        row = None
    v = str(row["value"] or "").strip() if row else ""
    return v or DEFAULT_ATTACHMENT_NAME_TEMPLATE


def get_attachment_name_template():
    """当前附件目录命名规则（默认 {表单名称}-{单位名称}-{字段名称}）。"""
    with connect() as c:
        return _attachment_template_in_conn(c)


def normalize_attachment_name_template(tpl):
    """校验并规范化命名规则；不支持的占位符或未配对花括号会抛出 ValueError。"""
    s = str(tpl or "").strip()
    if not s:
        raise ValueError("命名规则不能为空")
    if "\n" in s or "\r" in s or "\t" in s:
        raise ValueError("命名规则不能包含换行或制表符")
    if len(s) > 120:
        raise ValueError("命名规则过长（最多 120 个字符）")
    parts = []
    pos = 0
    for m in _ATT_PLACEHOLDER_RE.finditer(s):
        between = s[pos:m.start()]
        if "{" in between or "}" in between:
            raise ValueError("命名规则中的花括号未配对")
        parts.append(between)
        name = m.group(1).strip()
        if name not in ATTACHMENT_TEMPLATE_PLACEHOLDERS:
            raise ValueError("不支持的占位符 {%s}；可用占位符：%s" % (
                name, "、".join("{%s}" % x for x in ATTACHMENT_TEMPLATE_PLACEHOLDERS)))
        parts.append("{" + name + "}")
        pos = m.end()
    tail = s[pos:]
    if "{" in tail or "}" in tail:
        raise ValueError("命名规则中的花括号未配对")
    parts.append(tail)
    out = "".join(parts).strip()
    if not out:
        raise ValueError("命名规则不能为空")
    if len(out) > 120:
        raise ValueError("命名规则过长（最多 120 个字符）")
    return out


def set_attachment_name_template(tpl):
    """保存附件命名规则（仅影响之后新添加的附件；已有附件可在设置页按新规则重命名）。"""
    norm = normalize_attachment_name_template(tpl)
    set_meta("attachment_name_template", norm)
    return norm


def _clean_attachment_part(v):
    s = str(v or "")
    s = re.sub(r'[\\/:*?"<>|\r\n\t\x00-\x1f\x7f]+', "_", s)
    return s.strip(" .")


def _render_attachment_name(tpl, ctx, kind, orig_filename):
    """按命名规则生成附件目录中的文件名（含扩展名）。"""
    fn = _safe_filename(orig_filename)
    stem, ext = os.path.splitext(fn)
    if kind == "image":
        ext_out = ".jpg"
    else:
        ext_clean = re.sub(r"[^A-Za-z0-9.]", "", ext or "")
        ext_out = ext_clean[:12] if ext_clean and ext_clean != "." else ""
    ctx = ctx if isinstance(ctx, dict) else {}
    try:
        seq_v = int(ctx.get("seq") or 1)
    except Exception:
        seq_v = 1
    values = {
        "表单名称": ctx.get("template_name") or "",
        "单位名称": ctx.get("unit_name") or "",
        "字段名称": ctx.get("field_label") or "",
        "原文件名": stem,
        "序号": str(max(1, seq_v)),
        "日期": str(ctx.get("date") or today_str()),
    }

    def _sub(m):
        return _clean_attachment_part(values.get(m.group(1).strip(), ""))

    try:
        rendered = _ATT_PLACEHOLDER_RE.sub(_sub, str(tpl or DEFAULT_ATTACHMENT_NAME_TEMPLATE))
    except Exception:
        rendered = _clean_attachment_part(stem)
    rendered = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', "_", rendered)
    rendered = re.sub(r"\s+", " ", rendered)
    rendered = re.sub(r"-{2,}", "-", rendered)
    rendered = re.sub(r"_{2,}", "_", rendered)
    rendered = rendered.strip(" .-_")
    if not rendered:
        rendered = _clean_attachment_part(stem)
    if not rendered:
        rendered = "图片" if kind == "image" else "附件"
    if len(rendered) > ATTACHMENT_NAME_MAX:
        rendered = rendered[:ATTACHMENT_NAME_MAX].rstrip(" .-_") or ("图片" if kind == "image" else "附件")
    return rendered + ext_out


def _unique_attachment_file(name, writer):
    """在附件目录中创建不重名的文件：优先使用 name，重名自动追加 -2、-3 …；writer(fh) 写入内容。"""
    root, ext = os.path.splitext(str(name or "附件"))
    root = root or "附件"
    d = attachments_dir()
    for i in range(1, 1000):
        cand = "%s%s" % (root, ext) if i == 1 else "%s-%d%s" % (root, i, ext)
        full = os.path.join(d, cand)
        try:
            fh = open(full, "xb")
        except FileExistsError:
            continue
        try:
            writer(fh)
        except Exception:
            try:
                fh.close()
            except Exception:
                pass
            try:
                os.remove(full)
            except Exception:
                pass
            raise
        fh.close()
        return cand
    cand = "%s-%s%s" % (root, uuid.uuid4().hex[:8], ext)
    with open(os.path.join(d, cand), "wb") as fh:
        writer(fh)
    return cand


def _write_attachment_file(name, data):
    return _unique_attachment_file(name, lambda fh: fh.write(data))


def _copy_attachment_file(name, src_path):
    def _copy(fh):
        with open(src_path, "rb") as src:
            shutil.copyfileobj(src, fh, 1024 * 1024)
    return _unique_attachment_file(name, _copy)


def _store_attachment_bytes(c, kind, filename, data, context=None):
    """按当前命名规则把附件内容写入附件目录，返回 (path, blob)；目录不可写时回退为数据库 BLOB。"""
    ctx = dict(context or {})
    try:
        tpl = _attachment_template_in_conn(c)
    except Exception:
        tpl = DEFAULT_ATTACHMENT_NAME_TEMPLATE
    try:
        name = _render_attachment_name(tpl, ctx, kind, filename)
    except Exception:
        name = _render_attachment_name(DEFAULT_ATTACHMENT_NAME_TEMPLATE, {}, kind, filename)
    try:
        return _write_attachment_file(name, data), b""
    except Exception:
        return "", data


def _insert_attachment_row(c, row):
    data = row.get("data") or b""
    c.execute(
        "INSERT INTO attachments(uid, kind, filename, mime, size, orig_size, width, height, sha256, path, data, thumb, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (row["uid"], row["kind"], row["filename"], row["mime"], int(row["size"]), int(row["orig_size"]),
         int(row["width"]), int(row["height"]), row["sha256"], str(row.get("path") or ""), sqlite3.Binary(data),
         sqlite3.Binary(row["thumb"]) if row.get("thumb") else None, row["created_at"]))


def add_attachment(kind, filename, raw, mime="", context=None, seq=1):
    """保存图片或附件：图片自动压缩为最长边 1600px 的 JPEG 并生成缩略图；
    文件保存到附件目录（data\\attachments），目录内文件名按后台命名规则生成，返回附件元数据。

    context 可包含 template_name（表单名称）、unit_name（单位名称）、field_label（字段名称）、
    date（日期）；seq 为同一字段中的序号。未提供上下文时占位符为空，最后回退为原文件名。
    """
    kind = kind if kind in ATTACHMENT_TYPES else "file"
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise ValueError("文件内容为空：%s" % filename)
    raw = bytes(raw)
    fn = _safe_filename(filename)
    if kind == "image":
        if len(raw) > MAX_IMAGE_BYTES:
            raise ValueError("图片「%s」超过大小限制（最大 %s）" % (fn, format_size(MAX_IMAGE_BYTES)))
        data, thumb, width, height = _process_image_bytes(raw, fn)
        mime_out = "image/jpeg"
    else:
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError("附件「%s」超过大小限制（最大 %s）" % (fn, format_size(MAX_FILE_BYTES)))
        data, thumb, width, height = raw, None, 0, 0
        mime_out = (str(mime or "").split(";")[0].strip()[:100] or mimetypes.guess_type(fn)[0] or "application/octet-stream")
    uid = "a" + uuid.uuid4().hex
    ts = now_str()
    ctx = dict(context or {})
    if not ctx.get("seq"):
        ctx["seq"] = seq
    with connect() as c:
        path, blob = _store_attachment_bytes(c, kind, fn, data, ctx)
        row = {"uid": uid, "kind": kind, "filename": fn, "mime": mime_out, "size": len(data),
               "orig_size": len(raw), "width": width, "height": height,
               "sha256": hashlib.sha256(data).hexdigest(), "path": path, "data": blob,
               "thumb": thumb, "created_at": ts}
        try:
            _insert_attachment_row(c, row)
        except Exception:
            if path:
                _remove_attachment_file(path)
            raise
    return get_attachment_meta(uid)


def _clean_attachment_filename(kind, orig_filename, new_name):
    raw = str(new_name or "").strip()
    if not raw:
        raise ValueError("请输入文件名")
    raw = re.sub(r'[\\/:*?"<>|\r\n\t\x00-\x1f]+', "_", raw).strip(" .")
    if not raw:
        raise ValueError("请输入文件名")
    if len(raw) > 120:
        raw = raw[:120]
    if not os.path.splitext(raw)[1]:
        ext = os.path.splitext(str(orig_filename or ""))[1]
        if not ext and kind == "image":
            ext = ".jpg"
        raw = raw + ext
    return _safe_filename(raw)


def rename_attachment(uid, new_name):
    """修改图片 / 附件的显示与下载文件名（仅改名称，不改内容和类型）。"""
    uid = str(uid or "")
    with connect() as c:
        r = c.execute("SELECT uid, kind, filename FROM attachments WHERE uid=?", (uid,)).fetchone()
        if not r:
            raise ValueError("图片或附件不存在，可能已被清理")
        fn = _clean_attachment_filename(r["kind"], r["filename"], new_name)
        c.execute("UPDATE attachments SET filename=? WHERE uid=?", (fn, uid))
    return get_attachment_meta(uid)


def get_attachment_meta(uid):
    with connect() as c:
        r = c.execute("SELECT " + _ATT_META_COLS + " FROM attachments WHERE uid=?", (str(uid or ""),)).fetchone()
    return dict(r) if r else None


def get_attachments_meta(uids, kind=None):
    order = []
    for u in uids or []:
        s = str(u).strip()
        if s and s not in order:
            order.append(s)
    if not order:
        return []
    by = {}
    with connect() as c:
        for i in range(0, len(order), 400):
            chunk = order[i:i + 400]
            qs = ",".join("?" for _ in chunk)
            for r in c.execute("SELECT " + _ATT_META_COLS + " FROM attachments WHERE uid IN (%s)" % qs, chunk).fetchall():
                by[r["uid"]] = dict(r)
    out = []
    for u in order:
        m = by.get(u)
        if m and (kind is None or m["kind"] == kind):
            out.append(m)
    return out


def get_attachment(uid, include_thumb=True):
    with connect() as c:
        r = c.execute("SELECT * FROM attachments WHERE uid=?", (str(uid or ""),)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["data"] = _attachment_data(d)
    if not include_thumb:
        d.pop("thumb", None)
    return d


def get_attachment_thumb(uid):
    with connect() as c:
        r = c.execute("SELECT thumb FROM attachments WHERE uid=?", (str(uid or ""),)).fetchone()
    return bytes(r["thumb"]) if r and r["thumb"] is not None else None


def attachment_metas(raw, kind=None):
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    uids = []
    for x in raw:
        s = str(x).strip()
        if ATTACHMENT_UID_RE.match(s) and s not in uids:
            uids.append(s)
    return get_attachments_meta(uids, kind=kind)


def attachment_display(field, raw, max_names=6, limit=300):
    kind = field.get("type") if isinstance(field, dict) else "file"
    if kind not in ATTACHMENT_TYPES:
        kind = "file"
    metas = attachment_metas(raw, kind=kind)
    if not metas:
        return ""
    names = [m["filename"] for m in metas]
    shown = names[:max_names]
    tail = " 等" if len(names) > max_names else ""
    head = "%d 张图片：" % len(metas) if kind == "image" else "%d 个附件：" % len(metas)
    s = head + "、".join(shown) + tail
    if limit and len(s) > limit:
        s = s[:max(1, limit - 1)] + "…"
    return s


def _collect_data_uids(data, out):
    if isinstance(data, dict):
        for v in data.values():
            _collect_data_uids(v, out)
    elif isinstance(data, list):
        for v in data:
            _collect_data_uids(v, out)
    elif isinstance(data, str):
        s = data.strip()
        if ATTACHMENT_UID_RE.match(s):
            out.add(s)


def _referenced_attachment_uids(c):
    refs = set()
    for table in ("records", "archive_records"):
        try:
            rows = c.execute("SELECT data FROM " + table + " WHERE data LIKE ?", ('%"a%',)).fetchall()
        except Exception:
            rows = []
        for r in rows:
            try:
                d = json.loads(r["data"] or "{}")
            except Exception:
                continue
            _collect_data_uids(d, refs)
    return refs


def _delete_unreferenced_in_conn(c, only_uids=None):
    if only_uids is not None:
        cand = set(u for u in only_uids if isinstance(u, str) and ATTACHMENT_UID_RE.match(u))
    else:
        cand = set(r["uid"] for r in c.execute("SELECT uid FROM attachments").fetchall())
    if not cand:
        return 0
    refs = _referenced_attachment_uids(c)
    to_del = sorted(cand - refs)
    if not to_del:
        return 0
    n = 0
    removed_paths = []
    for i in range(0, len(to_del), 400):
        chunk = to_del[i:i + 400]
        qs = ",".join("?" for _ in chunk)
        for pr in c.execute("SELECT path FROM attachments WHERE uid IN (%s)" % qs, chunk).fetchall():
            if pr["path"]:
                removed_paths.append(pr["path"])
        cur = c.execute("DELETE FROM attachments WHERE uid IN (%s)" % qs, chunk)
        n += cur.rowcount
    if removed_paths:
        pending = _PENDING_ATT_DELETES.get(id(c))
        if pending is not None:
            pending.extend(removed_paths)
        else:
            for p in removed_paths:
                _remove_attachment_file(p)
    return n


def delete_attachments_if_unreferenced(uids):
    with connect() as c:
        return _delete_unreferenced_in_conn(c, only_uids=uids)


def cleanup_unreferenced_attachments():
    with connect() as c:
        return _delete_unreferenced_in_conn(c, only_uids=None)


def attachment_owned_by_user(uid, owner_user_id):
    uid = str(uid or "")
    if not ATTACHMENT_UID_RE.match(uid):
        return False
    try:
        ouid = int(owner_user_id)
    except Exception:
        return False
    with connect() as c:
        rows = c.execute(
            "SELECT data FROM records WHERE owner_user_id=? AND deleted_at IS NULL AND pending=0 AND data LIKE ?",
            (ouid, "%" + uid + "%")).fetchall()
    for r in rows:
        try:
            d = json.loads(r["data"] or "{}")
        except Exception:
            continue
        refs = set()
        _collect_data_uids(d, refs)
        if uid in refs:
            return True
    return False


def _attachments_payload(record_blocks):
    refs = set()
    for rec in record_blocks or []:
        if isinstance(rec, dict):
            _collect_data_uids(rec.get("data"), refs)
    if not refs:
        return []
    out = []
    with connect() as c:
        lst = sorted(refs)
        rows = []
        for i in range(0, len(lst), 400):
            chunk = lst[i:i + 400]
            rows.extend(c.execute("SELECT * FROM attachments WHERE uid IN (%s) ORDER BY id" % ",".join("?" for _ in chunk), chunk).fetchall())
    for r in sorted(rows, key=lambda x: x["id"]):
        d = dict(r)
        out.append({
            "uid": d["uid"], "kind": d["kind"], "filename": d["filename"], "mime": d["mime"],
            "size": int(d["size"] or 0), "orig_size": int(d["orig_size"] or 0),
            "width": int(d["width"] or 0), "height": int(d["height"] or 0),
            "sha256": d["sha256"], "created_at": d["created_at"],
            "data_b64": base64.b64encode(_attachment_data(d)).decode("ascii"),
            "thumb_b64": base64.b64encode(d["thumb"]).decode("ascii") if d["thumb"] else "",
        })
    return out


def _b64_decode(v):
    if not v:
        return b""
    try:
        return base64.b64decode(str(v).encode("ascii"), validate=False)
    except Exception:
        return b""


def _import_attachments_in_conn(c, raw_list):
    uid_map, count, skipped = {}, 0, 0
    if not isinstance(raw_list, list):
        return uid_map, count, skipped
    ts = now_str()
    for ent in raw_list:
        if not isinstance(ent, dict):
            skipped += 1
            continue
        old_uid = str(ent.get("uid") or "").strip()
        kind = ent.get("kind") if ent.get("kind") in ATTACHMENT_TYPES else "file"
        data = _b64_decode(ent.get("data_b64") or ent.get("data"))
        if not old_uid or not data or len(data) > 40 * 1024 * 1024:
            skipped += 1
            continue
        thumb = _b64_decode(ent.get("thumb_b64") or ent.get("thumb")) or None
        filename = _safe_filename(ent.get("filename"))
        mime = str(ent.get("mime") or "").split(";")[0].strip()[:100]
        if not mime:
            mime = "image/jpeg" if kind == "image" else (mimetypes.guess_type(filename)[0] or "application/octet-stream")
        new_uid = "a" + uuid.uuid4().hex
        c_at = str(ent.get("created_at") or ts)[:19] or ts
        path, blob = _store_attachment_bytes(c, kind, filename, data, {"date": c_at[:10]})
        row = {"uid": new_uid, "kind": kind, "filename": filename, "mime": mime,
               "size": len(data), "orig_size": _to_int(ent.get("orig_size"), len(data)),
               "width": _to_int(ent.get("width")), "height": _to_int(ent.get("height")),
               "sha256": str(ent.get("sha256") or "") or hashlib.sha256(data).hexdigest(),
               "path": path, "data": blob, "thumb": thumb, "created_at": c_at}
        try:
            _insert_attachment_row(c, row)
        except Exception:
            if path:
                _remove_attachment_file(path)
            raise
        uid_map[old_uid] = new_uid
        count += 1
    return uid_map, count, skipped


def primary_unit_name(fields, data):
    """提取用于附件命名的单位名称：优先单位信息字段，其次单位文本字段、引用单位库的下拉字段。"""
    if not isinstance(data, dict):
        return ""
    fields = [f for f in (fields or []) if isinstance(f, dict)]
    for f in fields:
        if f.get("type") == "unit":
            raw = data.get(f.get("id"))
            s = str(raw.get("name") or "").strip() if isinstance(raw, dict) else str(raw or "").strip()
            if s:
                return s[:120]
    for f in fields:
        if f.get("type") == "text" and any(k in str(f.get("label") or "") for k in UNIT_LABEL_KEYWORDS):
            s = str(data.get(f.get("id")) or "").strip()
            if s:
                return s[:120]
    for f in fields:
        if f.get("type") in ("select", "multiselect") and str(f.get("source") or "options") == "units":
            raw = data.get(f.get("id"))
            if isinstance(raw, list):
                s = next((str(x).strip() for x in raw if str(x or "").strip()), "")
            else:
                s = str(raw or "").strip()
            if s:
                return s[:120]
    return ""


def _collect_attachment_contexts(fields, data, template_name, out):
    """把一个记录中附件字段的命名上下文写入 out（uid -> 上下文，先到先得）。"""
    if not isinstance(data, dict) or not isinstance(out, dict):
        return
    unit_name = primary_unit_name(fields, data)
    for f in fields or []:
        if not isinstance(f, dict) or f.get("type") not in ATTACHMENT_TYPES:
            continue
        raw = data.get(f.get("id"))
        if isinstance(raw, str):
            raw = [raw]
        if not isinstance(raw, list):
            continue
        seq = 0
        for uid in raw:
            s = str(uid or "").strip()
            if not ATTACHMENT_UID_RE.match(s):
                continue
            seq += 1
            if s not in out:
                out[s] = {"template_name": str(template_name or ""), "unit_name": unit_name,
                          "field_label": str(f.get("label") or ""), "seq": seq}


def _attachment_context_map(c):
    """扫描记录与归档记录，返回 附件UID -> 命名上下文 映射（按记录 ID 顺序先到先得）。"""
    out = {}
    for table, tpl_table, fk in (("records", "templates", "template_id"),
                                 ("archive_records", "archive_templates", "archive_template_id")):
        try:
            rows = c.execute(
                "SELECT r.data AS data, t.name AS tname, t.fields AS fields FROM %s r "
                "LEFT JOIN %s t ON t.id = r.%s ORDER BY r.id" % (table, tpl_table, fk)).fetchall()
        except Exception:
            rows = []
        for r in rows:
            try:
                data = json.loads(r["data"] or "{}")
                fields = json.loads(r["fields"] or "[]")
            except Exception:
                continue
            _collect_attachment_contexts(fields, data, r["tname"] or "", out)
    return out


def _migrate_attachments_to_dir(c):
    """升级迁移：把仍以 BLOB 形式保存在数据库中的附件写到附件目录并按当前命名规则命名；
    写入失败时保留原 BLOB，不影响使用。返回迁移数量。"""
    rows = c.execute(
        "SELECT id, uid, kind, filename, path, created_at, data FROM attachments "
        "WHERE (path IS NULL OR path='') AND data IS NOT NULL AND length(data)>0 ORDER BY id").fetchall()
    if not rows:
        return 0
    tpl = _attachment_template_in_conn(c)
    ctx_map = _attachment_context_map(c)
    moved = 0
    for r in rows:
        try:
            data = bytes(r["data"])
            if not data:
                continue
            ctx = dict(ctx_map.get(r["uid"]) or {})
            ctx["date"] = str(r["created_at"] or "")[:10] or today_str()
            name = _render_attachment_name(tpl, ctx, r["kind"], r["filename"])
            disk = _write_attachment_file(name, data)
            c.execute("UPDATE attachments SET path=?, data=? WHERE id=?",
                      (disk, sqlite3.Binary(b""), r["id"]))
            moved += 1
        except Exception:
            continue
    return moved


def reorganize_attachment_files():
    """按当前命名规则重命名附件目录中的全部已有附件文件（不改显示名称与内容）。

    先写入新文件并更新数据库，事务提交后再删除被替换的旧文件，避免中途失败导致附件丢失。
    返回 {"total", "renamed", "unchanged", "failed"}。
    """
    stats = {"total": 0, "renamed": 0, "unchanged": 0, "failed": 0}
    stale = []
    with connect() as c:
        tpl = _attachment_template_in_conn(c)
        rows = c.execute("SELECT id, uid, kind, filename, path, created_at, data FROM attachments ORDER BY id").fetchall()
        stats["total"] = len(rows)
        if not rows:
            return stats
        ctx_map = _attachment_context_map(c)
        for r in rows:
            old_path = str(r["path"] or "")
            old_full = _attachment_file_path(old_path) if old_path else None
            old_exists = bool(old_full and os.path.isfile(old_full))
            blob = bytes(r["data"]) if r["data"] else b""
            if not old_exists and not blob:
                stats["failed"] += 1
                continue
            ctx = dict(ctx_map.get(r["uid"]) or {})
            ctx["date"] = str(r["created_at"] or "")[:10] or today_str()
            desired = _render_attachment_name(tpl, ctx, r["kind"], r["filename"])
            if old_exists and desired == old_path:
                if blob:
                    c.execute("UPDATE attachments SET data=? WHERE id=?", (sqlite3.Binary(b""), r["id"]))
                stats["unchanged"] += 1
                continue
            try:
                if old_exists:
                    new_path = _copy_attachment_file(desired, old_full)
                else:
                    new_path = _write_attachment_file(desired, blob)
                c.execute("UPDATE attachments SET path=?, data=? WHERE id=?",
                          (new_path, sqlite3.Binary(b""), r["id"]))
                if old_path and old_path != new_path:
                    stale.append(old_path)
                if new_path == old_path:
                    stats["unchanged"] += 1
                else:
                    stats["renamed"] += 1
            except Exception:
                stats["failed"] += 1
    if stale:
        try:
            with connect() as c:
                referenced = set(str(x["path"]) for x in
                                 c.execute("SELECT path FROM attachments WHERE path<>''").fetchall())
        except Exception:
            referenced = set()
        for p in stale:
            if p and p not in referenced:
                _remove_attachment_file(p)
    return stats


def _remap_attachment_fields(fields, data, uid_map):
    out = dict(data or {})
    for f in fields or []:
        if f.get("type") not in ATTACHMENT_TYPES:
            continue
        fid = f.get("id")
        v = out.get(fid)
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list):
            out[fid] = []
            continue
        mapped = []
        for x in v:
            s = str(x).strip()
            if s in uid_map and uid_map[s] not in mapped:
                mapped.append(uid_map[s])
        out[fid] = mapped[:MAX_FIELD_ATTACHMENTS]
    return out


def create_record(tid, data, pending=0, owner_id=None, owner_name=""):
    tpl = get_template(tid)
    clean = clean_record_data(tpl, data)
    ts = now_str()
    is_pending = 1 if pending else 0
    with connect() as c:
        cur = c.execute("INSERT INTO records(template_id, data, created_at, updated_at, pending, owner_user_id, owner_name) VALUES (?,?,?,?,?,?,?)",
                        (tid, json.dumps(clean, ensure_ascii=False), ts, ts, is_pending, owner_id, str(owner_name or "")))
        rid = cur.lastrowid
        if is_pending:
            _log_change(c, rid, tid, "guest", summarize(tpl["fields"], clean, 80), "游客提交（待管理员确认入库）", None, clean, ts)
        else:
            detail = "新增记录，共 %d 个字段" % len(tpl["fields"])
            if owner_id is not None or owner_name:
                detail = "局域网用户「%s」录入，共 %d 个字段" % (owner_name or ("用户#%s" % owner_id), len(tpl["fields"]))
            _log_change(c, rid, tid, "create", summarize(tpl["fields"], clean, 80), detail, None, clean, ts)
            _ingest_units_from_record(c, tpl["fields"], clean, ts)
    return get_record(rid)


def bulk_create_records(tid, clean_list, note="通过 Excel / CSV 导入新增"):
    ts = now_str()
    with connect() as c:
        tpl = _template_row(c, tid)
        fields = json.loads(tpl["fields"] or "[]")
        for d in clean_list:
            cur = c.execute("INSERT INTO records(template_id, data, created_at, updated_at, pending) VALUES (?,?,?,?,0)",
                            (tid, json.dumps(d, ensure_ascii=False), ts, ts))
            rid = cur.lastrowid
            _log_change(c, rid, tid, "import", summarize(fields, d, 80), note, None, d, ts)
            _ingest_units_from_record(c, fields, d, ts)
    return len(clean_list)


def bulk_update_records(tid, updates):
    """导入覆盖：updates = [{"id": rid, "data": clean_new, "old": old_data}]，逐条更新并写日志。"""
    if not updates:
        return 0
    ts = now_str()
    n = 0
    with connect() as c:
        tpl = _template_row(c, tid)
        fields = json.loads(tpl["fields"] or "[]")
        removed_uids = set()
        for up in updates:
            try:
                rid = int(up["id"])
            except Exception:
                continue
            new_data = up["data"]
            row = c.execute("SELECT * FROM records WHERE id=? AND template_id=?", (rid, tid)).fetchone()
            if not row or row["deleted_at"] or int(row["pending"] or 0):
                continue
            old_data = up.get("old")
            if old_data is None:
                try:
                    old_data = json.loads(row["data"] or "{}")
                except Exception:
                    old_data = {}
            detail = _diff_detail(fields, old_data, new_data)
            c.execute("UPDATE records SET data=?, updated_at=? WHERE id=?",
                      (json.dumps(new_data, ensure_ascii=False), ts, rid))
            _log_change(c, rid, tid, "overwrite", summarize(fields, new_data, 80), detail, old_data, new_data, ts)
            _ingest_units_from_record(c, fields, new_data, ts)
            _o, _n = set(), set()
            _collect_data_uids(old_data, _o)
            _collect_data_uids(new_data, _n)
            removed_uids |= (_o - _n)
            n += 1
        if removed_uids:
            _delete_unreferenced_in_conn(c, removed_uids)
    return n


def get_record(rid):
    with connect() as c:
        r = _record_row(c, rid)
        tpl = c.execute("SELECT name FROM templates WHERE id=?", (r["template_id"],)).fetchone()
    d = _fmt_record(r)
    d["template_name"] = tpl["name"] if tpl else ""
    return d


def update_record(rid, data, operator=""):
    with connect() as c:
        r = _record_row(c, rid)
        if r["deleted_at"]:
            raise ValueError("该记录在回收站中，请先恢复后再编辑")
        if int(r.get("pending") or 0):
            raise ValueError("该记录为游客提交，待管理员确认入库后才能编辑")
        tpl = _template_row(c, r["template_id"])
        tpl["fields"] = json.loads(tpl["fields"] or "[]")
        try:
            old = json.loads(r["data"] or "{}")
        except Exception:
            old = {}
        data_for_clean = data
        if isinstance(data, dict) and isinstance(old, dict):
            data_for_clean = dict(data)
            for _hf in (tpl.get("fields") or []):
                _hfid = _hf.get("id")
                if _hf.get("hidden") and _hfid not in data_for_clean and _hfid in old:
                    data_for_clean[_hfid] = old.get(_hfid)
        clean = clean_record_data(tpl, data_for_clean)
        if _has_changes(tpl["fields"], old, clean):
            ts = now_str()
            c.execute("UPDATE records SET data=?, updated_at=? WHERE id=?",
                      (json.dumps(clean, ensure_ascii=False), ts, rid))
            _detail = _diff_detail(tpl["fields"], old, clean)
            if operator:
                _detail = "%s修改：%s" % (operator, _detail)
            _log_change(c, rid, r["template_id"], "update", summarize(tpl["fields"], clean, 80),
                        _detail, old, clean, ts)
            _ingest_units_from_record(c, tpl["fields"], clean, ts)
            _old_uids, _new_uids = set(), set()
            _collect_data_uids(old, _old_uids)
            _collect_data_uids(clean, _new_uids)
            if _old_uids - _new_uids:
                _delete_unreferenced_in_conn(c, _old_uids - _new_uids)
    return get_record(rid)


def _id_list(ids):
    out = []
    for i in ids or []:
        try:
            out.append(int(i))
        except Exception:
            pass
    return out


def _log_fields(c, tid):
    row = c.execute("SELECT fields FROM templates WHERE id=?", (tid,)).fetchone()
    if not row:
        return []
    try:
        return json.loads(row["fields"] or "[]")
    except Exception:
        return []


def soft_delete_records(ids):
    ids = _id_list(ids)
    if not ids:
        return 0
    ts = now_str()
    n = 0
    with connect() as c:
        for rid in ids:
            row = c.execute("SELECT * FROM records WHERE id=? AND deleted_at IS NULL", (rid,)).fetchone()
            if not row:
                continue
            rec = _fmt_record(row)
            fields = _log_fields(c, row["template_id"])
            c.execute("UPDATE records SET deleted_at=?, delete_pending=0 WHERE id=? AND deleted_at IS NULL", (ts, rid))
            detail = "拒绝游客提交，移入回收站" if rec.get("pending") else "移入回收站"
            _log_change(c, rid, row["template_id"], "delete", summarize(fields, rec["data"], 80), detail, rec["data"], None, ts)
            n += 1
    return n


def restore_records(ids):
    ids = _id_list(ids)
    if not ids:
        return 0
    ts = now_str()
    n = 0
    with connect() as c:
        for rid in ids:
            row = c.execute("SELECT * FROM records WHERE id=? AND deleted_at IS NOT NULL", (rid,)).fetchone()
            if not row:
                continue
            rec = _fmt_record(row)
            fields = _log_fields(c, row["template_id"])
            _was_req = bool(rec.get("delete_pending"))
            c.execute("UPDATE records SET deleted_at=NULL, delete_pending=0 WHERE id=?", (rid,))
            detail = "恢复到待确认列表" if rec.get("pending") else ("管理员拒绝删除申请并恢复记录" if _was_req else "从回收站恢复")
            _log_change(c, rid, row["template_id"], "restore", summarize(fields, rec["data"], 80), detail, None, rec["data"], ts)
            n += 1
    return n


def purge_records(ids):
    ids = _id_list(ids)
    if not ids:
        return 0
    ts = now_str()
    n = 0
    with connect() as c:
        att_cand = set()
        for rid in ids:
            row = c.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
            if not row:
                continue
            rec = _fmt_record(row)
            fields = _log_fields(c, row["template_id"])
            _pdetail = "管理员确认删除申请并彻底删除（不可恢复）" if rec.get("delete_pending") else "彻底删除（不可恢复）"
            _log_change(c, rid, row["template_id"], "purge", summarize(fields, rec["data"], 80), _pdetail, rec["data"], None, ts)
            c.execute("DELETE FROM records WHERE id=?", (rid,))
            _collect_data_uids(rec["data"], att_cand)
            n += 1
        if att_cand:
            _delete_unreferenced_in_conn(c, att_cand)
    return n


def empty_trash():
    with connect() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM records WHERE deleted_at IS NOT NULL").fetchall()]
    if not ids:
        return 0
    return purge_records(ids)


def lan_delete_record(rid, owner_user_id, owner_name=""):
    """局域网用户申请删除自己的记录：软删除，标记待管理员确认。"""
    with connect() as c:
        row = c.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
        if not row:
            raise ValueError("记录不存在或已被彻底删除")
        if row["deleted_at"]:
            raise ValueError("该记录已删除或已提交删除申请")
        try:
            _ouid = int(row["owner_user_id"] or 0)
        except Exception:
            _ouid = 0
        if _ouid != int(owner_user_id or 0):
            raise ValueError("无权删除该记录")
        rec = _fmt_record(row)
        fields = _log_fields(c, row["template_id"])
        ts = now_str()
        c.execute("UPDATE records SET deleted_at=?, delete_pending=1, updated_at=? WHERE id=?", (ts, ts, rid))
        who = owner_name or rec.get("owner_name") or ("用户#%s" % owner_user_id)
        _log_change(c, rid, row["template_id"], "delete_request", summarize(fields, rec["data"], 80),
                    "局域网用户「%s」申请删除（软删除，待管理员确认）" % who, rec["data"], None, ts)
    return True


def list_delete_requests(q=""):
    q = (q or "").strip().lower()
    with connect() as c:
        rows = c.execute("SELECT r.*, t.name AS template_name, t.fields AS template_fields FROM records r JOIN templates t ON t.id=r.template_id "
                         "WHERE r.deleted_at IS NOT NULL AND r.delete_pending=1 ORDER BY r.id DESC").fetchall()
    items = []
    for r in rows:
        try:
            fields = json.loads(r["template_fields"] or "[]")
        except Exception:
            fields = []
        d = _fmt_record(r)
        d["template_name"] = r["template_name"] or ""
        d["fields"] = fields
        d["summary"] = summarize(fields, d["data"])
        if q and q not in (d["summary"] + "\n" + d["template_name"] + "\n" + str(d.get("owner_name") or "") + "\n" + str(d["id"])).lower():
            continue
        items.append(d)
    return {"items": items, "total": len(items)}


def delete_pending_count():
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM records WHERE deleted_at IS NOT NULL AND delete_pending=1").fetchone()[0]


def _like_escape(q):
    return "%" + str(q).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _fields_by_id(template):
    return {f["id"]: f for f in template["fields"]}


def _match_query(data, q, fields=None):
    q = (q or "").strip().lower()
    if not q:
        return True
    parts = []
    for v in (data or {}).values():
        if isinstance(v, list):
            parts.extend(str(x) for x in v)
        elif isinstance(v, dict):
            parts.extend(str(x) for x in v.values() if x is not None)
        elif v is not None:
            parts.append(str(v))
    for f in fields or []:
        if f.get("type") in ATTACHMENT_TYPES:
            parts.append(attachment_display(f, (data or {}).get(f.get("id")), max_names=20, limit=500))
    return q in "\n".join(parts).lower()


def _match_filters(fields_by_id, data, filters):
    data = data or {}
    for key, val in (filters or {}).items():
        if val is None:
            continue
        val = str(val).strip()
        if val == "":
            continue
        if key.endswith("__from") or key.endswith("__to"):
            base = key.rsplit("__", 1)[0]
            f = fields_by_id.get(base)
            if not f or f["type"] != "date" or not DATE_RE.match(val):
                continue
            v = str(data.get(base) or "").strip()
            if not v:
                return False
            if key.endswith("__from") and v < val:
                return False
            if key.endswith("__to") and v > val:
                return False
            continue
        f = fields_by_id.get(key)
        if not f or f["type"] not in CHOICE_TYPES:
            continue
        v = data.get(key)
        if f["type"] == "checkbox":
            if not isinstance(v, list) or val not in [str(x) for x in v]:
                return False
        else:
            if str(v if v is not None else "").strip() != val:
                return False
    return True


def _sort_records(fields_by_id, items, sort, order):
    desc = str(order or "").lower() == "desc"
    if sort in ("created_at", "updated_at"):
        items.sort(key=lambda r: ((r.get(sort) or ""), r["id"]), reverse=desc)
        return items
    if sort == "id":
        items.sort(key=lambda r: r["id"], reverse=desc)
        return items
    f = fields_by_id.get(sort)
    if not f:
        items.sort(key=lambda r: ((r.get("created_at") or ""), r["id"]), reverse=True)
        return items
    ftype = f["type"]

    def key_of(r):
        v = (r.get("data") or {}).get(sort)
        if ftype == "number":
            try:
                return float(v)
            except Exception:
                return None
        if isinstance(v, list):
            v = "、".join(str(x) for x in v)
        if v is None:
            return None
        s = str(v)
        return s if s != "" else None

    nonempty, empty = [], []
    for r in items:
        kv = key_of(r)
        if kv is None:
            empty.append(r)
        else:
            nonempty.append((kv, r))
    nonempty.sort(key=lambda x: x[0], reverse=desc)
    return [r for _, r in nonempty] + empty


def _fetch_active_records(c, tid):
    rows = c.execute("SELECT * FROM records WHERE template_id=? AND deleted_at IS NULL AND pending=0 ORDER BY id", (tid,)).fetchall()
    return [_fmt_record(r) for r in rows]


def query_records(tid, q="", filters=None, page=1, page_size=20, sort="created_at", order="desc", owner_user_id=None):
    tpl = get_template(tid)
    fields_by_id = _fields_by_id(tpl)
    try:
        page_size = int(page_size)
    except Exception:
        page_size = 20
    page_size = max(1, min(page_size, 200))
    try:
        page = int(page)
    except Exception:
        page = 1
    page = max(1, page)
    owner_filter = None
    if owner_user_id is not None:
        try:
            owner_filter = int(owner_user_id)
        except Exception:
            owner_filter = -1
    has_q = bool(str(q or "").strip())
    has_filters = any(str(v).strip() for v in (filters or {}).values() if v is not None)
    # 无关键词、无筛选且按时间 / ID 排序时走 SQL 分页快路径，避免把全部记录读入内存
    if not has_q and not has_filters and sort in ("created_at", "updated_at", "id"):
        where = "template_id=? AND deleted_at IS NULL AND pending=0"
        params = [tid]
        if owner_filter is not None:
            where += " AND owner_user_id=?"
            params.append(owner_filter)
        desc = str(order or "").lower() == "desc"
        if sort == "id":
            order_sql = "id " + ("DESC" if desc else "ASC")
        else:
            order_sql = "%s %s, id %s" % (sort, "DESC" if desc else "ASC", "DESC" if desc else "ASC")
        with connect() as c:
            total = c.execute("SELECT COUNT(*) FROM records WHERE " + where, params).fetchone()[0]
            pages = max(1, (total + page_size - 1) // page_size)
            if page > pages:
                page = pages
            rows = c.execute("SELECT * FROM records WHERE " + where + " ORDER BY " + order_sql + " LIMIT ? OFFSET ?",
                             params + [page_size, (page - 1) * page_size]).fetchall()
            items = [_fmt_record(r) for r in rows]
        return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": pages}
    with connect() as c:
        records = _fetch_active_records(c, tid)
    if owner_filter is not None:
        records = [r for r in records if r.get("owner_user_id") == owner_filter]
    items = [r for r in records if _match_query(r["data"], q, tpl.get("fields")) and _match_filters(fields_by_id, r["data"], filters)]
    items = _sort_records(fields_by_id, items, sort, order)
    total = len(items)
    pages = max(1, (total + page_size - 1) // page_size)
    if page > pages:
        page = pages
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "total": total, "page": page, "page_size": page_size, "pages": pages}


def records_for_export(tpl, scope="all", ids=None, q="", filters=None, sort="created_at", order="desc"):
    fields_by_id = _fields_by_id(tpl)
    with connect() as c:
        records = _fetch_active_records(c, tpl["id"])
    if scope == "selected":
        idset = set(_id_list(ids))
        return [r for r in records if r["id"] in idset]
    if scope == "filtered":
        items = [r for r in records if _match_query(r["data"], q, tpl.get("fields")) and _match_filters(fields_by_id, r["data"], filters)]
        return _sort_records(fields_by_id, items, sort, order)
    return records


def format_unit_value(v, multiline=True, field=None):
    """把单位信息字典格式化为便于展示 / 导出的文本；传入 field 时只显示「入记录表」的子项。"""
    if isinstance(v, dict):
        name = str(v.get("name") or "").strip()
        address = str(v.get("address") or "").strip()
        contact = str(v.get("contact") or "").strip()
        phone = str(v.get("phone") or "").strip()
    elif v is None:
        return ""
    else:
        return str(v).strip()
    if field is not None:
        _modes = unit_modes(field)
        if _modes["address"] != "both":
            address = ""
        if _modes["contact"] != "both":
            contact = ""
        if _modes["phone"] != "both":
            phone = ""
    if multiline:
        lines = []
        if name:
            lines.append(name)
        row = []
        if contact:
            row.append("联系人：" + contact)
        if phone:
            row.append("电话：" + phone)
        if row:
            lines.append("　".join(row))
        if address:
            lines.append("地址：" + address)
        return "\n".join(lines)
    parts = []
    if name:
        parts.append(name)
    if contact:
        parts.append("联系人：" + contact)
    if phone:
        parts.append("电话：" + phone)
    if address:
        parts.append("地址：" + address)
    return " · ".join(parts)


def parse_unit_text(raw):
    """解析单位信息单元格 / 文本：首行为单位名称，其余尝试识别「联系人 / 电话 / 地址：」。"""
    if isinstance(raw, dict):
        return {"name": str(raw.get("name") or "").strip(), "address": str(raw.get("address") or "").strip(),
                "contact": str(raw.get("contact") or "").strip(), "phone": str(raw.get("phone") or "").strip()}
    s = str(raw if raw is not None else "").strip()
    if not s:
        return {"name": "", "address": "", "contact": "", "phone": ""}
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", s) if ln.strip()]
    name = lines[0] if lines else ""
    rest = " ".join(lines[1:]) if len(lines) > 1 else ""
    search = rest if rest else s

    def grab(label):
        m = re.search(label + r"[：:]\s*([^；;，,\n\u3000]+)", search)
        return m.group(1).strip() if m else ""

    return {"name": name, "address": grab("地址"), "contact": grab("联系人"), "phone": grab("电话")}


def unit_by_name(name):
    name = str(name or "").strip()
    if not name:
        return None
    with connect() as c:
        r = c.execute("SELECT * FROM units WHERE name=?", (name,)).fetchone()
    return dict(r) if r else None


def unit_value_for_name(name):
    """根据单位名称生成单位信息字典：单位库已有则自动带出地址 / 联系人 / 电话。"""
    name = str(name or "").strip()
    u = unit_by_name(name)
    if u:
        return {"name": u["name"], "address": u.get("address") or "", "contact": u.get("contact") or "",
                "phone": u.get("phone") or ""}
    return {"name": name, "address": "", "contact": "", "phone": ""}


def unit_value_from_import(raw):
    """导入时解析单位信息：优先按单位名称从单位库带出完整信息，否则保留解析结果。"""
    parsed = parse_unit_text(raw)
    if not parsed.get("name"):
        return parsed
    u = unit_by_name(parsed["name"])
    if u:
        return {"name": u["name"], "address": u.get("address") or "", "contact": u.get("contact") or "",
                "phone": u.get("phone") or ""}
    return parsed


def summarize(fields, data, limit=90):
    parts = []
    ordered = [f for f in fields if f.get("show_in_list")] + [f for f in fields if not f.get("show_in_list")]
    for f in ordered:
        v = data.get(f["id"])
        if f.get("type") == "unit":
            if isinstance(v, dict):
                nm = str(v.get("name") or "").strip()
            else:
                nm = str(v or "").strip()
            if nm:
                parts.append(nm)
                if len(parts) >= 3:
                    break
            continue
        if f.get("type") in ATTACHMENT_TYPES:
            if isinstance(v, list):
                n = len([x for x in v if str(x).strip()])
            else:
                n = 1 if v else 0
            if n:
                parts.append(("%d张图片" if f["type"] == "image" else "%d个附件") % n)
                if len(parts) >= 3:
                    break
            continue
        if isinstance(v, list):
            v = "、".join(str(x) for x in v)
        if v is None:
            continue
        s = str(v).strip()
        if not s:
            continue
        parts.append(s)
        if len(parts) >= 3:
            break
    s = re.sub(r"\s+", " ", " · ".join(parts))
    return s[:limit] + ("…" if len(s) > limit else "")


def list_trash(q="", page=1, page_size=20):
    try:
        page_size = int(page_size)
    except Exception:
        page_size = 20
    page_size = max(1, min(page_size, 200))
    try:
        page = max(1, int(page))
    except Exception:
        page = 1
    where = ["r.deleted_at IS NOT NULL"]
    params = []
    q = (q or "").strip()
    if q:
        like = _like_escape(q)
        where.append("(r.data LIKE ? ESCAPE '\\' OR t.name LIKE ? ESCAPE '\\')")
        params.extend([like, like])
    where_sql = " AND ".join(where)
    with connect() as c:
        total = c.execute("SELECT COUNT(*) FROM records r JOIN templates t ON t.id = r.template_id WHERE " + where_sql, params).fetchone()[0]
        pages = max(1, (total + page_size - 1) // page_size)
        if page > pages:
            page = pages
        rows = c.execute(
            "SELECT r.*, t.name AS template_name, t.fields AS template_fields FROM records r JOIN templates t ON t.id = r.template_id WHERE "
            + where_sql + " ORDER BY r.deleted_at DESC, r.id DESC LIMIT ? OFFSET ?",
            params + [page_size, (page - 1) * page_size]).fetchall()
    items = []
    for r in rows:
        d = _fmt_record(r, r["template_name"])
        try:
            fields = json.loads(r["template_fields"] or "[]")
        except Exception:
            fields = []
        d["fields"] = fields
        d["summary"] = summarize(fields, d["data"])
        items.append(d)
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": pages}


def overview():
    templates = list_templates()
    today = today_str()
    with connect() as c:
        total_records = c.execute("SELECT COUNT(*) FROM records WHERE deleted_at IS NULL AND pending=0").fetchone()[0]
        trash_count = c.execute("SELECT COUNT(*) FROM records WHERE deleted_at IS NOT NULL").fetchone()[0]
        pending_cnt = c.execute("SELECT COUNT(*) FROM records WHERE deleted_at IS NULL AND pending=1").fetchone()[0]
        today_count = c.execute("SELECT COUNT(*) FROM records WHERE deleted_at IS NULL AND pending=0 AND created_at LIKE ?", (today + "%",)).fetchone()[0]
        recent_rows = c.execute(
            "SELECT r.*, t.name AS template_name, t.fields AS template_fields FROM records r JOIN templates t ON t.id = r.template_id "
            "WHERE r.deleted_at IS NULL AND r.pending=0 ORDER BY r.created_at DESC, r.id DESC LIMIT 8").fetchall()
    recent = []
    for r in recent_rows:
        try:
            fields = json.loads(r["template_fields"] or "[]")
        except Exception:
            fields = []
        d = _fmt_record(r, r["template_name"])
        d["summary"] = summarize(fields, d["data"])
        recent.append(d)
    return {"templates": templates, "recent": recent,
            "stats": {"template_count": len(templates), "record_count": total_records,
                      "today_count": today_count, "trash_count": trash_count, "pending_count": pending_cnt}}


# ---------------------------------------------------------------------------
# 整库备份 / 恢复
# ---------------------------------------------------------------------------

def _templates_block():
    templates = list_templates()
    out = []
    with connect() as c:
        for t in templates:
            rows = c.execute("SELECT data, created_at, updated_at FROM records WHERE template_id=? AND deleted_at IS NULL AND pending=0 ORDER BY id",
                             (t["id"],)).fetchall()
            out.append({
                "name": t["name"], "description": t["description"], "fields": t["fields"],
                "created_at": t["created_at"], "updated_at": t["updated_at"],
                "records": [{"data": json.loads(r["data"] or "{}"), "created_at": r["created_at"], "updated_at": r["updated_at"]} for r in rows],
            })
    return out


def _archives_block():
    out = []
    with connect() as c:
        for a in c.execute("SELECT * FROM archive_templates ORDER BY id").fetchall():
            try:
                fields = json.loads(a["fields"] or "[]")
            except Exception:
                fields = []
            rows = c.execute("SELECT * FROM archive_records WHERE archive_template_id=? ORDER BY id", (a["id"],)).fetchall()
            recs = []
            for r in rows:
                try:
                    data = json.loads(r["data"] or "{}")
                except Exception:
                    data = {}
                recs.append({
                    "original_record_id": r["original_record_id"], "data": data,
                    "created_at": r["created_at"], "updated_at": r["updated_at"], "deleted_at": r["deleted_at"],
                    "pending": r["pending"], "owner_user_id": r["owner_user_id"], "owner_name": r["owner_name"],
                    "delete_pending": r["delete_pending"], "archived_at": r["archived_at"],
                })
            out.append({
                "name": a["name"], "description": a["description"], "fields": fields,
                "archived_at": a["archived_at"], "archived_by": a["archived_by"],
                "original_template_id": a["original_template_id"], "records": recs,
            })
    return out


def _attachments_for_blocks(blocks, archives=None):
    recs = []
    for b in blocks or []:
        recs.extend(b.get("records") or [])
    for a in archives or []:
        recs.extend(a.get("records") or [])
    return _attachments_payload(recs)


def _attachments_for_templates(blocks):
    return _attachments_for_blocks(blocks)


def export_backup(include_archives=True):
    blocks = _templates_block()
    archives = _archives_block() if include_archives else []
    return {"app": APP_NAME, "format": "inspection-backup", "version": 3, "exported_at": now_str(),
            "templates": blocks, "archives": archives,
            "attachments": _attachments_for_blocks(blocks, archives)}


def import_backup(payload, mode="merge"):
    if not isinstance(payload, dict) or payload.get("format") != "inspection-backup":
        raise ValueError("不是有效的备份文件（请选择由本程序导出的备份 .json 文件）")
    if mode not in ("merge", "replace"):
        raise ValueError("不支持的恢复方式")
    tpl_list = payload.get("templates")
    if not isinstance(tpl_list, list):
        raise ValueError("备份文件内容不完整")
    has_archives = "archives" in payload and isinstance(payload.get("archives"), list)
    raw_archives = payload.get("archives") if has_archives else []
    stats = {"templates_added": 0, "templates_merged": 0, "records_imported": 0, "records_skipped": 0,
             "attachments_imported": 0, "attachments_skipped": 0,
             "archives_imported": 0, "archive_records_imported": 0, "archives_skipped": 0, "mode": mode}
    ts = now_str()
    with connect() as c:
        old_att_cand = set()
        if mode == "replace":
            for _r in c.execute("SELECT data FROM records").fetchall():
                try:
                    _collect_data_uids(json.loads(_r["data"] or "{}"), old_att_cand)
                except Exception:
                    pass
            if has_archives:
                for _r in c.execute("SELECT data FROM archive_records").fetchall():
                    try:
                        _collect_data_uids(json.loads(_r["data"] or "{}"), old_att_cand)
                    except Exception:
                        pass
                c.execute("DELETE FROM archive_templates")
            c.execute("DELETE FROM change_logs")
            c.execute("DELETE FROM records")
            c.execute("DELETE FROM templates")
        uid_map, att_n, att_skip = _import_attachments_in_conn(c, payload.get("attachments"))
        stats["attachments_imported"] += att_n
        stats["attachments_skipped"] += att_skip
        for raw_t in tpl_list:
            if not isinstance(raw_t, dict):
                continue
            tname = str(raw_t.get("name") or "").strip()[:40]
            if not tname:
                raise ValueError("备份中存在缺少名称的模板")
            desc = str(raw_t.get("description") or "")[:300]
            try:
                norm_fields = normalize_fields(raw_t.get("fields") or [])
            except ValueError as e:
                raise ValueError("备份中模板「%s」的字段定义无效：%s" % (tname, e))
            raw_records = raw_t.get("records") or []
            existing = c.execute("SELECT * FROM templates WHERE name=?", (tname,)).fetchone()
            if existing:
                stats["templates_merged"] += 1
                ex_fields = json.loads(existing["fields"] or "[]")
                label_to_existing = {f["label"]: f for f in ex_fields}
                id_map = {}
                changed = False
                for bf in norm_fields:
                    orig_id = bf["id"]
                    ex = label_to_existing.get(bf["label"])
                    if ex:
                        id_map[orig_id] = ex["id"]
                    else:
                        bf["id"] = "f_" + uuid.uuid4().hex[:10]
                        ex_fields.append(bf)
                        label_to_existing[bf["label"]] = bf
                        id_map[orig_id] = bf["id"]
                        changed = True
                if changed:
                    try:
                        ex_fields = normalize_fields(ex_fields)
                    except ValueError:
                        pass
                    c.execute("UPDATE templates SET fields=?, updated_at=? WHERE id=?",
                              (json.dumps(ex_fields, ensure_ascii=False), ts, existing["id"]))
                tpl_obj = {"id": existing["id"], "fields": ex_fields}
                tid = existing["id"]
            else:
                c_at = str(raw_t.get("created_at") or ts)[:19] or ts
                u_at = str(raw_t.get("updated_at") or ts)[:19] or ts
                cur = c.execute("INSERT INTO templates(name, description, fields, created_at, updated_at) VALUES (?,?,?,?,?)",
                                (tname, desc, json.dumps(norm_fields, ensure_ascii=False), c_at, u_at))
                tid = cur.lastrowid
                tpl_obj = {"id": tid, "fields": norm_fields}
                id_map = {f["id"]: f["id"] for f in norm_fields}
                stats["templates_added"] += 1
            for rr in raw_records:
                if not isinstance(rr, dict) or not isinstance(rr.get("data"), dict):
                    stats["records_skipped"] += 1
                    continue
                remapped = {id_map.get(k, k): v for k, v in rr["data"].items()}
                remapped = _remap_attachment_fields(tpl_obj.get("fields"), remapped, uid_map)
                try:
                    clean = clean_record_data(tpl_obj, remapped)
                except ValueError:
                    stats["records_skipped"] += 1
                    continue
                rc = str(rr.get("created_at") or ts)[:19] or ts
                ru = str(rr.get("updated_at") or ts)[:19] or ts
                c.execute("INSERT INTO records(template_id, data, created_at, updated_at) VALUES (?,?,?,?)",
                          (tid, json.dumps(clean, ensure_ascii=False), rc, ru))
                stats["records_imported"] += 1
        if has_archives:
            for raw_a in raw_archives:
                if not isinstance(raw_a, dict):
                    stats["archives_skipped"] += 1
                    continue
                aname = str(raw_a.get("name") or "").strip()[:40] or "归档模板"
                adesc = str(raw_a.get("description") or "")[:300]
                try:
                    afields = normalize_fields(raw_a.get("fields") or [])
                except ValueError:
                    stats["archives_skipped"] += 1
                    continue
                a_at = str(raw_a.get("archived_at") or ts)[:19] or ts
                a_by = str(raw_a.get("archived_by") or "")[:60]
                orig_tid = raw_a.get("original_template_id")
                try:
                    orig_tid = int(orig_tid) if orig_tid is not None else None
                except Exception:
                    orig_tid = None
                cur = c.execute(
                    "INSERT INTO archive_templates(original_template_id, name, description, fields, archived_at, archived_by) VALUES (?,?,?,?,?,?)",
                    (orig_tid, aname, adesc, json.dumps(afields, ensure_ascii=False), a_at, a_by))
                aid = cur.lastrowid
                stats["archives_imported"] += 1
                for rr in (raw_a.get("records") or []):
                    if not isinstance(rr, dict) or not isinstance(rr.get("data"), dict):
                        continue
                    adata = _remap_attachment_fields(afields, rr.get("data"), uid_map)
                    ar_at = str(rr.get("archived_at") or a_at)[:19] or a_at
                    c.execute(
                        "INSERT INTO archive_records(archive_template_id, original_record_id, data, created_at, updated_at, deleted_at, pending, owner_user_id, owner_name, delete_pending, archived_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (aid, rr.get("original_record_id"), json.dumps(adata, ensure_ascii=False),
                         rr.get("created_at"), rr.get("updated_at"), rr.get("deleted_at"), int(rr.get("pending") or 0),
                         rr.get("owner_user_id"), str(rr.get("owner_name") or ""), int(rr.get("delete_pending") or 0), ar_at))
                    stats["archive_records_imported"] += 1
        if uid_map:
            _delete_unreferenced_in_conn(c, set(uid_map.values()))
        if old_att_cand:
            _delete_unreferenced_in_conn(c, old_att_cand)
    return stats


# ---------------------------------------------------------------------------
# 数据库文件级备份（SQLite 在线备份 API，含附件 BLOB，适合大库）
# ---------------------------------------------------------------------------

def backup_database_file(dest_path):
    """使用 SQLite 在线备份 API 把当前数据库完整备份到 dest_path。

    附件文件已外置到 data\\attachments：备份时把附件文件内容写回备份库的 data 列并清空 path，
    使备份出的 .db 文件自身包含全部附件，可单独复制恢复。
    """
    dest_path = os.path.abspath(dest_path)
    parent = os.path.dirname(dest_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    src = sqlite3.connect(DB_PATH, timeout=20)
    dst = sqlite3.connect(dest_path)
    try:
        src.backup(dst)
        try:
            rows = dst.execute("SELECT uid, path, data FROM attachments WHERE path<>''").fetchall()
            for uid, path, data in rows:
                raw = _read_attachment_file(path)
                if raw is None and data:
                    raw = bytes(data)
                if raw is None:
                    continue
                dst.execute("UPDATE attachments SET data=?, path='' WHERE uid=?",
                            (sqlite3.Binary(raw), uid))
            dst.commit()
        except Exception:
            pass
    finally:
        try:
            dst.close()
        except Exception:
            pass
        try:
            src.close()
        except Exception:
            pass
    return dest_path


def get_auto_backup_enabled():
    v = get_meta("auto_backup_enabled")
    return True if v is None else str(v) != "0"


def set_auto_backup_enabled(enabled):
    set_meta("auto_backup_enabled", "1" if enabled else "0")


def create_backup_now():
    bdir = os.path.join(DATA_DIR, "backups")
    os.makedirs(bdir, exist_ok=True)
    dest = os.path.join(bdir, "inspection_manual_%s.db" % datetime.now().strftime("%Y%m%d_%H%M%S"))
    return backup_database_file(dest)


def auto_backup_daily(keep=3):
    """每日首次启动时自动备份数据库文件，保留最近 keep 份；返回备份路径或 None。"""
    if not get_auto_backup_enabled():
        return None
    today = today_str()
    if str(get_meta("last_auto_backup", "") or "") == today:
        return None
    bdir = os.path.join(DATA_DIR, "backups")
    os.makedirs(bdir, exist_ok=True)
    dest = os.path.join(bdir, "inspection_%s.db" % datetime.now().strftime("%Y%m%d"))
    tmp = dest + ".tmp"
    try:
        backup_database_file(tmp)
        os.replace(tmp, dest)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return None
    try:
        files = sorted(f for f in os.listdir(bdir) if f.startswith("inspection_") and f.endswith(".db"))
        for old in files[:-max(1, int(keep))]:
            try:
                os.remove(os.path.join(bdir, old))
            except Exception:
                pass
    except Exception:
        pass
    set_meta("last_auto_backup", today)
    return dest


# ---------------------------------------------------------------------------
# 软件设置：欢迎页名称 / 启动密码
# ---------------------------------------------------------------------------

DEFAULT_APP_TITLE = APP_NAME


def get_meta(key, default=None):
    with connect() as c:
        row = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(key, value):
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?,?)", (key, str(value)))


def delete_meta(key):
    with connect() as c:
        c.execute("DELETE FROM meta WHERE key=?", (key,))


def get_lan_enabled():
    v = get_meta("lan_enabled")
    return True if v is None else str(v) != "0"


def set_lan_enabled(enabled):
    set_meta("lan_enabled", "1" if enabled else "0")


def get_fill_sync_enabled():
    return str(get_meta("fill_sync_enabled", "0")) == "1"


def set_fill_sync_enabled(enabled):
    set_meta("fill_sync_enabled", "1" if enabled else "0")


def get_lan_port():
    try:
        p = int(str(get_meta("lan_port", "8765")).strip())
    except Exception:
        p = 8765
    if p < 1024 or p > 65535:
        p = 8765
    return p


def set_lan_port(port):
    p = int(port)
    if p < 1024 or p > 65535:
        raise ValueError("端口应为 1024–65535 之间的整数")
    set_meta("lan_port", str(p))
    return p


def get_lan_code():
    return str(get_meta("lan_code", "") or "").strip()


def set_lan_code(code):
    s = str(code if code is not None else "").strip()[:24]
    set_meta("lan_code", s)
    return s


def get_app_title():
    v = get_meta("app_title")
    if v is None:
        return DEFAULT_APP_TITLE
    v = str(v).strip()
    return v or DEFAULT_APP_TITLE


def set_app_title(title):
    title = (title or "").strip()
    if len(title) > 30:
        raise ValueError("名称不能超过 30 个字")
    if title == "" or title == DEFAULT_APP_TITLE:
        delete_meta("app_title")
        return DEFAULT_APP_TITLE
    set_meta("app_title", title)
    return title


PBKDF2_ITERATIONS = 120000


def _pw_hash(password, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))


def has_password():
    return bool(get_meta("app_password"))


def set_password(password):
    pw = password or ""
    if len(pw) < 4:
        raise ValueError("密码长度至少 4 位")
    if len(pw) > 64:
        raise ValueError("密码长度不能超过 64 位")
    salt = os.urandom(16)
    dk = _pw_hash(pw, salt, PBKDF2_ITERATIONS)
    payload = {"algo": "pbkdf2_sha256", "iterations": PBKDF2_ITERATIONS, "salt": salt.hex(), "hash": dk.hex()}
    set_meta("app_password", json.dumps(payload))


def verify_password(password):
    raw = get_meta("app_password")
    if not raw:
        return True
    try:
        p = json.loads(raw)
        salt = bytes.fromhex(p["salt"])
        it = int(p.get("iterations") or PBKDF2_ITERATIONS)
        expect = bytes.fromhex(p["hash"])
    except Exception:
        return False
    return hmac.compare_digest(_pw_hash(password or "", salt, it), expect)


def clear_password():
    delete_meta("app_password")


# ---------------------------------------------------------------------------
# 数据包（换电脑迁移）与表单模板包
# ---------------------------------------------------------------------------

def export_transfer(include_archives=True):
    blocks = _templates_block()
    archives = _archives_block() if include_archives else []
    return {"app": APP_NAME, "format": "inspection-transfer", "version": 3, "exported_at": now_str(),
            "app_version": APP_VERSION, "settings": {"app_title": get_app_title()}, "templates": blocks,
            "archives": archives, "attachments": _attachments_for_blocks(blocks, archives)}


def import_transfer(payload, mode="merge"):
    if not isinstance(payload, dict) or payload.get("format") != "inspection-transfer":
        raise ValueError("不是有效的数据包文件（请选择由本程序导出的「数据转移包」）")
    if mode not in ("merge", "replace"):
        raise ValueError("不支持的导入方式")
    tpl_list = payload.get("templates")
    if not isinstance(tpl_list, list):
        raise ValueError("数据包内容不完整")
    bk_payload = {"format": "inspection-backup", "templates": tpl_list,
                  "attachments": payload.get("attachments") or []}
    if "archives" in payload:
        bk_payload["archives"] = payload.get("archives") or []
    stats = import_backup(bk_payload, mode)
    if mode == "replace":
        settings = payload.get("settings") or {}
        if isinstance(settings, dict) and "app_title" in settings:
            try:
                set_app_title(settings.get("app_title") or "")
            except ValueError:
                pass
    return stats


def export_template_package(tid, include_records=False):
    t = get_template(tid)
    block = {"name": t["name"], "description": t.get("description") or "", "fields": t["fields"],
             "unit_quota": t.get("unit_quota") or default_unit_quota(), "records": []}
    if include_records:
        with connect() as c:
            rows = c.execute("SELECT data, created_at, updated_at FROM records WHERE template_id=? AND deleted_at IS NULL AND pending=0 ORDER BY id",
                             (tid,)).fetchall()
        block["records"] = [{"data": json.loads(r["data"] or "{}"), "created_at": r["created_at"], "updated_at": r["updated_at"]} for r in rows]
    return {"app": APP_NAME, "format": "inspection-template", "version": 2, "exported_at": now_str(),
            "template": block, "attachments": _attachments_payload(block["records"])}


def import_template_package(payload):
    if not isinstance(payload, dict) or payload.get("format") != "inspection-template":
        raise ValueError("不是有效的模板包文件（请选择由本程序导出的模板包 .json）")
    raw = payload.get("template")
    if not isinstance(raw, dict):
        raise ValueError("模板包内容不完整")
    name = str(raw.get("name") or "").strip()[:40] or "导入模板"
    desc = str(raw.get("description") or "")[:300]
    try:
        fields = normalize_fields(raw.get("fields") or [])
    except ValueError as e:
        raise ValueError("模板包中的字段定义无效：%s" % e)
    if not fields:
        raise ValueError("模板包中没有任何字段")
    try:
        uq = normalize_unit_quota(raw.get("unit_quota") or {}, fields)
    except ValueError:
        uq = default_unit_quota()
    qc = _unit_quota_sql(uq)
    stats = {"renamed": False, "records_imported": 0, "records_skipped": 0,
             "attachments_imported": 0, "attachments_skipped": 0}
    ts = now_str()
    tpl_obj = {"id": None, "fields": fields}
    with connect() as c:
        existing = set(r["name"] for r in c.execute("SELECT name FROM templates").fetchall())
        if name not in existing:
            new_name = name
        else:
            stats["renamed"] = True
            new_name = (name[:34] + "（导入）")[:40]
            k = 2
            while new_name in existing:
                suffix = "（导入%d）" % k
                new_name = (name[:40 - len(suffix)] + suffix)[:40]
                k += 1
        cur = c.execute(
            "INSERT INTO templates(name, description, fields, unit_quota_enabled, unit_quota_per_unit, unit_quota_units, unit_quota_tags, unit_field_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (new_name, desc, json.dumps(fields, ensure_ascii=False), qc[0], qc[1], qc[2], qc[3], qc[4], ts, ts))
        tid = cur.lastrowid
        tpl_obj["id"] = tid
        uid_map, att_n, att_skip = _import_attachments_in_conn(c, payload.get("attachments"))
        stats["attachments_imported"] = att_n
        stats["attachments_skipped"] = att_skip
        for rr in (raw.get("records") or []):
            if not isinstance(rr, dict) or not isinstance(rr.get("data"), dict):
                stats["records_skipped"] += 1
                continue
            remapped = _remap_attachment_fields(fields, rr.get("data"), uid_map)
            try:
                clean = clean_record_data(tpl_obj, remapped)
            except ValueError:
                stats["records_skipped"] += 1
                continue
            rc = str(rr.get("created_at") or ts)[:19] or ts
            ru = str(rr.get("updated_at") or ts)[:19] or ts
            cur2 = c.execute("INSERT INTO records(template_id, data, created_at, updated_at, pending) VALUES (?,?,?,?,0)",
                             (tid, json.dumps(clean, ensure_ascii=False), rc, ru))
            _log_change(c, cur2.lastrowid, tid, "import", summarize(fields, clean, 80), "通过模板包导入", None, clean, ru)
            stats["records_imported"] += 1
        if uid_map:
            _delete_unreferenced_in_conn(c, set(uid_map.values()))
    stats["template_id"] = tid
    stats["template_name"] = new_name
    stats["field_count"] = len(fields)
    return stats

# ---------------------------------------------------------------------------
# 改动日志（每条记录保留最近 LOG_KEEP 次）
# ---------------------------------------------------------------------------

LOG_ACTIONS = [("create", "新增记录"), ("update", "编辑记录"), ("overwrite", "导入覆盖"), ("import", "导入新增"),
               ("guest", "游客提交"), ("fill_sync", "队员同步入库"), ("fill_pending", "队员提交待确认"),
               ("confirm", "确认入库"), ("delete", "移入回收站"), ("delete_request", "申请删除"),
               ("restore", "恢复记录"), ("purge", "彻底删除"), ("fill_edit", "队员修改已同步记录")]
LOG_ACTION_LABELS = dict(LOG_ACTIONS)


def _val_text(field, v):
    if v is None:
        return ""
    if isinstance(field, dict) and field.get("type") == "unit":
        return format_unit_value(v, multiline=False, field=field) or "（空）"
    if isinstance(field, dict) and field.get("type") in ATTACHMENT_TYPES:
        return attachment_display(field, v, max_names=4, limit=120) or "（空）"
    if isinstance(v, list):
        return "、".join(str(x) for x in v)
    return str(v)


def _diff_detail(fields, before, after, limit=260):
    before = before or {}
    after = after or {}
    parts = []

    def short(s):
        s = s.replace("\n", " ")
        return s if len(s) <= 22 else s[:21] + "…"

    for f in fields:
        fid = f["id"]
        ta = _val_text(f, before.get(fid))
        tb = _val_text(f, after.get(fid))
        if ta == tb:
            continue
        parts.append("%s：%s → %s" % (f["label"], short(ta) or "（空）", short(tb) or "（空）"))
    if not parts:
        return "内容无变化"
    text = "；".join(parts)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _norm_cmp_v(v):
    if isinstance(v, list):
        return [str(x) for x in v]
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        fv = float(v)
        return str(int(fv)) if fv.is_integer() else str(round(fv, 6))
    if v is None:
        return ""
    return str(v).strip()


def _data_cmp(data):
    return dict((k, _norm_cmp_v(v)) for k, v in (data or {}).items())


def _has_changes(fields, before, after):
    cb = _data_cmp(before)
    ca = _data_cmp(after)
    for f in fields:
        fid = f["id"]
        if cb.get(fid, "") != ca.get(fid, ""):
            return True
    return False


def _log_change(c, record_id, tid, action, summary, detail, before, after, ts=None):
    row = c.execute("SELECT name FROM templates WHERE id=?", (tid,)).fetchone()
    tname = row["name"] if row else ""
    c.execute("INSERT INTO change_logs(record_id, template_id, template_name, action, summary, detail, before_json, after_json, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
              (record_id, tid, tname, action, summary or "", detail or "",
               json.dumps(before, ensure_ascii=False) if before is not None else None,
               json.dumps(after, ensure_ascii=False) if after is not None else None,
               ts or now_str()))
    c.execute("DELETE FROM change_logs WHERE record_id=? AND id NOT IN (SELECT id FROM change_logs WHERE record_id=? ORDER BY id DESC LIMIT ?)",
              (record_id, record_id, LOG_KEEP))


def list_logs(q="", action="", page=1, page_size=20):
    try:
        page_size = max(1, min(int(page_size), 200))
    except Exception:
        page_size = 20
    try:
        page = max(1, int(page))
    except Exception:
        page = 1
    where = ["1=1"]
    params = []
    q = (q or "").strip()
    if q:
        like = _like_escape(q)
        where.append("(summary LIKE ? ESCAPE '\\' OR detail LIKE ? ESCAPE '\\' OR template_name LIKE ? ESCAPE '\\' OR CAST(record_id AS TEXT) = ?)")
        params.extend([like, like, like, q])
    if action:
        where.append("action = ?")
        params.append(action)
    where_sql = " AND ".join(where)
    with connect() as c:
        total = c.execute("SELECT COUNT(*) FROM change_logs WHERE " + where_sql, params).fetchone()[0]
        pages = max(1, (total + page_size - 1) // page_size)
        if page > pages:
            page = pages
        rows = c.execute("SELECT id, record_id, template_id, template_name, action, summary, detail, created_at, "
                         "(after_json IS NOT NULL) AS has_after, (before_json IS NOT NULL) AS has_before FROM change_logs WHERE "
                         + where_sql + " ORDER BY id DESC LIMIT ? OFFSET ?", params + [page_size, (page - 1) * page_size]).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["action_label"] = LOG_ACTION_LABELS.get(d["action"], d["action"])
        items.append(d)
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": pages}


def get_log(log_id):
    with connect() as c:
        r = c.execute("SELECT * FROM change_logs WHERE id=?", (log_id,)).fetchone()
    if not r:
        raise ValueError("日志记录不存在")
    d = dict(r)
    for k, out in (("before_json", "before"), ("after_json", "after")):
        try:
            d[out] = json.loads(d.pop(k) or "null")
        except Exception:
            d[out] = None
    d["action_label"] = LOG_ACTION_LABELS.get(d["action"], d["action"])
    return d


# ---------------------------------------------------------------------------
# 单位库
# ---------------------------------------------------------------------------

UNIT_LABEL_KEYWORDS = ("单位", "受检", "被检查")


def _unit_entries_from_data(fields, data, for_sync=False):
    """从记录数据中提取「单位信息」字段的单位资料；for_sync=True 时包含「入单位库」的子项。"""
    out = []
    by_name = {}
    if not isinstance(data, dict):
        return out
    for f in fields or []:
        if not isinstance(f, dict) or f.get("type") != "unit":
            continue
        raw = data.get(f.get("id"))
        modes = unit_modes(f)
        if isinstance(raw, dict):
            name = str(raw.get("name") or "").strip()
            vals = {"address": str(raw.get("address") or "").strip()[:120],
                    "contact": str(raw.get("contact") or "").strip()[:40],
                    "phone": str(raw.get("phone") or "").strip()[:40]}
        elif isinstance(raw, str):
            name = raw.strip()
            vals = {"address": "", "contact": "", "phone": ""}
        else:
            continue
        for k in ("address", "contact", "phone"):
            allowed = ("both", "library_only") if for_sync else ("both",)
            if modes[k] not in allowed:
                vals[k] = ""
        if not name or len(name) > 60:
            continue
        if name in by_name:
            cur = by_name[name]
            for k in ("address", "contact", "phone"):
                if not cur.get(k) and vals.get(k):
                    cur[k] = vals[k]
        else:
            ent = {"name": name, "address": vals["address"], "contact": vals["contact"], "phone": vals["phone"]}
            by_name[name] = ent
            out.append(ent)
    return out


def _unit_names_from_data(fields, data):
    """从记录数据中提取应收入单位库的单位名称。

    规则：
    - 字段类型为下拉单选 / 下拉多选且引用单位库：所有选中值；
    - 字段类型为单行文本且字段名含「单位」「受检」「被检查」：该文本值；
    - 字段类型为「单位信息」：其中的单位名称（即使为纯数字也收录）；
    - 只过滤空白、超过 60 字以及纯数字内容（单位信息字段除外）；单个字的单位名称也正常收录。
    """
    out = []
    if not isinstance(data, dict):
        return out
    for f in fields or []:
        if not isinstance(f, dict):
            continue
        label = str(f.get("label") or "")
        t = f.get("type")
        src = f.get("source") or "options"
        raw = data.get(f.get("id"))
        vals = []
        if t in ("select", "multiselect") and src == "units":
            if isinstance(raw, list):
                vals = raw
            elif raw:
                vals = [raw]
        elif t == "text" and any(k in label for k in UNIT_LABEL_KEYWORDS):
            if isinstance(raw, str):
                vals = [raw]
        for v in vals:
            s = str(v if v is not None else "").strip()
            if not s or len(s) > 60:
                continue
            if s.isdigit():
                continue
            if s not in out:
                out.append(s)
    for ent in _unit_entries_from_data(fields, data, for_sync=True):
        if ent["name"] not in out:
            out.append(ent["name"])
    return out


def _upsert_unit_info(c, ent, ts=None):
    """把单位信息字段中的资料同步到单位库：新单位自动创建；已有单位只补充空字段，不覆盖已有信息。"""
    name = str(ent.get("name") or "").strip()
    if not name:
        return
    ts = ts or now_str()
    row = c.execute("SELECT * FROM units WHERE name=?", (name,)).fetchone()
    contact = str(ent.get("contact") or "").strip()[:40]
    phone = str(ent.get("phone") or "").strip()[:40]
    address = str(ent.get("address") or "").strip()[:120]
    if not row:
        c.execute("INSERT INTO units(name, contact, phone, address, note, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                  (name, contact, phone, address, "由记录自动加入", ts, ts))
        return
    sets, params = [], []
    for key, val in (("address", address), ("contact", contact), ("phone", phone)):
        if val and not str(row[key] or "").strip():
            sets.append(key + "=?")
            params.append(val)
    if sets:
        sets.append("updated_at=?")
        params.append(ts)
        params.append(row["id"])
        c.execute("UPDATE units SET " + ", ".join(sets) + " WHERE id=?", params)


def _ingest_units_from_record(c, fields, data, ts=None):
    """保存记录 / 确认入库 / 同步单位时统一调用：收录单位名称并补充单位信息字段的资料。"""
    ts = ts or now_str()
    added = _ensure_units(c, _unit_names_from_data(fields, data), ts)
    for ent in _unit_entries_from_data(fields, data, for_sync=True):
        _upsert_unit_info(c, ent, ts)
    return added


def _backfill_units_once(c, flag="units_backfill_v2"):
    """一次性把现有正式记录中的单位相关字段值补录进单位库；返回新增数量。"""
    row = c.execute("SELECT value FROM meta WHERE key=?", (flag,)).fetchone()
    if row:
        return 0
    fields_map = {}
    for tr in c.execute("SELECT id, fields FROM templates").fetchall():
        try:
            fields_map[tr["id"]] = json.loads(tr["fields"] or "[]")
        except Exception:
            fields_map[tr["id"]] = []
    bts = now_str()
    added = 0
    for rr in c.execute("SELECT template_id, data FROM records WHERE deleted_at IS NULL AND pending=0").fetchall():
        try:
            rdata = json.loads(rr["data"] or "{}")
        except Exception:
            rdata = {}
        added += len(_ingest_units_from_record(c, fields_map.get(rr["template_id"], []), rdata, bts))
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, '1')", (flag,))
    return added


def _ensure_units(c, names, ts=None):
    """把尚不存在的单位名称补进单位库；返回新增的名称列表。"""
    added = []
    if not names:
        return added
    ts = ts or now_str()
    for name in names:
        if c.execute("SELECT 1 FROM units WHERE name=?", (name,)).fetchone():
            continue
        c.execute("INSERT INTO units(name, contact, phone, address, note, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                  (name, "", "", "", "由记录自动加入", ts, ts))
        added.append(name)
    return added


def sync_units_from_records():
    """把现有正式记录中单位相关字段的值补录进单位库，返回 {"added": n, "names": [...]}。"""
    added_all = []
    ts = now_str()
    with connect() as c:
        fields_cache = {}
        rows = c.execute("SELECT template_id, data FROM records WHERE deleted_at IS NULL AND pending=0").fetchall()
        for r in rows:
            tid = r["template_id"]
            if tid not in fields_cache:
                fields_cache[tid] = _log_fields(c, tid)
            try:
                data = json.loads(r["data"] or "{}")
            except Exception:
                data = {}
            for name in _ingest_units_from_record(c, fields_cache[tid], data, ts):
                if name not in added_all:
                    added_all.append(name)
    return {"added": len(added_all), "names": added_all}


def _unit_dict(row):
    d = dict(row)
    try:
        d["tags"] = parse_unit_tags(d.get("tags") or "[]")
    except Exception:
        d["tags"] = []
    return d


def list_units(q=""):
    q = (q or "").strip().lower()
    with connect() as c:
        rows = c.execute("SELECT * FROM units ORDER BY id").fetchall()
    out = [_unit_dict(r) for r in rows]
    if q:
        out = [u for u in out if q in (u["name"] + "\n" + u["contact"] + "\n" + u["phone"] + "\n" + u["address"] + "\n" + u["note"] + "\n" + str(u.get("license_code") or "") + "\n" + "、".join(u.get("tags") or [])).lower()]
    return out


def list_unit_tags():
    """返回单位库中已使用的全部标签：[{tag, count}]（按单位数从多到少、再按名称排序）。"""
    counts = {}
    with connect() as c:
        rows = c.execute("SELECT tags FROM units").fetchall()
    for r in rows:
        try:
            tags = parse_unit_tags(r["tags"] if "tags" in r.keys() else "[]")
        except Exception:
            tags = []
        for tag in tags:
            counts[tag] = counts.get(tag, 0) + 1
    return [{"tag": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def get_unit(uid):
    with connect() as c:
        r = c.execute("SELECT * FROM units WHERE id=?", (uid,)).fetchone()
    if not r:
        raise ValueError("单位不存在或已被删除")
    return _unit_dict(r)


def get_unit_by_name(name):
    """按单位名称精确查找（忽略首尾空格），不存在返回 None。"""
    nm = (name or "").strip()
    if not nm:
        return None
    with connect() as c:
        r = c.execute("SELECT * FROM units WHERE name=?", (nm,)).fetchone()
    return _unit_dict(r) if r else None


def _clean_license_code(code):
    return str(code or "").strip().replace(" ", "").upper()[:40]


def create_unit(name, contact="", phone="", address="", note="", tags=None, license_code=""):
    name = (name or "").strip()
    if not name:
        raise ValueError("请输入单位名称")
    if len(name) > 60:
        raise ValueError("单位名称不能超过 60 个字")
    tag_list = normalize_unit_tags(tags)
    ts = now_str()
    with connect() as c:
        if c.execute("SELECT 1 FROM units WHERE name=?", (name,)).fetchone():
            raise ValueError("已存在同名单位：%s" % name)
        cur = c.execute("INSERT INTO units(name, contact, phone, address, note, tags, license_code, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (name, (contact or "").strip()[:40], (phone or "").strip()[:40], (address or "").strip()[:120], (note or "").strip()[:200], json.dumps(tag_list, ensure_ascii=False), _clean_license_code(license_code), ts, ts))
        uid = cur.lastrowid
    return get_unit(uid)


def update_unit(uid, name, contact="", phone="", address="", note="", tags=None, license_code=None):
    name = (name or "").strip()
    if not name:
        raise ValueError("请输入单位名称")
    if len(name) > 60:
        raise ValueError("单位名称不能超过 60 个字")
    with connect() as c:
        cur_row = c.execute("SELECT * FROM units WHERE id=?", (uid,)).fetchone()
        if not cur_row:
            raise ValueError("单位不存在或已被删除")
        row = c.execute("SELECT id FROM units WHERE name=?", (name,)).fetchone()
        if row and row["id"] != uid:
            raise ValueError("已存在同名单位：%s" % name)
        if tags is None:
            tag_list = parse_unit_tags(cur_row["tags"] if "tags" in cur_row.keys() else "[]")
        else:
            tag_list = normalize_unit_tags(tags)
        if license_code is None:
            lic = _clean_license_code(cur_row["license_code"] if "license_code" in cur_row.keys() else "")
        else:
            lic = _clean_license_code(license_code)
        c.execute("UPDATE units SET name=?, contact=?, phone=?, address=?, note=?, tags=?, license_code=?, updated_at=? WHERE id=?",
                  (name, (contact or "").strip()[:40], (phone or "").strip()[:40], (address or "").strip()[:120], (note or "").strip()[:200], json.dumps(tag_list, ensure_ascii=False), lic, now_str(), uid))
    return get_unit(uid)


def delete_units(ids):
    ids = _id_list(ids)
    if not ids:
        return 0
    with connect() as c:
        cur = c.execute("DELETE FROM units WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
    return cur.rowcount


def merge_units(target_id, source_ids):
    """把多个单位合并到主单位：补充主单位空字段、更新记录中的单位引用并删除被合并单位。"""
    try:
        target_id = int(target_id)
    except Exception:
        raise ValueError("请选择要保留的主单位")
    sids = []
    for x in source_ids or []:
        try:
            i = int(x)
        except Exception:
            continue
        if i != target_id and i not in sids:
            sids.append(i)
    if not sids:
        raise ValueError("请至少选择两个单位进行合并")
    ts = now_str()
    with connect() as c:
        trow = c.execute("SELECT * FROM units WHERE id=?", (target_id,)).fetchone()
        if not trow:
            raise ValueError("主单位不存在或已被删除")
        tgt = dict(trow)
        srcs = []
        for sid in sids:
            r = c.execute("SELECT * FROM units WHERE id=?", (sid,)).fetchone()
            if r:
                srcs.append(dict(r))
        if not srcs:
            raise ValueError("被合并的单位不存在或已被删除")
        merged = {k: str(tgt.get(k) or "").strip() for k in ("name", "contact", "phone", "address", "note")}
        merged_license = _clean_license_code(tgt.get("license_code") or "")
        merged_tags = parse_unit_tags(tgt.get("tags") or "[]")
        for s in srcs:
            if not merged_license:
                merged_license = _clean_license_code(s.get("license_code") or "")
            for tg in parse_unit_tags(s.get("tags") or "[]"):
                if tg not in merged_tags:
                    merged_tags.append(tg)
        merged_tags = merged_tags[:30]

        def _note_blank(s):
            return (not s) or s == "由记录自动加入"

        for s in srcs:
            for k in ("contact", "phone", "address"):
                val = str(s.get(k) or "").strip()
                if not merged[k] and val:
                    merged[k] = val
            sn = str(s.get("note") or "").strip()
            if sn and sn != "由记录自动加入":
                if _note_blank(merged["note"]):
                    merged["note"] = sn
                elif sn not in merged["note"].split("；"):
                    cand = merged["note"] + "；" + sn
                    if len(cand) <= 200:
                        merged["note"] = cand
        c.execute("UPDATE units SET contact=?, phone=?, address=?, note=?, tags=?, license_code=?, updated_at=? WHERE id=?",
                  (merged["contact"], merged["phone"], merged["address"], merged["note"], json.dumps(merged_tags, ensure_ascii=False), merged_license, ts, target_id))
        target_name = tgt["name"]
        old_names = [s["name"] for s in srcs if s["name"] != target_name]
        old_to_new = {n: target_name for n in old_names}
        target_info = {"name": target_name, "address": merged["address"], "contact": merged["contact"],
                       "phone": merged["phone"]}
        records_updated = 0
        fields_cache = {}
        rows = c.execute("SELECT id, template_id, data FROM records").fetchall()
        for rr in rows:
            tid = rr["template_id"]
            if tid not in fields_cache:
                fields_cache[tid] = _log_fields(c, tid)
            fields = fields_cache[tid]
            try:
                old_data = json.loads(rr["data"] or "{}")
            except Exception:
                continue
            if not isinstance(old_data, dict):
                continue
            new_data = json.loads(json.dumps(old_data, ensure_ascii=False))
            changed_names = set()
            for f in fields:
                if not isinstance(f, dict):
                    continue
                fid = f.get("id")
                if fid not in new_data:
                    continue
                t = f.get("type")
                raw = new_data.get(fid)
                if t == "unit":
                    _umodes = unit_modes(f)
                    if isinstance(raw, dict):
                        nm = str(raw.get("name") or "").strip()
                        if nm in old_to_new:
                            changed_names.add(nm)
                            raw = dict(raw)
                            raw["name"] = target_name
                            for k in ("address", "contact", "phone"):
                                if _umodes[k] in ("both", "library_only") and not str(raw.get(k) or "").strip() and target_info.get(k):
                                    raw[k] = target_info[k]
                            new_data[fid] = raw
                    elif isinstance(raw, str) and raw.strip() in old_to_new:
                        nm = raw.strip()
                        changed_names.add(nm)
                        new_data[fid] = {
                            "name": target_name,
                            "address": target_info["address"] if _umodes["address"] in ("both", "library_only") else "",
                            "contact": target_info["contact"] if _umodes["contact"] in ("both", "library_only") else "",
                            "phone": target_info["phone"] if _umodes["phone"] in ("both", "library_only") else "",
                        }
                elif t in ("select", "multiselect") and (f.get("source") or "options") == "units":
                    if t == "select":
                        if isinstance(raw, str) and raw.strip() in old_to_new:
                            nm = raw.strip()
                            changed_names.add(nm)
                            new_data[fid] = target_name
                    else:
                        if isinstance(raw, list):
                            vals, hit = [], False
                            for x in raw:
                                s = str(x).strip()
                                if s in old_to_new:
                                    hit = True
                                    changed_names.add(s)
                                    s = target_name
                                if s and s not in vals:
                                    vals.append(s)
                            if hit:
                                new_data[fid] = vals
                        elif isinstance(raw, str) and raw.strip() in old_to_new:
                            changed_names.add(raw.strip())
                            new_data[fid] = [target_name]
                elif t == "text" and any(k in str(f.get("label") or "") for k in UNIT_LABEL_KEYWORDS):
                    if isinstance(raw, str) and raw.strip() in old_to_new:
                        nm = raw.strip()
                        changed_names.add(nm)
                        new_data[fid] = target_name
            if changed_names and new_data != old_data:
                c.execute("UPDATE records SET data=?, updated_at=? WHERE id=?",
                          (json.dumps(new_data, ensure_ascii=False), ts, rr["id"]))
                detail = "单位库合并：%s → %s" % ("、".join(sorted(changed_names)), target_name)
                _log_change(c, rr["id"], tid, "update", summarize(fields, new_data, 80), detail, old_data, new_data, ts)
                records_updated += 1
        c.execute("DELETE FROM units WHERE id IN (%s)" % ",".join("?" for _ in sids), sids)
    return {"target": get_unit(target_id), "merged": len(sids), "records_updated": records_updated,
            "from_names": old_names, "to_name": target_name}


def list_unit_names():
    with connect() as c:
        rows = c.execute("SELECT name FROM units ORDER BY id").fetchall()
    return [r["name"] for r in rows]


def bulk_add_units(lines):
    added, skipped, errors = 0, 0, []
    if isinstance(lines, str):
        lines = lines.splitlines()
    for i, line in enumerate(lines or []):
        raw = str(line).strip()
        if not raw:
            continue
        parts = [p.strip() for p in re.split(r"[\t,，]", raw)]
        name = parts[0] if parts else ""
        if not name:
            skipped += 1
            continue
        contact = parts[1] if len(parts) > 1 else ""
        phone = parts[2] if len(parts) > 2 else ""
        address = parts[3] if len(parts) > 3 else ""
        note = parts[4] if len(parts) > 4 else ""
        try:
            create_unit(name, contact, phone, address, note)
            added += 1
        except ValueError as e:
            skipped += 1
            if len(errors) < 40:
                errors.append("第 %d 行：%s" % (i + 1, str(e)))
    return {"added": added, "skipped": skipped, "errors": errors}


UNITS_EXPORT_FORMAT = "xf-units"
UNITS_EXPORT_VERSION = 1


def export_units():
    """导出全部单位名录（含数据库 id 与标签），用于 JSON / Excel 批量编辑后再导入。"""
    out = []
    for u in list_units():
        out.append({
            "id": int(u["id"]),
            "name": u.get("name") or "",
            "tags": list(u.get("tags") or []),
            "license_code": u.get("license_code") or "",
            "contact": u.get("contact") or "",
            "phone": u.get("phone") or "",
            "address": u.get("address") or "",
            "note": u.get("note") or "",
            "updated_at": u.get("updated_at") or "",
        })
    return out


def _pick_unit_field(raw, aliases, default):
    for k in aliases:
        if k in raw:
            v = raw.get(k)
            return "" if v is None else str(v).strip()
    return default


def _pick_unit_tags(raw, default):
    for k in ("tags", "标签", "单位标签", "tag"):
        if k in raw:
            v = raw.get(k)
            if v is None:
                return []
            if isinstance(v, (list, tuple)):
                return normalize_unit_tags([str(x) for x in v if str(x).strip()])
            return normalize_unit_tags(str(v))
    return normalize_unit_tags(list(default or []))


def import_units(items):
    """按编号（id）优先、其次按单位名称匹配导入单位名录。

    items 为字典列表，支持键：id / name / contact / phone / address / note / tags（也兼容中文表头）。
    规则：
    - 带 id 且数据库中存在：更新该单位（可改名，但不能与其它单位重名）；
    - 带 id 但数据库不存在：按名称新增（id 由数据库重新分配）；
    - 不带 id：按名称匹配已有单位则更新，否则新增；
    - 字典中未出现的字段保留原值（新单位则为空）。
    返回 {total, added, updated, skipped, errors: [{row, name, message}], added_names, updated_names}。
    """
    added = updated = skipped = total = 0
    errors = []
    added_names = []
    updated_names = []
    if not isinstance(items, (list, tuple)):
        items = []
    with connect() as c:
        by_id = {}
        by_name = {}
        for row in c.execute("SELECT id, name FROM units ORDER BY id").fetchall():
            by_id[int(row["id"])] = str(row["name"] or "")
            by_name[str(row["name"] or "")] = int(row["id"])

    def _has_any(raw):
        for k in ("name", "单位名称", "名称", "id", "编号", "编号(id)", "unit_id", "单位id", "单位ID",
                  "contact", "联系人", "phone", "联系电话", "电话", "address", "地址", "note", "备注",
                  "tags", "标签", "单位标签", "license_code", "营业执照代码", "统一社会信用代码", "信用代码"):
            v = raw.get(k)
            if v is not None and str(v).strip() != "":
                return True
        return False

    for idx, raw in enumerate(items):
        if not isinstance(raw, dict):
            continue
        if not _has_any(raw):
            continue
        total += 1
        row_no = idx + 1
        try:
            name = _pick_unit_field(raw, ("name", "单位名称", "名称"), "").strip()
            uid_raw = _pick_unit_field(raw, ("id", "编号", "编号(id)", "unit_id", "单位id", "单位ID", "ID"), "")
            uid = None
            if uid_raw != "":
                try:
                    uid = int(float(str(uid_raw).strip()))
                except Exception:
                    uid = None
            existing = get_unit(uid) if (uid is not None and uid in by_id) else None
            if existing is None and name:
                hit_id = by_name.get(name)
                if hit_id is not None:
                    existing = get_unit(hit_id)
            if existing is None:
                if not name:
                    raise ValueError("缺少单位名称")
                tags = _pick_unit_tags(raw, [])
                contact = _pick_unit_field(raw, ("contact", "联系人"), "")
                phone = _pick_unit_field(raw, ("phone", "联系电话", "电话"), "")
                address = _pick_unit_field(raw, ("address", "地址"), "")
                note = _pick_unit_field(raw, ("note", "备注"), "")
                license_code = _pick_unit_field(raw, ("license_code", "营业执照代码", "统一社会信用代码", "信用代码"), "")
                created = create_unit(name, contact, phone, address, note, tags=tags, license_code=license_code)
                by_id[int(created["id"])] = created["name"]
                by_name[created["name"]] = int(created["id"])
                added += 1
                added_names.append(created["name"])
            else:
                new_name = name or existing.get("name") or ""
                if not new_name:
                    raise ValueError("缺少单位名称")
                other_id = by_name.get(new_name)
                if other_id is not None and int(other_id) != int(existing["id"]):
                    raise ValueError("已存在同名单位：%s" % new_name)
                tags = _pick_unit_tags(raw, existing.get("tags") or [])
                contact = _pick_unit_field(raw, ("contact", "联系人"), existing.get("contact") or "")
                phone = _pick_unit_field(raw, ("phone", "联系电话", "电话"), existing.get("phone") or "")
                address = _pick_unit_field(raw, ("address", "地址"), existing.get("address") or "")
                note = _pick_unit_field(raw, ("note", "备注"), existing.get("note") or "")
                license_code = _pick_unit_field(raw, ("license_code", "营业执照代码", "统一社会信用代码", "信用代码"), existing.get("license_code") or "")
                saved = update_unit(int(existing["id"]), new_name, contact, phone, address, note, tags=tags, license_code=license_code)
                if new_name != str(existing.get("name") or ""):
                    by_name.pop(str(existing.get("name") or ""), None)
                by_id[int(saved["id"])] = saved["name"]
                by_name[saved["name"]] = int(saved["id"])
                updated += 1
                updated_names.append(saved["name"])
        except Exception as e:
            skipped += 1
            if len(errors) < 60:
                errors.append({"row": row_no,
                               "name": str(raw.get("name") or raw.get("单位名称") or raw.get("名称") or ""),
                               "message": str(e)})
    return {"total": total, "added": added, "updated": updated, "skipped": skipped,
            "errors": errors, "added_names": added_names, "updated_names": updated_names}


# ---------------------------------------------------------------------------
# 游客提交（待确认入库）
# ---------------------------------------------------------------------------

def list_pending(q="", page=1, page_size=20):
    try:
        page_size = max(1, min(int(page_size), 200))
    except Exception:
        page_size = 20
    try:
        page = max(1, int(page))
    except Exception:
        page = 1
    q = (q or "").strip().lower()
    with connect() as c:
        rows = c.execute("SELECT r.*, t.name AS template_name, t.fields AS template_fields FROM records r JOIN templates t ON t.id=r.template_id "
                         "WHERE r.deleted_at IS NULL AND r.pending=1 ORDER BY r.id DESC").fetchall()
    items = []
    for r in rows:
        try:
            fields = json.loads(r["template_fields"] or "[]")
        except Exception:
            fields = []
        d = _fmt_record(r, r["template_name"])
        d["fields"] = fields
        d["summary"] = summarize(fields, d["data"])
        if q and q not in (d["summary"] + "\n" + d["template_name"] + "\n" + str(d["id"])).lower():
            continue
        items.append(d)
    total = len(items)
    pages = max(1, (total + page_size - 1) // page_size)
    if page > pages:
        page = pages
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "total": total, "page": page, "page_size": page_size, "pages": pages}


def pending_count():
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM records WHERE deleted_at IS NULL AND pending=1").fetchone()[0]


def confirm_pending(ids):
    ids = _id_list(ids)
    if not ids:
        return 0
    ts = now_str()
    n = 0
    with connect() as c:
        for rid in ids:
            row = c.execute("SELECT * FROM records WHERE id=? AND pending=1 AND deleted_at IS NULL", (rid,)).fetchone()
            if not row:
                continue
            rec = _fmt_record(row)
            fields = _log_fields(c, row["template_id"])
            c.execute("UPDATE records SET pending=0, updated_at=? WHERE id=?", (ts, rid))
            _log_change(c, rid, row["template_id"], "confirm", summarize(fields, rec["data"], 80), "管理员确认入库", rec["data"], rec["data"], ts)
            _ingest_units_from_record(c, fields, rec["data"], ts)
            n += 1
    return n


# ---------------------------------------------------------------------------
# 到期提醒、后台运行等设置
# ---------------------------------------------------------------------------

def _meta_flag(key, default=True):
    v = get_meta(key)
    if v is None:
        return default
    return str(v) != "0"


def get_remind_enabled():
    return _meta_flag("remind_enabled", True)


def set_remind_enabled(flag):
    set_meta("remind_enabled", "1" if flag else "0")


def get_remind_days():
    try:
        n = int(get_meta("remind_days", "3"))
    except Exception:
        n = 3
    return max(0, min(365, n))


def set_remind_days(n):
    try:
        n = int(n)
    except Exception:
        n = 3
    set_meta("remind_days", str(max(0, min(365, n))))


def get_background_enabled():
    return _meta_flag("background_run", True)


def set_background_enabled(flag):
    set_meta("background_run", "1" if flag else "0")


def get_hotkeys_enabled():
    return _meta_flag("hotkeys_enabled", True)


def set_hotkeys_enabled(flag):
    set_meta("hotkeys_enabled", "1" if flag else "0")


def get_quick_hotkeys():
    """各表单专属快速录入快捷键：{template_id(int): "Ctrl+Alt+3"}。"""
    raw = get_meta("quick_hotkeys")
    try:
        d = json.loads(raw or "{}")
    except Exception:
        d = {}
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            try:
                tid = int(k)
            except Exception:
                continue
            s = str(v or "").strip()
            if s:
                out[tid] = s
    return out


def set_quick_hotkey(tid, spec):
    try:
        tid = int(tid)
    except Exception:
        raise ValueError("表单不存在")
    d = get_quick_hotkeys()
    s = str(spec or "").strip()
    if s:
        d[tid] = s
    else:
        d.pop(tid, None)
    set_meta("quick_hotkeys", json.dumps(dict((str(k), v) for k, v in d.items()), ensure_ascii=False))
    return d


def _remind_fields(template):
    fields = template.get("fields") or []
    marked = [f for f in fields if f.get("type") == "date" and f.get("remind")]
    if marked:
        return marked
    for f in fields:
        if f.get("type") == "date" and any(k in str(f.get("label") or "") for k in ("期限", "到期", "截止", "有效期")):
            return [f]
    return []


def get_due_reminders(days=None):
    """返回已逾期与未来 days 天内到期的记录（按到期日升序）。"""
    if days is None:
        days = get_remind_days()
    today = datetime.now().date()
    out = []
    for t in list_templates():
        rfields = _remind_fields(t)
        if not rfields:
            continue
        fd = rfields[0]
        with connect() as c:
            rows = c.execute("SELECT * FROM records WHERE template_id=? AND deleted_at IS NULL AND pending=0", (t["id"],)).fetchall()
        for row in rows:
            rec = _fmt_record(row)
            dv = str(rec["data"].get(fd["id"]) or "").strip()
            if not DATE_RE.match(dv):
                continue
            try:
                dd = datetime.strptime(dv, "%Y-%m-%d").date()
            except Exception:
                continue
            delta = (dd - today).days
            if delta > days:
                continue
            out.append({"id": rec["id"], "template_id": t["id"], "template_name": t["name"], "field_id": fd["id"],
                        "field_label": fd.get("label") or "到期日", "date": dv, "delta": delta,
                        "status": ("overdue" if delta < 0 else "due"), "over": abs(delta) if delta < 0 else 0,
                        "left": delta, "summary": summarize(t["fields"], rec["data"], 60), "data": rec["data"]})
    out.sort(key=lambda x: (x["delta"], x["id"]))
    return out


# ---------------------------------------------------------------------------
# 数据统计（日 / 周 / 月 / 季 / 半年 / 年）
# ---------------------------------------------------------------------------

STAT_PERIODS = [("day", "日"), ("week", "周"), ("month", "月"), ("quarter", "季"), ("half", "半年"), ("year", "年")]
STAT_DEFAULT_BUCKETS = {"day": 14, "week": 8, "month": 12, "quarter": 8, "half": 6, "year": 5}


def _month_add(y, m, delta):
    total = y * 12 + (m - 1) + delta
    return total // 12, total % 12 + 1


def _bucket_start(period, d):
    if period == "day":
        return datetime(d.year, d.month, d.day).date()
    if period == "week":
        return d - timedelta(days=d.weekday())
    if period == "month":
        return datetime(d.year, d.month, 1).date()
    if period == "quarter":
        qm = ((d.month - 1) // 3) * 3 + 1
        return datetime(d.year, qm, 1).date()
    if period == "half":
        hm = 1 if d.month <= 6 else 7
        return datetime(d.year, hm, 1).date()
    return datetime(d.year, 1, 1).date()


def _bucket_shift_start(period, start, k):
    if period == "day":
        return start - timedelta(days=k)
    if period == "week":
        return start - timedelta(days=7 * k)
    if period == "month":
        y, m = _month_add(start.year, start.month, -k)
        return datetime(y, m, 1).date()
    if period == "quarter":
        y, m = _month_add(start.year, start.month, -3 * k)
        return datetime(y, m, 1).date()
    if period == "half":
        y, m = _month_add(start.year, start.month, -6 * k)
        return datetime(y, m, 1).date()
    return datetime(start.year - k, 1, 1).date()


def _bucket_end(period, start):
    if period == "day":
        return start
    if period == "week":
        return start + timedelta(days=6)
    if period == "month":
        y, m = _month_add(start.year, start.month, 1)
        return datetime(y, m, 1).date() - timedelta(days=1)
    if period == "quarter":
        y, m = _month_add(start.year, start.month, 3)
        return datetime(y, m, 1).date() - timedelta(days=1)
    if period == "half":
        y, m = _month_add(start.year, start.month, 6)
        return datetime(y, m, 1).date() - timedelta(days=1)
    return datetime(start.year, 12, 31).date()


def _bucket_label(period, start):
    if period == "day":
        return start.strftime("%m-%d")
    if period == "week":
        e = _bucket_end("week", start)
        return "%s-%s" % (start.strftime("%m/%d"), e.strftime("%m/%d"))
    if period == "month":
        return start.strftime("%Y-%m")
    if period == "quarter":
        return "%d年Q%d" % (start.year, (start.month - 1) // 3 + 1)
    if period == "half":
        return "%d年%s" % (start.year, "上半年" if start.month <= 6 else "下半年")
    return "%d年" % start.year


def stats_summary(period="month", buckets=None, template_id=None):
    if period not in STAT_DEFAULT_BUCKETS:
        period = "month"
    try:
        n = int(buckets or STAT_DEFAULT_BUCKETS[period])
    except Exception:
        n = STAT_DEFAULT_BUCKETS[period]
    n = max(2, min(n, 60))
    today = datetime.now().date()
    cur_start = _bucket_start(period, today)
    bucket_list = []
    for k in range(n - 1, -1, -1):
        st = _bucket_shift_start(period, cur_start, k)
        en = _bucket_end(period, st)
        bucket_list.append({"start": st, "end": en, "label": _bucket_label(period, st), "count": 0})
    with connect() as c:
        if template_id:
            rows = c.execute("SELECT template_id, created_at FROM records WHERE deleted_at IS NULL AND pending=0 AND template_id=?", (template_id,)).fetchall()
        else:
            rows = c.execute("SELECT template_id, created_at FROM records WHERE deleted_at IS NULL AND pending=0").fetchall()
    buckets_by_start = dict((b["start"], b) for b in bucket_list)
    first_start = bucket_list[0]["start"]
    last_end = bucket_list[-1]["end"]
    per_tpl = {}
    total = 0
    for r in rows:
        try:
            rd = datetime.strptime(str(r["created_at"])[:10], "%Y-%m-%d").date()
        except Exception:
            continue
        total += 1
        tid = r["template_id"]
        if tid not in per_tpl:
            per_tpl[tid] = {"total": 0, "current": 0}
        per_tpl[tid]["total"] += 1
        if first_start <= rd <= last_end:
            bs = _bucket_start(period, rd)
            if bs in buckets_by_start:
                buckets_by_start[bs]["count"] += 1
                if bs == cur_start:
                    per_tpl[tid]["current"] += 1
    current = buckets_by_start[cur_start]["count"]
    previous = bucket_list[-2]["count"]
    templates = []
    for t in list_templates():
        st = per_tpl.get(t["id"], {"total": 0, "current": 0})
        templates.append({"id": t["id"], "name": t["name"], "total": st["total"], "current": st["current"]})
    templates.sort(key=lambda x: (-x["total"], x["id"]))
    out_buckets = [{"label": b["label"], "count": b["count"], "start": b["start"].isoformat(), "end": b["end"].isoformat()} for b in bucket_list]
    return {"period": period, "buckets": out_buckets, "current": current, "previous": previous,
            "total": total, "templates": templates, "today": today.isoformat(),
            "current_label": _bucket_label(period, cur_start)}


# ---------------------------------------------------------------------------
# 局域网用户（手机端账号与权限）
# ---------------------------------------------------------------------------

def _validate_lan_username(username):
    s = str(username if username is not None else "").strip()
    if len(s) < 2 or len(s) > 30:
        raise ValueError("用户名长度应为 2–30 个字符")
    if any(ch.isspace() for ch in s):
        raise ValueError("用户名不能包含空格")
    return s


def _validate_lan_password(password):
    pw = str(password if password is not None else "")
    if len(pw) < 4:
        raise ValueError("密码长度至少 4 位")
    if len(pw) > 64:
        raise ValueError("密码长度不能超过 64 位")
    return pw


def list_lan_users():
    with connect() as c:
        rows = c.execute(
            "SELECT u.id, u.username, u.display_name, u.note, u.enabled, u.created_at, u.updated_at, "
            "(SELECT COUNT(*) FROM records r WHERE r.owner_user_id=u.id AND r.deleted_at IS NULL) AS record_count "
            "FROM lan_users u ORDER BY u.id").fetchall()
    return [dict(r) for r in rows]


def _lan_user_row(c, uid):
    row = c.execute("SELECT * FROM lan_users WHERE id=?", (uid,)).fetchone()
    if not row:
        raise ValueError("局域网用户不存在或已被删除")
    return row


def get_lan_user(uid):
    with connect() as c:
        row = _lan_user_row(c, uid)
    d = dict(row)
    d.pop("salt", None)
    d.pop("pw_hash", None)
    d.pop("iterations", None)
    return d


def create_lan_user(username, password, display_name="", note="", enabled=True):
    uname = _validate_lan_username(username)
    pw = _validate_lan_password(password)
    ts = now_str()
    salt = os.urandom(16)
    it = PBKDF2_ITERATIONS
    dk = _pw_hash(pw, salt, it)
    with connect() as c:
        if c.execute("SELECT 1 FROM lan_users WHERE username=? COLLATE NOCASE", (uname,)).fetchone():
            raise ValueError("用户名已存在：%s" % uname)
        cur = c.execute(
            "INSERT INTO lan_users(username, display_name, note, salt, iterations, pw_hash, enabled, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (uname, str(display_name or "").strip()[:40], str(note or "").strip()[:100],
             salt.hex(), it, dk.hex(), 1 if enabled else 0, ts, ts))
        uid = cur.lastrowid
    return get_lan_user(uid)


def update_lan_user(uid, username=None, password=None, display_name=None, note=None, enabled=None):
    with connect() as c:
        row = _lan_user_row(c, uid)
        sets = []
        params = []
        if username is not None:
            uname = _validate_lan_username(username)
            if uname.lower() != str(row["username"]).lower():
                if c.execute("SELECT 1 FROM lan_users WHERE username=? COLLATE NOCASE AND id<>?", (uname, uid)).fetchone():
                    raise ValueError("用户名已存在：%s" % uname)
            sets.append("username=?")
            params.append(uname)
        if display_name is not None:
            sets.append("display_name=?")
            params.append(str(display_name or "").strip()[:40])
        if note is not None:
            sets.append("note=?")
            params.append(str(note or "").strip()[:100])
        if enabled is not None:
            sets.append("enabled=?")
            params.append(1 if enabled else 0)
        if password is not None and str(password) != "":
            pw = _validate_lan_password(password)
            salt = os.urandom(16)
            it = PBKDF2_ITERATIONS
            dk = _pw_hash(pw, salt, it)
            sets.extend(["salt=?", "iterations=?", "pw_hash=?"])
            params.extend([salt.hex(), it, dk.hex()])
        sets.append("updated_at=?")
        params.append(now_str())
        params.append(uid)
        c.execute("UPDATE lan_users SET " + ", ".join(sets) + " WHERE id=?", params)
    return get_lan_user(uid)


def delete_lan_user(uid):
    with connect() as c:
        _lan_user_row(c, uid)
        c.execute("UPDATE records SET owner_user_id=NULL WHERE owner_user_id=?", (uid,))
        c.execute("DELETE FROM lan_users WHERE id=?", (uid,))
    return {"deleted": True, "id": uid}


def authenticate_lan_user(username, password):
    uname = str(username if username is not None else "").strip()
    if not uname:
        return None
    with connect() as c:
        row = c.execute("SELECT * FROM lan_users WHERE username=? COLLATE NOCASE", (uname,)).fetchone()
    if not row or not int(row["enabled"] or 0):
        return None
    try:
        salt = bytes.fromhex(row["salt"])
        it = int(row["iterations"])
        expect = bytes.fromhex(row["pw_hash"])
        dk = _pw_hash(str(password if password is not None else ""), salt, it)
    except Exception:
        return None
    if not hmac.compare_digest(dk, expect):
        return None
    d = dict(row)
    d.pop("salt", None)
    d.pop("pw_hash", None)
    d.pop("iterations", None)
    return d


# ---------------------------------------------------------------------------
# 离开自动锁定 / 手动锁定设置
# ---------------------------------------------------------------------------

def get_auto_lock_enabled():
    v = get_meta("auto_lock_enabled")
    return True if v is None else str(v) != "0"


def set_auto_lock_enabled(flag):
    set_meta("auto_lock_enabled", "1" if flag else "0")


def get_auto_lock_minutes():
    try:
        n = int(str(get_meta("auto_lock_minutes", "10")).strip())
    except Exception:
        n = 10
    return max(1, min(120, n))


def set_auto_lock_minutes(n):
    try:
        n = int(n)
    except Exception:
        n = 10
    n = max(1, min(120, n))
    set_meta("auto_lock_minutes", str(n))
    return n
