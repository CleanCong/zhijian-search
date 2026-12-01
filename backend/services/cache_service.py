"""缓存键与查询。

## 键里必须有什么

只要某个因素变化会**改变结果**，就必须进键。否则会命中不该命中的旧结果。

KnowledgePackage 的键包含：

    query 归一化     同一个问题的不同写法应命中同一份包
    检索参数         时间窗、来源、条数变了，检索结果就变了
    schema_version   契约变了，旧包结构可能不兼容
    PLAN_VERSION     检索计划变了，拿到的材料不同
    RETRIEVER_VERSION 打分权重变了，候选排序不同
    EXTRACT_PROMPT_VERSION  抽取 prompt 改了，Claim 会变
    MATCH_PROMPT_VERSION    关系判断 prompt 改了，关系会变

## 为什么不把包 JSON 也存进来

`cache_entries` 只存「键 → package_id」。
包本体在 `knowledge_packages` 表，多个键可以指向同一个包。
存副本会导致"两份数据不一致"这种最难查的问题。

## 脚本缓存

不复用这张表 —— `scripts` 表本身有 `UNIQUE(package_id, depth)`，
直接查就行。缓存表只处理「输入 → 对象 ID」这种间接映射。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from evidence.candidate_retriever import RETRIEVER_VERSION
from evidence.claim_extractor import EXTRACT_PROMPT_VERSION
from evidence.relation_classifier import MATCH_PROMPT_VERSION
from retrieval.query_planner import PLAN_VERSION
from storage.repositories import cache_repo, package_repo

SCHEMA_VERSION = "1.0"


def normalize_query(query: str) -> str:
    """归一化问题文本：去空白、去标点、小写。

    让「飞机为什么能飞？」和「飞机 为什么 能飞」命中同一份缓存。
    """
    import re
    t = re.sub(r"\s+", "", query or "")
    t = re.sub(r"[，。、；：！？,.;:!?\"'“”‘’（）()【】\[\]…—·]", "", t)
    return t.lower()


def package_key(query: str, retrieval_params: dict | None = None) -> str:
    """KnowledgePackage 的缓存键。"""
    payload = {
        "q": normalize_query(query),
        "r": retrieval_params or {},
        "schema": SCHEMA_VERSION,
        "plan": PLAN_VERSION,
        "retriever": RETRIEVER_VERSION,
        "extract": EXTRACT_PROMPT_VERSION,
        "match": MATCH_PROMPT_VERSION,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return "pkg:" + hashlib.sha1(raw.encode()).hexdigest()[:20]


@dataclass
class CacheLookup:
    hit: bool
    package_id: str | None = None
    key: str = ""
    reason: str = ""

    def to_dict(self) -> dict:
        return {"hit": self.hit, "package_id": self.package_id,
                "key": self.key, "reason": self.reason}


def lookup_package(query: str, retrieval_params: dict | None = None) -> CacheLookup:
    """查包缓存。

    命中还要确认包真的还在 —— 缓存索引和对象表可能不同步
    （比如手动清过 knowledge_packages）。宁可误判未命中，也不能返回不存在的 ID。
    """
    key = package_key(query, retrieval_params)
    row = cache_repo.get(key)
    if row is None:
        return CacheLookup(hit=False, key=key, reason="未命中")

    package_id = row["value"]
    if not package_repo.exists(package_id):
        return CacheLookup(hit=False, key=key,
                           reason=f"索引存在但包 {package_id} 已丢失，按未命中处理")

    return CacheLookup(hit=True, package_id=package_id, key=key, reason="命中")


def store_package(query: str, package_id: str,
                  retrieval_params: dict | None = None) -> str:
    """构建完写入缓存索引，返回键。"""
    key = package_key(query, retrieval_params)
    cache_repo.put(key, "package", package_id, {"query": query})
    return key


def stats() -> dict:
    return cache_repo.stats()
