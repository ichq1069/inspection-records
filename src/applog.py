# -*- coding: utf-8 -*-
"""轻量错误日志：写入 data/app.log，超过 2MB 自动轮换为 app.log.1。"""
import os
import traceback
from datetime import datetime


def log_error(context, exc=None):
    try:
        import db
        path = os.path.join(db.DATA_DIR, "app.log")
        try:
            if os.path.exists(path) and os.path.getsize(path) > 2 * 1024 * 1024:
                os.replace(path, path + ".1")
        except Exception:
            pass
        if exc is None:
            detail = ""
        elif isinstance(exc, BaseException):
            detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        else:
            detail = str(exc)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("[%s] %s\n%s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), context, detail))
    except Exception:
        pass
