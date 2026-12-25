# -*- coding: utf-8 -*-
"""队员填报同步接口（/api/fill/v1/*）与队员端网页（/fill/）静态托管。

由 lan_server 的请求处理器在进入原有 Cookie 登录校验之前按路径分发；
接口鉴权使用队员设备令牌（Authorization: Bearer <token>），不使用 Cookie。
"""
import json
import mimetypes
import os
import sys
import urllib.parse

import applog
import db
import fill_store

MAX_JSON_BYTES = 256 * 1024
MAX_PAIR_BYTES = 8 * 1024
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json",
    ".txt": "text/plain; charset=utf-8",
}
APK_REL = "app.apk"


def _cors_headers():
    return [
        ("Access-Control-Allow-Origin", "*"),
        ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
        ("Access-Control-Allow-Headers", "Authorization, Content-Type"),
        ("Access-Control-Max-Age", "600"),
    ]


def _json(handler, obj, status=200):
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler._send(body, status=status, headers=_cors_headers(), ctype="application/json; charset=utf-8")


def _err(handler, status, code, message):
    _json(handler, {"ok": False, "code": code, "message": message}, status=status)


def _text(handler, status, text, ctype="text/plain; charset=utf-8"):
    handler._send(text.encode("utf-8") if isinstance(text, str) else text, status=status,
                  headers=_cors_headers(), ctype=ctype)


def handle_options(handler):
    handler._send(b"", status=204, headers=_cors_headers(), ctype="text/plain; charset=utf-8")


def _web_dir():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "fill_web")


def _apk_path():
    return os.path.join(db.DATA_DIR, "fill", "队员填报.apk")


def _station_info(handler):
    """主程序连接信息（名称 / 当前局域网地址列表 / 版本）：随 ping、心跳下发给队员端缓存显示。"""
    try:
        from lan_server import get_lan_urls
    except Exception:
        get_lan_urls = None
    port = None
    try:
        port = getattr(getattr(handler.server, "lan", None), "port", None)
    except Exception:
        port = None
    if not port:
        port = db.get_lan_port()
    urls = []
    if get_lan_urls is not None:
        try:
            urls = get_lan_urls(port)
        except Exception:
            urls = []
    cloud = {}
    try:
        cloud = fill_store.get_cloud_settings()
    except Exception:
        cloud = {}
    return {"name": db.get_app_title(), "urls": urls, "port": port, "version": db.APP_VERSION,
            "cloud_url": cloud.get("raw_url") or "", "cloud_api_url": cloud.get("api_url") or "",
            "cloud_branch": cloud.get("branch") or "", "cloud_has_token": bool(cloud.get("has_token"))}


