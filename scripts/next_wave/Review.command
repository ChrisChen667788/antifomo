#!/bin/sh
# Manual macOS entry point. Run the same local preview as the documented CLI.
set -eu
cd "$(dirname "$0")/../.."
if [ ! -x backend/.venv311/bin/python ]; then
  printf '%s\n' "请先按仓库说明安装后端依赖到 backend/.venv311。此入口不会自动联网安装。"
  exit 1
fi
printf '%s\n' "仅限本机演练。按 Control+C 关闭服务。浏览器不会保留页面中的草稿。"
unset PYTHONPATH PYTHONHOME
exec backend/.venv311/bin/python -B scripts/next_wave/review_hub.py --open-browser
