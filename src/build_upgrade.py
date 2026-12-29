# -*- coding: utf-8 -*-
"""构建离线升级包（Windows / UOS）。升级包为完整累计包：包含完整新版程序文件，保留 data 数据目录。"""
import hashlib
import json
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
WIN_EXE = os.path.join(ROOT, "检查记录管理.exe")


def read_version():
    with open(os.path.join(HERE, "db.py"), "r", encoding="utf-8") as fh:
        m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', fh.read(), re.M)
    return m.group(1) if m else "0.0.0"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read_file(path):
    with open(path, "rb") as fh:
        return fh.read()


def _walk_collect(base_dir, arc_prefix, skip_dirs=(), skip_exts=()):
    out = []
    for dp, dn, fn in os.walk(base_dir):
        dn[:] = sorted([d for d in dn if d not in skip_dirs and d != "__pycache__"])
        for name in sorted(fn):
            if name.endswith(skip_exts):
                continue
            full = os.path.join(dp, name)
            rel = os.path.relpath(full, base_dir).replace(os.sep, "/")
            out.append((arc_prefix + "/" + rel, _read_file(full), 0o755 if name.endswith(".sh") else 0o644))
    return out


def _uos_payload(version):
    items = []
    for sh in ("start_uos.sh", "install_uos.sh", "diagnose_uos.sh"):
        items.append((sh, _read_file(os.path.join(UOS, sh)), 0o755))
    items.append(("check_env.py", _read_file(os.path.join(UOS, "check_env.py")), 0o755))
    for doc in ("使用说明.txt", "版权与开源声明.txt"):
        txt = _read_file(os.path.join(UOS, doc)).decode("utf-8").replace("__VERSION__", version).encode("utf-8")
        items.append((doc, txt, 0o644))
    items.append(("VERSION.txt", ("检查记录管理 · UOS / 龙芯兼容版\n版本：v%s\n构建时间：%s\n" % (
        version, time.strftime("%Y-%m-%d %H:%M:%S"))).encode("utf-8"), 0o644))
    items.append(("assets/icon.png", _read_file(os.path.join(HERE, "app.png")), 0o644))
    for name in ("openpyxl-MIT.txt", "et_xmlfile-MIT.txt"):
        p = os.path.join(UOS, "licenses", name)
        if os.path.isfile(p):
            items.append(("licenses/" + name, _read_file(p), 0o644))
    items.extend(_walk_collect(os.path.join(UOS, "vendor"), "vendor", skip_exts=(".pyc", ".pyo")))
    items.extend(_walk_collect(HERE, "src", skip_dirs=("_build", "ucrt_x64", "__pycache__"),
                               skip_exts=(".pyc", ".pyo", ".spec")))
    return items


def _write_package(out_path, platform, version, payload_items):
    files_meta = []
    for rel, data, _mode in payload_items:
        files_meta.append({"path": rel, "size": len(data), "sha256": _sha(data)})
    manifest = {
        "kind": "inspection-records-upgrade",
        "schema": 1,
        "app": "inspection-records",
        "version": version,
        "platform": platform,
        "min_version": "",
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "notes": "离线升级包 v%s：包含完整新版程序（保留本机 data 数据目录）。升级包为完整累计包，可直接从任意旧版本升级，无需逐级升级。升级前程序会自动备份数据库。" % version,
        "files": files_meta,
    }
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zi = zipfile.ZipInfo("upgrade.json", date_time=time.localtime()[:6])
        zi.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(zi, json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
        for rel, data, mode in payload_items:
            arc = "payload/" + rel
            zi = zipfile.ZipInfo(arc, date_time=time.localtime()[:6])
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (mode & 0xFFFF) << 16
            zf.writestr(zi, data)
    data = _read_file(out_path)
    return out_path, len(data), _sha(data), len(files_meta)


def main():
    version = read_version()
    os.makedirs(DIST, exist_ok=True)
    results = []
    want_win = "--uos-only" not in sys.argv
    want_uos = "--win-only" not in sys.argv
    if want_win:
        if not os.path.isfile(WIN_EXE):
            if "--win-only" in sys.argv or "--uos-only" not in sys.argv:
                print("NOTE: 未找到 %s，跳过 Windows 升级包（先运行 src/build.py 构建 exe）" % WIN_EXE)
        else:
            out = os.path.join(DIST, "检查记录管理_离线升级包_v%s_win.zip" % version)
            exe_data = _read_file(WIN_EXE)
            payload = [("检查记录管理.exe", exe_data, 0o644)]
            results.append(("win",) + _write_package(out, "win", version, payload))
    if want_uos:
        out = os.path.join(DIST, "检查记录管理_离线升级包_v%s_uos.zip" % version)
        payload = _uos_payload(version)
        results.append(("uos",) + _write_package(out, "uos", version, payload))
    chk = os.path.join(DIST, "v%s-upgrade-checksums.txt" % version)
    with open(chk, "w", encoding="utf-8") as fh:
        for plat, path, size, sha, n in results:
            print("BUILT_UPGRADE %s  %.2f MB  files=%d  %s" % (path, size / 1048576.0, n, sha))
            fh.write("%s  %s\n" % (sha, os.path.basename(path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
