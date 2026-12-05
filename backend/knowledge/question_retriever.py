"""Deterministic retrieval and context assembly within one KnowledgePackage."""

from __future__ import annotations

import re

from models import Claim, KnowledgePackage
from services.question_grounding import RetrievedContext

_CJK = re.compile(r"[\u4e00-\u9fff]+")
_WORD = re.compile(r"[a-z0-9]{2,}")
_STOP = {
    "的是", "可以", "什么", "怎么", "如何", "为什么", "為什", "以及", "一个",
    "这个", "那个", "我们", "没有", "是否", "有关", "相关", "请问", "能否",
    "因为", "所以", "而且", "但是", "或者", "如果", "怎样", "为何", "这种",
    "这些", "那些", "自己", "他们", "它们", "已经", "进行", "目前", "通过",
}
_STOP_CHARS = {
    "的", "了", "和", "是", "在", "与", "及", "或", "而", "也", "都", "有", "把", "被", "时",
}
_STOP_PATTERN = re.compile(
    "|".join(re.escape(item) for item in sorted(_STOP | _STOP_CHARS, key=len, reverse=True))
)
_MIN_TOKEN_OVERLAP = 3
_MIN_SCORE = 0.5
_MAX_CLAIMS = 8
_MAX_EVIDENCE = 16


def _tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    normalized = (text or "").lower()
    for segment in _CJK.findall(normalized):
        for part in _STOP_PATTERN.split(segment):
            if len(part) >= 2:
                tokens.update(
                    gram for gram in (part[i:i + 2] for i in range(len(part) - 1))
                    if gram not in _STOP
                )
    tokens.update(_WORD.findall(normalized))
    return tokens


def _score(query: str, text: str, query_tokens: set[str]) -> float:
    text_tokens = _tokens(text)
    if not text_tokens:
        return 0.0
    overlap = len(query_tokens & text_tokens)
    if not overlap:
        return 0.0
    normalized_query = re.sub(r"\s+", "", query).lower()
    normalized_text = re.sub(r"\s+", "", text).lower()
    phrase_bonus = 2.0 if len(normalized_query) >= 2 and normalized_query in normalized_text else 0.0
    score = overlap / len(query_tokens) + phrase_bonus
    if overlap < min(_MIN_TOKEN_OVERLAP, len(query_tokens)) or score < _MIN_SCORE:
        return 0.0
    return score


def _rank_claims(
    claims: list[Claim],
    scores: dict[str, float],
    claims_with_valid_support: set[str],
    query_token_count: int,
) -> list[Claim]:
    ranked = sorted(
        claims,
        key=lambda claim: (-scores[claim.claim_id], claim.claim_id),
    )
    token_score = 1 / query_token_count
    result: list[Claim] = []
    offset = 0

    while offset < len(ranked):
        highest_score = scores[ranked[offset].claim_id]
        end = offset + 1
        while (
            end < len(ranked)
            and highest_score - scores[ranked[end].claim_id] <= token_score
        ):
            end += 1

        group = ranked[offset:end]
        group.sort(key=lambda claim: (
            claim.claim_id not in claims_with_valid_support,
            -scores[claim.claim_id],
            claim.claim_id,
        ))
        result.extend(group)
        offset = end

    return result


