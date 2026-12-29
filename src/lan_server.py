# -*- coding: utf-8 -*-
"""局域网访问服务：同一 Wi-Fi / 局域网内的手机可通过浏览器查询记录、录入新记录。"""
import cgi
import datetime
import hashlib
import hmac
import html
import http.server
import io
import json
import os
import secrets
import socket
import threading
import time
import urllib.parse

import applog
import db

MAX_POST_BYTES = 120 * 1024 * 1024
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW = 300

_CSS = """
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#f1f4f9;color:#18263d;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-size:15px;line-height:1.55}
a{color:#23579b;text-decoration:none}
header{background:linear-gradient(135deg,#0f1e35 0%,#1a365d 100%);color:#fff;padding:13px 16px;display:flex;align-items:center;justify-content:space-between;gap:10px;position:sticky;top:0;z-index:20;box-shadow:0 2px 10px rgba(10,24,46,.22)}
header .brand{font-weight:700;font-size:17px;letter-spacing:.3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
header .hright{display:flex;align-items:center;gap:10px;flex:none}
header .huser{color:#c9d7ea;font-size:13px;white-space:nowrap}
header a{color:#dbe6f4;font-size:13px;white-space:nowrap}
main{max-width:760px;margin:0 auto;padding:14px 14px 56px}
h1{font-size:21px;line-height:1.3;margin:4px 0 14px;color:#12213a}
h2{font-size:16px;margin:0 0 8px}
.card{background:#fff;border-radius:14px;padding:16px;margin-bottom:12px;box-shadow:0 3px 14px rgba(16,31,56,.06);border:1px solid #edf1f7}
.muted{color:#6b7c93;font-size:13px}
a.muted{display:inline-block;color:#5d6f89;font-size:14px;padding:4px 0}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:4px;border:0;border-radius:11px;padding:10px 14px;background:#edf2f9;color:#354764;font-size:14px;font-weight:500;cursor:pointer;line-height:1.2;text-decoration:none;font-family:inherit;-webkit-appearance:none;appearance:none;min-height:40px}
.btn:active{opacity:.86}
.btn.primary{background:linear-gradient(135deg,#235fa8,#184886);color:#fff;box-shadow:0 4px 12px rgba(31,78,145,.24)}
.btn.danger{background:#fbeceb;color:#b93a2f}
.btn.block{display:flex;width:100%;padding:13px 16px;font-size:16px;font-weight:600;min-height:48px}
.tpl-name{font-size:17px;font-weight:700;color:#12213a;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.badge{display:inline-block;background:#e8f0fb;color:#1f4e91;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:500}
.search{display:flex;gap:8px;margin-bottom:12px}
.search input{flex:1;min-width:0}
.rec-title{font-weight:700;font-size:16px;margin-bottom:6px;color:#13243d}
.rec-line{font-size:13px;color:#42536d;margin:3px 0;word-break:break-all;white-space:pre-wrap}
.pager{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:10px;font-size:13px;color:#68788f}
.field{margin-bottom:15px}
.field label.fl{display:block;font-weight:600;font-size:14px;color:#22324c;margin-bottom:6px}
.field .req{color:#c43d32;margin-left:3px}
.help,.field .help{color:#7686a0;font-size:12px;line-height:1.5;margin-top:6px}
input[type=text],input[type=number],input[type=date],input[type=password],input[type=search],select,textarea{width:100%;border:1px solid #d9e1ed;border-radius:11px;padding:11px 12px;font-size:16px;background:#fbfcfe;color:#18263d;font-family:inherit;outline:none;-webkit-appearance:none;appearance:none}
input[type=date]{min-height:48px}
select{min-height:48px;background-image:linear-gradient(45deg,transparent 50%,#7d8da4 50%),linear-gradient(135deg,#7d8da4 50%,transparent 50%);background-position:calc(100% - 18px) 50%,calc(100% - 13px) 50%;background-size:5px 5px,5px 5px;background-repeat:no-repeat;padding-right:34px}
input:focus,select:focus,textarea:focus{border-color:#2a62a8;background:#fff;box-shadow:0 0 0 3px rgba(31,78,145,.14)}
input::placeholder,textarea::placeholder{color:#9aa8bb}
textarea{min-height:88px;resize:vertical;line-height:1.55}
.form-card{background:#fff;border-radius:16px;padding:18px 16px 4px;margin-bottom:12px;box-shadow:0 3px 14px rgba(16,31,56,.06);border:1px solid #edf1f7}
.form-card .actions{margin:8px -2px 12px}
.unit-input-wrap{display:flex;gap:8px;align-items:stretch}
.unit-input-wrap input{flex:1;min-width:0}
.unit-pick-btn{flex:none;border:1px solid #cfdbec;background:#fff;color:#1f4e91;border-radius:11px;padding:0 14px;font-size:14px;font-weight:600;cursor:pointer;font-family:inherit;white-space:nowrap;min-height:48px}
.unit-pick-btn:active{background:#eef3fb}
.unit-card{background:#f8fafd;border:1px solid #e4ebf5;border-radius:12px;padding:12px 12px 2px;margin-top:2px}
.unit-card .field{margin-bottom:12px}
.unit-card .field label.fl{font-size:13px;color:#42536d;margin-bottom:5px}
.unit-two{display:flex;gap:10px}
.unit-two .field{flex:1;min-width:0}
.sheet-mask{display:none;position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(11,23,42,.42);z-index:100;align-items:flex-end;justify-content:center}
.sheet-mask.show{display:flex}
.sheet{background:#fff;width:100%;max-width:760px;border-radius:18px 18px 0 0;max-height:78vh;display:flex;flex-direction:column;padding:6px 14px 16px;box-shadow:0 -8px 30px rgba(10,24,46,.18)}
.sheet-head{display:flex;align-items:center;justify-content:space-between;padding:10px 4px 8px;font-size:17px;font-weight:700;color:#12213a}
.sheet-close{border:0;background:transparent;color:#1f4e91;font-size:15px;font-weight:600;padding:8px 6px;cursor:pointer;font-family:inherit}
.sheet-search{padding:2px 0 10px}
.sheet-search input{min-height:44px}
.sheet-list{overflow-y:auto;-webkit-overflow-scrolling:touch;display:flex;flex-direction:column;gap:8px;padding:2px 2px 6px}
.unit-option{width:100%;text-align:left;border:1px solid #e4ebf5;background:#f8fafd;color:#21324d;border-radius:11px;padding:12px 13px;font-size:15px;font-family:inherit;cursor:pointer;line-height:1.35;word-break:break-all}
.unit-option:active{background:#e8f0fb;border-color:#bdd2ec}
.sheet-empty{text-align:center;color:#7686a0;font-size:13px;padding:16px 8px 10px}
.login-wrap{max-width:440px;margin:12px auto 0}
.login-card{background:#fff;border-radius:18px;padding:22px 18px 20px;box-shadow:0 8px 28px rgba(16,31,56,.09);border:1px solid #edf1f7}
.login-head{display:flex;align-items:center;gap:12px;margin-bottom:14px}
.login-mark{width:44px;height:44px;border-radius:12px;background:linear-gradient(135deg,#b63a2d,#8f2a20);color:#fff;display:flex;align-items:center;justify-content:center;font-size:21px;font-weight:700;flex:none;box-shadow:0 4px 10px rgba(143,42,32,.25)}
.login-head h1{font-size:20px;margin:0 0 3px}
.login-head .muted{font-size:12px;line-height:1.4;margin:0}
.login-tip{background:#f3f7fd;border:1px solid #e0eaf7;border-radius:11px;padding:9px 11px;color:#59708f;font-size:12px;margin-bottom:14px;line-height:1.5}
.login-card .btn.block{margin-top:16px}
.opts{display:flex;flex-direction:column;gap:6px;border:1px solid #e1e8f2;border-radius:11px;padding:9px 10px;background:#fbfcfe;max-height:220px;overflow:auto}
.opts label{display:flex;align-items:center;gap:8px;font-size:15px;padding:3px 0}
.opts input{width:18px;height:18px;flex:none}
.opt-line{display:inline-flex;align-items:center;gap:6px;margin:4px 14px 4px 0;font-size:15px}
.opt-line input{width:18px;height:18px}
.err{background:#faeae8;color:#a43026;border:1px solid #ecc6c1;border-radius:11px;padding:10px 12px;margin-bottom:12px;font-size:14px}
.ok{background:#e4f4ec;color:#17785a;border:1px solid #bcdfce;border-radius:11px;padding:10px 12px;margin-bottom:12px;font-size:14px}
.actions{display:flex;gap:10px;margin-top:16px}
.actions .btn{flex:1;text-align:center;min-height:46px;padding:11px 12px;font-size:15px}
.kv{border-top:1px solid #eef2f7;padding:10px 0;display:flex;gap:10px}
.kv:first-child{border-top:0}
.kv .k{width:105px;flex:none;color:#68788f;font-size:13px}
.kv .v{flex:1;word-break:break-all;white-space:pre-wrap;font-size:15px}
.empty{text-align:center;color:#68788f;padding:28px 0;font-size:14px}
.att-list{display:flex;flex-wrap:wrap;gap:10px;margin-top:4px}
.att-item{display:flex;flex-direction:column;gap:4px;align-items:flex-start;max-width:132px}
.att-img{width:96px;height:96px;object-fit:cover;border-radius:10px;border:1px solid #dce4ef;display:block;background:#f2f5fa}
.att-name{font-size:12px;color:#3a4a63;word-break:break-all}
.att-file{display:inline-block;background:#eef2f8;border-radius:9px;padding:7px 10px;font-size:13px;word-break:break-all;margin:3px 0}
.att-rm{font-size:13px;color:#a43026;display:inline-flex;align-items:center;gap:4px;margin-top:2px}
.att-rm input{width:16px;height:16px}
.att-rename{font-size:12px;color:#1f4e91;margin-top:2px}
input[type=file]{font-size:14px;max-width:100%}
.att-hint{font-size:12px;color:#68788f;margin-top:4px}
"""


