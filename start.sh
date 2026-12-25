#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:$PATH"

auto_open=false
for arg in "$@"; do
  case "$arg" in
    --open) auto_open=true ;;
    --no-open) auto_open=false ;;
    *) echo "用法: $0 [--open|--no-open]" >&2; exit 1 ;;
  esac
done

open_browser() {
  if [ "$auto_open" = true ] && command -v open >/dev/null 2>&1; then
    open "$1" || true
  fi
}

# If a previously launched copy is healthy, reuse it instead of starting duplicates.
port=5174
while [ "$port" -le 5194 ]; do
  url="http://127.0.0.1:$port"
  if curl -fsS --max-time 1 "$url/" 2>/dev/null | grep -q '交我赛' &&
     curl -fsS --max-time 1 "$url/api/health" 2>/dev/null | grep -q '"status":"ok"'; then
    echo "交我赛正在运行：$url"
    open_browser "$url"
    exit 0
  fi
  port=$((port + 1))
done

for cmd in python3 node npm; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "未找到 $cmd。请安装 Python 3.11+ 与 Node.js 22+ 后重试。" >&2
    exit 1
  fi
done

echo "正在检查交我赛的本地环境…"
if ! .venv/bin/python -c 'import sys' 2>/dev/null; then python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import fastapi, sqlalchemy, apscheduler' 2>/dev/null; then .venv/bin/pip install -r backend/requirements.txt; fi
if [ ! -f frontend/node_modules/vite/bin/vite.js ]; then (cd frontend && npm ci); fi

free_port() {
  .venv/bin/python - "$1" "$2" <<'PY'
import socket, sys
for port in range(int(sys.argv[1]), int(sys.argv[2]) + 1):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            continue
        print(port)
        sys.exit(0)
sys.exit(1)
PY
}

api_port=$(free_port 8000 8020) || { echo "没有可用的后端端口（8000–8020）。" >&2; exit 1; }
web_port=$(free_port 5174 5194) || { echo "没有可用的前端端口（5174–5194）。" >&2; exit 1; }
url="http://127.0.0.1:$web_port"
export JIAOWOSAI_API_PORT="$api_port"

api_pid=
web_pid=
cleanup() {
  [ -z "$web_pid" ] || kill "$web_pid" 2>/dev/null || true
  [ -z "$api_pid" ] || kill "$api_pid" 2>/dev/null || true
  [ -z "$web_pid" ] || wait "$web_pid" 2>/dev/null || true
  [ -z "$api_pid" ] || wait "$api_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

(cd backend && exec ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$api_port") &
api_pid=$!
(cd frontend && exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$web_port" --strictPort) &
web_pid=$!

tries=0
until curl -fsS --max-time 1 "$url/api/health" 2>/dev/null | grep -q '"status":"ok"'; do
  if ! kill -0 "$api_pid" 2>/dev/null || ! kill -0 "$web_pid" 2>/dev/null; then
    echo "启动失败，请检查上方错误信息。" >&2; exit 1
  fi
  tries=$((tries + 1))
  if [ "$tries" -ge 60 ]; then
    echo "启动超时，请检查上方日志后重试。" >&2; exit 1
  fi
  sleep 0.5
done

echo
echo "✅ 交我赛已启动：$url"
echo "   API 文档：http://127.0.0.1:$api_port/docs"
echo "   保持此终端窗口打开；按 Control+C 停止服务。"
open_browser "$url"
while kill -0 "$api_pid" 2>/dev/null && kill -0 "$web_pid" 2>/dev/null; do
  sleep 2
done
echo "服务已停止。" >&2
exit 1
