#!/usr/bin/env bash
# 检查记录管理 · UOS 兼容版 安装 / 检查脚本
# 用法：bash install_uos.sh [--apt] [--install-desktop]
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-python3}"
DO_APT=0; DO_DESKTOP=0
for arg in "$@"; do
  case "$arg" in
    --apt) DO_APT=1 ;;
    --install-desktop) DO_DESKTOP=1 ;;
    -h|--help)
      echo "用法: bash install_uos.sh [--apt] [--install-desktop]"
      echo "  --apt              尝试用 sudo apt-get 安装缺失的系统依赖（python3-tk / python3-pil 等）"
      echo "  --install-desktop  创建应用菜单与桌面快捷方式"
      exit 0 ;;
  esac
done
chmod +x "$DIR/start_uos.sh" "$DIR/diagnose_uos.sh" 2>/dev/null || true
chmod +x "$DIR/check_env.py" 2>/dev/null || true
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "[缺少] 未找到 python3，请先安装 Python 3"
  if [ "$DO_APT" = "1" ]; then sudo apt-get update && sudo apt-get install -y python3 python3-tk python3-pil; else exit 1; fi
fi
DEPS_OK=0
if "$PY" "$DIR/check_env.py"; then
  DEPS_OK=1
else
  echo ""
  echo "请安装缺失的系统依赖（需管理员权限）："
  echo "  sudo apt update && sudo apt install -y python3 python3-tk python3-pil fonts-noto-cjk"
  echo "  （可选：sudo apt install -y python3-pil.imagetk，用于显示图片缩略图）"
  if [ "$DO_APT" = "1" ]; then
    echo "正在通过 apt-get 安装..."
    sudo apt-get update && sudo apt-get install -y python3 python3-tk python3-pil fonts-noto-cjk
    sudo apt-get install -y python3-pil.imagetk || true
    if "$PY" "$DIR/check_env.py"; then DEPS_OK=1; fi
  fi
fi
if [ "$DO_DESKTOP" = "1" ]; then
  APP_DIR="$HOME/.local/share/applications"
  mkdir -p "$APP_DIR" 2>/dev/null || true
  DESK="$APP_DIR/inspection-records-uos.desktop"
  cat > "$DESK" <<EOF
[Desktop Entry]
Type=Application
Name=检查记录管理（UOS 兼容版）
Comment=检查记录管理 / 队员填报局域网同步（离线本地）
Exec=bash "$DIR/start_uos.sh"
Icon=$DIR/assets/icon.png
Terminal=false
Categories=Office;Utility;
StartupNotify=true
EOF
  chmod +x "$DESK" 2>/dev/null || true
  DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
  if [ -d "$DESKTOP_DIR" ]; then
    cp "$DESK" "$DESKTOP_DIR/inspection-records-uos.desktop" 2>/dev/null || true
    chmod +x "$DESKTOP_DIR/inspection-records-uos.desktop" 2>/dev/null || true
  fi
  echo "[完成] 已创建应用菜单快捷方式：$DESK"
  echo "如桌面图标未直接启动，请右键桌面图标选择「允许启动」或属性中勾选「允许作为程序执行」。"
fi
if [ "$DEPS_OK" = "1" ]; then
  echo "[完成] 依赖检查通过。启动命令：bash \"$DIR/start_uos.sh\""
  echo "如有问题请先运行：bash \"$DIR/diagnose_uos.sh\" 并把输出文件反馈给开发者。"
else
  echo "[未就绪] 请先安装上述缺失依赖后重新运行本脚本。"
  exit 1
fi
