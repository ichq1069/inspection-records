#!/usr/bin/env bash
# 检查记录管理 · UOS 环境诊断脚本（所有输出保存到 ~/.local/share/InspectionRecords/diagnose_uos.txt）
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/InspectionRecords"
mkdir -p "$OUT_DIR" 2>/dev/null || OUT_DIR="$HOME"
OUT="$OUT_DIR/diagnose_uos.txt"
if [ -t 1 ]; then exec > >(tee "$OUT") 2>&1; else exec > "$OUT" 2>&1; fi
echo "=== 检查记录管理 UOS 环境检测 ==="
date
uname -a; uname -m
[ -f /etc/os-release ] && head -8 /etc/os-release
echo "桌面: XDG_CURRENT_DESKTOP=${XDG_CURRENT_DESKTOP:-} DISPLAY=${DISPLAY:-} WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-}"
echo "--- Python ---"
command -v python3 || true
python3 --version 2>&1 || true
echo "--- python3 -c 测试（不使用 stdin heredoc）---"
python3 -c "print('PY_C_OK')" 2>&1 || true
echo "--- 环境与依赖检查（check_env.py）---"
python3 "$DIR/check_env.py" 2>&1 || true
echo "--- KySec 状态（只读）---"
if command -v getstatus >/dev/null 2>&1; then getstatus 2>&1 || true; else echo "getstatus 不可用"; fi
echo "--- 关键 apt 包 ---"
if command -v dpkg-query >/dev/null 2>&1; then
  for p in python3 python3-tk python3-pil python3-pil.imagetk python3-gi gir1.2-webkit2-4.0 libwebkit2gtk-4.0-37 gir1.2-webkit2-4.1 libwebkit2gtk-4.1-0 fonts-noto-cjk fonts-wqy-zenhei xdg-utils; do
    v="$(dpkg-query -W -f='${Status} ${Version}' "$p" 2>/dev/null)"
    if [ -n "$v" ]; then echo "$p : $v"; else echo "$p : (未安装)"; fi
  done
fi
echo "--- 中文字体 ---"
if command -v fc-list >/dev/null 2>&1; then fc-list :lang=zh file family | head -12; else echo "fc-list 不存在"; fi
echo "--- 硬件 / 内存 ---"
if command -v lscpu >/dev/null 2>&1; then lscpu | grep -E 'Model name|架构|Architecture|CPU\(' | head -6; fi
free -h 2>/dev/null || true
echo "--- vendor 目录 ---"
ls "$DIR/vendor" 2>/dev/null | head -20 || true
echo "--- 启动脚本检查 ---"
bash -n "$DIR/start_uos.sh" && echo "start_uos.sh 语法 OK" || echo "start_uos.sh 语法错误"
echo "--- 主程序模块导入测试（python3 -c）---"
PYTHONPATH="$DIR/vendor:$DIR/src" python3 -c "import db, tkutil, fill_store; print('SRC_IMPORT_OK')" 2>&1 | head -5 || true
echo "=== 检测完成，输出已保存：$OUT ==="
