# A · M2 Matcher 评估报告

> 日期：2026-12-03　｜　状态：标注集与两层评估入口已整理；指标待运行环境放行后补齐
> 范围：仅评估 Matcher 关系分类质量，不包含 M3 延期功能。

## 一、样本与范围

`data/annotations/m2_relation_annotations.json` 共 **48 对**：

| 关系 | 条数 |
|---|---:|
| supports | 18 |
| refutes | 14 |
| supplements | 9 |
| mentions | 3 |
| no_relation | 4 |

其中 20 条取自 M1 标注集的范围内样本，28 条为新增材料标注，新增条目带来源标题、
URL、原文引句和 `independence_key`。新增样本来自 9 个来源 URL；9 条 supplements
集中在 4 个来源组，不能视为 9 个独立来源，也不足以支持统计充分性结论。
其余直接陈述 Claim 的材料按规范标为 `supports`，没有为达到目标数而挪标签。

按任务边界排除 16 条 M1 样本；未把越界材料复制进本数据集、评估输入或报告案例。
旧标注 a04、a17 的 M1 `supplements` 标签依照 Claim 原句范围重新审阅，M2 集中改标为
`refutes`，并保留 `legacy_gold_relation` 以便追溯；原始 M1 文件未改。

## 二、a04 / a17 标注复核

M1 标注文件没有这两条的来源 URL 或完整材料正文。下列引句和理由是 M1 文件中保存的
文本，不应冒称已逐字核验外部原文。

| ID | M1 保存的 Claim | M1 保存的 Evidence quote | M1 原理由 | M2 复核 |
|---|---|---|---|---|
| a04 | 伯努利效应是完整升力解释 | 压力差仍然存在，伯努利方程适用范围有限 | 材料承认压力差机制，但补充适用限制 | Claim 明确声称“完整”；Evidence 指出适用范围有限，否定完整性，改标 `refutes`。若 Claim 改成“压力差是升力机制之一”，才适合 `supplements`。 |
| a17 | 课本上的伯努利解释是完全错误的 | 流传最广的解释过于简化，但压力差机制仍成立 | 批评解释方式和适用范围，不否定压力差事实 | Evidence 承认核心机制成立，否定 Claim 的“完全错误”，改标 `refutes`。 |

因此，这两条更像是**旧标注对绝对限定词处理不一致**，不能据此得出模型把
`supplements` 错判成 `refutes`。M1 文档对模型输出互相矛盾：任务书/整改报告记录了
分类指标和两次误判；[A 的 M1 交付报告](../M1-核心能力/交付/A-交付报告.md)则记载
分类请求失败、31 条全部 abstain。缺少原始预测、完整 Evidence 和请求记录，无法确认
模型是否真的作出这些预测。

### 三条人工复核案例

以下是标注口径审阅，不是模型错误案例：

1. **a04**：`“完整”` 是 Claim 的必要限定；材料说适用范围有限，否定该限定，标
   `refutes`。
2. **a17**：`“完全错误”` 与“压力差机制仍成立”冲突，标 `refutes`；不能只看材料批评
   了常见解释，就把该 Claim 改写成“压力差机制仍成立”。
3. **m2s04**：Claim 为“迎角增大通常会使升力增加”；材料补充升力增长存在上限。
   按“补充条件但不否定 Claim 的通常方向”标 `supplements`。

完整材料和引用见标注集；例如 NASA 对升力方程变量及实验确定条件的说明，以及
科普中国对压力差、下洗和迎角限制的说明，均在对应样本保留来源链接。

## 三、双向混淆与指标

### 检索层

| 项 | 结果 |
|---|---|
| 标注为 `no_relation`、应排除 | 4 |
| 正确排除 / 误召回 | **待运行** |
| 正例数 | 44 |
| Precision / Recall | **待运行** |

### 分类层

仅统计已召回且非 `no_relation` 的配对。当前四类 P/R/F1、4×4 混淆矩阵及
`refutes → supplements` / `supplements → refutes` 双向误判数均为**待运行**；没有把未运行
或 abstain 伪装成 0 分。

2026-12-03 本轮重试时，标注集构建脚本成功运行，输出仍为 48 条（supports 18、
refutes 14、supplements 9、mentions 3、no_relation 4）。随后定向 pytest 和检索评估
分别因沙箱拒绝读取全局 Python 安装目录下的 `pytest`、`pydantic` 文件而失败
（`PermissionError`）。因此没有可复核的检索指标；没有改用其他命令绕过该限制，也
没有调用外部分类 API。

### M1 对照限制

M1 历史文档曾报告 accuracy 0.6944、micro F1 0.7463、macro F1 0.5031、
supplements F1 0.286（4 条）。但另有 M1 最终交付报告记录分类请求均失败、31 条均
abstain。两种记录不能同时作为已验证的模型基线；且 M2 样本范围和 a04/a17 标签已变。
取得 M1 原始分类预测并在相同评估口径重跑前，**不做数值上的前后提升/退化结论**。

## 四、结论与待办

- 已形成 48 条、9 条 supplements 的评估集，但未达到任务书要求的 15 条。现有可追溯
  航空材料中，直接支持 Claim 的材料不能为了达标改标为 supplements；应补充更多真实且
  独立的限定条件/机制材料后再复评。
- 9 条 supplements 集中在 4 个来源组；样本数不等于独立证据数，不能宣称统计充分。
- a04/a17 的旧标签与 Claim 绝对限定词冲突；按 Claim 原句修订后更像标注口径问题，
  不是已证实的模型错误。
- 两层指标、反向混淆和至少三条**模型错误**分析仍未完成；目前只能提供三条人工标注
  复核案例。待有可访问的 Python 依赖环境及可复核的分类输出后，运行评估并补充真实
  错误案例。不得调 0.80 / 0.60 阈值。

## 五、复现

```powershell
python -X utf8 scripts\build_m2_annotation_set.py
python -X utf8 -m pytest backend\tests\test_m2_matcher_evaluation.py -q
python -X utf8 backend\m2_matcher_evaluation.py `
  --dataset data\annotations\m2_relation_annotations.json `
  --retrieval-only `
  --save data\annotations\m2_retrieval_report.json
```

完整分类运行会调用项目配置的分类服务；只有在运行者确认服务授权与凭据配置后才应执行。
`no_relation` 未召回应记作正确排除；误召回留在检索层；分类层不把 `no_relation` 当模型
输出类别。
