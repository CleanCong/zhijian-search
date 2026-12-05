#!/usr/bin/env bash
# 事件快照：用户测试前后各跑一次，用两次快照的差值判断事件有没有丢
#
# 为什么需要它
#   B 的测试要求「记录测试前后的 events/summary 增量」。
#   手工 curl 容易抄错数字，也没留证据文件；这里每次快照都落盘成 JSON，
#   对比时直接 diff 两个文件，问题清单里可以引用文件名。
#
# 用法
#   bash scripts/event_snapshot.sh <邀请码> before
#   ...（测试）...
#   bash scripts/event_snapshot.sh <邀请码> after
#   bash scripts/event_snapshot.sh <邀请码> --diff before after
#
# 环境变量：HOST（默认 47.238.165.6）
# 注意：自签证书，curl 需要 -k；脚本已带。

set -euo pipefail

HOST="${HOST:-47.238.165.6}"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/data/event_snapshots"

CODE="${1:-}"
if [[ -z "$CODE" ]]; then
    echo "用法：bash scripts/event_snapshot.sh <邀请码> before|after|--diff a b" >&2
    exit 2
fi

fetch_summary() {
    curl -sk --noproxy '*' -m 20 \
        "https://${HOST}/api/v1/events/summary?invite=${CODE}&days=7&limit=30"
}

if [[ "${2:-}" == "--diff" ]]; then
    A="$DIR/${3:-}.json"
    B="$DIR/${4:-}.json"
    [[ -f "$A" && -f "$B" ]] || { echo "找不到快照：$A / $B" >&2; exit 2; }
    python3 - "$A" "$B" <<'PY'
import json, sys
a = json.load(open(sys.argv[1], encoding="utf-8"))
b = json.load(open(sys.argv[2], encoding="utf-8"))
print(f"{'事件':<24}{'前':>6}{'后':>6}{'增量':>6}")
for k in sorted(set(a["data"]["by_event"]) | set(b["data"]["by_event"])):
    x = a["data"]["by_event"].get(k, 0)
    y = b["data"]["by_event"].get(k, 0)
    print(f"{k:<24}{x:>6}{y:>6}{y - x:>+6}")
print(f"{'total':<24}{a['data']['total']:>6}{b['data']['total']:>6}{b['data']['total'] - a['data']['total']:>+6}")
PY
    exit 0
fi

LABEL="${2:-snapshot}"
mkdir -p "$DIR"
OUT="$DIR/${LABEL}.json"
BODY="$(fetch_summary)"
echo "$BODY" > "$OUT"

python3 - "$OUT" "$LABEL" <<'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))["data"]
print(f"[{sys.argv[2]}] 采集时间 {d.get('since') or ''} total={d['total']}")
for k, v in sorted(d["by_event"].items()):
    print(f"  {k:<24}{v}")
PY
echo "已保存：$OUT"
echo "测试结束后跑：bash scripts/event_snapshot.sh <邀请码> --diff ${LABEL} after"
