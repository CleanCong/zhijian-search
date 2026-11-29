# 前端脚手架配置（C 提供，B 直接抄）

> 这几个文件由 C 维护，B 不要自行改协议相关的部分。
> 后端地址、proxy 规则、类型生成命令变更时找 C。

---

## 1. package.json

```json
{
  "name": "vibe-science-frontend",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview",
    "gen:types": "openapi-typescript http://127.0.0.1:8000/openapi.json -o src/types/api.ts",
    "check:types": "tsc --noEmit"
  },
  "dependencies": {
    "react": "^18.3.1",
    "react-dom": "^18.3.1"
  },
  "devDependencies": {
    "@types/react": "^18.3.12",
    "@types/react-dom": "^18.3.1",
    "@vitejs/plugin-react": "^4.3.4",
    "openapi-typescript": "^7.4.4",
    "typescript": "^5.6.3",
    "vite": "^5.4.11"
  }
}
```

**两个命令必须保留**：

| 命令 | 用途 |
|---|---|
| `npm run gen:types` | 从后端 OpenAPI 生成 `src/types/api.ts` |
| `npm run check:types` | 提交前确认类型没坏 |

---

## 2. vite.config.ts

```ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // 开发期把 /api 转到后端，避免跨域
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    // 产物给 FastAPI 挂载，不需要 hash 前缀
    outDir: 'dist',
    sourcemap: false,
  },
})
```

**关键点**：`/api` 前缀必须保留，不要重写成 `/v1` 之类。后端所有接口都在 `/api/v1/*` 下。

---

## 3. tsconfig.json

```json
{
  "compilerOptions": {
    "target": "ES2020",
    "useDefineForClassFields": true,
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "resolveJsonModule": true,
    "isolatedModules": true,
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noFallthroughCasesInSwitch": true,
    "baseUrl": ".",
    "paths": { "@/*": ["src/*"] }
  },
  "include": ["src"]
}
```

`strict: true` 别关——类型检查是这套方案唯一能提前发现契约不一致的手段。

---

## 4. 类型生成流程

```bash
# 1. 先起后端
cd backend && uvicorn main:app --reload --port 8000

# 2. 另开一个终端生成类型
cd frontend && npm run gen:types

# 3. 后端改了字段，重跑第 2 步，然后
npm run check:types        # 编译期就能发现哪里对不上
```

**约定**：

| 规则 | 说明 |
|---|---|
| `src/types/api.ts` 是生成物 | 不手工编辑，不进 code review 重点 |
| 业务便利类型单独放 | 如 `src/types/ui.ts`，必须 `extends` 生成类型，不能重写字段 |
| 改过后端 models 的 PR | 必须附重新生成的 `api.ts` |

---

## 5. API 客户端约定

```ts
// src/api/client.ts
const BASE = '/api/v1'

export interface ApiResponse<T> {
  success: boolean
  data: T | null
  error: { code: string; message: string; retryable: boolean } | null
  request_id: string
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  const body: ApiResponse<T> = await res.json()

  if (!body.success) {
    // 按 code 分支，不要解析 message 文本
    throw Object.assign(new Error(body.error?.message ?? '请求失败'), {
      code: body.error?.code,
      retryable: body.error?.retryable,
      requestId: body.request_id,
    })
  }
  return body.data as T
}
```

**三点必须遵守**：

1. 只判断 `success`，不判断 HTTP 状态码（业务错误也返回 200）
2. 出错时**按 `error.code` 分支**，不要去匹配 message 里的文字
3. 报错时把 `request_id` 一起告诉后端，能直接定位日志

---

## 6. 生产构建与挂载

```bash
cd frontend && npm run build      # 产出 frontend/dist
```

后端 `main.py` 已经写好了挂载逻辑：

```python
FRONTEND_DIST = Path(__file__).parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/app", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
```

所以构建完成后：

```
http://127.0.0.1:8000/app/     ← 前端页面
http://127.0.0.1:8000/api/v1/  ← 同源接口，无跨域
```

**MVP 不用 react-router**：只有 Home / Result 两个页面，用状态切换即可。
上路由就要处理 SPA fallback，多一处出错点。

如果将来确实要加路由，需要把挂载改成自定义 404 回退到 `index.html`——**改之前先找 C**。

---

## 7. 目录对齐

```
frontend/
├── package.json          ← 本文第 1 节
├── vite.config.ts        ← 本文第 2 节
├── tsconfig.json         ← 本文第 3 节
├── index.html
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── types/api.ts      ← 生成物
    ├── api/client.ts     ← 本文第 5 节
    ├── components/...
    └── pages/...
```

---

## 8. 联调检查清单

B 开工第一天按这个顺序验：

| # | 检查 | 命令 / 地址 |
|---|---|---|
| 1 | 后端活着 | `curl http://127.0.0.1:8000/api/v1/health` |
| 2 | OpenAPI 可访问 | 浏览器打开 `/openapi.json` |
| 3 | 类型能生成 | `npm run gen:types` 不报错 |
| 4 | proxy 通 | 前端 `fetch('/api/v1/health')` 能拿到数据 |
| 5 | 能创建任务 | `POST /api/v1/generations` 返回 task_id |
| 6 | 能拿到结果 | 轮询到 completed 后 `/result` 有 package 和 script |

第 4 步最容易出问题：`vite.config.ts` 里的 proxy 没配好，前端会拿到 404 而不是数据。
