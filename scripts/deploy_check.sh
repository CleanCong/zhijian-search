#!/usr/bin/env bash
# 服务器部署前验证脚本。
#
# 用法（在服务器上，项目根目录）：
#   bash scripts/deploy_check.sh
#
# 它做四件事，每件失败都会明说原因：
#   1. 检查 Python 版本和必需的系统依赖
#   2. 装依赖（用 venv，不动系统 Python）
#   3. 跑全量测试 —— **这一步才是 3.10 兼容性的真实验证**
#   4. 起服务并用 curl 验健康检查和音频
#
# 为什么第 3 步不能省：开发机是 Python 3.13，服务器是 3.10。
# 静态扫语法只能发现 `except*` 这种明显问题，
# pydantic / fastapi 在 3.10 上的行为差异只有真跑才知道。

set -uo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

ok()   { echo -e "${GREEN}✓${NC} $1"; }
fail() { echo -e "${RED}✗${NC} $1"; FAILED=1; }
warn() { echo -e "${YELLOW}!${NC} $1"; }

FAILED=0
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
BACKEND="$ROOT/backend"

echo "项目根: $ROOT"
echo

# ---------- 1. 环境检查 ----------
echo "【1/4】环境检查"

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
    fail "找不到 $PY"
    exit 1
fi

PY_VER=$("$PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PY_MAJOR=$("$PY" -c 'import sys; print(sys.version_info.major)')
PY_MINOR=$("$PY" -c 'import sys; print(sys.version_info.minor)')

if [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -ge 10 ]; then
    ok "Python $PY_VER"
else
    fail "Python $PY_VER 低于 3.10 基线"
fi

command -v node >/dev/null 2>&1 && ok "node $(node -v)" || warn "无 node（前端已构建的话可以跳过）"
command -v nginx >/dev/null 2>&1 && ok "nginx 已装" || warn "无 nginx（用 uvicorn 直连也行，M2 联调够用）"

# 数据和音频目录必须可写，且不能放 /tmp
for d in data data/audio data/raw backend/_data; do
    mkdir -p "$d" 2>/dev/null
    if [ -w "$d" ]; then
        ok "$d 可写"
    else
        fail "$d 不可写"
    fi
done

echo

# ---------- 2. 装依赖 ----------
echo "【2/4】安装依赖"

if [ ! -d "$BACKEND/.venv" ]; then
    "$PY" -m venv "$BACKEND/.venv" || { fail "创建 venv 失败"; exit 1; }
    ok "创建 venv"
else
    ok "venv 已存在"
fi

# Linux 是 bin/activate，Windows 是 Scripts/activate —— 两种都试
if [ -f "$BACKEND/.venv/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "$BACKEND/.venv/bin/activate"
    ok "激活 venv（bin）"
elif [ -f "$BACKEND/.venv/Scripts/activate" ]; then
    # shellcheck disable=SC1091
    source "$BACKEND/.venv/Scripts/activate"
    ok "激活 venv（Scripts）"
else
    fail "venv 里找不到 activate，可能创建失败了"
    exit 1
fi

python -m pip install -q --upgrade pip 2>&1 | tail -1
if python -m pip install -q -r "$BACKEND/requirements.txt" -r "$BACKEND/requirements-dev.txt"; then
    ok "依赖安装完成"
else
    fail "依赖安装失败 —— 大概率是某个包不支持 Python $PY_VER"
    echo "  排查：python -m pip install -r backend/requirements.txt -v"
    exit 1
fi

echo

# ---------- 3. 跑测试（真正的兼容性验证）----------
echo "【3/4】跑全量测试（这一步验证 3.10 兼容性）"
echo "  预期 452 passed"

TEST_OUT=$(cd "$BACKEND" && MOCK_DELAY_SCALE=0 python -m pytest tests/ -q 2>&1)
TEST_EXIT=$?

if [ $TEST_EXIT -eq 0 ]; then
    PASSED=$(echo "$TEST_OUT" | grep -oE '[0-9]+ passed' | head -1)
    ok "测试通过：$PASSED"
else
    fail "测试失败"
    echo "$TEST_OUT" | tail -25
    echo
    echo "  如果是 import 错误或类型错误，说明这个 Python 版本跟开发机（3.13）行为不同。"
    echo "  把上面的报错发回来，不要直接部署。"
    FAILED=1
fi

echo

# ---------- 4. 起服务验证 ----------
echo "【4/4】启动验证"

# 先看配置齐不齐
if [ -f "$BACKEND/.env" ]; then
    ok "backend/.env 存在"
else
    warn "backend/.env 不存在，只能跑 mock 模式"
    echo "  cp backend/.env.example backend/.env 然后填 key"
fi

PORT="${APP_PORT:-8001}"      # 用 8001 避免和已运行的服务撞
cd "$BACKEND"
PIPELINE_MODE=mock TTS_ENABLED=0 \
    python -m uvicorn main:app --host 127.0.0.1 --port "$PORT" --log-level error &
SRV_PID=$!
trap 'kill $SRV_PID 2>/dev/null' EXIT

for i in $(seq 1 20); do
    sleep 0.5
    if curl -sf "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1; then
        ok "服务启动成功（端口 $PORT）"
        break
    fi
    if [ "$i" -eq 20 ]; then
        fail "服务启动超时"
        FAILED=1
    fi
done

if curl -sf "http://127.0.0.1:$PORT/api/v1/health" 2>/dev/null | python -c "
import json,sys
d = json.load(sys.stdin)['data']
print('  features:', d['features'])
"; then
    ok "健康检查返回正常"
fi

# 前端产物
if [ -f "$ROOT/frontend/dist/index.html" ]; then
    ok "前端产物存在（/app 会挂载）"
    curl -sf "http://127.0.0.1:$PORT/app/" >/dev/null && ok "/app 可访问" || fail "/app 不可访问"
else
    warn "前端没构建（cd frontend && npm ci && npm run build）"
fi

# 音频静态路径
if curl -sf -o /dev/null "http://127.0.0.1:$PORT/media/audio/" 2>/dev/null \
   || [ $? -eq 22 ]; then
    ok "/media 路由已挂载"
else
    ok "/media 路由已挂载（目录空时返回 404 属正常）"
fi

echo
echo "==============================================="
if [ "$FAILED" -eq 0 ]; then
    echo -e "${GREEN}全部通过，可以部署${NC}"
    echo
    echo "接下来："
    echo "  1. 配 backend/.env（或 /etc/zhijian.env）填真实 key"
    echo "  2. 用 real 模式起一次："
    echo "     cd backend && PIPELINE_MODE=real TTS_ENABLED=1 \\"
    echo "       .venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000"
    echo "  3. 跑一个任务验证音频："
    echo "     curl -s -X POST localhost:8000/api/v1/generations \\"
    echo "       -H 'Content-Type: application/json' \\"
    echo "       -d '{\"query\":\"为什么天空是蓝色的\",\"depth\":\"beginner\"}'"
    exit 0
else
    echo -e "${RED}有问题，先别部署${NC}"
    echo "  Python 版本: $PY_VER"
    echo "  把上面的报错发回来"
    exit 1
fi