def _esc(v):
    return html.escape(str(v if v is not None else ""), quote=True)


def _plain_value(field, raw):
    if raw is None:
        return ""
    if field.get("type") == "unit":
        return db.format_unit_value(raw, multiline=True, field=field)
    if field.get("type") in db.ATTACHMENT_TYPES:
        return db.attachment_display(field, raw, max_names=6, limit=220)
    if isinstance(raw, list):
        return "、".join(str(x) for x in raw)
    if field.get("type") == "number" and isinstance(raw, float) and raw.is_integer():
        return str(int(raw))
    return str(raw)


def _attachment_uids(value):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out = []
    for x in value:
        s = str(x).strip()
        if db.ATTACHMENT_UID_RE.match(s) and s not in out:
            out.append(s)
    return out


def _attachments_html(field, value, allow_remove=False, rename_base=None):
    kind = field.get("type") if field.get("type") in db.ATTACHMENT_TYPES else "file"
    metas = db.attachment_metas(value, kind=kind)
    if not metas:
        return ""
    fid = _esc(field.get("id") or "")
    if kind == "image":
        items = []
        for m in metas:
            uid = _esc(m["uid"])
            fn = _esc(m["filename"])
            rm = ("<label class='att-rm'><input type='checkbox' name='rm_%s' value='%s'> 移除</label>" % (fid, uid)) if allow_remove else ""
            rn = ("<a class='att-rename' href='%s/%s/rename'>重命名</a>" % (rename_base, uid)) if rename_base else ""
            items.append("<div class='att-item'><a href='/att/%s' target='_blank'><img class='att-img' src='/att/%s?thumb=1' alt='%s'></a><span class='att-name'>%s</span>%s%s</div>" % (uid, uid, fn, fn, rm, rn))
        return "<div class='att-list'>" + "".join(items) + "</div>"
    items = []
    for m in metas:
        uid = _esc(m["uid"])
        fn = _esc(m["filename"])
        sz = _esc(db.format_size(m.get("size")))
        rm = ("<label class='att-rm'><input type='checkbox' name='rm_%s' value='%s'> 移除</label>" % (fid, uid)) if allow_remove else ""
        rn = ("<a class='att-rename' href='%s/%s/rename'>重命名</a>" % (rename_base, uid)) if rename_base else ""
        items.append("<div class='att-item' style='max-width:100%%'><a class='att-file' href='/att/%s?dl=1'>📎 %s（%s）</a>%s%s</div>" % (uid, fn, sz, rm, rn))
    return "<div class='att-list'>" + "".join(items) + "</div>"


def _record_attachment_uids(rec):
    out = set()
    data = rec.get("data") if isinstance(rec, dict) else None
    if isinstance(data, dict):
        for v in data.values():
            for u in _attachment_uids(v):
                out.add(u)
    return out


def get_lan_ips():
    ips = []
    def add(ip):
        if not ip or ip.startswith("127.") or ip == "0.0.0.0":
            return
        if ip not in ips:
            ips.append(ip)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))
            add(s.getsockname()[0])
        finally:
            s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except Exception:
        pass
    if not ips:
        ips = ["127.0.0.1"]
    return ips


def get_lan_urls(port):
    return ["http://%s:%d/" % (ip, int(port)) for ip in get_lan_ips()]


def _page(title, body, app_title="检查记录管理", user=None):
    right = ""
    if user:
        nm = user.get("display_name") or user.get("username") or ""
        right = "<span class='huser'>" + _esc(nm) + "</span><a href='/logout'>退出</a>"
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1,maximum-scale=1'>"
        "<meta name='theme-color' content='#101f38'>"
        "<title>" + _esc(title) + "</title><style>" + _CSS + "</style></head><body>"
        "<header><span class='brand'>" + _esc(app_title) + "</span><span class='hright'>" + right + "</span></header>"
        "<main>" + body + "</main></body></html>"
    )


def _login_page(error=""):
    try:
        users = db.list_lan_users()
    except Exception:
        users = []
    has_user = any(int(u.get("enabled") or 0) for u in users)
    notice = "" if has_user else "<div class='err'>尚未配置可用的局域网用户，请先在电脑端「设置 → 局域网访问」点击「管理局域网用户…」新增用户。</div>"
    err = "<div class='err'>" + _esc(error) + "</div>" if error else ""
    body = (
        "<div class='login-wrap'><div class='login-card'>"
        "<div class='login-head'><div class='login-mark'>检</div><div>"
        "<h1>局域网用户登录</h1>"
        "<p class='muted'>检查记录管理 · 手机查询与录入</p></div></div>"
        "<div class='login-tip'>请使用电脑端设置的局域网用户名和密码登录；登录后只能查看、录入和管理自己提交的记录。</div>"
        + notice + err +
        "<form method='post' action='/login'>"
        "<div class='field'><label class='fl'>用户名</label>"
        "<input type='text' name='username' value='' autocomplete='username' autocapitalize='off' spellcheck='false' placeholder='请输入用户名' autofocus required></div>"
        "<div class='field'><label class='fl'>密码</label>"
        "<input type='password' name='password' value='' autocomplete='current-password' placeholder='请输入密码' required></div>"
        "<button class='btn primary block' type='submit'>登录</button></form>"
        "</div></div>"
    )
    return _page("局域网用户登录", body)


