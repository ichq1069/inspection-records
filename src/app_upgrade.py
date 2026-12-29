# -*- coding: utf-8 -*-
"""本地离线升级：校验升级包、备份数据库、替换程序文件并自动重启。

升级包为 zip，结构：
    upgrade.json
    payload/<文件...>
upgrade.json 字段：
    kind = "inspection-records-upgrade", schema = 1, app = "inspection-records"
    version（目标版本）, platform（"win" / "uos" / "all"）, min_version（可选，空=任意旧版本可直接升级）
    notes（说明）, files = [{path, size, sha256}, ...]
"""
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import zipfile

import db
import tkutil as T

KIND = "inspection-records-upgrade"
APP_ID = "inspection-records"
SCHEMA = 1
MIN_TARGET_VERSION = "0.0.0"


class UpgradeError(Exception):
    pass


def current_platform():
    if sys.platform.startswith("win"):
        return "win"
    if sys.platform.startswith("linux"):
        return "uos"
    return sys.platform or "other"


def platform_label(p):
    return {"win": "Windows", "uos": "UOS / Linux"}.get(str(p or ""), str(p or "未知"))


def version_tuple(v):
    parts = []
    for seg in str(v or "").strip().lstrip("vV").replace("-", ".").replace("_", ".").split("."):
        digits = ""
        for ch in seg:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _fmt_size(n):
    try:
        n = int(n)
    except Exception:
        n = 0
    if n >= 1048576:
        return "%.2f MB" % (n / 1048576.0)
    if n >= 1024:
        return "%.1f KB" % (n / 1024.0)
    return "%d B" % n


def _safe_rel(rel):
    r = str(rel or "").replace("\\", "/").strip()
    if not r:
        raise UpgradeError("升级包文件清单包含空路径")
    if r.startswith("/") or r.startswith("~") or ":" in r:
        raise UpgradeError("升级包包含非法路径：%s" % r[:80])
    parts = []
    for p in r.split("/"):
        if p in ("", "."):
            continue
        if p == "..":
            raise UpgradeError("升级包包含非法路径（..）：%s" % r[:80])
        parts.append(p)
    if not parts:
        raise UpgradeError("升级包包含非法路径：%s" % r[:80])
    return "/".join(parts)


