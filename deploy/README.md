# 部署说明

> 更新 2026-12-05　｜　对应状态：最终交付归档 + H4（自签 HTTPS / 邀请码访问控制）
> 依据：`deploy/zhijian.service` · `deploy/zhijian.env.example` · `scripts/run_prod.sh`
> **不要照 `archive/旧部署记录/部署清单.md` 操作**——那是旧方案的，里面的接口和脚本都已失效。

---

## 一、目标环境

```
阿里云 ECS（Ubuntu 20.04+）
Python 3.10+（最低基线，CONSTRAINTS 规定）
Node 18+（构建前端）
nginx（反代 + 静态）
systemd（守护）
```

> ⚠️ **必须用 Python 3.10 验证过一次**。开发机是 3.13，两者在
> `typing` 行为上有差异，不能假定"本地能跑服务器就能跑"。

---

## 二、目录布局

```
/opt/zhijian-search/          # 项目根（systemd 的 WorkingDirectory）
├── backend/
│   ├── _data/app.db          # SQLite，运行时自动创建
│   └── .env                  # 可选，本地开发用
├── frontend/
│   └── dist/                 # 前端构建产物，后端挂载到 /app
├── data/
│   ├── audio/                # TTS 音频（M2 用）
│   └── raw/                  # 检索结果落盘
├── scripts/run_prod.sh       # 启动脚本
└── deploy/                   # 本目录
```

**SQLite 和音频目录要确保可写**，且**不要放在 `/tmp`**——重启会丢。

---

## 三、环境变量

复制 `zhijian.env.example` 到 `/etc/zhijian.env`，`chmod 600`。

```bash
# 知乎检索（必需，否则只能跑 mock 模式）
ZHIHU_CLI_PATH=/opt/zhihu-cli/zhihu-cli
ZHIHU_ACCESS_SECRET=xxx          # developer.zhihu.com 生成

# 大模型（必需，否则抽取和关系判断都跑不了）
DEEPSEEK_API_KEY=xxx
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat

# 服务进程
APP_HOST=127.0.0.1
APP_PORT=8000
APP_WORKERS=1                    # 见下方说明

# 运行模式：mock 用假数据不花额度；real 走真实检索
PIPELINE_MODE=real
```

### 为什么 `APP_WORKERS=1`

多 worker 会多进程同时调知乎，**实测 4 路并发就撞限流**。
演示场景单 worker + 缓存完全够用（缓存命中时 0.1 秒返回）。
确有并发需求再按额度谨慎上调。

### 密钥不许进 git

`/etc/zhijian.env` 权限 600，`.gitignore` 已排除 `.env`。
**不要把真实密钥写进 `deploy/zhijian.env.example`。**

---

## 四、部署步骤

### 1. 拉代码、装依赖

```bash
cd /opt/zhijian-search
git pull

cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt        # 生产环境不装 dev 依赖
```

### 2. 构建前端

```bash
cd frontend
npm ci
npm run build          # 产出 dist/
cd ..
```

后端会自动把 `frontend/dist` 挂到 `/app`（`main.py` 里判断目录存在才挂）。

### 3. 首次启动验证

```bash
cd backend
source .venv/bin/activate
PIPELINE_MODE=mock uvicorn main:app --port 8000
```

另开终端：

```bash
curl -s localhost:8000/api/v1/health | head -c 200
# 应返回 {"success":true,"data":{"status":"ok",...,"features":{...}}}
```

**这一步会创建 `_data/app.db`**，五张表自动建好。

### 4. 配 systemd

```bash
sudo cp deploy/zhijian.service /etc/systemd/system/
sudo cp deploy/zhijian.env.example /etc/zhijian.env
sudo chmod 600 /etc/zhijian.env
sudo vi /etc/zhijian.env                 # 填真实密钥
sudo systemctl daemon-reload
sudo systemctl enable --now zhijian
sudo systemctl status zhijian
```

### 5. 配 nginx（自签 HTTPS + 邀请码）

当前线上是「自签证书 + 邀请码」的受控内测方案，配置以 `deploy/nginx.conf` 为准
（文件头有完整的证书生成与安装命令）。

```bash
# 1) 自签证书（SAN 必须带公网 IP，否则浏览器报证书名不匹配）
sudo mkdir -p /etc/nginx/ssl
sudo openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
  -keyout /etc/nginx/ssl/zhijian.key -out /etc/nginx/ssl/zhijian.crt \
  -subj "/C=CN/O=Vibe Science/CN=<公网IP>" \
  -addext "subjectAltName=IP:<公网IP>,IP:127.0.0.1,DNS:localhost"

# 2) 站点配置（把占位符换成真实邀请码，文件不要进 git）
sudo cp deploy/nginx.conf /etc/nginx/sites-available/zhijian
sudo sed -i 's/__INVITE_CODE__/<真实邀请码>/g' /etc/nginx/sites-available/zhijian
sudo chmod 600 /etc/nginx/sites-available/zhijian
sudo ln -sf /etc/nginx/sites-available/zhijian /etc/nginx/sites-enabled/zhijian
sudo rm -f /etc/nginx/sites-enabled/default

# 3) 校验并重载
sudo nginx -t && sudo systemctl reload nginx
```

