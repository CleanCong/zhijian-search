"""Grounded generation for the optional KnowledgePackage enrichment fields."""

from __future__ import annotations

import json
from typing import Any

from llm_client import LLMClient, LLMError, parse_json_loose
from models import Analogy, GlossaryItem, KnowledgePackage, RelatedQuestion

_SYSTEM_PROMPT = """你负责为一份现有知识包生成术语表、一个生活类比和关联问题。
只能使用输入中的 Claims 和 Evidence，不得补充外部事实或自行编造来源。
严格输出一个 JSON object，字段：
{
  "glossary": [{"term":"...", "definition":"...", "claim_ids":["..."], "evidence_ids":["..."]}],
  "analogy": {"title":"...", "source_domain":"...", "target_domain":"...", "explanation":"...",
    "mappings":[{"from":"...", "to":"..."}], "limitations":["..."],
    "claim_ids":["..."], "evidence_ids":["..."]},
  "related_questions": [{"question":"...", "reason":"...", "claim_ids":["..."], "evidence_ids":["..."]}]
}
claim_ids 和 evidence_ids 必须逐字使用输入中的 ID。Glossary 最多 8 项，关联问题最多 4 项。
没有可溯源依据的项不要输出。类比必须写出至少一条具体 limitation；类比只能用于帮助理解，
不能声称两个领域完全等同。关联问题只能从现有 Claim 延伸，不得假称为知乎发现。"""


def _package_sources(package: KnowledgePackage) -> tuple[dict[str, Any], dict[str, set[str]]]:
    evidence_by_id = {e.evidence_id: e for e in package.evidence}
    claims_by_id = {c.claim_id: c for c in package.claims}
    evidence_ids_by_claim: dict[str, set[str]] = {}
    relation_rows: dict[str, list[dict[str, str]]] = {}
    for relation in package.claim_evidences:
        if (relation.review_status != "accepted"
                or relation.claim_id not in claims_by_id
                or relation.evidence_id not in evidence_by_id):
            continue
        evidence_ids_by_claim.setdefault(relation.claim_id, set()).add(relation.evidence_id)
        relation_rows.setdefault(relation.claim_id, []).append({
            "evidence_id": relation.evidence_id,
            "relation": relation.relation,
        })

    source_claims = []
    for claim in package.claims:
        linked_ids = evidence_ids_by_claim.get(claim.claim_id, set())
        if not linked_ids:
            continue
        source_claims.append({
            "claim_id": claim.claim_id,
            "claim": claim.claim_text,
            "evidence_status": claim.evidence_status,
            "relations": relation_rows.get(claim.claim_id, []),
            "evidence": [
                {
                    "evidence_id": evidence_id,
                    "source_type": evidence_by_id[evidence_id].source_type,
                    "title": evidence_by_id[evidence_id].title,
                    "url": evidence_by_id[evidence_id].url,
                    "content": evidence_by_id[evidence_id].content[:600],
                }
                for evidence_id in sorted(linked_ids)[:3]
            ],
        })
    selected_claims = source_claims[:24]
    selected_ids = {item["claim_id"] for item in selected_claims}
    return (
        {"query": package.query, "claims": selected_claims},
        {claim_id: evidence_ids_by_claim[claim_id] for claim_id in selected_ids},
    )


def _valid_sources(
    claim_ids: Any,
    evidence_ids: Any,
    evidence_ids_by_claim: dict[str, set[str]],
) -> tuple[list[str], list[str]]:
    if not isinstance(claim_ids, list) or not isinstance(evidence_ids, list):
        return [], []
    valid_claims = list(dict.fromkeys(
        cid for cid in claim_ids
        if isinstance(cid, str) and cid in evidence_ids_by_claim
    ))
    valid_evidence = set().union(
        *(evidence_ids_by_claim[cid] for cid in valid_claims)
    ) if valid_claims else set()
    valid_evidence_ids = list(dict.fromkeys(
        eid for eid in evidence_ids
        if isinstance(eid, str) and eid in valid_evidence
    ))
    if not valid_claims or not valid_evidence_ids:
        return [], []
    return valid_claims, valid_evidence_ids


