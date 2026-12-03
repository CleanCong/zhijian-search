# 给 A · M2 交付与待办

> 2026-12-03　｜　依据仓库 `ec02ada` 的实际代码与文件
> 这份是完整的，看完不需要再翻别的

---

## 一、总判断

```
任务书方向      通过
评估脚本        有实质缺陷，必须先修
数据交付        仓库里没找到
最终报告        未提交
```

**顺序不能反**：口径错了，跑出来的数越漂亮越危险。

---

## 二、必读：评估脚本的两层改造

### 2.1 现在的问题

`backend/evaluate_matcher.py`：

```python
LABELS = ("supports", "refutes", "supplements", "mentions", "no_relation")
is_correct = prediction == gold        # no_relation 未召回 → 判错
for label in LABELS: ...               # 五类都算指标
sum(...) / len(LABELS)                 # macro 除以 5
```

`no_relation` 不是分类器的输出类别——模型只出四个标签。

把它当第五类算指标，会连锁产生四个后果：

```
① 分子恒为 0        模型不预测 no_relation
② 分母是 3 条        样本本来就少
③ 得到 P/R/F1 = 0    这个 0 是假的
④ macro 除 5         假 0 进平均，拖低整体
```

**M1 报告的 `macro F1 0.5031` 就被这个不存在的类别拖低了。**

### 2.2 改成两层

**第一层：检索**

```python
retrieval = {
    "should_exclude": 3,          # 标注为 no_relation
    "correctly_excluded": 3,      # 未召回 → 正确排除
    "wrongly_retrieved": 0,       # 召回还判了关系 → 误召回
    "positive_total": 33,         # 标注为应建立关系
    "positive_recalled": 31,
    "positive_recall": 0.939,
}
```

判定规则：

| 标注 | 实际 | 记为 |
|---|---|---|
| `no_relation` | 未召回 | ✅ 正确排除 |
| `no_relation` | 召回，判成某关系 | ❌ 误召回 |
| 四种关系之一 | 未召回 | ❌ 正样本漏召回 |
| 四种关系之一 | 召回 | ✅ 进分类层 |

**第二层：分类**

```python
CLASSIFIER_LABELS = ("supports", "refutes", "supplements", "mentions")

# 4×4，不含 no_relation 行，不含 not_retrieved 列
matrix = {g: {p: 0 for p in CLASSIFIER_LABELS} for g in CLASSIFIER_LABELS}

for item in items:
    if item["gold"] == "no_relation":
        continue                 # 不进分类层
    if item["prediction"] == "not_retrieved":
        continue                 # 已在检索层计过
    matrix[item["gold"]][item["prediction"]] += 1

macro_f1 = sum(per_class[l]["f1"] for l in CLASSIFIER_LABELS) / 4
```

**`not_retrieved` 不能出现在混淆矩阵的列里**——它不是"判错了"，
是"没送到模型面前"，属于检索层。

---

## 三、交付物（五项）

```
[ ] 1. 修改后的 evaluate_matcher.py

[ ] 2. 自动化测试，覆盖四件事：
       · no_relation 未召回 → 正确排除，不计错误
       · 正样本漏召回 → 检索层可见，不进分类层
       · 四类分类指标正确
       · macro 按四类平均

[ ] 3. 扩充后的标注集
       路径：data/annotations/（目录现在不存在）
       或者说明实际放在哪

[ ] 4. 用真实模型预测跑出的评估报告
       路径：docs/team/阶段二/A-M2-评估报告.md（现在不存在）

[ ] 5. 至少三个错误案例分析
       每个含：原文 + 模型判断 + 人工标注 + 理由
```

---

## 四、验收标准

```
[ ] 混淆矩阵是 4×4
[ ] 四类各自 P/R/F1
[ ] no_relation + 未召回 出现在 correctly_excluded
[ ] macro F1 除以 4
[ ] 检索层与分类层分开报，数字不混
[ ] 不给单一 accuracy（混合了两层的问题）
[ ] 报告里说明「标注材料池评估 ≠ 生产环境完整检索召回率」
```

**最后一条容易漏**：评估用的是人工标注的材料池，不是生产检索结果。
算出来的召回率是「池内召回」，不能当端到端召回率报出去。

---

## 五、真实预测：先确认 key 加载了

M1 踩过这个坑：31 对全部 `abstain`，当时以为是"模型判断不了"，
**实际是 `.env` 里的 key 没被评估脚本加载**。

跑之前先加一行：

```python
print(f"key 长度: {len(os.environ.get('DEEPSEEK_API_KEY', ''))}")
```

长度是 0 就先解决加载，别继续跑。

**判断标准**：abstain 比例超过 20%，先查 key 和网络，别急着出报告。

key 怎么配：自己申请（DeepSeek 注册送额度，几块钱够跑完 M2）。
不要问别人要，不要把 key 写进仓库。

---

## 六、不允许的做法

```
✗ 调 0.80 / 0.60 阈值提分
  样本不到 50 条，调完不知道是真变好还是过拟合

✗ 删困难样本（尤其 supplements 那几条错的）
  自欺欺人，问题还在

✗ 只报 accuracy
  混合了检索层漏召回和分类层错判

✗ 用 abstain 当分类成绩
  abstain 占满说明 key 没加载，不是模型不确定
```

---

## 七、建议顺序

```
第 1 步  改 evaluate_matcher.py（纯代码，不依赖数据，现在就能做）
第 2 步  配 key，确认 abstain < 20%
第 3 步  跑扩充标注集
第 4 步  出报告，重点看 supplements 扩充后还错不错
```

**第 1 步不依赖任何人，可以先做。**

---

## 八、C 会帮你什么

```
✓ 检查混淆矩阵是不是 4×4
✓ 检查 macro 是不是除 4
✓ 检查 no_relation 有没有混进分类层
✓ 跑你写的测试
✓ 核对报告里的数字和图能否对上
```

**不代替你判断「supplements 为什么差」**——那是你的分析。

---

## 九、一句话

> 口径错了，数越漂亮越危险。
> 先拆两层，再跑数据，最后写结论。
> 如果 supplements 还是差，就说差——**报告的价值是说清问题在哪，不是数字好看**。
