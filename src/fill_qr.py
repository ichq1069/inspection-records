# -*- coding: utf-8 -*-
"""配对二维码：内容 xf-fill://pair?u=<主程序地址>&c=<6 位配对码>；纯 Python 生成（内置 segno），不依赖运行环境额外装包。"""
import base64
import io
import urllib.parse


def pair_uri(server_url, code):
    base = str(server_url or "").strip().rstrip("/")
    code = str(code or "").strip()
    return "xf-fill://pair?u=%s&c=%s" % (urllib.parse.quote(base, safe=""), urllib.parse.quote(code, safe=""))


def png_bytes(text, scale=7, border=2, error="m"):
    import segno
    qr = segno.make(str(text), error=error)
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=scale, border=border)
    return buf.getvalue()


def png_base64(text, scale=7, border=2, error="m"):
    return base64.b64encode(png_bytes(text, scale=scale, border=border, error=error)).decode("ascii")
