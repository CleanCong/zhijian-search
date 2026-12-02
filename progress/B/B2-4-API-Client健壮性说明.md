# B2-4 · API Client 健壮性说明

> 阶段二 M2 / P2。目标：失败不被当成功，错误可区分、用户能看懂、可追踪、可重试。
> 实现位置：`frontend/src/api/client.ts`。协议相关部分（`BASE` / `ApiResponse<T>` / `request(path, init)`）保持 C 原约定不变。

## 一、七种情况的处理

| 情况 | 错误类型 `kind` | `code` | 可重试 | 用户看到的文案 |
|---|---|---|---|---|
| HTTP 非 2xx | `http` | 后端 code 或 `HTTP_{status}` | 5xx/429 为 true，其余 false | 优先用错误码映射；否则「请求失败（HTTP xxx）」 |
| 后端 JSON 错误（`success=false`） | `business` | 后端 code | 原样透出 `error.retryable` | 按码映射中文；未知码保留后端 message |
| 非 JSON 响应（2xx） | `protocol` | `INVALID_RESPONSE` | true | 服务返回了无法解析的响应，请稍后重试 |
| 网络失败 | `network` | `NETWORK_ERROR` | true | 网络连接失败，请检查网络后重试 |
| 超时 | `timeout` | `TIMEOUT` | true | 请求超时，请检查网络后重试 |
| `data` 为 null / 缺失 | `empty` | `EMPTY_DATA` | true | 服务没有返回数据，请重试 |
| `request_id` 追踪 | 所有类型都带 | — | — | 从响应体提取；网络/超时无值时不伪造 |

**非 2xx 一律失败**：即使响应体伪装成 `success=true`，也先按 HTTP 状态抛错，杜绝「失败被当成功」。

## 二、关键实现点

- `ApiError`：`kind` 分类、`code` 保留后端码、`retryable` 决定是否显示重试、`requestId` 供排查、`status` 记录 HTTP 状态、`serverMessage` 保留后端原文。
- `FRIENDLY_MESSAGES` 覆盖 `backend/api/errors.py` 全部错误码 + 契约错误码；未知码保留后端原文，不丢失信息。
- 超时用 `AbortController` + `RequestOptions.timeoutMs`（默认 15 秒）。调用方自带 `signal` 时合并处理，主动取消归入 `network/ABORTED`，不误报超时。
- 新增工具函数：`isRetryable(error)`、`requestIdOf(error)`，供 UI 后续显示重试按钮和追踪 ID。
- 成功路径仍返回 `data`，`getGeneration` / `getResult` / `getTraceBudget` 等调用方无需改动。

## 三、验证

- 新增 `frontend/tests/api-client.test.ts`，`npm run test:client`：**12/12**。
  覆盖成功、HTTP 503 伪装成功、HTTP 404 非 JSON、业务错误、不可重试错误、非 JSON、缺 `success`、`data=null`、网络失败、超时、调用方取消、未知错误码。
- 回归：`test:completeness` 24/24、`test:source` 9/9、`test:display` 6/6、`check:types`、`build` 全过。
- `package.json` 新增 `test:client` 脚本。

## 四、未做 / 边界

- 没有自动重试循环：只暴露 `retryable`，由 UI 决定何时重试，避免重复创建生成任务。
- 没有修改 OpenAPI 生成物 `src/types/api.ts`，也没有改 C 的接口形状。
- Trace 失败的上层展示仍由 B-Q1 降级逻辑负责；本层只提供可区分的错误对象。

## 状态

未提交 / 未推送，按用户节奏统一处理。
