# -*- coding: utf-8 -*-
"""构建检查记录管理 UOS / Linux 离线包（纯 Python + 系统 Python 运行，无需 PyInstaller，可在 Windows / Linux 运行）。"""
import hashlib
import os
import re
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
UOS = os.path.join(ROOT, "uos")
DIST = os.path.join(ROOT, "dist")
PKG_NAME = "检查记录管理-UOS兼容版"


def read_version():
    try:
        with open(os.path.join(HERE, "db.py"), "r", encoding="utf-8") as fh:
            m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', fh.read(), re.M)
            if m:
                return m.group(1)
    except Exception:
        pass
    return "0.0.0"


def _add(zf, arcname, data, mode=0o644):
    if isinstance(data, str):
        data = data.encode("utf-8")
    zi = zipfile.ZipInfo(arcname, date_time=time.localtime()[:6])
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = (mode & 0xFFFF) << 16
    zf.writestr(zi, data)


def _add_file(zf, src, arcname, mode=0o644):
    with open(src, "rb") as fh:
        _add(zf, arcname, fh.read(), mode)


def _walk(zf, src_dir, arc_prefix, skip_dirs=(), skip_exts=(), mode_map=None):
    mode_map = mode_map or {}
    for dp, dn, fn in os.walk(src_dir):
        dn[:] = sorted([d for d in dn if d not in skip_dirs and d != "__pycache__"])
        for name in sorted(fn):
            if name.endswith(skip_exts):
                continue
            full = os.path.join(dp, name)
            rel = os.path.relpath(full, src_dir).replace(os.sep, "/")
            arc = arc_prefix + "/" + rel
            mode = mode_map.get(os.path.splitext(name)[1].lower(), 0o644)
            _add_file(zf, full, arc, mode)


def main():
    version = read_version()
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, "%s-v%s.zip" % (PKG_NAME, version))
    prefix = PKG_NAME + "/"

    # 校验源文件存在
    for req in ("start_uos.sh", "install_uos.sh", "diagnose_uos.sh", "check_env.py",
                "使用说明.txt", "版权与开源声明.txt"):
        p = os.path.join(UOS, req)
        if not os.path.isfile(p):
            raise SystemExit("缺少 UOS 文件：%s" % p)
    for req in (os.path.join("vendor", "openpyxl", "__init__.py"),
                os.path.join("vendor", "et_xmlfile", "__init__.py")):
        if not os.path.isfile(os.path.join(UOS, req)):
            raise SystemExit("缺少 vendor 依赖：%s" % req)

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        # 启动 / 安装 / 诊断脚本（保留可执行位）
        for sh in ("start_uos.sh", "install_uos.sh", "diagnose_uos.sh"):
            _add_file(zf, os.path.join(UOS, sh), prefix + sh, 0o755)
        _add_file(zf, os.path.join(UOS, "check_env.py"), prefix + "check_env.py", 0o755)
        for doc in ("使用说明.txt", "版权与开源声明.txt"):
            with open(os.path.join(UOS, doc), "r", encoding="utf-8") as fh:
                txt = fh.read().replace("__VERSION__", version)
            _add(zf, prefix + doc, txt)
        _add(zf, prefix + "VERSION.txt",
             "检查记录管理 · UOS / 龙芯兼容版\n版本：v%s\n构建时间：%s\n" % (version, time.strftime("%Y-%m-%d %H:%M:%S")))
        # 图标
        _add_file(zf, os.path.join(HERE, "app.png"), prefix + "assets/icon.png")
        # 许可证
        for name in ("openpyxl-MIT.txt", "et_xmlfile-MIT.txt"):
            p = os.path.join(UOS, "licenses", name)
            if os.path.isfile(p):
                _add_file(zf, p, prefix + "licenses/" + name)
        # vendor 纯 Python 依赖
        _walk(zf, os.path.join(UOS, "vendor"), prefix + "vendor", skip_exts=(".pyc", ".pyo"),
              mode_map={".txt": 0o644})
        # 主程序源码（含 fill_web、segno、app.ico / app.png）
        _walk(zf, HERE, prefix + "src", skip_dirs=("_build", "ucrt_x64", "__pycache__"),
              skip_exts=(".pyc", ".pyo", ".spec"), mode_map={".sh": 0o755})

    data = open(out, "rb").read()
    sha = hashlib.sha256(data).hexdigest().upper()
    chk = os.path.join(DIST, "v%s-uos-checksums.txt" % version)
    with open(chk, "w", encoding="utf-8") as fh:
        fh.write("%s  %s\n" % (sha, os.path.basename(out)))
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
    print("BUILT_UOS %s  %.2f MB  entries=%d" % (out, len(data) / 1048576.0, len(names)))
    print("SHA256", sha)
    for must in (prefix + "start_uos.sh", prefix + "src/main.py", prefix + "src/fill_web/index.html",
                 prefix + "vendor/openpyxl/__init__.py", prefix + "assets/icon.png", prefix + "VERSION.txt"):
        if must not in names:
            raise SystemExit("打包校验失败，缺少：%s" % must)
    return 0


if __name__ == "__main__":
    sys.exit(main())