def retrieve_for_question(package: KnowledgePackage, question: str) -> RetrievedContext:
    """Return relevant claims and their in-package evidence and controversies.

    Relations are not rewritten or reclassified: callers receive the original package
    objects and can resolve all four relation types through `package.claim_evidences`.
    No database or external search is performed.
    """
    question = (question or "").strip()
    query_tokens = _tokens(question)
    if not question or not query_tokens:
        return RetrievedContext()

    claims_by_id = {claim.claim_id: claim for claim in package.claims}
    evidence_by_id = {item.evidence_id: item for item in package.evidence}
    claim_scores = {
        claim.claim_id: _score(question, claim.claim_text, query_tokens)
        for claim in package.claims
    }
    evidence_scores = {
        item.evidence_id: _score(
            question,
            " ".join((item.title, item.content)),
            query_tokens,
        )
        for item in package.evidence
    }
    claim_relevance_scores = dict(claim_scores)
    has_direct_claim_match = any(score > 0 for score in claim_scores.values())
    if not has_direct_claim_match and len(query_tokens) >= _MIN_TOKEN_OVERLAP:
        for relation in package.claim_evidences:
            if relation.claim_id in claims_by_id and relation.evidence_id in evidence_by_id:
                claim_relevance_scores[relation.claim_id] = max(
                    claim_relevance_scores[relation.claim_id],
                    evidence_scores[relation.evidence_id],
                )
        for claim in package.claims:
            for evidence_id in (*claim.evidence_ids, *claim.origin_evidence_ids):
                if evidence_id in evidence_by_id:
                    claim_relevance_scores[claim.claim_id] = max(
                        claim_relevance_scores[claim.claim_id],
                        evidence_scores[evidence_id],
                    )

    selected_claim_ids = {
        claim_id for claim_id, score in claim_relevance_scores.items() if score > 0
    }
    selected_evidence_ids = {
        evidence_id for evidence_id, score in evidence_scores.items() if score > 0
    }

    for relation in package.claim_evidences:
        if relation.claim_id in selected_claim_ids:
            selected_evidence_ids.add(relation.evidence_id)
        if relation.evidence_id in selected_evidence_ids:
            selected_claim_ids.add(relation.claim_id)

    # Legacy packages can carry only Claim.evidence_ids; preserve their linked materials.
    for claim_id in tuple(selected_claim_ids):
        claim = claims_by_id.get(claim_id)
        if claim:
            selected_evidence_ids.update(claim.evidence_ids)
            selected_evidence_ids.update(claim.origin_evidence_ids)

    claims_with_valid_support = {
        relation.claim_id
        for relation in package.claim_evidences
        if relation.claim_id in claims_by_id
        and relation.evidence_id in evidence_by_id
        and relation.relation == "supports"
        and relation.review_status == "accepted"
    }
    relevant_claims = [
        claims_by_id[claim_id]
        for claim_id in selected_claim_ids
        if claim_id in claims_by_id and claim_relevance_scores[claim_id] > 0
    ]
    ranked_claims = _rank_claims(
        relevant_claims,
        claim_relevance_scores,
        claims_with_valid_support,
        len(query_tokens),
    )[:_MAX_CLAIMS]
    included_claim_ids = {claim.claim_id for claim in ranked_claims}

    # Keep evidence connected to returned claims as well as directly matched evidence.
    included_evidence_ids = {
        relation.evidence_id
        for relation in package.claim_evidences
        if relation.claim_id in included_claim_ids
    }
    for claim in ranked_claims:
        included_evidence_ids.update(claim.evidence_ids)
        included_evidence_ids.update(claim.origin_evidence_ids)
    included_evidence_ids.update(
        evidence_id for evidence_id in selected_evidence_ids
        if any(
            relation.claim_id in included_claim_ids
            and relation.evidence_id == evidence_id
            for relation in package.claim_evidences
        )
    )
    ranked_evidence = sorted(
        (evidence_by_id[eid] for eid in included_evidence_ids if eid in evidence_by_id),
        key=lambda item: (evidence_scores.get(item.evidence_id, 0), item.evidence_id),
        reverse=True,
    )[:_MAX_EVIDENCE]
    included_evidence_ids = {item.evidence_id for item in ranked_evidence}

    # Bound claims to those with a selected evidence relation or direct text match.
    ranked_claims = [
        claim for claim in ranked_claims
        if claim_relevance_scores.get(claim.claim_id, 0) > 0
        or any(
            relation.claim_id == claim.claim_id and relation.evidence_id in included_evidence_ids
            for relation in package.claim_evidences
        )
    ]
    included_claim_ids = {claim.claim_id for claim in ranked_claims}
    controversies = [
        item for item in package.controversies
        if set(item.claim_ids) & included_claim_ids
        or set(item.evidence_ids) & included_evidence_ids
    ]
    return RetrievedContext(
        claims=ranked_claims,
        evidence=ranked_evidence,
        controversies=controversies,
    )