def inspect_package(package_path, current_version=None, platform_name=None):
    """校验升级包并返回描述信息；不修改本机文件。"""
    if not package_path or not os.path.isfile(package_path):
        raise UpgradeError("找不到升级包文件")
    if not zipfile.is_zipfile(package_path):
        raise UpgradeError("所选文件不是有效的升级包（.zip）")
    cur = str(current_version or db.APP_VERSION)
    plat = str(platform_name or current_platform()).lower()
    try:
        zf = zipfile.ZipFile(package_path)
    except Exception as e:
        raise UpgradeError("无法打开升级包：%s" % str(e)[:100])
    with zf:
        names = set(zf.namelist())
        if "upgrade.json" not in names:
            raise UpgradeError("升级包缺少 upgrade.json，不是检查记录管理离线升级包")
        try:
            manifest = json.loads(zf.read("upgrade.json").decode("utf-8-sig"))
        except Exception as e:
            raise UpgradeError("升级包清单读取失败：%s" % str(e)[:100])
        if not isinstance(manifest, dict):
            raise UpgradeError("升级包清单格式不正确")
        if manifest.get("kind") != KIND or str(manifest.get("app") or "") != APP_ID:
            raise UpgradeError("该文件不是检查记录管理的离线升级包")
        try:
            schema = int(manifest.get("schema") or 0)
        except Exception:
            schema = 0
        if schema != SCHEMA:
            raise UpgradeError("升级包格式版本不支持（schema=%s，当前程序支持 %d）" % (schema, SCHEMA))
        pkg_plat = str(manifest.get("platform") or "").strip().lower()
        if pkg_plat not in ("win", "uos", "all"):
            raise UpgradeError("升级包平台信息缺失或无效")
        if pkg_plat != "all" and pkg_plat != plat:
            raise UpgradeError("升级包平台不匹配：当前系统为 %s，此包适用于 %s。请在对应系统的电脑上使用正确升级包。" % (
                platform_label(plat), platform_label(pkg_plat)))
        new_ver = str(manifest.get("version") or "").strip()
        if not new_ver:
            raise UpgradeError("升级包缺少版本号")
        if version_tuple(new_ver) <= version_tuple(cur):
            if version_tuple(new_ver) == version_tuple(cur):
                raise UpgradeError("当前已经是 v%s，无需重复升级。" % cur)
            raise UpgradeError("该升级包版本 v%s 低于当前版本 v%s，不支持降级。" % (new_ver, cur))
        min_ver = str(manifest.get("min_version") or "").strip()
        if min_ver and version_tuple(cur) < version_tuple(min_ver):
            raise UpgradeError("该升级包要求当前版本不低于 v%s（当前 v%s），请先升级到 v%s 或更高版本后再使用本包。" % (
                min_ver, cur, min_ver))
        raw_files = manifest.get("files")
        if not isinstance(raw_files, list) or not raw_files:
            raise UpgradeError("升级包文件清单为空")
        files = []
        seen = set()
        total = 0
        for item in raw_files:
            if not isinstance(item, dict):
                raise UpgradeError("升级包文件清单格式不正确")
            rel = _safe_rel(item.get("path"))
            if rel in seen:
                raise UpgradeError("升级包文件清单存在重复路径：%s" % rel)
            seen.add(rel)
            arc = "payload/" + rel
            if arc not in names:
                raise UpgradeError("升级包缺少文件：%s" % rel)
            exp_sha = str(item.get("sha256") or "").strip().lower()
            exp_size = item.get("size")
            h = hashlib.sha256()
            size = 0
            try:
                with zf.open(arc) as fh:
                    while True:
                        chunk = fh.read(1024 * 128)
                        if not chunk:
                            break
                        h.update(chunk)
                        size += len(chunk)
            except Exception as e:
                raise UpgradeError("读取升级包文件失败（%s）：%s" % (rel, str(e)[:80]))
            if exp_size not in (None, "") and int(exp_size) != size:
                raise UpgradeError("升级包文件大小不符：%s" % rel)
            if exp_sha and h.hexdigest() != exp_sha:
                raise UpgradeError("升级包文件校验失败（可能下载不完整或已损坏）：%s" % rel)
            files.append({"path": rel, "size": size, "sha256": h.hexdigest()})
            total += size
    out = dict(manifest)
    out["version"] = new_ver
    out["platform"] = pkg_plat
    out["min_version"] = str(manifest.get("min_version") or "").strip()
    out["notes"] = str(manifest.get("notes") or "").strip()
    out["files"] = files
    out["total_size"] = total
    out["package_path"] = os.path.abspath(package_path)
    out["package_size"] = os.path.getsize(package_path)
    return out