def _apk_update_info():
    """读取 data/fill/apk_info.json 判断是否有可更新版本。

    url 省略 → 使用局域网 /fill/app.apk（要求 data/fill/队员填报.apk 存在）；
    url 为绝对 http(s) 链接 → 可直接指向云端 Release 的 .apk 直链（应用内下载安装）或发布页链接（浏览器打开），
    此时不要求本地放 APK；size 可写在 apk_info.json 里作为显示值。
    """
    info_path = os.path.join(db.DATA_DIR, "fill", "apk_info.json")
    apk_path = _apk_path()
    if not os.path.isfile(info_path):
        return None
    try:
        with open(info_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        vc = int(meta.get("versionCode") or 0)
        vn = str(meta.get("versionName") or "").strip()
        if vc <= 0:
            return None
        local_exists = os.path.isfile(apk_path)
        raw_url = str(meta.get("url") or "").strip()
        if raw_url.startswith("http://") or raw_url.startswith("https://"):
            url = raw_url
            size = os.path.getsize(apk_path) if local_exists else int(meta.get("size") or 0)
        elif raw_url.startswith("/"):
            if not local_exists:
                return None
            url = raw_url
            size = os.path.getsize(apk_path)
        else:
            if not local_exists:
                return None
            url = "/fill/app.apk"
            size = os.path.getsize(apk_path)
        return {"versionCode": vc, "versionName": vn, "size": size,
                "url": url, "notes": str(meta.get("notes") or "")[:200]}
    except Exception:
        return None


def _read_body(handler, max_bytes):
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except Exception:
        length = 0
    if length <= 0:
        return b"", None
    if length > max_bytes:
        return None, "TOO_LARGE"
    try:
        raw = handler.rfile.read(length)
    except Exception:
        return None, "READ_ERROR"
    return raw, None


def _read_json(handler, max_bytes):
    raw, err = _read_body(handler, max_bytes)
    if err is not None:
        return None, err
    try:
        return json.loads(raw.decode("utf-8")), None
    except Exception:
        return None, "BAD_JSON"


def _bearer(handler):
    h = handler.headers.get("Authorization") or ""
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return ""


def _require_member(handler):
    member, err = fill_store.authenticate_token(_bearer(handler))
    if member is None:
        if err == "MEMBER_DISABLED":
            _err(handler, 403, "MEMBER_DISABLED", "该队员已被停用，请联系管理员")
        else:
            _err(handler, 401, "UNAUTHORIZED", "登录已失效，请在设置里重新输入配对码")
        return None
    return member


# ---------------------------------------------------------------------------
# GET：ping + 静态页面
# ---------------------------------------------------------------------------

def handle_get(handler, path, query):
    if not fill_store.get_fill_sync_enabled():
        if path.startswith("/api/fill/"):
            _err(handler, 403, "FILL_SYNC_DISABLED", "主程序已关闭「队员填报同步」，请在主程序「队员填报」页开启")
        else:
            _text(handler, 403, "队员填报同步未开启：请在主程序电脑上打开「队员填报」页并开启同步服务。")
        return
    if path == "/api/fill/v1/ping":
        _json(handler, {"ok": True, "app": "inspection-records", "version": db.APP_VERSION,
                        "server_time": fill_store.iso_now(), "station": _station_info(handler),
                        "update": _apk_update_info()})
        return
    if path.startswith("/api/fill/"):
        _err(handler, 404, "NOT_FOUND", "接口不存在")
        return
    if path == "/fill":
        handler._send(b"", status=302, headers=_cors_headers() + [("Location", "/fill/")],
                      ctype="text/plain; charset=utf-8")
        return
    if path == "/fill/":
        rel = "index.html"
    elif path.startswith("/fill/"):
        rel = urllib.parse.unquote(path[len("/fill/"):])
    else:
        _err(handler, 404, "NOT_FOUND", "页面不存在")
        return
    if rel in (APK_REL, "队员填报.apk"):
        apk = _apk_path()
        if not os.path.isfile(apk):
            _text(handler, 404, "尚未放置 APK 安装包（约定路径：data/fill/队员填报.apk）")
            return
        try:
            with open(apk, "rb") as fh:
                body = fh.read()
        except Exception as e:
            _text(handler, 500, "读取安装包失败：%s" % e)
            return
        handler._send(body, status=200, headers=_cors_headers() + [
            ("Content-Disposition", "attachment; filename*=UTF-8''%E9%98%9F%E5%91%98%E5%A1%AB%E6%8A%A5.apk")
        ], ctype="application/vnd.android.package-archive")
        return
    base = os.path.normpath(_web_dir())
    rel_clean = rel.replace("\\", "/")
    if rel_clean.startswith("/") or ".." in rel_clean.split("/"):
        _text(handler, 404, "资源不存在")
        return
    fp = os.path.normpath(os.path.join(base, *rel_clean.split("/")))
    if fp != base and not fp.startswith(base + os.sep):
        _text(handler, 404, "资源不存在")
        return
    if not os.path.isfile(fp):
        _text(handler, 404, "页面或资源不存在（请确认主程序内已打包 fill_web 目录）")
        return
    ext = os.path.splitext(fp)[1].lower()
    ctype = STATIC_TYPES.get(ext) or mimetypes.guess_type(fp)[0] or "application/octet-stream"
    try:
        with open(fp, "rb") as fh:
            body = fh.read()
    except Exception as e:
        _text(handler, 500, "读取资源失败：%s" % e)
        return
    handler._send(body, status=200, headers=_cors_headers(), ctype=ctype)


# ---------------------------------------------------------------------------
# POST：pair / forms/check / submissions
# ---------------------------------------------------------------------------

def handle_post(handler, path, query):
    if not fill_store.get_fill_sync_enabled():
        _err(handler, 403, "FILL_SYNC_DISABLED", "主程序已关闭「队员填报同步」，请在主程序「队员填报」页开启")
        return
    if path == "/api/fill/v1/pair":
        _handle_pair(handler)
        return
    if path == "/api/fill/v1/forms/check":
        _handle_forms_check(handler)
        return
    if path == "/api/fill/v1/submissions":
        _handle_submissions(handler)
        return
    if path == "/api/fill/v1/heartbeat":
        _handle_heartbeat(handler)
        return
    if path == "/api/fill/v1/pull/respond":
        _handle_pull_respond(handler)
        return
    if path == "/api/fill/v1/returns":
        _handle_returns(handler)
        return
    if path == "/api/fill/v1/returns/ack":
        _handle_returns_ack(handler)
        return
    if path == "/api/fill/v1/my/submissions":
        _handle_my_submissions(handler)
        return
    if path == "/api/fill/v1/todos":
        _handle_todos(handler)
        return
    if path == "/api/fill/v1/todos/done":
        _handle_todo_done(handler)
        return
    _err(handler, 404, "NOT_FOUND", "接口不存在")


def _handle_pair(handler):
    srv = getattr(handler.server, "lan", None)
    ip = handler.client_address[0] if getattr(handler, "client_address", None) else ""
    if srv is not None and srv.login_blocked(ip, fill_store.PAIR_LOCK_KEY):
        _err(handler, 429, "RATE_LIMITED", "尝试次数过多，请 5 分钟后再试")
        return
    body, err = _read_json(handler, MAX_PAIR_BYTES)
    if err is not None:
        _err(handler, 413 if err == "TOO_LARGE" else 400, "BAD_REQUEST", "请求内容无效")
        return
    if not isinstance(body, dict):
        _err(handler, 400, "BAD_REQUEST", "请求内容无效")
        return
    res = fill_store.pair_member(
        body.get("code") or "", device_name=body.get("device_name") or "",
        platform=body.get("platform") or "", app_version=body.get("app_version") or "")
    if not res.get("ok"):
        if srv is not None:
            srv.record_login_failure(ip, fill_store.PAIR_LOCK_KEY)
        code = res.get("code")
        status = 429 if code == "RATE_LIMITED" else (403 if code == "MEMBER_DISABLED" else 400)
        _json(handler, res, status=status)
        return
    if srv is not None:
        srv.clear_login_failures(ip, fill_store.PAIR_LOCK_KEY)
    res["server_time"] = fill_store.iso_now()
    _json(handler, res, status=200)


def _handle_forms_check(handler):
    member = _require_member(handler)
    if member is None:
        return
    body, err = _read_json(handler, MAX_JSON_BYTES)
    if err is not None:
        _err(handler, 413 if err == "TOO_LARGE" else 400, "BAD_REQUEST", "请求内容无效")
        return
    if not isinstance(body, dict):
        body = {}
    res = fill_store.check_forms(body.get("forms") or {}, body.get("units_hash") or "", member=member,
                                 local_units=body.get("local_units"))
    res["member"] = {"id": member["id"], "name": member["name"]}
    res["server_time"] = fill_store.iso_now()
    _json(handler, res, 200)


def _handle_heartbeat(handler):
    """队员端在线心跳：上报待同步条数；返回当前待回应的主程序拉取请求（需要队员在本机同意）。"""
    member = _require_member(handler)
    if member is None:
        return
    body, err = _read_json(handler, MAX_JSON_BYTES)
    if err is not None or not isinstance(body, dict):
        body = {}
    ip = handler.client_address[0] if getattr(handler, "client_address", None) else ""
    pending = body.get("pending")
    if pending is None:
        pending = 0
    fill_store.touch_presence(member["token_hash"], ip=ip, pending_count=pending)
    pr = fill_store.poll_pull_request(member["token_hash"])
    try:
        _todo_ver = fill_store.todos_signature(member["id"])
        _ret_unseen = fill_store.returns_unseen_count(member["id"])
        _forms_ver = fill_store.forms_signature(member["id"])
    except Exception:
        _todo_ver = ""
        _ret_unseen = 0
        _forms_ver = ""
    _json(handler, {"ok": True, "server_time": fill_store.iso_now(), "pull_request": pr,
                    "todos_ver": _todo_ver, "returns_unseen": _ret_unseen, "forms_ver": _forms_ver,
                    "station": _station_info(handler), "update": _apk_update_info()}, 200)


def _handle_pull_respond(handler):
    """队员端回应拉取请求：accept / reject / done（同意并同步完成后回报上传条数）。"""
    member = _require_member(handler)
    if member is None:
        return
    body, err = _read_json(handler, MAX_JSON_BYTES)
    if err is not None or not isinstance(body, dict):
        _err(handler, 400, "BAD_REQUEST", "请求内容无效")
        return
    res = fill_store.respond_pull_request(member["id"], member["token_hash"], body.get("id"),
                                          str(body.get("action") or ""), body.get("uploaded") or 0)
    if not res.get("ok"):
        code = res.get("code") or "ERROR"
        _err(handler, 409 if code == "PULL_BAD_STATE" else 404, code, res.get("message") or "操作失败")
        return
    res["server_time"] = fill_store.iso_now()
    _json(handler, res, 200)


def _handle_returns(handler):
    """设备同步时拉取管理员退回的记录（尚未送达设备的），设备编辑后可用同一 record_uid 重新提交。"""
    member = _require_member(handler)
    if member is None:
        return
    items = fill_store.returns_for_member(member["id"])
    _json(handler, {"ok": True, "server_time": fill_store.iso_now(), "items": items}, 200)


def _handle_returns_ack(handler):
    member = _require_member(handler)
    if member is None:
        return
    body, err = _read_json(handler, MAX_JSON_BYTES)
    if err is not None or not isinstance(body, dict):
        _err(handler, 400, "BAD_REQUEST", "请求内容无效")
        return
    uids = body.get("record_uids") or []
    if not isinstance(uids, list):
        uids = []
    n = fill_store.ack_returns(member["id"], [str(x)[:64] for x in uids[:50]])
    _json(handler, {"ok": True, "updated": n, "server_time": fill_store.iso_now()}, 200)


def _handle_todos(handler):
    """同步当前队员的待办事项（含本人完成状态）。"""
    member = _require_member(handler)
    if member is None:
        return
    items = fill_store.todos_for_member(member["id"])
    _json(handler, {"ok": True, "items": items, "ver": fill_store.todos_signature(member["id"]),
                    "server_time": fill_store.iso_now()}, 200)


def _handle_todo_done(handler):
    """队员标记待办完成 / 取消完成。"""
    member = _require_member(handler)
    if member is None:
        return
    body, err = _read_json(handler, MAX_JSON_BYTES)
    if err is not None or not isinstance(body, dict):
        _err(handler, 400, "BAD_REQUEST", "请求内容无效")
        return
    res = fill_store.mark_todo_done(member["id"], body.get("id"), bool(body.get("done", True)))
    if not res.get("ok"):
        _err(handler, 404, res.get("code") or "TODO_NOT_FOUND", res.get("message") or "待办事项不存在")
        return
    res["server_time"] = fill_store.iso_now()
    _json(handler, res, 200)


def _handle_my_submissions(handler):
    """按队员拉取自己已入库的提交记录（重装 / 换机后恢复「已同步」记录，也用于编辑前刷新）。"""
    member = _require_member(handler)
    if member is None:
        return
    body, err = _read_json(handler, MAX_JSON_BYTES)
    if err is not None or not isinstance(body, dict):
        body = {}
    items = fill_store.my_submissions(member["id"], limit=body.get("limit") or 500)
    _json(handler, {"ok": True, "server_time": fill_store.iso_now(), "items": items}, 200)


def _handle_submissions(handler):
    member = _require_member(handler)
    if member is None:
        return
    try:
        clen = int(handler.headers.get("Content-Length") or 0)
    except Exception:
        clen = 0
    if clen > fill_store.MAX_BATCH_BYTES + 2 * 1024 * 1024:
        _err(handler, 413, "PAYLOAD_TOO_LARGE", "单批上传不能超过 40MB")
        return
    try:
        form, files = handler._read_post()
    except ValueError as e:
        _err(handler, 400, "BAD_REQUEST", str(e)[:160])
        return
    except Exception as e:
        applog.log_error("fill submissions read", e)
        _err(handler, 400, "BAD_REQUEST", "上传数据解析失败")
        return
    payload_text = (form.get("payload") or [""])[0]
    try:
        payload = json.loads(payload_text)
    except Exception:
        _err(handler, 400, "BAD_REQUEST", "payload 不是合法 JSON")
        return
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        _err(handler, 400, "BAD_REQUEST", "payload 缺少 records")
        return
    records = payload["records"]
    if len(records) > fill_store.MAX_SUBMISSION_RECORDS:
        _err(handler, 413, "PAYLOAD_TOO_MANY", "单批最多 %d 条记录" % fill_store.MAX_SUBMISSION_RECORDS)
        return
    uploads = {}
    total = 0
    for k, v in (files or {}).items():
        if not k.startswith("att:") or not isinstance(v, list):
            continue
        uid = k[4:]
        for item in v:
            raw = item.get("data") or b""
            total += len(raw)
            uploads[uid] = {"filename": item.get("filename") or "", "data": raw,
                            "content_type": item.get("content_type") or ""}
    if total > fill_store.MAX_BATCH_BYTES:
        _err(handler, 413, "PAYLOAD_TOO_LARGE", "单批附件总大小不能超过 40MB")
        return
    platform = str(payload.get("platform") or "")[:10]
    app_version = str(payload.get("app_version") or "")[:20]
    device_name = str(payload.get("device_name") or "")[:60]
    auto = fill_store.get_auto_import()
    results = []
    for rec in records:
        try:
            results.append(fill_store.receive_record(member, rec, uploads, auto_import=auto,
                                                     platform=platform, app_version=app_version,
                                                     device_name=device_name))
        except Exception as e:
            applog.log_error("fill submissions record", e)
            uid = str(rec.get("record_uid") or "")[:64] if isinstance(rec, dict) else ""
            results.append({"record_uid": uid, "status": "rejected", "code": "SERVER_ERROR",
                            "message": "服务器处理失败，请稍后重试"})
    if any(r.get("status") in ("accepted", "duplicate", "updated") for r in results):
        try:
            fill_store.touch_member_sync(member["id"])
        except Exception:
            pass
    _json(handler, {"ok": True, "server_time": fill_store.iso_now(), "results": results}, 200)
