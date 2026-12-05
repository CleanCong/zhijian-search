#!/bin/bash
# HTTPS + 邀请码的本机验证（在服务器上执行，不是开发机）
#   scp 或用 workbench upload 传到服务器后：bash verify_https.sh
# 前置：nginx 已按 deploy/nginx.conf 配置，/etc/zhijian-invite.txt 存在
# 说明：音频用例依赖服务器 data/audio 下的样本文件，换环境需改 AUDIO 变量。
#
H=https://127.0.0.1
CODE=$(cat /etc/zhijian-invite.txt)
A=/media/audio/tts_10e77f8d338781ec.mp3
pass=0; fail=0
chk() {
  if [ "$2" = "$3" ]; then r=PASS; pass=$((pass+1)); else r=FAIL; fail=$((fail+1)); fi
  printf '%-4s %-40s got=%s want=%s\n' "$r" "$1" "$2" "$3"
}
code() { curl -sk -o /dev/null -w '%{http_code}' "$@"; }

echo "===== 访问控制 ====="
chk "健康 无码"        "$(code $H/api/v1/health)" 401
chk "健康 错码"        "$(code "$H/api/v1/health?invite=wrong")" 401
chk "健康 对码"        "$(code "$H/api/v1/health?invite=$CODE")" 200
chk "健康 错cookie"    "$(code -H "Cookie: zj_invite=wrong" $H/api/v1/health)" 401
chk "健康 对cookie"    "$(code -H "Cookie: zj_invite=$CODE" $H/api/v1/health)" 200
chk "页面 无码"        "$(code $H/app/)" 401
chk "页面 对码"        "$(code "$H/app/?invite=$CODE")" 200

echo "===== 音频 ====="
chk "音频 无码"        "$(code $H$A)" 401
chk "音频 完整 200"    "$(code -H "Cookie: zj_invite=$CODE" $H$A)" 200
chk "音频 Range 206"   "$(code -H "Cookie: zj_invite=$CODE" -H 'Range: bytes=0-1023' $H$A)" 206
chk "音频 不存在 404"  "$(code -H "Cookie: zj_invite=$CODE" $H/media/audio/none.mp3)" 404

echo "===== 前端资源 ====="
JS=$(curl -sk -H "Cookie: zj_invite=$CODE" $H/app/ | grep -o '/app/assets/[a-zA-Z0-9._-]*\.js' | head -1)
echo "asset: $JS"
chk "JS 无码"          "$(code $H$JS)" 401
chk "JS 对码"          "$(code -H "Cookie: zj_invite=$CODE" $H$JS)" 200
echo "JS 体积: $(curl -sk -o /dev/null -w '%{size_download}' -H "Cookie: zj_invite=$CODE" $H$JS) bytes"

echo "===== TLS / 回退 ====="
echo | openssl s_client -connect 127.0.0.1:443 -servername 127.0.0.1 2>/dev/null | grep -E 'subject=|TLSv' | head -3
chk "8000 回退入口"    "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/v1/health)" 200
echo "8000 无码（回退不受控）: $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/v1/health)"

echo "===== PASS=$pass FAIL=$fail ====="