def _make_work_dir(new_version, data_dir=None):
    base = os.path.join(data_dir or db.DATA_DIR, "upgrades")
    os.makedirs(base, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    work = os.path.join(base, "v%s_%s" % (new_version, stamp))
    os.makedirs(work, exist_ok=True)
    return work


def _backup_db(work_dir, old_version):
    dest = os.path.join(work_dir, "backup_db_v%s.db" % old_version)
    try:
        db.backup_database_file(dest)
        return dest
    except Exception:
        return ""


def _extract_one(zf, rel, target, expected_sha=""):
    arc = "payload/" + rel
    h = hashlib.sha256()
    data_chunks = []
    with zf.open(arc) as fh:
        while True:
            chunk = fh.read(1024 * 128)
            if not chunk:
                break
            h.update(chunk)
            data_chunks.append(chunk)
    if expected_sha and h.hexdigest() != str(expected_sha).lower():
        raise UpgradeError("升级包文件校验失败：%s" % rel)
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = target + ".upgrade_tmp"
    with open(tmp, "wb") as out:
        for chunk in data_chunks:
            out.write(chunk)
    os.replace(tmp, target)
    return target


def apply_uos_package(package_path, manifest, app_root=None, data_dir=None, work_dir=None):
    """UOS / Linux：把升级包 payload 文件覆盖到程序目录（先备份数据库与旧文件，失败自动回滚）。"""
    app_root = os.path.abspath(app_root or os.path.dirname(os.path.dirname(os.path.abspath(db.__file__))))
    work = work_dir or _make_work_dir(manifest["version"], data_dir=data_dir)
    os.makedirs(work, exist_ok=True)
    backup_db = _backup_db(work, db.APP_VERSION) if data_dir is None else ""
    stage = os.path.join(work, "payload")
    touched = []
    try:
        with zipfile.ZipFile(package_path) as zf:
            for item in manifest["files"]:
                rel = _safe_rel(item["path"])
                dest = os.path.abspath(os.path.join(app_root, rel.replace("/", os.sep)))
                if not (dest == app_root or dest.startswith(app_root + os.sep)):
                    raise UpgradeError("升级包路径越界：%s" % rel)
                _extract_one(zf, rel, os.path.join(stage, rel.replace("/", os.sep)), item.get("sha256") or "")
        backup_dir = os.path.join(work, "files_backup")
        for item in manifest["files"]:
            rel = _safe_rel(item["path"])
            dest = os.path.join(app_root, rel.replace("/", os.sep))
            bk = os.path.join(backup_dir, rel.replace("/", os.sep))
            existed = os.path.isfile(dest)
            if existed:
                os.makedirs(os.path.dirname(bk), exist_ok=True)
                shutil.copy2(dest, bk)
            touched.append((dest, bk if existed else "", existed))
        for item in manifest["files"]:
            rel = _safe_rel(item["path"])
            src = os.path.join(stage, rel.replace("/", os.sep))
            dest = os.path.join(app_root, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            tmp = dest + ".upgrade_tmp"
            shutil.copy2(src, tmp)
            os.replace(tmp, dest)
            try:
                if rel.endswith(".sh") or rel.endswith("check_env.py"):
                    os.chmod(dest, 0o755)
                else:
                    os.chmod(dest, 0o644)
            except Exception:
                pass
    except Exception as e:
        # 回滚已备份/已替换文件
        for dest, bk, existed in reversed(touched):
            try:
                if existed and bk and os.path.isfile(bk):
                    tmp = dest + ".restore_tmp"
                    shutil.copy2(bk, tmp)
                    os.replace(tmp, dest)
                elif not existed and os.path.isfile(dest):
                    os.remove(dest)
            except Exception:
                pass
        raise UpgradeError("升级文件写入失败，已回滚原文件：%s" % str(e)[:140])
    info = {"mode": "uos", "from": db.APP_VERSION, "to": manifest["version"], "app_root": app_root,
            "work_dir": work, "backup_db": backup_db,
            "restart_script": os.path.join(app_root, "start_uos.sh") if os.path.isfile(os.path.join(app_root, "start_uos.sh")) else "",
            "files": len(manifest["files"])}
    try:
        db.set_meta("last_upgrade_info", json.dumps({"from": db.APP_VERSION, "to": manifest["version"],
                                                     "at": db.now_str(), "mode": "uos"}, ensure_ascii=False))
    except Exception:
        pass
    return info


def schedule_uos_restart(app_root, start_script):
    """延迟 1.2 秒后在新会话中启动 start_uos.sh（等待当前进程退出释放单实例锁）。"""
    cmd = "sleep 1.2; cd %s && exec bash %s" % (shlex.quote(app_root), shlex.quote(start_script))
    try:
        return subprocess.Popen(["bash", "-c", cmd], cwd=app_root, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True, close_fds=True)
    except Exception as e:
        raise UpgradeError("无法启动新版程序：%s" % str(e)[:120])


def prepare_windows_update(package_path, manifest, target_exe=None, updater_source=None, work_dir=None,
                           wait_pid=None, restart=True, data_dir=None):
    """Windows：校验并准备升级文件与更新计划（不退出当前进程、不替换正在运行的程序）。"""
    target_exe = os.path.abspath(target_exe or sys.executable)
    updater_source = os.path.abspath(updater_source or sys.executable)
    if not os.path.isfile(target_exe):
        raise UpgradeError("找不到当前程序文件：%s" % target_exe)
    if not os.path.isfile(updater_source):
        raise UpgradeError("找不到升级辅助程序文件：%s" % updater_source)
    exes = [f for f in manifest.get("files") or [] if str(f["path"]).lower().endswith(".exe")]
    if len(exes) != 1:
        raise UpgradeError("Windows 升级包应包含且仅包含一个 exe 程序")
    exe_item = exes[0]
    work = work_dir or _make_work_dir(manifest["version"], data_dir=data_dir)
    os.makedirs(work, exist_ok=True)
    backup_db = _backup_db(work, db.APP_VERSION) if data_dir is None else ""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    new_exe = os.path.join(work, "new_app_v%s_%s.exe" % (manifest["version"], stamp))
    with zipfile.ZipFile(package_path) as zf:
        _extract_one(zf, exe_item["path"], new_exe, exe_item.get("sha256") or "")
    updater_exe = os.path.join(work, "updater_v%s_%s.exe" % (db.APP_VERSION, stamp))
    shutil.copy2(updater_source, updater_exe)
    plan = {
        "old_version": db.APP_VERSION,
        "new_version": manifest["version"],
        "target_exe": target_exe,
        "new_exe": new_exe,
        "backup_exe": os.path.join(work, "backup_old_exe_v%s_%s.exe" % (db.APP_VERSION, stamp)),
        "work_dir": work,
        "wait_pid": int(wait_pid if wait_pid is not None else os.getpid()),
        "restart": bool(restart),
        "log": os.path.join(work, "upgrade.log"),
        "created_at": db.now_str(),
    }
    plan_path = os.path.join(work, "upgrade_plan.json")
    with open(plan_path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False, indent=1)
    return {"mode": "win", "plan": plan_path, "plan_data": plan, "updater": updater_exe,
            "work": work, "backup_db": backup_db, "new_exe": new_exe, "backup_exe": plan["backup_exe"]}


def spawn_windows_updater(prepared):
    cmd = [prepared["updater"], "--apply-upgrade", prepared["plan"]]
    kwargs = {"cwd": os.path.dirname(prepared["plan_data"]["target_exe"]), "close_fds": True}
    if sys.platform.startswith("win"):
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        if flags:
            kwargs["creationflags"] = flags
    try:
        return subprocess.Popen(cmd, **kwargs)
    except Exception as e:
        raise UpgradeError("无法启动升级辅助进程：%s" % str(e)[:120])


def _log_line(log_path, text):
    try:
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except Exception:
        pass


def _wait_pid_exit(pid, timeout=45.0):
    try:
        pid = int(pid or 0)
    except Exception:
        pid = 0
    if pid <= 0 or pid == os.getpid():
        return
    if sys.platform.startswith("win"):
        try:
            import ctypes
            SYNCHRONIZE = 0x00100000
            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.restype = ctypes.c_void_p
            handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if handle:
                try:
                    kernel32.WaitForSingleObject(ctypes.c_void_p(handle), int(timeout * 1000))
                finally:
                    kernel32.CloseHandle(ctypes.c_void_p(handle))
                return
        except Exception:
            pass
    end = time.time() + timeout
    while time.time() < end:
        try:
            if not os.path.exists("/proc/%d" % pid) and sys.platform.startswith("linux"):
                return
            os.kill(pid, 0)
        except Exception:
            return
        time.sleep(0.25)


def run_apply_upgrade(plan_path):
    """升级辅助进程入口：等待旧程序退出 -> 备份旧 exe -> 替换为新 exe -> 启动新版。返回退出码。"""
    try:
        with open(plan_path, "r", encoding="utf-8") as fh:
            plan = json.load(fh)
    except Exception:
        return 2
    log_path = plan.get("log") or ""
    target = plan.get("target_exe") or ""
    new_exe = plan.get("new_exe") or ""
    backup_exe = plan.get("backup_exe") or ""
    try:
        _log_line(log_path, "开始升级：v%s -> v%s，目标 %s" % (plan.get("old_version"), plan.get("new_version"), target))
        _wait_pid_exit(plan.get("wait_pid"), 45.0)
        if not os.path.isfile(new_exe):
            raise RuntimeError("新版本文件不存在：%s" % new_exe)
        if not target:
            raise RuntimeError("目标程序路径为空")
        last_err = None
        for attempt in range(60):
            tmp_new = target + ".upgrade_new"
            try:
                if os.path.isfile(target) and backup_exe and not os.path.isfile(backup_exe):
                    try:
                        shutil.copy2(target, backup_exe)
                    except Exception as e:
                        _log_line(log_path, "备份旧程序失败（继续替换）：%s" % e)
                shutil.copy2(new_exe, tmp_new)
                os.replace(tmp_new, target)
                last_err = None
                break
            except Exception as e:
                last_err = e
                try:
                    if os.path.exists(tmp_new):
                        os.remove(tmp_new)
                except Exception:
                    pass
                time.sleep(0.4)
        if last_err is not None:
            raise RuntimeError("替换程序文件失败：%s" % last_err)
        _log_line(log_path, "程序文件替换成功")
        try:
            if os.path.isfile(new_exe):
                os.remove(new_exe)
        except Exception:
            pass
        if plan.get("restart", True):
            kwargs = {"cwd": os.path.dirname(target), "close_fds": True}
            if sys.platform.startswith("win"):
                flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                if flags:
                    kwargs["creationflags"] = flags
            subprocess.Popen([target], **kwargs)
            _log_line(log_path, "已启动新版本")
        _log_line(log_path, "升级完成")
        return 0
    except Exception as e:
        _log_line(log_path, "升级失败：%s" % e)
        # 若目标文件已被破坏/替换失败，尝试恢复备份
        try:
            if backup_exe and os.path.isfile(backup_exe) and not os.path.isfile(target):
                shutil.copy2(backup_exe, target)
        except Exception:
            pass
        return 1


def apply_package(app, package_path, manifest):
    plat = current_platform()
    if plat == "win":
        if not getattr(sys, "frozen", False):
            raise UpgradeError("Windows 本地升级请在打包后的 exe 中运行（当前为 Python 源码模式）。")
        prepared = prepare_windows_update(package_path, manifest)
        spawn_windows_updater(prepared)
        return {"mode": "win", "will_exit": True, "prepared": prepared, "work_dir": prepared["work"],
                "message": "升级包校验通过，程序将关闭并在后台替换为新版本 v%s 后自动重启。\n升级前数据库已备份到：%s\n升级日志：%s" % (
                    manifest["version"], prepared.get("backup_db") or "（见数据目录 upgrades）", prepared["plan_data"]["log"])}
    if plat == "uos":
        res = apply_uos_package(package_path, manifest)
        if res.get("restart_script"):
            schedule_uos_restart(res["app_root"], res["restart_script"])
            res["will_exit"] = True
            res["message"] = "升级已完成，程序将自动重启为新版本 v%s。\n升级前数据库已备份到：%s\n原有 data 数据目录保留不变。" % (
                manifest["version"], res.get("backup_db") or "（见数据目录 upgrades）")
        else:
            res["will_exit"] = False
            res["message"] = "升级文件已写入，请手动重新启动程序使新版本生效。"
        return res
    raise UpgradeError("当前系统不支持本地离线升级")


def upgrade_ui(app, parent=None):
    """设置页「选择离线升级包…」入口：选择 -> 校验 -> 确认 -> 备份并应用 -> 重启。"""
    from tkinter import filedialog
    try:
        path = filedialog.askopenfilename(parent=app.root, title="选择检查记录管理离线升级包（.zip）",
                                          filetypes=[("检查记录管理离线升级包", "*.zip"), ("所有文件", "*.*")])
    except Exception:
        path = ""
    if not path:
        return None
    try:
        info = inspect_package(path)
    except UpgradeError as e:
        T.show_warning(app.root, "无法升级", str(e))
        return None
    except Exception as e:
        T.show_error(app.root, "升级包读取失败", "读取升级包时发生错误：%s" % str(e)[:160])
        return None
    old = db.APP_VERSION
    new = info["version"]
    msg = ("当前版本：v%s\n升级包版本：v%s\n适用平台：%s\n文件数：%d 个，解压后约 %s\n\n更新说明：%s\n\n"
           "· 升级包为完整累计包，可直接从旧版本升级（若包说明要求最低版本，则需先升级到该版本）。\n"
           "· 升级前会自动备份数据库，原有 data 数据目录保持不变。\n"
           "· 确认后程序将关闭并自动重启到新版本。\n\n是否立即升级？") % (
        old, new, platform_label(info["platform"]), len(info["files"]), _fmt_size(info["total_size"]),
        info["notes"] or "（无特别说明）")
    if not T.ask_confirm(app.root, "离线升级确认", msg):
        return None
    try:
        res = apply_package(app, path, info)
    except UpgradeError as e:
        T.show_error(app.root, "升级失败", "升级未完成：\n%s\n\n原程序与数据保持不变。" % e)
        return None
    except Exception as e:
        T.show_error(app.root, "升级失败", "升级未完成：\n%s\n\n原程序与数据保持不变。" % str(e)[:200])
        return None
    if res.get("will_exit"):
        T.ask_ok(app.root, "升级准备完成", res.get("message") or "程序将自动重启完成升级。")
        try:
            app._do_exit()
        except Exception:
            pass
    else:
        T.ask_ok(app.root, "升级完成", res.get("message") or "升级文件已写入。")
    return res
