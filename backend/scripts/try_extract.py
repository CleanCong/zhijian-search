"""抽取实验脚本 —— 给 A 用。

不是完整的 claim_extractor，只是让你在 10 分钟内看到：
一次调用能抽出多少条、质量大概什么样、token 花多少。

用法：
    cd backend
    python scripts/try_extract.py                 # 默认取前 8 条真实 Evidence
    python scripts/try_extract.py --limit 15      # 多喂一些（注意预算，一批别超 15 条）
    python scripts/try_extract.py --query "飞机升力"

改判定标准就改 PROMPT，改字段就改 DATA_CONTRACT。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from llm_client import LLMClient                      # noqa: E402
from models import Claim                              # noqa: E402

DATA_CONTRACT = """严格输出 JSON，不要任何额外文字：

{
  "claims": [
    {
      "claim_text": "一句断言，不超过 60 字，必须能判断真假",
      "claim_type": "fact | mechanism | experience | opinion | recommendation",
      "explanation": "为什么从材料里能得出这条，20 字以内",
      "topic": "所属主题，如「飞机升力」",
      "scope": "适用范围，如「常规固定翼飞机巡航」；没有就 null",
      "qualifiers": ["限定条件，如「忽略黏性效应」"],
      "origin_evidence_ids": ["这条从哪几条材料抽出来的，填材料编号 ev_xxx"]
    }
  ]
}"""

PROMPT = """从下面的材料里提取「原子主张」。

要求：
1. 一条 Claim 只表达一个可判断真假的命题。不要把两个意思塞进一句。
2. **必须保留限定条件**。「2000 元档差距不大」和「差距不大」是两个命题，
   丢掉限定会误导人。
3. **不要把不同来源的不同说法合并成一条**。哪怕它们看着相似，
   只要范围、条件、程度不同，就分开。
4. 材料里如果没有明确主张（纯背景、纯情绪），不要硬抽。
5. 每条 Claim 都要标注 origin_evidence_ids，填材料的 ev_xxx 编号。

""" + DATA_CONTRACT


def load_evidences(path: Path, limit: int) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("items") if isinstance(data, dict) else data
    return (items or [])[:limit]


def build_user_prompt(items: list[dict]) -> str:
    lines = []
    for e in items:
        eid = e.get("evidence_id", "?")
        title = e.get("title") or "（无标题）"
        body = (e.get("content") or "").replace("\n", " ").strip()
        if len(body) > 500:
            body = body[:500] + "…"
        lines.append(f"[{eid}] {title}")
        lines.append(f"    来源：{e.get('source_name') or e.get('source_type')}　"
                     f"类型：{e.get('content_type')}")
        lines.append(f"    正文：{body}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=8, help="喂几条 Evidence（建议 ≤15）")
    parser.add_argument("--path", default=str(BACKEND.parent / "data/raw/day1/evidence_from_search.json"))
    parser.add_argument("--max-tokens", type=int, default=2000)
    args = parser.parse_args()

    items = load_evidences(Path(args.path), args.limit)
    if not items:
        print("没有读到 Evidence，检查 --path")
        return 1

    print(f"输入：{len(items)} 条 Evidence")
    print(f"证据长度：{[len(e.get('content') or '') for e in items]}\n")

    llm = LLMClient()
    if not llm.available:
        print("LLM 不可用：检查 backend/.env 里的 DEEPSEEK_API_KEY")
        return 1

    raw = llm.chat_json(system=PROMPT, user=build_user_prompt(items),
                        max_tokens=args.max_tokens)
    print("用量：", llm.usage.as_dict(), "\n")

    if not raw:
        print("模型没有返回可解析的 JSON。看看 usage.failures，或临时把 max_tokens 调大。")
        return 1

    claims_raw = raw.get("claims") if isinstance(raw, dict) else raw
    if not isinstance(claims_raw, list):
        print("返回结构不对：期望 {'claims': [...]}，实际：", str(raw)[:200])
        return 1

    print(f"抽到 {len(claims_raw)} 条 Claim\n" + "=" * 68)

    valid, invalid = 0, 0
    for i, c in enumerate(claims_raw, 1):
        try:
            claim = Claim(
                claim_id=f"cl_{i:03d}",
                claim_text=c.get("claim_text", ""),
                claim_type=c.get("claim_type", "fact"),
                explanation=c.get("explanation", ""),
                topic=c.get("topic"),
                scope=c.get("scope"),
                qualifiers=c.get("qualifiers") or [],
                origin_evidence_ids=c.get("origin_evidence_ids") or [],
                model_confidence="medium",
            )
            valid += 1
            src = ", ".join(claim.origin_evidence_ids) or "**没标来源**"
            print(f"[{i}] {claim.claim_type:14} {claim.claim_text}")
            print(f"    来源: {src}")
            if claim.scope or claim.qualifiers:
                print(f"    限定: scope={claim.scope} qualifiers={claim.qualifiers}")
            print()
        except Exception as exc:                          # noqa: BLE001
            invalid += 1
            print(f"[{i}] ✗ 校验失败：{str(exc)[:100]}")
            print(f"    原始: {str(c)[:150]}\n")

    print("=" * 68)
    print(f"通过校验 {valid} 条 / 不合法 {invalid} 条")
    print("\n接下来自己看一眼：")
    print("  · 有没有把一句话拆成三条（太碎）")
    print("  · 有没有把两个不同观点合成一条（太粗）")
    print("  · 限定条件有没有丢")
    print("  · 有没有材料里根本没有的说法（幻觉）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