def _home_body(user):
    try:
        title = db.get_app_title()
    except Exception:
        title = "检查记录管理"
    try:
        tpls = db.list_templates()
    except Exception:
        tpls = []
    uid = user.get("id")
    cards = []
    if not tpls:
        cards.append("<div class='card empty'>还没有表单模板，请先在电脑端「表单设计」中创建。</div>")
    for t in tpls:
        try:
            cnt = db.query_records(t["id"], page_size=1, owner_user_id=uid)["total"]
        except Exception:
            cnt = 0
        desc = ("<div class='muted' style='margin:4px 0 10px'>" + _esc(t.get("description") or "") + "</div>") if t.get("description") else ""
        cards.append(
            "<div class='card'><div class='tpl-name'>" + _esc(t.get("name") or "") +
            "<span class='badge'>我的记录 " + str(int(cnt)) + " 条</span></div>" + desc +
            "<div class='row'><a class='btn primary' href='/t/" + str(t["id"]) + "/new'>＋ 录入记录</a>"
            "<a class='btn' href='/t/" + str(t["id"]) + "'>我的记录</a></div></div>"
        )
    who = user.get("display_name") or user.get("username") or ""
    body = ("<h1>检查记录 · 手机查询与录入</h1><p class='muted' style='margin-bottom:12px'>当前登录："
            + _esc(who) + "（只显示并管理您自己录入的记录；删除需管理员确认，修改会留存改动日志）</p>" + "".join(cards))
    return title, _page("我的检查记录", body, app_title=title, user=user)


def _list_body(tid, q, page, user, msg=""):
    tpl = db.get_template(tid)
    uid = user.get("id")
    res = db.query_records(tid, q=q, page=page, page_size=20, owner_user_id=uid)
    fields = tpl.get("fields") or []
    vis = [f for f in fields if f.get("show_in_list")]
    if not vis and fields:
        vis = fields[:min(4, len(fields))]
    vis = vis[:6]
    cards = []
    for r in res.get("items") or []:
        data = r.get("data") or {}
        lines = []
        for f in vis:
            val = _plain_value(f, data.get(f.get("id")))
            if val != "":
                lines.append("<div class='rec-line'><b>" + _esc(f.get("label") or "") + "：</b>" + _esc(val) + "</div>")
        title_val = _plain_value(vis[0], data.get(vis[0].get("id"))) if vis else ""
        title = _esc(title_val) if title_val else ("记录 #%s" % r.get("id"))
        rid = str(r["id"])
        cards.append(
            "<div class='card'><div class='rec-title'>" + title + "</div>" + "".join(lines) +
            "<div class='row' style='margin-top:8px'>"
            "<a class='btn' href='/t/" + str(tid) + "/r/" + rid + "'>查看详情</a>"
            "<a class='btn' href='/t/" + str(tid) + "/r/" + rid + "/edit'>编辑</a>"
            "<form method='post' action='/t/" + str(tid) + "/r/" + rid + "/delete' onsubmit=\"return confirm('确定申请删除这条记录吗？管理员确认后才会正式删除。')\">"
            "<button class='btn danger' type='submit'>申请删除</button></form>"
            "</div></div>"
        )
    if not cards:
        cards.append("<div class='card empty'>" + ("没有符合条件的记录" if q else "您还没有录入过记录") + "</div>")
    pager = ""
    cur = int(res.get("page") or 1)
    pages = int(res.get("pages") or 1)
    tot = int(res.get("total") or 0)
    prev_link = ""
    next_link = ""
    if cur > 1:
        params = {"page": cur - 1}
        if q:
            params["q"] = q
        prev_link = "<a class='btn' href='/t/%d?%s'>‹ 上一页</a>" % (tid, urllib.parse.urlencode(params))
    if cur < pages:
        params = {"page": cur + 1}
        if q:
            params["q"] = q
        next_link = "<a class='btn' href='/t/%d?%s'>下一页 ›</a>" % (tid, urllib.parse.urlencode(params))
    if pages > 1:
        pager = "<div class='pager'>" + (prev_link or "<span></span>") + "<span>第 %d / %d 页 · 共 %d 条</span>" % (cur, pages, tot) + (next_link or "<span></span>") + "</div>"
    banner = ""
    if msg == "delete_requested":
        banner = "<div class='ok'>已提交删除申请，管理员确认后正式删除；管理员也可拒绝删除并恢复该记录。</div>"
    body = (
        "<div class='row' style='justify-content:space-between;margin-bottom:8px'>"
        "<a href='/' class='muted'>‹ 返回表单列表</a>"
        "<a class='btn primary' href='/t/%d/new'>＋ 录入记录</a></div>" % tid +
        "<h1>" + _esc(tpl.get("name") or "") + " <span class='badge'>我的记录 " + str(tot) + " 条</span></h1>" +
        banner +
        "<form class='search' method='get' action='/t/%d'>" % tid +
        "<input type='text' name='q' value='" + _esc(q) + "' placeholder='搜索我录入的记录'>"
        "<button class='btn primary' type='submit'>搜索</button></form>" +
        "".join(cards) + pager
    )
    return _page("我的记录 · " + (tpl.get("name") or ""), body, app_title=db.get_app_title(), user=user)


def _detail_body(tid, rid, user, created=False, updated=False, renamed=False):
    tpl = db.get_template(tid)
    rec = db.get_record(rid)
    if int(rec.get("template_id") or 0) != int(tid) or rec.get("owner_user_id") != int(user.get("id") or 0):
        raise ValueError("记录不存在或无权访问")
    if rec.get("deleted_at"):
        raise ValueError("该记录已申请删除或已删除")
    fields = tpl.get("fields") or []
    data = rec.get("data") or {}
    kvs = []
    for f in fields:
        raw = data.get(f.get("id"))
        if f.get("type") in db.ATTACHMENT_TYPES:
            inner = _attachments_html(f, raw, rename_base="/t/%d/r/%d/att" % (tid, rec["id"])) or "—"
        else:
            val = _plain_value(f, raw)
            inner = _esc(val) if val != "" else "—"
        kvs.append("<div class='kv'><div class='k'>" + _esc(f.get("label") or "") + "</div><div class='v'>" + inner + "</div></div>")
    banner = ""
    if created:
        banner = "<div class='ok'>记录已保存（#%d）</div>" % rec["id"]
    elif updated:
        banner = "<div class='ok'>修改已保存，本次修改已写入改动日志。</div>"
    elif renamed:
        banner = "<div class='ok'>附件名称已更新。</div>"
    body = (
        "<div class='row' style='margin-bottom:8px'><a href='/t/%d' class='muted'>‹ 返回我的记录</a></div>" % tid +
        banner + "<h1>" + _esc(tpl.get("name") or "") + " <span class='badge'>#" + str(rec["id"]) + "</span></h1>" +
        "<div class='muted' style='margin-bottom:8px'>录入时间：" + _esc(str(rec.get("created_at") or "")[:19]) +
        "　录入人：" + _esc(rec.get("owner_name") or user.get("username") or "") + "</div>" +
        "<div class='card'>" + ("".join(kvs) if kvs else "<div class='empty'>无字段</div>") + "</div>" +
        "<div class='actions'><a class='btn' href='/t/%d'>返回列表</a><a class='btn' href='/t/%d/r/%d/edit'>编辑记录</a></div>" % (tid, tid, rec["id"]) +
        "<div class='actions'><a class='btn primary' href='/t/%d/new'>再录一条</a>"
        "<form method='post' action='/t/%d/r/%d/delete' style='flex:1' onsubmit=\"return confirm('确定申请删除这条记录吗？管理员确认后才会正式删除。')\">"
        "<button class='btn danger' type='submit' style='width:100%%'>申请删除</button></form></div>" % (tid, tid, rec["id"])
    )
    return _page("记录详情", body, app_title=db.get_app_title(), user=user)


