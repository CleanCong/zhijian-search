"""多查询多渠道检索。

不调真实 CLI：mock 掉 search 和 normalize_batch，
专注验证编排逻辑（预算截断、失败隔离、按计划分配渠道）。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from models import Evidence  # noqa: E402
from services import retrieval_service as rs  # noqa: E402
from zhihu import ZhihuError  # noqa: E402


class FakeNormReport:
    merged = 0


def make_evidence(i: int) -> Evidence:
    return Evidence(evidence_id=f"ev_{i:03d}", source_type="zhihu",
                    content=f"材料{i}", content_type="answer_excerpt",
                    independence_key=f"k{i}")


@pytest.fixture
def patch_search(monkeypatch):
    """记录每次调用的 (query, channel)，返回固定条数。"""
    calls: list[tuple[str, str]] = []

    def fake_search(query, count=10, channel="zhihu", timeout=30):
        calls.append((query, channel))
        return [{"ContentID": f"{channel}_{query}_{i}", "Title": f"{query}-{i}"}
                for i in range(count)]

    def fake_normalize(items):
        evs = [make_evidence(i) for i in range(len(items))]
        return evs, FakeNormReport()

    monkeypatch.setattr(rs, "search", fake_search)
    monkeypatch.setattr(rs, "normalize_batch", fake_normalize)
    return calls


# ---------------- 参数校验 ----------------

def test_max_calls_must_be_positive_int():
    for bad in (0, -1, 1.5, True):
        with pytest.raises(ValueError, match="max_calls"):
            rs.retrieve_multi("q", max_calls=bad)


def test_per_query_bounds():
    with pytest.raises(ValueError, match="per_query"):
        rs.retrieve_multi("q", per_query=0)
    with pytest.raises(ValueError, match="per_query"):
        rs.retrieve_multi("q", per_query=21)


def test_invalid_channel_rejected():
    with pytest.raises(ValueError, match="不支持的渠道"):
        rs.retrieve_multi("q", channels=("baidu",))


# ---------------- 执行 ----------------

def test_single_query_single_channel(patch_search):
    evs, rep = rs.retrieve_multi("飞机能飞吗", channels=("zhihu",), per_query=3)
    assert len(patch_search) == 1
    assert patch_search[0] == ("飞机能飞吗", "zhihu")
    assert rep.calls == 1
    assert rep.raw_total == 3


def test_two_channels(patch_search):
    evs, rep = rs.retrieve_multi("q", channels=("zhihu", "global"), per_query=2)
    assert len(patch_search) == 2
    assert set(rep.channels) == {"zhihu", "global"}
    assert rep.per_channel["zhihu"] == 2


def test_budget_truncation(patch_search):
    """4 个查询 × 2 渠道 = 8 次，上限 3 次 —— 只执行前 3 次。"""
    evs, rep = rs.retrieve_multi(
        "q", sub_queries=["a", "b", "c"],
        channels=("zhihu", "global"), max_calls=3, per_query=2,
    )
    assert len(patch_search) == 3
    assert rep.calls == 3
    assert rep.budget_truncated is True
    # 截断是按预算取舍，不是渠道失败 —— 进 notes 不进 errors
    assert any("超过上限" in n for n in rep.notes)
    assert rep.errors == [], "截断不该被算成错误"


def test_no_sub_queries_dedup(patch_search):
    """子查询和主查询相同时不该重复搜。"""
    evs, rep = rs.retrieve_multi("q", sub_queries=["q", "  q  "], per_query=2)
    assert len(patch_search) == 1


# ---------------- 失败隔离 ----------------

def test_one_failure_does_not_kill_others(monkeypatch):
    calls = []

    def fake_search(query, count=10, channel="zhihu", timeout=30):
        calls.append((query, channel))
        if channel == "global":
            raise ZhihuError("全网接口挂了")
        return [{"Title": "ok"}]

    monkeypatch.setattr(rs, "search", fake_search)
    monkeypatch.setattr(rs, "normalize_batch",
                        lambda items: ([make_evidence(i) for i in range(len(items))],
                                       FakeNormReport()))

    evs, rep = rs.retrieve_multi("q", channels=("zhihu", "global"), per_query=2)
    assert rep.calls == 2                    # 失败也算调用
    assert len(evs) == 1                     # 知乎那条还在
    assert any("全网接口挂了" in e for e in rep.errors)


def test_all_failed_returns_empty(monkeypatch):
    def fake_search(**kw):
        raise ZhihuError("全挂了")

    monkeypatch.setattr(rs, "search", fake_search)
    evs, rep = rs.retrieve_multi("q", channels=("zhihu",), per_query=2)
    assert evs == []
    assert rep.errors


# ---------------- 按计划执行 ----------------

class FakeSubQuery:
    def __init__(self, query, sources, priority=1):
        self.query = query
        self.target_sources = sources
        self.priority = priority


class FakePlan:
    def __init__(self, subs):
        self.sub_queries = subs


def test_retrieve_by_plan_uses_target_sources(patch_search):
    """Planner 说搜哪就搜哪，不能所有子查询都搜所有渠道。"""
    plan = FakePlan([
        FakeSubQuery("经验类", ["zhihu"], priority=1),
        FakeSubQuery("事实类", ["web"], priority=1),
    ])
    evs, rep = rs.retrieve_by_plan(plan, per_query=2, max_calls=4)

    assert len(patch_search) == 2
    assert ("经验类", "zhihu") in patch_search
    assert ("事实类", "global") in patch_search      # web 映射到 global


def test_retrieve_by_plan_respects_budget(patch_search):
    plan = FakePlan([FakeSubQuery(f"q{i}", ["zhihu", "web"], priority=i) for i in range(5)])
    evs, rep = rs.retrieve_by_plan(plan, per_query=2, max_calls=3)
    assert len(patch_search) == 3
    assert rep.budget_truncated is True


def test_retrieve_by_plan_dedups_same_pair(patch_search):
    """两个子查询内容相同、渠道相同，只搜一次。"""
    plan = FakePlan([
        FakeSubQuery("同一个查询", ["zhihu"]),
        FakeSubQuery("同一个查询", ["zhihu"]),
    ])
    evs, rep = rs.retrieve_by_plan(plan, per_query=2)
    assert len(patch_search) == 1


def test_channel_failure_recorded_not_swallowed(monkeypatch):
    """渠道失败要留下痕迹，不能被当成"没搜到"。

    系统不崩只是最低要求。还得能回答：
    成功渠道的结果在不在？失败渠道有没有记录？结果里能不能看出降级？
    """
    def fake_search(query, count=10, channel="zhihu", timeout=30):
        if channel == "global":
            raise ZhihuError("全网接口 502")
        return [{"ContentID": f"zhihu_{i}", "Title": f"{query}-{i}"} for i in range(count)]

    monkeypatch.setattr(rs, "search", fake_search)
    monkeypatch.setattr(rs, "normalize_batch",
                        lambda items: ([make_evidence(i) for i in range(len(items))],
                                       FakeNormReport()))

    evs, rep = rs.retrieve_multi("q", channels=("zhihu", "global"), per_query=3)

    # 成功渠道的结果还在
    assert len(evs) == 3
    assert rep.per_channel == {"zhihu": 3}          # 失败渠道不产生结果
    # 失败被记录
    assert rep.calls == 2
    assert any("502" in e for e in rep.errors)
    # 能看出这是降级，不是零结果
    assert "global" in rep.channels                 # 计划里有它
    assert rep.per_channel.get("global", 0) == 0    # 但实际没拿到


def test_all_failed_is_not_empty_result(monkeypatch):
    """全部失败必须能被区分于"搜到了但是空的"。"""
    def fake_search(**kw):
        raise ZhihuError("接口全挂")

    monkeypatch.setattr(rs, "search", fake_search)
    evs, rep = rs.retrieve_multi("q", channels=("zhihu",), per_query=3)

    assert evs == []
    assert rep.raw_total == 0
    assert len(rep.errors) >= 1                    # 有错误记录
    assert rep.calls == 1                          # 尝试过了
