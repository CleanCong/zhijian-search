# A · evaluate_matcher.py 两层改造任务

> 2026-12-03　｜　由 C 提出的验收口径，**执行由 A 负责**
> 这个脚本属于 Matcher 业务评估，归 A；C 只定义口径和检查结果

---

## 一、为什么要改

现在的 `evaluate_matcher.py` 把 `no_relation` 当成了分类器的第五个输出类别：

```python
LABELS = ("supports", "refutes", "supplements", "mentions", "no_relation")
is_correct = prediction == gold        # no_relation 未召回 → 判错
for label in LABELS: ...               # 五类都算指标
sum(...) / len(LABELS)                 # macro 除以 5
```

**问题在于**：RelationClassifier 只输出四个标签，永远不会预测 `no_relation`。

所以：

```
分子恒为 0          → P/R/F1 全 0
这个 0 是假的        → 那 3 条"未召回"其实是正确排除
但它进了 macro 平均  → 把 M1 的 macro F1 拉低
```

M1 报告的 `macro F1 0.5031` 里有这个假 0 的影响。

---

## 二、改成两层，不是把第五类藏起来

### 第一层：检索

评的是「该给模型看的材料，给到了吗」。

```python
retrieval = {
    # 标注为 no_relation 的样本
    "should_exclude": 3,
    "correctly_excluded": 3,      # 未召回 → 正确排除
    "wrongly_retrieved": 0,       # 召回还判了关系 → 误召回

    # 标注为应建立关系的样本
    "positive_total": 33,
    "positive_recalled": 31,
    "positive_recall": 0.939,
}
```

**判定规则**：

| 标注 | 实际 | 记为 |
|---|---|---|
| `no_relation` | 未召回 | ✅ `correctly_excluded` |
| `no_relation` | 召回，判成某关系 | ❌ `wrongly_retrieved` |
| 四种关系之一 | 未召回 | ❌ 正样本漏召回 |
| 四种关系之一 | 召回 | ✅ 进分类层 |

### 第二层：分类

评的是「给到模型之后，分对了吗」。

```python
CLASSIFIER_LABELS = ("supports", "refutes", "supplements", "mentions")

# 4×4，不含 no_relation 行，不含 not_retrieved 列
matrix = {g: {p: 0 for p in CLASSIFIER_LABELS} for g in CLASSIFIER_LABELS}

for item in items:
    if item["gold"] == "no_relation":
        continue                     # 不进分类层
    if item["prediction"] == "not_retrieved":
        continue                     # 没召回，已在检索层计过
    matrix[item["gold"]][item["prediction"]] += 1

# macro 除以 4
macro_f1 = sum(per_class[l]["f1"] for l in CLASSIFIER_LABELS) / 4
```

**`not_retrieved` 不能出现在混淆矩阵的列里**——它不是"模型判错了"，
是"根本没送到模型面前"。这是检索层的事。

---

## 三、交付物（五项）

```
[ ] 1. 修改后的 evaluate_matcher.py
[ ] 2. 自动化测试，覆盖这四件事：
       · no_relation 未召回 → 计为正确排除，不计为错误
       · 正样本漏召回 → 在检索层可见，不进分类层
       · 四类分类指标正确
       · macro 按四类平均
[ ] 3. 扩充后的标注集（放到 data/annotations/ 或说明实际路径）
[ ] 4. 用真实模型预测跑出的评估报告
[ ] 5. 至少三个错误案例分析（原文 + 判断 + 理由）
```

---

## 四、验收标准

```
[ ] 混淆矩阵是 4×4
[ ] 四类各自 P/R/F1
[ ] no_relation + 未召回 出现在 correctly_excluded
[ ] macro F1 除以 4
[ ] 检索层与分类层分开报，数字不混在一起
[ ] 不给单一 accuracy（那个数混合了两层的问题）
[ ] 报告里说明「标注材料池评估 ≠ 生产环境完整检索召回率」
```

**最后一条容易漏**：评估用的是人工标注的材料池，不是生产检索的完整结果。
所以算出来的召回率是「池内召回」，不能当成端到端召回率报出去。

---

## 五、不允许的做法

```
✗ 调 0.80 / 0.60 阈值来提分
  样本不到 50 条，调完不知道是真变好还是过拟合

✗ 删掉困难样本（尤其是 supplements 那几条错的）
  那是自欺欺人

✗ 只报 accuracy
  那个数把检索层漏召回和分类层错判混算了

✗ 用 abstain 结果当分类成绩
  没有真实 API 预测时，abstain 占满说明 key 没加载，
  不是"模型不确定"
```

---

## 六、M1 踩过的坑，这次别再踩

M1 评估时 31 对全部 `abstain`，当时以为是"模型判断不了"。

**实际原因**：`backend/.env` 里的 key 没被评估脚本加载。

**这次跑之前先确认**：

```python
# 打印 key 长度，不要打印值
print(f"key 长度: {len(os.environ.get('DEEPSEEK_API_KEY', ''))}")
```

如果长度是 0，先解决加载问题，不要继续跑。

**判断标准**：abstain 比例超过 20% 就先查 key 和网络，别急着出报告。

---

## 七、做完之后

把四项交付交上来，C 负责：

```
[ ] 检查混淆矩阵是不是 4×4
[ ] 检查 macro 是不是除 4
[ ] 检查 no_relation 有没有混进分类层
[ ] 跑一遍你写的测试
[ ] 核对报告里的数字和图能否对上
```

**不代替你判断「supplements 为什么差」**——那是你的分析。

---

## 八、一句话

> 口径错了，跑出来的数越漂亮越危险。
> 先拆两层，再跑数据，最后写结论。
> 如果 supplements 还是差，就说差——**报告的价值是「说清问题在哪」，不是「数字好看」**。