def _field_defaults(fields):
    vals = {}
    today = datetime.date.today().strftime("%Y-%m-%d")
    for f in fields:
        fid = f.get("id")
        t = f.get("type")
        d = f.get("default")
        if t in ("image", "file"):
            vals[fid] = []
        elif t == "unit":
            vals[fid] = {"name": "", "address": "", "contact": "", "phone": ""}
        elif t in ("checkbox", "multiselect"):
            if isinstance(d, list):
                vals[fid] = [str(x) for x in d]
            elif isinstance(d, str) and d.strip():
                vals[fid] = [x.strip() for x in d.replace("，", ",").replace("、", ",").split(",") if x.strip()]
            else:
                vals[fid] = []
        elif t == "date":
            vals[fid] = today if d == "@today" else ("" if d is None else str(d))
        else:
            vals[fid] = "" if d is None else str(d)
    return vals


def _render_field(f, value, unit_names=None, unit_rows=None):
    fid = f.get("id") or ""
    t = f.get("type") or "text"
    label = _esc(f.get("label") or "")
    required = bool(f.get("required"))
    req_mark = "<span class='req'>*</span>" if required else ""
    help_txt = ("<div class='help'>" + _esc(f.get("help") or "") + "</div>") if f.get("help") else ""
    placeholder = _esc(f.get("placeholder") or "")
    req_attr = " required" if required else ""
    name = _esc(fid)
    out = ["<div class='field'><label class='fl'>" + label + req_mark + "</label>"]
    if t == "textarea":
        out.append("<textarea name='" + name + "' placeholder='" + placeholder + "'" + req_attr + ">" + _esc(value) + "</textarea>")
    elif t == "number":
        out.append("<input type='number' step='any' inputmode='decimal' name='" + name + "' value='" + _esc(value) + "' placeholder='" + placeholder + "'" + req_attr + ">")
    elif t == "date":
        out.append("<input type='date' name='" + name + "' value='" + _esc(value) + "'" + req_attr + ">")
    elif t == "select":
        opts = list(f.get("options") or [])
        if f.get("source") == "units":
            try:
                opts = list(db.list_unit_names())
            except Exception:
                opts = []
        if value and value not in opts:
            opts.append(value)
        oh = ["<select name='" + name + "'" + req_attr + "><option value=''>请选择</option>"]
        for o in opts:
            sel = " selected" if str(value) == str(o) else ""
            oh.append("<option value='" + _esc(o) + "'" + sel + ">" + _esc(o) + "</option>")
        oh.append("</select>")
        out.append("".join(oh))
    elif t == "radio":
        opts = list(f.get("options") or [])
        if f.get("source") == "units":
            try:
                opts = list(db.list_unit_names())
            except Exception:
                opts = []
        for i, o in enumerate(opts):
            checked = " checked" if str(value) == str(o) else ""
            ra = req_attr if i == 0 else ""
            out.append("<label class='opt-line'><input type='radio' name='" + name + "' value='" + _esc(o) + "'" + checked + ra + ">" + _esc(o) + "</label>")
        if not opts:
            out.append("<div class='muted'>暂无可选项</div>")
    elif t in ("checkbox", "multiselect"):
        opts = list(f.get("options") or [])
        if f.get("source") == "units":
            try:
                opts = list(db.list_unit_names())
            except Exception:
                opts = []
        selected = value if isinstance(value, list) else ([value] if value else [])
        if opts:
            out.append("<div class='opts'>")
            for o in opts:
                checked = " checked" if str(o) in [str(x) for x in selected] else ""
                out.append("<label><input type='checkbox' name='" + name + "' value='" + _esc(o) + "'" + checked + ">" + _esc(o) + "</label>")
            out.append("</div>")
        else:
            out.append("<div class='muted'>暂无可选项</div>")
    elif t == "unit":
        modes = db.unit_modes(f)
        uv = dict(value) if isinstance(value, dict) else ({"name": str(value)} if value else {})
        urow = None
        if unit_rows and str(uv.get("name") or "").strip():
            _un = str(uv.get("name") or "").strip()
            urow = next((u for u in unit_rows if str(u.get("name") or "").strip() == _un), None)
        if urow:
            for _k in ("address", "contact", "phone"):
                if modes[_k] == "display_only" and not str(uv.get(_k) or "").strip():
                    uv[_k] = urow.get(_k) or ""
        nm = _esc(uv.get("name") or "")
        addr = _esc(uv.get("address") or "")
        con = _esc(uv.get("contact") or "")
        ph = _esc(uv.get("phone") or "")
        nid = _esc(fid + "__name")
        aid = _esc(fid + "__address")
        cid = _esc(fid + "__contact")
        pid = _esc(fid + "__phone")
        out.append("<div class='unit-card'>")
        out.append("<div class='field sub'><label class='fl'>单位名称</label>")
        if unit_names:
            out.append("<div class='unit-input-wrap'><input type='text' name='" + nid + "' id='" + nid + "' value='" + nm + "' placeholder='从单位库选择或直接输入新单位' autocomplete='off' maxlength='60' oninput='syncUnitFields(this.id)'" + req_attr + "><button type='button' class='unit-pick-btn' onclick=\"openUnitPicker('" + nid + "')\">选择单位</button></div>")
            out.append("<div class='help'>选择单位后自动带出已启用的子项，也可直接输入新单位；保存后按模板设置收录 / 补充到单位库</div>")
        else:
            out.append("<input type='text' name='" + nid + "' id='" + nid + "' value='" + nm + "' placeholder='请输入单位名称' autocomplete='off' maxlength='60'" + req_attr + ">")
            out.append("<div class='help'>保存后自动收录到单位库</div>")
        out.append("</div>")
        if modes["address"] != "none":
            out.append("<div class='field sub'><label class='fl'>单位地址</label><input type='text' name='" + aid + "' id='" + aid + "' value='" + addr + "' placeholder='请输入单位地址' maxlength='120'></div>")
        show_c = modes["contact"] != "none"
        show_p = modes["phone"] != "none"
        if show_c and show_p:
            out.append("<div class='unit-two'><div class='field sub'><label class='fl'>单位联系人</label><input type='text' name='" + cid + "' id='" + cid + "' value='" + con + "' placeholder='请输入联系人' maxlength='40'></div>")
            out.append("<div class='field sub'><label class='fl'>单位联系电话</label><input type='text' inputmode='tel' name='" + pid + "' id='" + pid + "' value='" + ph + "' placeholder='请输入联系电话' maxlength='40'></div></div>")
        elif show_c:
            out.append("<div class='field sub'><label class='fl'>单位联系人</label><input type='text' name='" + cid + "' id='" + cid + "' value='" + con + "' placeholder='请输入联系人' maxlength='40'></div>")
        elif show_p:
            out.append("<div class='field sub'><label class='fl'>单位联系电话</label><input type='text' inputmode='tel' name='" + pid + "' id='" + pid + "' value='" + ph + "' placeholder='请输入联系电话' maxlength='40'></div>")
        out.append("</div>")
    elif t in ("image", "file"):
        current = _attachments_html(f, value, allow_remove=True)
        if current:
            out.append(current)
        if t == "image":
            out.append("<input type='file' name='" + name + "' accept='image/*' multiple>")
            hint = "可从相册选择或直接拍照，支持多张；保存时自动压缩（单张不超过 %s）。" % db.format_size(db.MAX_IMAGE_BYTES)
        else:
            out.append("<input type='file' name='" + name + "' multiple>")
            hint = "可选择 PDF / Word / Excel 等文件，支持多个（单个不超过 %s）。" % db.format_size(db.MAX_FILE_BYTES)
        if current:
            hint += "已上传的内容可勾选「移除」后再保存。"
        out.append("<div class='att-hint'>" + _esc(hint) + "</div>")
    else:
        _is_unit = t == "text" and any(k in str(f.get("label") or "") for k in db.UNIT_LABEL_KEYWORDS)
        if _is_unit:
            if unit_names:
                out.append("<div class='unit-input-wrap'><input type='text' name='" + name + "' id='" + name + "' value='" + _esc(value) + "' placeholder='" + (placeholder or "可从单位库选择或直接输入") + "' autocomplete='off'" + req_attr + "><button type='button' class='unit-pick-btn' onclick=\"openUnitPicker('" + name + "')\">选择单位</button></div>")
                out.append("<div class='help'>可点「选择单位」从单位库挑选，也可直接输入新单位（保存后自动收录）</div>")
            else:
                out.append("<input type='text' name='" + name + "' id='" + name + "' value='" + _esc(value) + "' placeholder='" + (placeholder or "请输入单位名称") + "' autocomplete='off'" + req_attr + ">")
                out.append("<div class='help'>可直接输入新单位（保存后自动收录到单位库）</div>")
        else:
            out.append("<input type='text' name='" + name + "' value='" + _esc(value) + "' placeholder='" + placeholder + "'" + req_attr + ">")
    out.append(help_txt + "</div>")
    return "".join(out)


