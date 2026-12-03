# A · M2 待办核对

> 核对时间：2026-12-03　｜　依据：仓库 `b3b0d73` 的实际代码
> 范围：只讲 A 这条线

---

## 一、总判断

```
任务书方向      通过（五项工作拆得清楚）
评估脚本        有实质缺陷，必须先修
数据交付        仓库里没找到
最终报告        未提交
```

**问题性质**：口径错了，跑出来的数字就是废的。所以先修脚本，再跑数据。

---

## 二、必须先修：evaluate_matcher.py 的两层统计

### 现在的代码

`backend/evaluate_matcher.py`：

```python
# 第 17 行
LABELS = ("supports", "refutes", "supplements", "mentions", "no_relation")
PREDICTION_LABELS = (*LABELS, "not_retrieved", "abstain")

# 第 41 行：混淆矩阵 5 类
matrix = {gold: {prediction: 0 for prediction in PREDICTION_LABELS} for gold in LABELS}

# 第 58 行：未召回直接判错
is_correct = prediction == gold
correct += is_correct

# 第 68 行：5 类都算指标
for label in LABELS: ...

# 第 76 行：macro 除以 5
sum(float(per_class[label][metric]) for label in LABELS) / len(LABELS)
```

### 为什么是问题

`no_relation` 不是分类器的输出类别。模型只出四个标签：

```
supports / refutes / supplements / mentions
```

把它放进分类指标，会连锁产生四个后果：

```
① 分子恒为 0    模型不可能预测 no_relation
② 分母是 3 条    样本本来就少
③ 得到 P/R/F1=0  这个 0 是假的
④ macro 除 5     假 0 被算进平均，拖低整体
```

**而真相是**：那 3 条标注为 `no_relation` 的样本，未召回**恰恰是正确结果**——
它们本来就该被排除在候选之外。

M1 报告里的 `macro F1 0.5031` 就是被这个不存在的类别拖低的。

### 修法：拆成两层，不是把第五类藏起来

```python
# ---------- 第一层：检索 ----------
retrieval = {
    "should_exclude": 3,           # 标注为 no_relation
    "correctly_excluded": 3,       # 未召回 → 正确排除
    "wrongly_retrieved": 0,        # 召回了还判成某关系 → 误召回
    "positive_total": 33,          # 标注为应建立关系的
    "positive_recalled": 31,
    "positive_recall": 0.939,
}

# ---------- 第二层：分类 ----------
CLASSIFIER_LABELS = ("supports", "refutes", "supplements", "mentions")

matrix = {g: {p: 0 for p in CLASSIFIER_LABELS} for g in CLASSIFIER_LABELS}
# 4×4，无 no_relation 行，无 not_retrieved 列

# 只统计已召回的正关系样本
for item in items:
    if item["gold"] == "no_relation":
        continue                      # 不进分类层
    if item["prediction"] == "not_retrieved":
        continue                      # 没召回，不进分类层（在检索层已计）
    matrix[item["gold"]][item["prediction"]] += 1

# macro 除以 4，不是 5
macro_f1 = sum(per_class[l]["f1"] for l in CLASSIFIER_LABELS) / 4
```

### 验收标准

```
[ ] 混淆矩阵是 4×4
[ ] 四类各自 P/R/F1
[ ] no_relation 未召回 出现在 correctly_excluded，不出现在错误计数
[ ] macro F1 除以 4
[ ] 检索层与分类层的数字分开报，不混在一起
[ ] 不给单一 accuracy（那个数把两层问题混算了）
```

### 顺带说明

`not_retrieved` 也不能进混淆矩阵的列。它不是"模型判错了"，是"根本没送到模型面前"。
这是检索层的事，不是分类层的。

---

## 三、数据交付

### 3.1 扩充标注集

```
任务书要求的路径    data/annotations/
实际情况            目录不存在
仓库现有            data/m1_relation_annotations.json（M1 那份，36 条）
```

所以「59 条、17 条 supplements」目前是口头数字，仓库里对不上。

**要求**：把扩充后的标注文件提交上来。如果放在别处，说明路径。

### 3.2 评估报告

```
任务书要求的路径    docs/team/阶段二/A-M2-评估报告.md
实际情况            不存在
```

M2 任务书第七节列了交付物清单，这部分没交。

**报告里要有**：

```
· 样本构成（分类型数量）
· 检索层：正确排除 / 误召回 / 正样本召回率
· 分类层：四类 P/R/F1 + 4×4 混淆矩阵
· 与 M1 那版对比：哪些类别变好、哪些变差
· 至少 3 条错误案例的逐条分析（原文 + 判断 + 理由）
```

### 3.3 关于"92.6% 正样本召回率"

这个数字如果来自 `candidate_retrieval` 那段，要注意它的口径：

评估脚本用的是**人工标注的材料池**构造候选，不是生产环境的完整检索结果。

所以它测的是「在这个池子里，该召回的都召回了」，**不等于生产检索的召回率**。

报告里要写清楚这个限制，否则读的人会以为是端到端召回率。

---

## 四、真实预测需要 key

分类层的指标依赖真实预测。没有 key 就全是 `abstain`，指标没意义。

**M1 已经踩过一次**：当时 31 对全部 abstain，原因不是没凭据，
是 `.env` 里的 key 没被评估脚本加载。

**这次先确认**：

```
[ ] 脚本读的是环境变量 DEEPSEEK_API_KEY，不是硬编码路径
[ ] 跑之前确认 key 已加载（打印 key 长度，不要打印值）
[ ] 如果 abstain 比例超过 20%，先查 key 和网络，不要直接出报告
```

key 怎么配：自己申请一个（DeepSeek 注册送额度，几块钱够跑完 M2）。
**不要问别人要 key，也不要把 key 写进仓库。**

---

## 五、不要做的事

```
✗ 调 0.80 / 0.60 阈值来提分
  样本不到 50 条，调完不知道是真变好还是过拟合

✗ 删掉困难样本
  那是自欺欺人，问题还在

✗ 在修好两层统计前出"最终报告"
  口径错的话，报告里的每个数字都要重来

✗ 只报总 accuracy
  那个数混合了检索层的漏召回和分类层的错判
```

---

## 六、建议顺序

```
第 1 步  改 evaluate_matcher.py 的两层统计
         纯代码，不依赖任何数据，现在就能做

第 2 步  配 key，确认能出真实预测（abstain < 20%）

第 3 步  跑扩充标注集，出报告

第 4 步  重点看 supplements 那 4 条错 2 条
         —— 样本扩充后还错不错，才是真结论
```

---

## 七、一句话

> 脚本口径错了，跑出来的数越漂亮越危险。
> 先修统计逻辑，再跑数据，最后写结论。
> 如果 supplements 还是差，就说差——**报告的价值是"说清问题在哪"，不是"数字好看"**。