def _zhihu_questions(
    package: KnowledgePackage,
    evidence_ids_by_claim: dict[str, set[str]],
    existing_questions: set[str],
) -> list[tuple[RelatedQuestion, list[str], list[str]]]:
    claim_ids_by_evidence: dict[str, list[str]] = {}
    for claim_id, evidence_ids in evidence_ids_by_claim.items():
        for evidence_id in evidence_ids:
            claim_ids_by_evidence.setdefault(evidence_id, []).append(claim_id)

    found: list[tuple[RelatedQuestion, list[str], list[str]]] = []
    seen_question_ids: set[str] = set()
    for evidence in package.evidence:
        question = evidence.title.strip()
        claim_ids = claim_ids_by_evidence.get(evidence.evidence_id, [])
        if (
            evidence.source_type != "zhihu"
            or not evidence.source_question_id
            or evidence.source_question_id in seen_question_ids
            or not evidence.url
            or not question
            or question in existing_questions
            or not claim_ids
        ):
            continue
        found.append((
            RelatedQuestion(
                question_id=f"rq_zhihu_{evidence.source_question_id}",
                question=question,
                reason=(
                    f"知乎问题发现；来源证据 {evidence.evidence_id}，"
                    f"关联主张 {', '.join(claim_ids)}"
                ),
                source="zhihu_discovery",
                url=evidence.url,
            ),
            claim_ids,
            [evidence.evidence_id],
        ))
        existing_questions.add(question)
        seen_question_ids.add(evidence.source_question_id)
    return found