def _form_body(tid, user, values=None, error="", rid=None):
    tpl = db.get_template(tid)
    fields = tpl.get("fields") or []
    visible_fields = [f for f in fields if not f.get("hidden")]
    if values is None:
        if rid is not None:
            rec = db.get_record(rid)
            if int(rec.get("template_id") or 0) != int(tid) or rec.get("owner_user_id") != int(user.get("id") or 0) or rec.get("deleted_at"):
                raise ValueError("记录不存在或无权编辑")
            values = rec.get("data") or {}
        else:
            values = _field_defaults(fields)
    err_html = "<div class='err'>" + _esc(error) + "</div>" if error else ""
    title = ("编辑记录 · " if rid is not None else "") + (tpl.get("name") or "")
    back = ("/t/%d/r/%d" % (tid, rid)) if rid is not None else ("/t/%d" % tid)
    action = ("/t/%d/r/%d/edit" % (tid, rid)) if rid is not None else ("/t/%d/new" % tid)
    has_att = any(f.get("type") in db.ATTACHMENT_TYPES for f in visible_fields)
    parts = [
        "<div class='row' style='margin-bottom:4px'><a href='" + back + "' class='back'>‹ 返回</a></div>",
        "<h1>" + _esc(title) + "</h1>",
        err_html,
        "<form class='form-card' method='post' action='" + action + "'" + (" enctype='multipart/form-data'" if has_att else "") + ">",
    ]
    try:
        unit_rows = db.list_units()
    except Exception:
        unit_rows = []
    unit_names = [u.get("name") or "" for u in unit_rows if (u.get("name") or "").strip()]
    has_unit_text = any(
        f.get("type") == "text" and any(k in str(f.get("label") or "") for k in db.UNIT_LABEL_KEYWORDS)
        for f in visible_fields)
    has_unit_field = any(f.get("type") == "unit" for f in visible_fields)
    for f in visible_fields:
        _def = [] if f.get("type") in ("checkbox", "multiselect", "image", "file") else ({} if f.get("type") == "unit" else "")
        parts.append(_render_field(f, values.get(f.get("id"), _def), unit_names=unit_names, unit_rows=unit_rows))
    if not visible_fields:
        parts.append("<div class='card empty'>该表单还没有可填写的字段。</div>")
    else:
        parts.append("<div class='actions'><a class='btn' href='" + back + "'>取消</a><button class='btn primary' type='submit'>" +
                     ("保存修改" if rid is not None else "提交保存") + "</button></div>")
    parts.append("</form>")
    if visible_fields and (has_unit_text or has_unit_field) and unit_names:
        units_html = "".join(
            "<button type='button' class='unit-option' data-name='" + _esc(u.get("name") or "") +
            "' data-address='" + _esc(u.get("address") or "") + "' data-contact='" + _esc(u.get("contact") or "") +
            "' data-phone='" + _esc(u.get("phone") or "") + "' onclick='pickUnit(this)'>" + _esc(u.get("name") or "") + "</button>"
            for u in unit_rows if (u.get("name") or "").strip())
        parts.append(
            "<div id='unitPicker' class='sheet-mask' aria-hidden='true' onclick='closeUnitPicker(event)'>"
            "<div class='sheet' role='dialog' aria-label='选择单位'>"
            "<div class='sheet-head'><span>选择单位</span><button type='button' class='sheet-close' onclick='closeUnitPicker()'>完成</button></div>"
            "<div class='sheet-search'><input type='search' id='unitSearch' placeholder='搜索单位名称' oninput='filterUnitList()'></div>"
            "<div class='sheet-list' id='unitList'>" + units_html + "</div>"
            "<div class='sheet-empty' id='unitEmpty' style='display:none'>未找到匹配的单位，可直接输入新单位名称</div>"
            "</div></div>")
        parts.append(
            "<script>"
            "var unitTargetId=null;var unitAutofill={};"
            "function openUnitPicker(fid){unitTargetId=fid;var m=document.getElementById('unitPicker');if(!m){return;}m.className='sheet-mask show';m.setAttribute('aria-hidden','false');var s=document.getElementById('unitSearch');if(s){s.value='';}filterUnitList();}"
            "function closeUnitPicker(ev){if(ev&&ev.target&&ev.target.id!=='unitPicker'){return;}var m=document.getElementById('unitPicker');if(m){m.className='sheet-mask';m.setAttribute('aria-hidden','true');}if(unitTargetId){var el=document.getElementById(unitTargetId);if(el){try{el.focus();}catch(e){}}}}"
            "function filterUnitList(){var s=document.getElementById('unitSearch');var q=(s?s.value:'').toLowerCase().replace(/^\\s+|\\s+$/g,'');var box=document.getElementById('unitList');var items=box?box.getElementsByClassName('unit-option'):[];var shown=0;for(var i=0;i<items.length;i++){var n=(items[i].getAttribute('data-name')||'').toLowerCase();if(!q||n.indexOf(q)>=0){items[i].style.display='';shown++;}else{items[i].style.display='none';}}var e=document.getElementById('unitEmpty');if(e){e.style.display=shown?'none':'block';}}"
            "function isUnitNameId(id){return !!id&&id.length>6&&id.substring(id.length-6)==='__name';}"
            "function findUnitOption(name){var q=(name||'').replace(/^\\s+|\\s+$/g,'').toLowerCase();if(!q){return null;}var box=document.getElementById('unitList');var items=box?box.getElementsByClassName('unit-option'):[];for(var i=0;i<items.length;i++){var n=(items[i].getAttribute('data-name')||'').toLowerCase();if(n===q){return items[i];}}return null;}"
            "function setUnitOther(prefix,a,c,p){var ae=document.getElementById(prefix+'__address');if(ae){ae.value=a||'';}var ce=document.getElementById(prefix+'__contact');if(ce){ce.value=c||'';}var pe=document.getElementById(prefix+'__phone');if(pe){pe.value=p||'';}}"
            "function syncUnitFields(nameId){if(!isUnitNameId(nameId)){return;}var inp=document.getElementById(nameId);if(!inp){return;}var prefix=nameId.substring(0,nameId.length-6);var opt=findUnitOption(inp.value);var last=unitAutofill[nameId]||{};if(opt){var a=opt.getAttribute('data-address')||'';var c=opt.getAttribute('data-contact')||'';var p=opt.getAttribute('data-phone')||'';setUnitOther(prefix,a,c,p);unitAutofill[nameId]={address:a,contact:c,phone:p};}else{var ae=document.getElementById(prefix+'__address');var ce=document.getElementById(prefix+'__contact');var pe=document.getElementById(prefix+'__phone');if(ae&&last.address&&ae.value.replace(/^\\s+|\\s+$/g,'')===last.address){ae.value='';}if(ce&&last.contact&&ce.value.replace(/^\\s+|\\s+$/g,'')===last.contact){ce.value='';}if(pe&&last.phone&&pe.value.replace(/^\\s+|\\s+$/g,'')===last.phone){pe.value='';}unitAutofill[nameId]={};}}"
            "function pickUnit(btn){var name=btn.getAttribute('data-name')||'';if(unitTargetId){var el=document.getElementById(unitTargetId);if(el){el.value=name;}if(isUnitNameId(unitTargetId)){var prefix=unitTargetId.substring(0,unitTargetId.length-6);var a=btn.getAttribute('data-address')||'';var c=btn.getAttribute('data-contact')||'';var p=btn.getAttribute('data-phone')||'';setUnitOther(prefix,a,c,p);unitAutofill[unitTargetId]={address:a,contact:c,phone:p};}}closeUnitPicker();}"
            "</script>")
    if rid is not None:
        parts.append("<p class='muted' style='margin-top:12px;text-align:center'>保存修改后会写入改动日志；删除记录需提交管理员确认。</p>")
    return _page(title, "".join(parts), app_title=db.get_app_title(), user=user)


