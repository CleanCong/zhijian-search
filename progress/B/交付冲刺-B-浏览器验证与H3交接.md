# 最终交付冲刺 · B 侧浏览器验证与 H3 交接

> 交付：2026-12-05　｜　负责人：冯——前端
> 依据：`docs/team/冲刺任务书/B.md`、`docs/team/最终交付冲刺.md`、`docs/team/交付冲刺-inference演示路径.md`
> H3 = B → C 的交接：浏览器验收结果 + 问题清单 + 演示确认

---

## 一句话结论

**本机复核范围内，演示可以稳定完成**：真实包三态追问 5/5、公网真实主流程 8/8、真实音频与 Scene 时间轴对齐 8/8、来源链接 15/15 合法可点；**唯一阻塞项是公网部署仍是旧版本**（`dialogue=false`、知识包三字段为空），需 C 更新部署后再做公网三态终验。

---

## 一、14:00 联调要确认的三件事

| # | 要求 | 实际结论 | 证据 |
|---|---|---|---|
| 1 | 真实包上三态都显示正确 | ✅ 本机隔离进程 5/5：evidence 有依据并渲染 3 条证据；inference 显示「推断」+ 警示、证据列表 0 条；unknown 来源 0 条；3 次真实 `/questions` 请求 | `frontend/scripts/verify-dialogue.mjs` |
| 2 | 真实音频能播、时间轴对得上 | ✅ 公网真实任务 `task_994019c0`：4 帧 `audio.duration` vs `audio_duration_ms` 偏差全 0ms；窗口=音频时长、帧间连续；音频末尾→切帧 **18ms**；真实鼠标点击后音频确实推进 | `verify-1d.mjs` 8/8、`verify-delivery.mjs` 8/8 |
| 3 | 来源链接能打开 | ✅ 展开来源后 15 个链接全部 `http(s)`，纯 `href + target=_blank`，无 `onClick`、不触发新检索 | `verify-delivery.mjs` |

**关于「7 个镜头」**：C 的固定包 `kp_6407973743` / 任务 `task_36fb3e94` 的数据文件**不在本机**（本地库只有 `kp_mock_001`），所以 7 镜头路径无法在 B 侧独立复核；采信 C 的部署记录（7 镜头、5 帧真实合成 + 2 帧缓存、76.7s、重启可读）。B 侧用公网另一个真实任务验证了同一条主链路。

**关于 inference 固定路径**：按队长的边界执行——`LLM_DISABLED=1` 下证明的是「判定 → 契约 → 渲染」，**不证明模型推断能力**，不把「文本像推断」当验收标准。本机复核使用 `kp_mock_001` 上的同一三态断言，结果与 C 的 5/5 一致；猫包的固定问题未在本机跑，采信 C 记录。

---

## 二、浏览器验证记录（均为真实 Edge + CDP）

| 场景 | 地址 | 结果 |
|---|---|---|
| 公网真实主流程 | `http://47.238.165.6:8000/app/?task_id=task_994019c0` | **8/8 PASS**：真实任务标识、22 条 Claim、15 个来源链接、4 帧时间轴、平台音频 URL 可解码（readyState=4）、跨帧切换、播放推进 0→1.38s、控制台 0 错误 |
| 公网时间轴对齐 | 同上（`TASK_ID` 环境变量） | **8/8 PASS**：4 段音频时长偏差 0ms、窗口连续、末帧闭合、切帧延迟 18ms |
| 本机三态追问 | `http://127.0.0.1:5174/?task_id=task_a912b27a`（隔离进程 8037） | **5/5 PASS**：三态渲染正确 + 3 次真实请求 |
| 固定交互 | 本地前端 | **7/7 PASS**（M3 已交付，本轮未重跑） |

真实问题复跑：`猫为什么喜欢钻纸箱` → `task_994019c0` / `kp_6444785484`，状态 completed、warnings 空、脚本为真实内容（非降级文案）。**主演示环境未带 `LLM_DISABLED`**。

---

## 三、问题清单（H3 → C）

| 级别 | 问题 | 影响 | 建议 |
|---|---|---|---|
| **P0** | 公网部署仍是旧版本：`health.features.dialogue=false`，真实包 glossary/analogy/related_questions 全空、争议 0 | 公网上无法演示三态追问和 M3 知识展示；H2「真实响应」交接未完成 | C 按最新 `main` 重新部署，并确认 `DIALOGUE_ENABLED=1`；部署后复跑 `verify-dialogue.mjs` 指向公网 |
| P1 | 固定猫包 `kp_6407973743` 数据不在本机，B 无法独立复核 7 镜头路径 | H3 的第 2 项只能引用 C 的记录 | 若需要 B 独立签认 7 镜头，请把该包所在 DB 或可访问地址给 B |
| P2 | 验收脚本用 `element.click()` 触发播放时，无头 Edge 因「非用户手势」拒绝 `audio.play()` | 表现为 UI 显示播放态但 `currentTime` 不动，容易误判成播放器缺陷 | 已修 `verify-delivery.mjs` 与 `verify-1d.mjs`：改用 CDP `Input.dispatchMouseEvent` + 滚动到按钮后取坐标。**产品代码无需改** |
| 遗留 | M2 密钥轮换未闭环（`is_configured()=True` 只说明 key 非空） | 不影响演示，但交付文档不能写成「已轮换」 | C / 负责人确认 |
| 技术债 | A 的词面检索相关性、grounding 措辞守卫 | 不影响本次验收 | 交付后再评估 |

---

## 四、边界声明（联调时照此表述）

```
1. B 只展示后端返回的 grounding / evidence_ids / claim_ids，不判定、不拼接、不生成答案。
2. inference 固定路径用降级文案，验证的是链路与渲染，不是模型推断能力。
3. unknown 不编来源；evidence_ids 为空时不渲染支持性证据列表——按后端返回走。
4. 来源 URL 只跳转查看，不触发新检索；关联问题只进包内追问，不建新任务。
5. M3 已冻结，本轮只修阻塞问题，未改 grounding 语义、未做大规模 UI 重构。
```

---

## 五、复现命令

```bash
# 本机隔离进程（仅用于确定性三态验证，不要用于正式演示）
cd backend
PIPELINE_MODE=mock TTS_ENABLED=0 DIALOGUE_ENABLED=1 LLM_DISABLED=1 \
  python -m uvicorn main:app --port 8037
cd ../frontend && VITE_API_TARGET=http://127.0.0.1:8037 npm run dev -- --port 5174

cd scripts
node verify-dialogue.mjs "http://127.0.0.1:5174/?task_id=task_a912b27a"
node verify-delivery.mjs "http://47.238.165.6:8000/app/?task_id=task_994019c0"
TASK_ID=task_994019c0 node verify-1d.mjs "http://47.238.165.6:8000/app/?task_id=task_994019c0"
```

---

## 六、同步完成的动作

- M3 联合签认已**回签 B**（`docs/team/阶段二/M3-联合签认.md`），A 待回签。
- 前端回归：`check:types` + 10 组测试 99/99 + 生产构建通过。
- 新增 `frontend/scripts/verify-delivery.mjs`；修正两个 CDP 脚本的播放触发方式。
