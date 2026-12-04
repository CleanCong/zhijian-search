# inference 演示路径（给 B 的操作步骤）

> 用途：14:00 联调时验证 `evidence / inference / unknown` 三态里的 **inference**
> 性质：**确定性测试路径**，验的是「grounding 判定 → API 契约 → 前端渲染」，
> 不是模型推断能力

## 一、为什么需要单独准备

真实包在自然提问下容易出 `evidence`（关系大多被采信）和 `unknown`（问包外），
但 `inference` 需要「有相关材料、又不构成直接支持」，自然触发不稳定。

现场临时找问题、调配置、等模型换措辞，会把联调时间耗光。所以固定一条路径。

## 二、固定参数（照抄即可）

```
知识包    kp_6407973743        猫为什么喜欢钻纸箱（26 Claim / 27 Evidence / 7 镜头）
任务      task_36fb3e94        已生成，带真实音频
问题      猫钻纸箱是因为每次体验不一样吗
预期      grounding = inference
          evidence_ids = []      ← 空
          claim_ids    = 8 条，全部属于当前包
```

为什么这条会是 inference：命中的 `cl_b1_006`「每次钻进去角度不同、体验不一样」
是 `disputed`，且没有可作为直接支持的有效 Evidence；其余命中 Claim 多为
`insufficient`。按当前判定规则落 inference。

## 三、启动（隔离进程，不要用在正式演示）

```bash
cd backend
PIPELINE_MODE=mock TTS_ENABLED=0 DIALOGUE_ENABLED=1 LLM_DISABLED=1 \
  python3 -m uvicorn main:app --port 8037
```

**`LLM_DISABLED=1` 只用于这条验证路径。** 它让答案变成固定降级文案，
好让断言可重复；正式演示环境不要带这个变量。

## 四、B 的操作步骤

| 步骤 | 操作 | 预期结果 |
|---|---|---|
| 1 | 打开 `http://127.0.0.1:8037/app/?task_id=task_36fb3e94` | 知识包正常加载，7 个镜头都在 |
| 2 | 在追问框输入「猫钻纸箱是因为每次体验不一样吗」并提交 | 请求成功（200） |
| 3 | 看答案区徽章 | 显示**推断**，不是「有依据」 |
| 4 | 看警示文案 | 「这是基于已有材料的推断，不是已证实的事实。」 |
| 5 | 看证据区 | **不出现**支持性 Evidence 列表（`evidence_ids` 为空） |
| 6 | 看依据区 | 能看到可参考的 Claim 列表（8 条） |
| 7 | 记录结果 | 截图或录屏，标注入参（包 ID + 问题） |

## 五、一条命令代替手工点击（可选）

```bash
cd frontend
node scripts/verify-inference.mjs \
  "http://127.0.0.1:8037/app/?task_id=task_36fb3e94" \
  "猫钻纸箱是因为每次体验不一样吗"
```

需要 Edge 开调试端口：

```bash
msedge.exe --remote-debugging-port=9222 --user-data-dir=C:/tmp/edge-m3 --headless=new about:blank
```

C 侧已跑过：**5/5 PASS**（请求成功 / 徽章推断 / 推断警示 / 无证据列表 / 有 Claim 依据）。

## 六、做完要恢复

```bash
# 1. 停掉隔离进程（8037），不要让 LLM_DISABLED 留在演示环境
# 2. 用正常配置起服务，复验一次真实模型
curl -s -X POST http://127.0.0.1:{端口}/api/v1/packages/kp_6407973743/questions \
  -H "Content-Type: application/json" -d '{"question":"猫为什么喜欢钻纸箱"}'
```

预期：`grounding=evidence`，答案不是降级文案（不含「暂不可用」）。

C 侧已复验：真实模型正常出答案，6 条证据，非降级文案。

## 七、边界说明（联调时请照此表述）

```
这条路径证明    判定能产出 inference、API 契约正确、前端三态渲染正确
这条路径不证明  模型在材料不足时能写出好的推断
后者            不在本次验收范围，已有记录如实标注为「未覆盖」
```

## 八、顺带说明：追问 Trace 现在怎么查

追问记录以**知识包**为键（一个包可能被多个任务复用）。之前只能按任务 ID 查，
数据在库里却查不到，现场没法解释「为什么判 inference」。现在：

```bash
curl http://127.0.0.1:8037/api/v1/generations/kp_6407973743/trace
```

返回该包所有追问的阶段、grounding、依据 ID 和 reason。
任务 Trace 不受影响，仍按 `task_id` 查。