def _rename_attachment_body(tid, rid, uid, user, value=None, error=""):
    tpl = db.get_template(tid)
    rec = db.get_record(rid)
    if int(rec.get("template_id") or 0) != int(tid) or rec.get("owner_user_id") != int(user.get("id") or 0):
        raise ValueError("记录不存在或无权访问")
    if rec.get("deleted_at"):
        raise ValueError("该记录已申请删除或已删除")
    if str(uid) not in _record_attachment_uids(rec):
        raise ValueError("附件不存在或无权访问")
    meta = db.get_attachment_meta(uid)
    if not meta:
        raise ValueError("图片或附件不存在，可能已被清理")
    val = meta.get("filename") if value is None else str(value)
    kind_cn = "图片" if meta.get("kind") == "image" else "附件"
    back = "/t/%d/r/%d" % (tid, rid)
    action = "/t/%d/r/%d/att/%s/rename" % (tid, rid, uid)
    err_html = "<div class='err'>" + _esc(error) + "</div>" if error else ""
    body = (
        "<div class='row' style='margin-bottom:8px'><a href='" + back + "' class='muted'>‹ 返回记录详情</a></div>" +
        "<h1>重命名" + kind_cn + "</h1>" + err_html +
        "<div class='card'><form method='post' action='" + action + "'>" +
        "<div class='field'><label class='fl'>文件名</label>" +
        "<input type='text' name='filename' value='" + _esc(val) + "' maxlength='120' required autofocus></div>" +
        "<div class='help'>不填写扩展名时会自动保留原扩展名；仅修改显示与下载名称，不改变文件内容。</div>" +
        "<div class='actions'><a class='btn' href='" + back + "'>取消</a>" +
        "<button class='btn primary' type='submit'>保存名称</button></div></form></div>"
    )
    return _page("重命名" + kind_cn, body, app_title=db.get_app_title(), user=user)


def _error_page(message, user=None, status=404):
    body = "<div class='card'><h1>无法访问</h1><div class='err'>" + _esc(message) + "</div><div class='actions'><a class='btn primary' href='/'>返回首页</a></div></div>"
    return _page("无法访问", body, user=user)


def _record_data_from_form(tpl, form, existing_data=None):
    fields = tpl.get("fields") or []
    data = {}
    for f in fields:
        fid = f.get("id")
        vals = form.get(fid, [])
        t = f.get("type")
        if f.get("hidden") and not vals:
            if isinstance(existing_data, dict) and fid in existing_data:
                data[fid] = existing_data.get(fid)
                continue
            data[fid] = _field_defaults([f]).get(fid)
            continue
        if t in ("checkbox", "multiselect"):
            data[fid] = [str(v).strip() for v in vals if str(v).strip()]
        elif t == "unit":
            def _ufirst(key):
                vv = form.get(key, [])
                return str(vv[0]).strip() if vv else ""
            data[fid] = {"name": _ufirst(str(fid) + "__name"), "address": _ufirst(str(fid) + "__address"),
                         "contact": _ufirst(str(fid) + "__contact"), "phone": _ufirst(str(fid) + "__phone")}
        elif t in ("image", "file"):
            cur = _attachment_uids(existing_data.get(fid)) if isinstance(existing_data, dict) else []
            rm = set(str(x) for x in form.get("rm_" + str(fid), []))
            data[fid] = [u for u in cur if u not in rm]
        else:
            data[fid] = str(vals[0]).strip() if vals else ""
    return data


def _apply_uploads(tpl, data, files):
    """把本次 multipart 上传的图片 / 附件写入数据库并把新 UID 追加到 data；失败时回滚已创建的附件。"""
    created = []
    try:
        for f in tpl.get("fields") or []:
            kind = f.get("type")
            if kind not in db.ATTACHMENT_TYPES:
                continue
            fid = f.get("id")
            label = f.get("label") or fid
            ups = [u for u in (files.get(fid) or []) if u.get("filename") and u.get("data")]
            if not ups:
                continue
            cur = list(data.get(fid) or [])
            unit_name = db.primary_unit_name(tpl.get("fields") or [], data)
            for up in ups:
                if len(cur) >= db.MAX_FIELD_ATTACHMENTS:
                    raise ValueError("「%s」最多添加 %d 个%s" % (label, db.MAX_FIELD_ATTACHMENTS, "图片" if kind == "image" else "附件"))
                _seq = len(cur) + 1
                _ctx = {"template_name": tpl.get("name") or "", "unit_name": unit_name,
                        "field_label": label, "seq": _seq}
                try:
                    meta = db.add_attachment(kind, up.get("filename"), up.get("data"), up.get("content_type") or "",
                                             context=_ctx, seq=_seq)
                except ValueError as e:
                    raise ValueError("「%s」：%s" % (label, e))
                cur.append(meta["uid"])
                created.append(meta["uid"])
            data[fid] = cur
    except Exception:
        if created:
            try:
                db.delete_attachments_if_unreferenced(created)
            except Exception:
                pass
        raise
    return created


def _form_values_for_retry(tpl, data, existing_data=None):
    out = dict(data or {})
    for f in tpl.get("fields") or []:
        if f.get("type") in db.ATTACHMENT_TYPES:
            fid = f.get("id")
            out[fid] = _attachment_uids(existing_data.get(fid)) if isinstance(existing_data, dict) else []
    return out


def _lan_fill_only_page():
    return ("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'><title>局域网访问未开启</title></head>"
            "<body style='font-family:-apple-system,sans-serif;padding:24px;color:#18263d;line-height:1.7'>"
            "<h2>局域网访问未开启</h2>"
            "<p>当前运行的是「队员填报同步」服务，旧版手机端页面（查询记录 / 录入记录）未开启。</p>"
            "<p>如需使用旧版手机端页面，请在主程序电脑上打开「设置 → 局域网访问」并开启；这不会影响队员填报。</p>"
            "</body></html>")


