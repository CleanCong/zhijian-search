#!/usr/bin/env bash
# 前端产物部署：本地构建 → 打包 → 上传 → 服务器替换 → 校验
#
# 为什么需要这个脚本
#   服务器没有 node，dist 也不入库，只能用本地构建的产物推上去。
#   之前每次都是手工敲 tar/upload/rm/chown，容易漏掉「清空旧 assets」这一步 ——
#   旧哈希文件留着不影响功能，但会越堆越多，回滚时也分不清哪份是哪份。
#
# 用法
#   bash scripts/deploy_frontend.sh              # 构建并部署
#   bash scripts/deploy_frontend.sh --no-build   # 用现有 dist 直接部署
#   bash scripts/deploy_frontend.sh --rollback   # 回滚到服务器上最近一次备份
#
# 环境变量
#   WB_CLI     workbench 可执行文件路径
#   INSTANCE   实例 ID
#   REGION     地域
#
# 说明：uvicorn 以 StaticFiles 读磁盘，替换文件后**不需要重启**服务。
#      回滚同理。若换了 index.html 结构（比如路由前缀），才需要重启。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WB_CLI="${WB_CLI:-C:/Users/可怜虫/AppData/Local/Programs/workbench/workbench.exe}"
INSTANCE="${INSTANCE:-i-j6c4mhk3f86dpc4x4i98}"
REGION="${REGION:-cn-hongkong}"
REMOTE_ROOT="/opt/zhijian-search"
DIST="$ROOT/frontend/dist"
TARBALL="$ROOT/.tmp-deploy/frontend-dist.tar.gz"

DO_BUILD=1
DO_ROLLBACK=0
for arg in "$@"; do
    case "$arg" in
        --no-build) DO_BUILD=0 ;;
        --rollback) DO_ROLLBACK=1 ;;
        *) echo "未知参数：$arg" >&2; exit 2 ;;
    esac
done

[[ -x "$WB_CLI" ]] || { echo "找不到 workbench：$WB_CLI" >&2; exit 2; }

# workbench 需要 Windows 能识别的相对路径，切到仓库根再调用
cd "$ROOT"

# 注意：不要用 `|| true` 吞掉失败。上一版就是 tar 失败被吞，
# 服务器上 dist 已清空却没恢复，线上前端直接挂掉（2026-12-05 20:18 事故）。
wb_exec() {
    local out rc
    out=$("$WB_CLI" exec --instance-id "$INSTANCE" --region "$REGION" --timeout 90 \
        --command "$1" 2>&1) || rc=$?
    echo "$out" | grep -v "Preparing\|⠋\|⠙\|⠹\|⠸\|⠼\|⠴\|⠦\|⠧\|⠇\|⠏" || true
    if [[ "${rc:-0}" != "0" ]]; then
        echo "远程命令失败（exit=$rc）" >&2
        return 1
    fi
    # 远程脚本显式失败时用标记回传，不依赖 workbench 的退出码
    if echo "$out" | grep -q "REMOTE_FAILED"; then
        echo "远程步骤标记为失败" >&2
        return 1
    fi
}

if [[ "$DO_ROLLBACK" == "1" ]]; then
    echo "=== 回滚到最近一次备份 ==="
    wb_exec "set -e
cd $REMOTE_ROOT/frontend
LATEST=\$(ls -d dist.bak.* 2>/dev/null | sort | tail -1)
if [ -z \"\$LATEST\" ]; then echo '没有可用备份'; exit 1; fi
echo \"使用备份 \$LATEST\"
rm -rf dist && mv \"\$LATEST\" dist
chown -R zhijian:zhijian dist
ls dist/assets | head -5"
    exit 0
fi

if [[ "$DO_BUILD" == "1" ]]; then
    echo "=== 构建 ==="
    ( cd "$ROOT/frontend" && npm run build 2>&1 | tail -6 )
fi

[[ -f "$DIST/index.html" ]] || { echo "dist/index.html 不存在，先构建" >&2; exit 2; }

echo "=== 打包 ==="
mkdir -p "$(dirname "$TARBALL")"
tar czf "$TARBALL" -C "$DIST" .
echo "产物：$(ls -lh "$TARBALL" | awk '{print $5}')"

echo "=== 上传 ==="
# 源路径必须是相对路径：workbench 不认 /c/Users/... 这种 MSYS 路径
MSYS_NO_PATHCONV=1 "$WB_CLI" upload ".tmp-deploy/frontend-dist.tar.gz" \
    "/root/frontend-dist.tar.gz" --instance-id "$INSTANCE" --region "$REGION" -f 2>&1 \
    | grep -v "Preparing\|⠋\|⠙\|⠹\|⠸\|⠼\|⠴\|⠦\|⠧\|⠇\|⠏" | tail -1

echo "=== 服务器替换（失败自动回滚） ==="
wb_exec "set -e
cd $REMOTE_ROOT/frontend
if ! tar tzf /root/frontend-dist.tar.gz >/dev/null 2>&1; then
  echo REMOTE_FAILED
  exit 1
fi
STAMP=\$(date +%Y%m%d%H%M%S)
if [ -d dist ]; then mv dist dist.bak.\$STAMP; fi
mkdir -p dist
# 解压失败必须把旧 dist 换回来，否则线上前端直接白屏
if ! tar xzf /root/frontend-dist.tar.gz -C dist; then
  rm -rf dist
  [ -d dist.bak.\$STAMP ] && mv dist.bak.\$STAMP dist
  echo REMOTE_FAILED
  exit 1
fi
if [ ! -f dist/index.html ]; then
  rm -rf dist
  [ -d dist.bak.\$STAMP ] && mv dist.bak.\$STAMP dist
  echo REMOTE_FAILED
  exit 1
fi
chown -R zhijian:zhijian dist
ls dist/assets | head -5
# 只留最近 3 份备份，避免磁盘无限涨
ls -d dist.bak.* 2>/dev/null | sort | head -n -3 | xargs -r rm -rf
echo \"backup=dist.bak.\$STAMP\"" || { echo "替换失败，线上仍为原版本" >&2; exit 1; }

echo "=== 校验（直连 8000，绕过 nginx 与会话） ==="
wb_exec "set -e
HTML=\$(curl -s http://127.0.0.1:8000/app/)
echo \"index bytes: \${#HTML}\"
JS=\$(echo \"\$HTML\" | grep -o '/app/assets/[a-zA-Z0-9._-]*\.js' | head -1)
CSS=\$(echo \"\$HTML\" | grep -o '/app/assets/[a-zA-Z0-9._-]*\.css' | head -1)
echo \"js: \$JS  \$(curl -s -o /dev/null -w '%{http_code} %{size_download}B' http://127.0.0.1:8000\$JS)\"
echo \"css: \$CSS \$(curl -s -o /dev/null -w '%{http_code} %{size_download}B' http://127.0.0.1:8000\$CSS)\"
echo \"health: \$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/v1/health)\""

echo
echo "部署完成。对外入口仍是 https://<IP>/app/（邀请码保护），8000 回退入口未改动。"
