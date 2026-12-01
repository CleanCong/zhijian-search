# 给 A 的跨模块反馈：KnowledgePackage 序列化后 `assert_ready()` 误报

反馈人：B（前端 / 生成侧）
时间：2026-12-02
优先级：P1（不阻塞当前 B 的实现，但会阻塞「在生成入口加 assert_ready 校验」）
涉及文件：`backend/models/knowledge.py`（A 的模型）、`data/samples/real_package.json`（A 的样例包）

## 一、现象

A 导出的真实样例包 `real_package.json` 里 `finalized=true`，但反序列化后调用 `assert_ready()` **失败**：

```
RuntimeError: finalize 之后 Evidence 或 Claim 引用关系发生变化，状态已过期，请重新 finalize()
```

实际上包内容没有任何变化，只是经过了 JSON 序列化 / 反序列化。

## 二、根因

`KnowledgePackage._finalized_fp` 用 `PrivateAttr` 声明：

```python
_finalized_fp: str | None = PrivateAttr(default=None)
```

Pydantic 的私有属性**不参与 `model_dump()` / `model_dump_json()` 序列化**。所以：

| 阶段 | `finalized` | `_finalized_fp` |
|---|---|---|
| `finalize()` 之后（内存里） | `True` | `8099d22857d3719a` |
| `model_dump_json()` → 再 `KnowledgePackage(**json)` | `True`（字段被序列化） | `None`（私有属性丢失） |

此时 `assert_ready()` 里 `_finalized_fp != _fingerprint()` 必然成立（`None != '8099...'`），误判成「状态已过期」。

实测输出：

```
finalized = True | _finalized_fp = None | current fp = 8099d22857d3719a
assert_ready: FAIL -> RuntimeError finalize 之后 Evidence 或 Claim 引用关系发生变化...
after JSON roundtrip: finalized= True fp= None
after re-finalize: fp= 8099d22857d3719a -> assert_ready: PASS
```

## 三、影响

- 当前 B 的生成入口**没有调用** `assert_ready()`（生成器只做 `validate_script` 自检），所以不影响现有链路。
- 但任务书 B2-5 第 ⑨ 条要求「通过 Script 模型校验 + **assert_ready()**」。如果后续在生成入口补上这个校验，真实包会被直接拒绝，主流程跑不通。
- 凡是「落库 → 读出 → 再校验」的场景都会踩到（C 的 SQLite 从 JSON 列还原 KnowledgePackage 同样受影响）。

## 四、建议修法（由 A 决定，B 不改 A 的代码）

三选一，按改动从小到大：

1. **把指纹改成可序列化字段**：去掉 `PrivateAttr`，改成普通字段 `_finalized_fp: str | None = None`（或正名 `finalization_fingerprint`），让它随 `model_dump_json()` 一起落库。最小改动，推荐。
2. **反序列化时恢复**：在 `model_validator(mode='after')` 里，若 `finalized=True` 且指纹缺失，用当前 `_fingerprint()` 回填——等于信任包内容，不再能识别「finalize 后又改了」，会削弱原有保护。
3. **显式重算入口**：文档约定「从存储读出后必须重新 `finalize()` 再 `assert_ready()`」，并把 `finalize()` 改成幂等。要求所有调用方记得做，容易漏。

我倾向方案 1：指纹本来就是包状态的一部分，落库是合理的，且不削弱「finalize 后变更检测」的能力。

## 五、B 侧当前的规避方式

- 生成器入口不调用 `assert_ready()`，避免误拒真实包；
- 测试里构造包时也不依赖 finalize 标志（`test_script_redlines.py` 显式不调 `finalize()`，因为 finalize 会按证据关系重算 `evidence_status`，把手工构造的状态冲成 insufficient）；
- `tests/test_generate_all_depths.py::test_finalized_package_passes_assert_ready_and_generates` 验证了「内存里正常 finalize 的包」assert_ready 通过且生成合法，把「包本身没问题」和「序列化丢指纹」两个事实区分开。

A 修复后，B 可以在生成入口补上 `assert_ready()` 校验，并补一条「序列化往返后仍通过」的回归测试。
