# -*- coding: utf-8 -*-
"""检查记录管理 · UOS / Linux 环境检查（不使用 stdin heredoc，避免麒麟 KySec 拦截）。"""
import os
import platform
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.isdir(os.path.join(HERE, "src")) and os.path.isdir(os.path.join(HERE, "vendor")):
    ROOT = HERE
else:
    ROOT = os.path.dirname(HERE)
VENDOR = os.path.join(ROOT, "vendor")
SRC = os.path.join(ROOT, "src")
if os.path.isdir(VENDOR) and VENDOR not in sys.path:
    sys.path.insert(0, VENDOR)
if os.path.isdir(SRC) and SRC not in sys.path:
    sys.path.insert(0, SRC)


def main():
    ok = True
    print("python:", sys.version.replace("\n", " "))
    print("platform:", platform.platform(), platform.machine())
    print("display:", os.environ.get("XDG_CURRENT_DESKTOP", ""), os.environ.get("DISPLAY", ""),
          os.environ.get("WAYLAND_DISPLAY", ""))
    try:
        import tkinter
        print("[OK] tkinter", tkinter.TkVersion)
    except Exception as e:
        ok = False
        print("[缺少] tkinter（请安装 python3-tk）：%r" % (e,))
    try:
        print("[OK] sqlite3", sqlite3.sqlite_version)
    except Exception as e:
        ok = False
        print("[缺少] sqlite3：%r" % (e,))
    try:
        import PIL
        print("[OK] Pillow", getattr(PIL, "__version__", "?"), PIL.__file__)
    except Exception as e:
        ok = False
        print("[缺少] Pillow（请安装 python3-pil）：%r" % (e,))
    try:
        from PIL import ImageTk  # noqa: F401
        print("[OK] PIL.ImageTk（图片缩略图 / 预览可用）")
    except Exception as e:
        print("[提示] PIL.ImageTk 不可用（可选，安装 python3-pil.imagetk 后图片缩略图更完整）：%r" % (e,))
    try:
        import openpyxl
        print("[OK] 内置 openpyxl", getattr(openpyxl, "__version__", "?"), openpyxl.__file__)
    except Exception as e:
        ok = False
        print("[缺少] 内置 openpyxl（vendor/openpyxl）：%r" % (e,))
    try:
        import et_xmlfile  # noqa: F401
        print("[OK] 内置 et_xmlfile", getattr(et_xmlfile, "__version__", "?"))
    except Exception as e:
        ok = False
        print("[缺少] 内置 et_xmlfile（vendor/et_xmlfile）：%r" % (e,))
    try:
        import segno  # noqa: F401
        print("[OK] 内置 segno（二维码）")
    except Exception as e:
        ok = False
        print("[缺少] 内置 segno（src/segno）：%r" % (e,))
    # WebKit / PyGObject 仅作诊断参考：检查记录管理主程序不依赖它们
    try:
        import gi
        print("[信息] PyGObject 可用")
        for wk, soup in (("4.0", "2.4"), ("4.1", "3.0")):
            try:
                gi.require_version("Gtk", "3.0")
                gi.require_version("WebKit2", wk)
                gi.require_version("Soup", soup)
                from gi.repository import Gtk, WebKit2, Soup  # noqa: F401
                print("[信息] GTK3 + WebKit2GTK %s + Soup %s 可用（本程序不需要）" % (wk, soup))
                break
            except Exception as e:
                print("[信息] WebKit2GTK %s 不可用（本程序不需要）：%s" % (wk, e))
    except Exception as e:
        print("[信息] PyGObject 不可用（本程序不需要）：%r" % (e,))
    # 写权限测试（优先程序目录 data，其次用户数据目录）
    probe = os.path.join(ROOT, "data")
    try:
        os.makedirs(probe, exist_ok=True)
        fp = os.path.join(probe, ".write_test_%d" % os.getpid())
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(fp)
        print("[OK] 数据目录可写：", probe)
    except Exception as e:
        fb = os.path.join(os.path.expanduser("~"), ".local", "share", "InspectionRecords", "data")
        try:
            os.makedirs(fb, exist_ok=True)
            print("[提示] 程序目录不可写，将使用用户数据目录：%s（%r）" % (fb, e))
        except Exception as e2:
            ok = False
            print("[缺少] 数据目录不可写：%r / %r" % (e, e2))
    print("RESULT:", "OK" if ok else "MISSING")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
