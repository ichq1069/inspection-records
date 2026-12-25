# -*- coding: utf-8 -*-
"""构建单文件 exe（兼容 Windows 7 SP1 x64 及以上）：请用 Python 3.8 运行  python src/build.py"""
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist")
WORK = os.path.join(HERE, "_build")
NAME = "检查记录管理"


def read_version():
    """从 db.py 读取 APP_VERSION，作为打包与 README 的唯一版本号来源。"""
    try:
        with open(os.path.join(HERE, "db.py"), "r", encoding="utf-8") as fh:
            m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', fh.read(), re.M)
        if m:
            return m.group(1)
    except Exception:
        pass
    return "0.0.0"


def sync_readme_version(ver):
    path = os.path.join(ROOT, "README.md")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
        new = re.sub(r"^# 检查记录管理（本地版 v[^·]+· 兼容 Windows 7）",
                     "# 检查记录管理（本地版 v%s · 兼容 Windows 7）" % ver, text, count=1, flags=re.M)
        if new != text:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
    except Exception:
        pass


def main():
    # 非 UTF-8 控制台（如 CI 的 cp1252）打印中文路径会抛 UnicodeEncodeError，统一改用 UTF-8 输出
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if sys.version_info[:2] != (3, 8):
        raise SystemExit("请使用 Python 3.8 运行本脚本以生成兼容 Windows 7 的 exe（当前 %s）" % sys.version.split()[0])
    version = read_version()
    sync_readme_version(version)
    args = [
        os.path.join(HERE, "main.py"),
        "--name", NAME,
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--noupx",
        "--icon", os.path.join(HERE, "app.ico"),
        "--distpath", DIST,
        "--workpath", os.path.join(WORK, "work"),
        "--specpath", WORK,
        "--paths", HERE,
        "--add-data", os.path.join(HERE, "app.ico") + os.pathsep + ".",
        "--add-data", os.path.join(HERE, "fill_web") + os.pathsep + "fill_web",
        "--hidden-import", "tray_hotkeys",
        "--hidden-import", "guest_entry",
        "--hidden-import", "reminder_dialog",
        "--hidden-import", "page_units",
        "--hidden-import", "page_pending",
        "--hidden-import", "page_stats",
        "--hidden-import", "page_logs",
        "--hidden-import", "quick_access",
        "--hidden-import", "quick_hub",
        "--hidden-import", "json_template",
        "--hidden-import", "json_import",
        "--hidden-import", "lan_server",
        "--hidden-import", "fill_store",
        "--hidden-import", "fill_server",
        "--hidden-import", "page_fill",
        "--hidden-import", "fill_qr",
        "--hidden-import", "segno",
        "--collect-submodules", "segno",
        "--hidden-import", "lan_users_dialog",
        "--hidden-import", "lock_dialog",
        "--hidden-import", "page_archive",
        "--hidden-import", "page_delete_requests",
        "--hidden-import", "attachments_ui",
        "--hidden-import", "windnd",
        "--hidden-import", "unit_field",
        "--hidden-import", "field_types",
        "--hidden-import", "applog",
        "--hidden-import", "selftest",
    ]
    # 附带 Win7 专用 UCRT 运行库（微软 KB2999226 x64），未安装该补丁的 Win7 也能启动
    ucrt_dir = os.path.join(HERE, "ucrt_x64")
    if os.path.isdir(ucrt_dir):
        import glob
        for dll in sorted(glob.glob(os.path.join(ucrt_dir, "*.dll"))):
            args += ["--add-binary", dll + os.pathsep + "."]
    import PyInstaller.__main__ as pm
    t0 = time.time()
    pm.run(args)
    src = os.path.join(DIST, NAME + ".exe")
    if not os.path.exists(src):
        raise SystemExit("build failed: exe not found")
    dst = os.path.join(ROOT, NAME + ".exe")
    final = dst
    try:
        shutil.copy2(src, dst)
    except PermissionError:
        alt = os.path.join(ROOT, "%s_v%s.exe" % (NAME, version))
        shutil.copy2(src, alt)
        final = alt
        print("NOTE: %s 正在运行，未能覆盖；已另存为 %s（关闭旧版后可改名替换）" % (dst, alt))
    print("BUILT %s  v%s  %.1f MB  in %.0fs" % (final, version, os.path.getsize(final) / 1048576.0, time.time() - t0))


if __name__ == "__main__":
    main()
