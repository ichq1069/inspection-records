#!/usr/bin/env bash
# 检查记录管理 · UOS / 龙芯兼容版 启动脚本
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR" || exit 1
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "[错误] 未找到 python3，请先安装 Python 3（UOS / 麒麟：sudo apt install python3）" >&2
  exit 1
fi
if [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then
  echo "[错误] 未检测到图形桌面会话（DISPLAY / WAYLAND_DISPLAY 为空），请在桌面终端中运行。" >&2
  exit 1
fi
# 使用 python3 -c 检查模块（不要用 python3 - <<PY 的 stdin 方式，麒麟 KySec 可能拦截）
if ! "$PY" -c "import tkinter" >/dev/null 2>&1; then
  echo "[错误] 缺少 Python Tkinter 图形库（python3-tk）。" >&2
  echo "请在有管理员权限的终端执行：" >&2
  echo "  sudo apt update && sudo apt install -y python3-tk python3-pil" >&2
  exit 1
fi
if ! "$PY" -c "import PIL" >/dev/null 2>&1; then
  echo "[错误] 缺少 Python 图像库 Pillow（python3-pil）。" >&2
  echo "请执行：sudo apt update && sudo apt install -y python3-pil" >&2
  exit 1
fi
export PYTHONPATH="$DIR/vendor${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONIOENCODING="utf-8"
export PYTHONDONTWRITEBYTECODE=1
exec "$PY" "$DIR/src/main.py" "$@"
