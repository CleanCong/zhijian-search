"""缓存键与查询。

核心要守住的：同义问题命中同一份包，但任何影响结果的参数变化都要换键。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from services import cache_service  # noqa: E402
from services.cache_service import (  # noqa: E402
    lookup_package,
    normalize_query,
    package_key,
    store_package,
)
from services.mock_data import build_mock_package  # noqa: E402
from storage.database import init_db  # noqa: E402
from storage.repositories import package_repo  # noqa: E402


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("VIBE_DB_PATH", str(tmp_path / "cache.db"))
    init_db()
    yield
    monkeypatch.delenv("VIBE_DB_PATH", raising=False)


# ---------------- 归一化 ----------------

def test_normalize_removes_punctuation_and_space():
    assert normalize_query("飞机为什么能飞？") == "飞机为什么能飞"
    assert normalize_query("飞机 为什么 能飞") == "飞机为什么能飞"
    assert normalize_query("  飞机为什么能飞！！ ") == "飞机为什么能飞"


def test_normalize_lowercases():
    assert normalize_query("AI Agent") == "aiagent"


# ---------------- 键 ----------------

def test_same_meaning_same_key():
    """同义写法必须命中同一个键，否则缓存白做。"""
    assert package_key("飞机为什么能飞？") == package_key("飞机 为什么 能飞")


def test_retrieval_params_change_key():
    """检索参数变了，拿到的材料不同，不能共用缓存。"""
    assert package_key("问题") != package_key("问题", {"count": 5})
    assert package_key("问题", {"count": 5}) != package_key("问题", {"count": 10})


def test_version_change_invalidates_key():
    """改 prompt 版本必须让旧缓存失效 —— 这是最容易漏的。"""
    base = package_key("问题")

    original = cache_service.EXTRACT_PROMPT_VERSION
    try:
        cache_service.EXTRACT_PROMPT_VERSION = "v2"
        assert package_key("问题") != base, "抽取 prompt 版本变了，键却没变"
    finally:
        cache_service.EXTRACT_PROMPT_VERSION = original


def test_key_is_stable():
    """同样的输入必须产生同样的键，否则永远命中不了。"""
    assert package_key("飞机能飞吗") == package_key("飞机能飞吗")


def test_key_has_prefix():
    assert package_key("问题").startswith("pkg:")


# ---------------- 查询 ----------------

def test_lookup_miss():
    hit = lookup_package("没缓存过的问题")
    assert hit.hit is False
    assert hit.package_id is None


def test_store_then_hit():
    pkg = build_mock_package()
    package_repo.save(pkg)
    store_package("飞机能飞吗", pkg.package_id)

    hit = lookup_package("飞机能飞吗")
    assert hit.hit is True
    assert hit.package_id == pkg.package_id


def test_lookup_ignores_orphan_index():
    """索引里有但包已经没了，必须按未命中处理。

    否则会返回一个不存在的 package_id，下游取包时崩在很远的地方。
    """
    store_package("孤儿问题", "kp_does_not_exist")
    hit = lookup_package("孤儿问题")
    assert hit.hit is False
    assert "已丢失" in hit.reason


def test_hit_count_increments():
    pkg = build_mock_package()
    package_repo.save(pkg)
    store_package("计数测试", pkg.package_id)

    for _ in range(3):
        lookup_package("计数测试")

    stats = cache_service.stats()
    assert stats["package"]["entries"] >= 1
    assert stats["package"]["hits"] >= 3


def test_store_is_idempotent():
    """同一个问题存两次，索引只有一条，指向最新的包。"""
    pkg1 = build_mock_package()
    pkg2 = build_mock_package()
    pkg2.package_id = "kp_second"
    package_repo.save(pkg1)
    package_repo.save(pkg2)

    store_package("重复写", pkg1.package_id)
    store_package("重复写", pkg2.package_id)

    hit = lookup_package("重复写")
    assert hit.package_id == "kp_second"


def test_version_change_causes_miss_not_just_key_diff():
    """行为级：切版本后，同一问题必须变成未命中。

    只断言 package_key 不同是不够的 —— 键变了但查询逻辑没改，
    照样能命中旧缓存。
    """
    pkg = build_mock_package()
    package_repo.save(pkg)
    store_package("版本测试", pkg.package_id)

    assert lookup_package("版本测试").hit is True

    original = cache_service.MATCH_PROMPT_VERSION
    try:
        cache_service.MATCH_PROMPT_VERSION = "cache-test-new-version"
        hit = lookup_package("版本测试")
        assert hit.hit is False, "切了版本却还能命中旧缓存"
    finally:
        cache_service.MATCH_PROMPT_VERSION = original

    # 切回来应该又能命中（键是确定的）
    assert lookup_package("版本测试").hit is True