def generate_package_enrichment(
    package: KnowledgePackage,
    llm: Any | None = None,
) -> tuple[Analogy | None, list[GlossaryItem], list[RelatedQuestion], list[dict], list[str], int]:
    """Generate validated enrichment data and a traceable source ledger.

    A failed or invalid generation returns empty optional fields. It never fabricates
    fallback content. `llm` is injectable so validation and failure paths stay offline-testable.
    """
    analogy: Analogy | None = None
    glossary: list[GlossaryItem] = []
    related_questions: list[RelatedQuestion] = []
    provenance: list[dict] = []
    warnings: list[str] = []
    client = llm or LLMClient(max_retries=0)
    usage_before = getattr(getattr(client, "usage", None), "calls", 0)

    prompt_data, evidence_ids_by_claim = _package_sources(package)
    if not prompt_data["claims"]:
        return analogy, glossary, related_questions, provenance, [
            "知识包没有带已采纳关系的 Claim/Evidence，增强字段保持为空"
        ], 0

    prompt = json.dumps(prompt_data, ensure_ascii=False)
    if llm is None:
        try:
            response = parse_json_loose(client.chat(
                _SYSTEM_PROMPT,
                prompt,
                json_mode=True,
                max_tokens=2600,
                temperature=0.2,
            ))
        except LLMError:
            response = None
    else:
        response = client.chat_json(
            _SYSTEM_PROMPT,
            prompt,
            max_tokens=2600,
            temperature=0.2,
        )
    calls = max(0, getattr(getattr(client, "usage", None), "calls", usage_before) - usage_before)
    if not isinstance(response, dict):
        warnings.append("知识增强生成失败或返回非 JSON，三个可选字段保持为空")
        return analogy, glossary, related_questions, provenance, warnings, calls

    raw_glossary = response.get("glossary")
    if isinstance(raw_glossary, list):
        seen_terms: set[str] = set()
        for item in raw_glossary[:8]:
            if not isinstance(item, dict):
                continue
            term = item.get("term")
            definition = item.get("definition")
            claim_ids, evidence_ids = _valid_sources(
                item.get("claim_ids"), item.get("evidence_ids"), evidence_ids_by_claim
            )
            if (
                not isinstance(term, str) or not term.strip()
                or not isinstance(definition, str) or not definition.strip()
                or term.strip() in seen_terms or not claim_ids or not evidence_ids
            ):
                continue
            term = term.strip()
            glossary.append(GlossaryItem(
                term=term,
                definition=definition.strip(),
                related_claim_ids=claim_ids,
            ))
            provenance.append({
                "kind": "glossary",
                "item": term,
                "claim_ids": claim_ids,
                "evidence_ids": evidence_ids,
            })
            seen_terms.add(term)

    raw_analogy = response.get("analogy")
    if isinstance(raw_analogy, dict):
        claim_ids, evidence_ids = _valid_sources(
            raw_analogy.get("claim_ids"),
            raw_analogy.get("evidence_ids"),
            evidence_ids_by_claim,
        )
        limitations = raw_analogy.get("limitations")
        mappings = raw_analogy.get("mappings")
        if (
            claim_ids and evidence_ids
            and isinstance(limitations, list)
            and any(isinstance(value, str) and value.strip() for value in limitations)
            and isinstance(mappings, list)
            and isinstance(raw_analogy.get("title"), str)
            and isinstance(raw_analogy.get("explanation"), str)
        ):
            analogy = Analogy(
                title=raw_analogy["title"].strip(),
                source_domain=str(raw_analogy.get("source_domain") or "").strip(),
                target_domain=str(raw_analogy.get("target_domain") or "").strip(),
                explanation=raw_analogy["explanation"].strip(),
                mappings=[
                    {"from": mapping["from"].strip(), "to": mapping["to"].strip()}
                    for mapping in mappings
                    if isinstance(mapping, dict)
                    and isinstance(mapping.get("from"), str) and mapping["from"].strip()
                    and isinstance(mapping.get("to"), str) and mapping["to"].strip()
                ],
                limitations=[
                    value.strip() for value in limitations
                    if isinstance(value, str) and value.strip()
                ],
                related_claim_ids=claim_ids,
            )
            if not analogy.mappings or not analogy.title or not analogy.explanation:
                analogy = None
            else:
                provenance.append({
                    "kind": "analogy",
                    "item": analogy.title,
                    "claim_ids": claim_ids,
                    "evidence_ids": evidence_ids,
                })

    raw_questions = response.get("related_questions")
    # 提到 if 外面：下面 _zhihu_questions 无条件要用，写在分支里会 NameError
    seen_questions: set[str] = set()
    if isinstance(raw_questions, list):
        for index, item in enumerate(raw_questions[:4], start=1):
            if not isinstance(item, dict):
                continue
            question = item.get("question")
            reason = item.get("reason")
            claim_ids, evidence_ids = _valid_sources(
                item.get("claim_ids"), item.get("evidence_ids"), evidence_ids_by_claim
            )
            if (
                not isinstance(question, str) or not question.strip()
                or not isinstance(reason, str) or not reason.strip()
                or question.strip() in seen_questions or not claim_ids or not evidence_ids
            ):
                continue
            question = question.strip()
            related_questions.append(RelatedQuestion(
                question_id=f"rq_llm_{index}",
                question=question,
                reason=(
                    f"{reason.strip()}（依据 Claim {', '.join(claim_ids)}；"
                    f"Evidence {', '.join(evidence_ids)}）"
                ),
                source="llm",
            ))
            provenance.append({
                "kind": "related_question",
                "item": question,
                "source": "llm",
                "claim_ids": claim_ids,
                "evidence_ids": evidence_ids,
            })
            seen_questions.add(question)
            if len(related_questions) >= 4:
                break

    for item, claim_ids, evidence_ids in _zhihu_questions(
        package, evidence_ids_by_claim, seen_questions
    ):
        related_questions.append(item)
        provenance.append({
            "kind": "related_question",
            "item": item.question,
            "source": "zhihu_discovery",
            "claim_ids": claim_ids,
            "evidence_ids": evidence_ids,
            "url": item.url,
        })

    if analogy is None:
        warnings.append("没有生成可验证溯源且 limitations 非空的 analogy")
    if not glossary:
        warnings.append("没有生成可验证溯源的 glossary 条目")
    if not related_questions:
        warnings.append("没有可溯源的关联问题")
    return analogy, glossary, related_questions, provenance, warnings, calls