两处容易踩的坑：

- `proxy_read_timeout` 必须调到 120s——默认 60s，真实模式一次任务约 20 秒，长任务会被掐断
- 证书 SAN 不写 IP，用 IP 访问一定报错，和浏览器设置无关

**回退入口（2026-12-06 起）**：uvicorn 只监听 `127.0.0.1:8000`，公网无法直连。
nginx 正常时一切走 443；nginx 出问题时的恢复通道是 **Workbench 私网隧道**
（运维入口），不再依赖公网明文 8000。

```bash
# 在服务器上核验后端存活（不需要公网）
curl -s localhost:8000/api/v1/health
```

公网 8000 已关闭的原因：它不受邀请码保护，知道 IP 即可绕过访问控制。
如需临时排障，改 `/etc/zhijian.env` 的 `APP_HOST=0.0.0.0` 并重启，用完立即改回。

### 6. nginx 改造的验证

```bash
curl -k -o /dev/null -w '%{http_code}\n' https://127.0.0.1/api/v1/health          # 401
curl -k -o /dev/null -w '%{http_code}\n' \
  "https://127.0.0.1/api/v1/health?invite=<邀请码>"                                # 200
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/health       # 200（回退）
```

浏览器级复验（需本机 Chrome/Edge 开 CDP）：

```bash
node frontend/scripts/verify-https.mjs <邀请码> <公网IP>
```

---

## 五、部署后验证

按顺序做，任何一步失败就停：

| # | 检查 | 命令 | 期望 |
|---|---|---|---|
| 1 | 进程在跑 | `systemctl status zhijian` | active (running) |
| 2 | 端口监听 | `ss -tlnp \| grep 8000` | LISTEN |
| 3 | 健康检查 | `curl localhost:8000/api/v1/health` | `status: ok` |
| 4 | 数据库已建 | `ls -la backend/_data/app.db` | 文件存在 |
| 5 | 前端可访问 | 浏览器打开 `/app/` | 页面加载 |
| 6 | **重启后数据还在** | `systemctl restart zhijian` → 查旧 task_id | 能查到 |
| 7 | 真实任务 | `PIPELINE_MODE=real` 跑一次完整流程 | 约 20 秒完成 |

第 6 条最重要——**它是"落库有没有真的生效"的唯一证据**。
只验证"写入成功"不算，必须验证"重启后能读"。

---

## 六、已知限制

| 项 | 现状 | 影响 |
|---|---|---|
| **仅邀请码访问控制** | 443 入口需邀请码；8000 回退入口不受控 | 单一共享口令，无法按人撤销；8000 仅作回退，**内测结束后应关闭公网 8000** |
| **HTTPS 为自签** | 443 已启用自签证书（TLSv1.3） | 浏览器会告警；无公共信任链，不是生产级 HTTPS |
| **SQLite 单写** | 并发写会排队（timeout 10s） | 单人演示无影响，多用户会卡 |
| **知乎 CLI 依赖** | 必须装在对路径，且凭据在 keychain | 无头服务器要单独解决 |
| **无监控** | 只有 systemd 的 `Restart=always` | 崩了会重启，但没人知道 |

---

## 七、常见问题

**Q：任务一直 queued 不动**
看 `journalctl -u zhijian -f`。多半是 `PIPELINE_MODE=real` 但知乎 CLI 调不通，
任务会在 `retrieving` 阶段失败，错误写在任务状态里。

**Q：真实模式很慢（20 秒+）**
正常。一次任务包含 1 次检索计划 + 4 次检索 + 1-2 次抽取 + 3 次关系判断。
**缓存能把它降到 0.1 秒**，所以别清 `_data/app.db`。

**Q：`_data/app.db` 能删吗**
能，但会丢所有任务和历史。想清空测试数据用 `python -c "from storage.database import reset_db; reset_db()"`。

**Q：前端页面 404**
先确认 `frontend/dist` 存在。后端只在目录存在时才挂载 `/app`。

**Q：改了 prompt 但结果没变**
缓存键包含 prompt 版本号。改 prompt 必须同时改
`EXTRACT_PROMPT_VERSION` / `MATCH_PROMPT_VERSION` 等常量，否则会命中旧缓存。

---

## 八、回滚

```bash
cd /opt/zhijian-search
git log --oneline -5          # 找上一个稳定 commit
git checkout <commit>
systemctl restart zhijian
```

数据库结构没做大版本迁移，回滚代码不会破坏数据。
如果将来加了迁移脚本，回滚要同步处理。

---

## 九、这个文档什么时候更新

**代码改动涉及以下任一项时必须更新本文件**：

```
启动方式 · 环境变量 · 目录布局 · 端口 · 依赖新增 · 部署步骤
```

不要把部署经验只写在聊天记录里——下一个人接手时找不到。