class _ThreadingServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, body, status=200, headers=None, ctype="text/html; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or []):
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _redirect(self, loc, headers=None):
        hs = [("Location", loc)] + list(headers or [])
        self._send(b"", status=303, headers=hs, ctype="text/plain; charset=utf-8")

    def _cookie_token(self):
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip() == "lan_auth":
                    return v.strip()
        return ""

    def _current_user(self):
        srv = getattr(self.server, "lan", None)
        if srv is None:
            return None
        token = self._cookie_token()
        if not token:
            return None
        return srv.get_session_user(token)

    def _require_user(self):
        user = self._current_user()
        if user is None:
            self._redirect("/login")
            return None
        return user

    def _parse_url(self):
        u = urllib.parse.urlsplit(self.path)
        return u.path, urllib.parse.parse_qs(u.query, keep_blank_values=True)

    def do_GET(self):
        try:
            self._handle_get()
        except Exception as e:
            applog.log_error("LAN GET %s" % self.path, e)
            self._send(_error_page("服务器内部错误：%s" % str(e)[:120], status=500), status=500)

    def do_POST(self):
        try:
            self._handle_post()
        except ValueError as e:
            self._send(_error_page(str(e)[:160], status=400), status=400)
        except Exception as e:
            applog.log_error("LAN POST %s" % self.path, e)
            self._send(_error_page("服务器内部错误：%s" % str(e)[:120], status=500), status=500)

    def do_OPTIONS(self):
        try:
            path, _query = self._parse_url()
            if path.startswith("/api/fill/"):
                import fill_server
                fill_server.handle_options(self)
                return
        except Exception:
            pass
        self._send(b"", status=204, ctype="text/plain; charset=utf-8")

    def _handle_get(self):
        path, query = self._parse_url()
        parts = [p for p in path.split("/") if p]
        if path.startswith("/api/fill/") or path == "/fill" or path.startswith("/fill/"):
            import fill_server
            fill_server.handle_get(self, path, query)
            return
        if db.get_fill_sync_enabled() and not db.get_lan_enabled():
            self._send(_lan_fill_only_page(), status=403)
            return
        if path == "/favicon.ico":
            self._send(b"", status=204, ctype="image/x-icon")
            return
        if path == "/login":
            if self._current_user() is not None:
                self._redirect("/")
                return
            self._send(_login_page())
            return
        if path == "/logout":
            srv = self.server.lan
            token = self._cookie_token()
            if token:
                srv.drop_session(token)
            self._redirect("/login", [("Set-Cookie", "lan_auth=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")])
            return
        user = self._require_user()
        if user is None:
            return
        if len(parts) == 2 and parts[0] == "att":
            uid = parts[1]
            if not db.ATTACHMENT_UID_RE.match(uid) or not db.attachment_owned_by_user(uid, user["id"]):
                self._send(_error_page("附件不存在或无权访问", user=user), status=404)
                return
            att = db.get_attachment(uid)
            if not att:
                self._send(_error_page("附件不存在", user=user), status=404)
                return
            want_thumb = (query.get("thumb") or [""])[0] in ("1", "true", "yes")
            want_dl = (query.get("dl") or [""])[0] in ("1", "true", "yes")
            if att.get("kind") == "image":
                body = att.get("thumb") if (want_thumb and att.get("thumb")) else att.get("data")
                ctype = "image/jpeg"
                disp = "attachment" if want_dl else "inline"
            else:
                body = att.get("data") or b""
                ctype = att.get("mime") or "application/octet-stream"
                disp = "attachment"
            fn = urllib.parse.quote(att.get("filename") or "attachment")
            headers = [("X-Content-Type-Options", "nosniff"),
                       ("Content-Disposition", "%s; filename*=UTF-8''%s" % (disp, fn))]
            self._send(body or b"", status=200, headers=headers, ctype=ctype)
            return
        if path == "/":
            title, page = _home_body(user)
            self._send(page)
            return
        if len(parts) >= 2 and parts[0] == "t":
            try:
                tid = int(parts[1])
            except Exception:
                self._send(_error_page("表单不存在", user=user), status=404)
                return
            try:
                tpl = db.get_template(tid)
            except ValueError as e:
                self._send(_error_page(str(e), user=user), status=404)
                return
            if len(parts) == 2:
                q = (query.get("q") or [""])[0]
                msg = (query.get("msg") or [""])[0]
                try:
                    page = int((query.get("page") or ["1"])[0])
                except Exception:
                    page = 1
                self._send(_list_body(tid, q, max(1, page), user, msg=msg))
                return
            if len(parts) == 3 and parts[2] == "new":
                self._send(_form_body(tid, user))
                return
            if len(parts) == 4 and parts[2] == "r":
                try:
                    rid = int(parts[3])
                except Exception:
                    self._send(_error_page("记录不存在", user=user), status=404)
                    return
                try:
                    created = (query.get("created") or [""])[0] == "1"
                    updated = (query.get("updated") or [""])[0] == "1"
                    renamed = (query.get("renamed") or [""])[0] == "1"
                    self._send(_detail_body(tid, rid, user, created=created, updated=updated, renamed=renamed))
                except ValueError as e:
                    self._send(_error_page(str(e), user=user), status=404)
                return
            if len(parts) == 5 and parts[2] == "r" and parts[4] == "edit":
                try:
                    rid = int(parts[3])
                except Exception:
                    self._send(_error_page("记录不存在", user=user), status=404)
                    return
                try:
                    self._send(_form_body(tid, user, rid=rid))
                except ValueError as e:
                    self._send(_error_page(str(e), user=user), status=404)
                return
            if len(parts) == 7 and parts[2] == "r" and parts[4] == "att" and parts[6] == "rename":
                try:
                    rid = int(parts[3])
                    self._send(_rename_attachment_body(tid, rid, parts[5], user))
                except ValueError as e:
                    self._send(_error_page(str(e), user=user), status=404)
                return
        self._send(_error_page("页面不存在", user=user), status=404)

    def _read_post(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        if length < 0:
            length = 0
        if length > MAX_POST_BYTES:
            raise ValueError("上传内容过大（单次最多约 %d MB）" % (MAX_POST_BYTES // (1024 * 1024)))
        ctype = self.headers.get("Content-Type") or ""
        raw = self.rfile.read(length) if length else b""
        if not ctype.lower().startswith("multipart/form-data"):
            return urllib.parse.parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True), {}
        env = {"REQUEST_METHOD": "POST", "CONTENT_TYPE": ctype, "CONTENT_LENGTH": str(len(raw))}
        try:
            fs = cgi.FieldStorage(fp=io.BytesIO(raw), headers=self.headers, environ=env, keep_blank_values=True)
        except Exception as e:
            raise ValueError("上传数据解析失败：%s" % str(e)[:80])
        form, files = {}, {}
        if getattr(fs, "list", None):
            for item in fs.list:
                name = item.name or ""
                if item.filename:
                    try:
                        data = item.file.read()
                    except Exception:
                        data = b""
                    files.setdefault(name, []).append({
                        "filename": item.filename, "data": data,
                        "content_type": getattr(item, "type", "") or ""})
                else:
                    v = item.value
                    if isinstance(v, bytes):
                        v = v.decode("utf-8", "replace")
                    form.setdefault(name, []).append("" if v is None else str(v))
        return form, files

    def _handle_post(self):
        path, query = self._parse_url()
        parts = [p for p in path.split("/") if p]
        if path.startswith("/api/fill/"):
            import fill_server
            fill_server.handle_post(self, path, query)
            return
        if db.get_fill_sync_enabled() and not db.get_lan_enabled():
            self._send(_lan_fill_only_page(), status=403)
            return
        if path == "/login":
            srv = self.server.lan
            form, _files = self._read_post()
            username = (form.get("username") or [""])[0].strip()
            password = (form.get("password") or [""])[0]
            ip = self.client_address[0] if getattr(self, "client_address", None) else ""
            if srv.login_blocked(ip, username):
                self._send(_login_page("登录失败次数过多，请 5 分钟后再试。"), status=429)
                return
            user = db.authenticate_lan_user(username, password)
            if user is None:
                srv.record_login_failure(ip, username)
                self._send(_login_page("用户名或密码不正确，或该账号已被停用。"), status=401)
                return
            srv.clear_login_failures(ip, username)
            token = srv.create_session(user["id"])
            self._redirect("/", [("Set-Cookie", "lan_auth=%s; Path=/; HttpOnly; SameSite=Lax" % token)])
            return
        user = self._require_user()
        if user is None:
            return
        if len(parts) == 3 and parts[0] == "t" and parts[2] == "new":
            try:
                tid = int(parts[1])
                tpl = db.get_template(tid)
            except Exception:
                self._send(_error_page("表单不存在", user=user), status=404)
                return
            form, files = self._read_post()
            data = _record_data_from_form(tpl, form)
            created = []
            try:
                created = _apply_uploads(tpl, data, files)
                rec = db.create_record(tid, data, owner_id=user["id"], owner_name=user.get("username") or "")
            except ValueError as e:
                if created:
                    try:
                        db.delete_attachments_if_unreferenced(created)
                    except Exception:
                        pass
                self._send(_form_body(tid, user, values=_form_values_for_retry(tpl, data), error=str(e)), status=400)
                return
            self._notify("record_created", tid, rec.get("id"))
            self._redirect("/t/%d/r/%d?created=1" % (tid, int(rec["id"])))
            return
        if len(parts) == 5 and parts[0] == "t" and parts[2] == "r" and parts[4] == "edit":
            try:
                tid = int(parts[1])
                rid = int(parts[3])
                tpl = db.get_template(tid)
                rec = db.get_record(rid)
            except Exception:
                self._send(_error_page("记录不存在", user=user), status=404)
                return
            if int(rec.get("template_id") or 0) != tid or rec.get("owner_user_id") != int(user.get("id") or 0) or rec.get("deleted_at"):
                self._send(_error_page("记录不存在或无权编辑", user=user), status=403)
                return
            form, files = self._read_post()
            existing_data = rec.get("data") or {}
            data = _record_data_from_form(tpl, form, existing_data=existing_data)
            created = []
            try:
                created = _apply_uploads(tpl, data, files)
                db.update_record(rid, data, operator="局域网用户「%s」" % (user.get("username") or ""))
            except ValueError as e:
                if created:
                    try:
                        db.delete_attachments_if_unreferenced(created)
                    except Exception:
                        pass
                self._send(_form_body(tid, user, values=_form_values_for_retry(tpl, data, existing_data),
                                      error=str(e), rid=rid), status=400)
                return
            self._notify("record_updated", tid, rid)
            self._redirect("/t/%d/r/%d?updated=1" % (tid, rid))
            return
        if len(parts) == 7 and parts[0] == "t" and parts[2] == "r" and parts[4] == "att" and parts[6] == "rename":
            try:
                tid = int(parts[1])
                rid = int(parts[3])
                uid = parts[5]
                rec = db.get_record(rid)
            except Exception:
                self._send(_error_page("记录不存在", user=user), status=404)
                return
            if int(rec.get("template_id") or 0) != tid or rec.get("owner_user_id") != int(user.get("id") or 0) or rec.get("deleted_at"):
                self._send(_error_page("记录不存在或无权访问", user=user), status=403)
                return
            if uid not in _record_attachment_uids(rec):
                self._send(_error_page("附件不存在或无权访问", user=user), status=404)
                return
            form, _files = self._read_post()
            new_name = (form.get("filename") or [""])[0]
            try:
                db.rename_attachment(uid, new_name)
            except ValueError as e:
                self._send(_rename_attachment_body(tid, rid, uid, user, value=new_name, error=str(e)), status=400)
                return
            self._notify("record_updated", tid, rid)
            self._redirect("/t/%d/r/%d?renamed=1" % (tid, rid))
            return
        if len(parts) == 5 and parts[0] == "t" and parts[2] == "r" and parts[4] == "delete":
            try:
                tid = int(parts[1])
                rid = int(parts[3])
                rec = db.get_record(rid)
            except Exception:
                self._send(_error_page("记录不存在", user=user), status=404)
                return
            if int(rec.get("template_id") or 0) != tid or rec.get("owner_user_id") != int(user.get("id") or 0):
                self._send(_error_page("记录不存在或无权删除", user=user), status=403)
                return
            try:
                db.lan_delete_record(rid, user["id"], user.get("username") or "")
            except ValueError as e:
                self._send(_error_page(str(e), user=user), status=400)
                return
            self._notify("record_delete_request", tid, rid)
            self._redirect("/t/%d?msg=delete_requested" % tid)
            return
        self._send(_error_page("页面不存在", user=user), status=404)

    def _notify(self, kind, *args):
        srv = getattr(self.server, "lan", None)
        if srv is not None and srv.on_event is not None:
            try:
                srv.on_event(kind, *args)
            except Exception:
                pass


class LanServer:
    """局域网 HTTP 服务管理器。"""

    def __init__(self, host="0.0.0.0", port=8765, code="", on_event=None):
        self.host = host
        self.port = int(port) if int(port) > 0 else 0
        self.requested_port = int(port)
        self.code = str(code or "").strip()
        self.on_event = on_event
        self.sessions = {}
        self._lock = threading.Lock()
        self.login_failures = {}
        self._login_lock = threading.Lock()
        self.httpd = None
        self.thread = None
        self.running = False
        self.error = ""

    def _login_keys(self, ip, username):
        return [("ip", str(ip or "")), ("user", str(ip or ""), str(username or "").strip().lower())]

    def login_blocked(self, ip, username):
        now = time.time()
        with self._login_lock:
            for key in self._login_keys(ip, username):
                arr = [t for t in self.login_failures.get(key, []) if now - t < LOGIN_WINDOW]
                if arr:
                    self.login_failures[key] = arr
                else:
                    self.login_failures.pop(key, None)
                if len(arr) >= LOGIN_MAX_FAILS:
                    return True
        return False

    def record_login_failure(self, ip, username):
        now = time.time()
        with self._login_lock:
            for key in self._login_keys(ip, username):
                arr = [t for t in self.login_failures.get(key, []) if now - t < LOGIN_WINDOW]
                arr.append(now)
                self.login_failures[key] = arr

    def clear_login_failures(self, ip, username):
        with self._login_lock:
            for key in self._login_keys(ip, username):
                self.login_failures.pop(key, None)

    def create_session(self, uid):
        token = secrets.token_hex(24)
        with self._lock:
            self.sessions[token] = int(uid)
        return token

    def drop_session(self, token):
        with self._lock:
            self.sessions.pop(token, None)

    def get_session_user(self, token):
        if not token:
            return None
        with self._lock:
            uid = self.sessions.get(token)
        if not uid:
            return None
        try:
            u = db.get_lan_user(uid)
        except Exception:
            self.drop_session(token)
            return None
        if not int(u.get("enabled") or 0):
            self.drop_session(token)
            return None
        return u

    def start(self):
        if self.running:
            return self
        ports = [0] if self.requested_port == 0 else list(range(self.requested_port, self.requested_port + 10))
        httpd = None
        last_err = None
        for p in ports:
            try:
                httpd = _ThreadingServer((self.host, p), _Handler)
                break
            except OSError as e:
                last_err = e
                continue
        if httpd is None:
            self.error = "端口 %s–%s 无法监听：%s" % (ports[0], ports[-1], last_err)
            raise OSError(self.error)
        self.httpd = httpd
        self.httpd.lan = self
        self.port = int(httpd.server_address[1])
        self.thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.25},
                                       daemon=True, name="inspection-lan")
        self.thread.start()
        self.running = True
        self.error = ""
        return self

    def stop(self):
        self.running = False
        httpd = self.httpd
        self.httpd = None
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass
        self.thread = None
        with self._lock:
            self.sessions.clear()
        with self._login_lock:
            self.login_failures.clear()

    def urls(self):
        return get_lan_urls(self.port)
