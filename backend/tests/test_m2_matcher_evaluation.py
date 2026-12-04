"""M2 两层评估脚本的单测：固化「no_relation 未召回 = 正确排除」口径。

对应任务 A-M2-4：评估拆成检索层 + 分类层，两层的数字不能混在一起报。
这些测试只依赖检索层与纯计算函数（不调用模型），无凭据也可跑。
"""

from m2_matcher_evaluation import (
    CLASSIFIER_LABELS,
    _compute_layer,
    _rebuild_with_injected,
    retrieve_layer,
)

ROWS = [
    {
        "id": "p01", "category": "科学原理",
        "claim": "机翼迎角增大可以在低速下继续增加升力",
        "evidence_id": "ev01", "independence_key": "k01",
        "gold_relation": "supplements",
        "evidence_quote": "迎角增大时上表面流速变化更明显，升力随之增加，但存在迎角极限",
        "rationale": "材料补充迎角机制与失速边界，不直接证明主张",
    },
    {
        "id": "p02", "category": "不应建立关系",
        "claim": "机翼迎角增大可以在低速下继续增加升力",
        "evidence_id": "ev02", "independence_key": "k02",
        "gold_relation": "no_relation",
        "evidence_quote": "鸟类迁徙依靠地磁场与太阳方位辨别方向",
        "rationale": "材料只讨论鸟类迁徙，与升力无关",
    },
]


def test_retrieve_layer_counts_no_relation_unretrieved_as_correct_exclusion():
    layer = retrieve_layer(ROWS)
    by_id = {o["id"]: o for o in layer["outcomes"]}
    assert by_id["p02"]["positive"] is False
    if by_id["p02"]["retrieved"] is False:
        # 应排除且未召回 → 检索层做对了，不是错误
        assert by_id["p02"]["status"] == "correct_exclusion"
        assert layer["correct_exclusion"] == 1
    else:
        assert by_id["p02"]["status"] == "false_recall"
        assert layer["false_recall"] == 1
    assert layer["correct_exclusion"] + layer["false_recall"] == layer["no_relation_count"]


def test_retrieve_layer_recall_precision_only_on_positive_rows():
    layer = retrieve_layer(ROWS)
    positives = [o for o in layer["outcomes"] if o["positive"]]
    recalled = sum(1 for o in positives if o["retrieved"])
    assert layer["recall"] == round(recalled / len(positives), 4)


def test_classification_layer_ignores_no_relation_rows():
    layer, detail = _rebuild_with_injected(ROWS, retrieved_keys=set(), injected={})
    assert layer["scored_pair_count"] == 0
    assert not detail


def test_injected_predictions_drive_confusion_matrix():
    retrieved = {(r["id"], r["evidence_id"]) for r in ROWS}
    injected = {
        "p01": {"relation": "refutes", "confidence": 0.85},
        "p02": {"relation": "supports", "confidence": 0.9},
    }
    layer, detail = _rebuild_with_injected(ROWS, retrieved, injected)
    # p01：gold supplements，预测 refutes → 错
    # p02：no_relation，即便被召回也不进分类层（A-M2-4 口径）
    assert layer["scored_pair_count"] == 1
    assert layer["confusion_matrix"]["supplements"]["refutes"] == 1
    assert layer["errors"] and layer["errors"][0]["id"] == "p01"
    assert CLASSIFIER_LABELS == ("supports", "refutes", "supplements", "mentions")


def test_low_confidence_downgrade_still_counts_as_mentions():
    retrieved = {(r["id"], r["evidence_id"]) for r in ROWS}
    injected = {"p01": {"relation": "refutes", "confidence": 0.4}}
    layer, _ = _rebuild_with_injected(ROWS, retrieved, injected)
    # 0.4 < 0.60 阈值 → 降级为 mentions（沿用 _decide_status 语义）
    assert layer["confusion_matrix"]["supplements"]["mentions"] == 1
