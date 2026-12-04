"""追问服务端到端：确认「判定结果」和「响应」不会各说一套。

评审指出的风险是：判定阶段把 refutes 材料当背景放进 allowed_evidence_ids，
服务层又原样塞进提示词和响应，前端就会把反驳材料展示成支持依据。

这里从服务入口验证：反驳材料既不到模型手里，也不进响应，
只留在 Trace 里供排查。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from models.claim import Claim, ClaimEvidence  # noqa: E402
from models.evidence import Evidence  # noqa: E402
from models.knowledge import KnowledgePackage  # noqa: E402
from services.question_grounding import RetrievedContext  # noqa: E402
from services.question_service import QuestionAnswerService  # noqa: E402


def _claim(cid: str, status: str = "supported") -> Claim:
    return Claim(claim_id=cid, claim_text=f"测试主张 {cid}", evidence_status=status)  # type: ignore[arg-type]


def _evidence(eid: str) -> Evidence:
    return Evidence(
        evidence_id=eid,
        source_type="web",                # type: ignore[arg-type]
        source_name="测试来源",
        title=f"测试材料 {eid}",
        content=f"这是 {eid} 的正文内容",
        content_type="web_snippet",       # type: ignore[arg-type]
    )


class _NoLLM:
    """强制 LLM 不可用。

    不这么做的话，ask() 会走真实客户端，default_client() 会把 backend/.env
    读进 os.environ —— 后面的 TTS 用例会看到 TTS_PROVIDER 被设过而失败。
    纯单元测试不该碰真实配置和网络。
    """

    available = False


class _NoLLM:
    """强制 LLM 不可用。

    不这么做的话，ask() 会走真实客户端，default_client() 会把 backend/.env
    读进 os.environ —— 后面的 TTS 用例会看到 TTS_PROVIDER 被设过而失败。
    纯单元测试不该碰真实配置和网络。
    """

    available = False


class _StubLLM:
    """记录提示词的假模型：用来验证「模型只能看到被允许的材料」。"""

    available = True

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def chat(self, system: str, user: str, **_kw) -> str:
        self.prompts.append(user)
        return "这是组织好的回答。"


class _StubRetriever:
    def __init__(self, ctx: RetrievedContext) -> None:
        self._ctx = ctx
        self.seen_question = ""

    def retrieve(self, package: KnowledgePackage, question: str) -> RetrievedContext:
        self.seen_question = question
        return self._ctx


class _CapturingTracer:
    def __init__(self) -> None:
        self.traces: list = []

    def record(self, trace) -> None:   # noqa: ANN001
        self.traces.append(trace)


def _service(pkg: KnowledgePackage, ctx: RetrievedContext, monkeypatch) -> tuple[QuestionAnswerService, _StubRetriever, _CapturingTracer]:
    monkeypatch.setattr("services.question_service.get_package", lambda _pid: pkg)
    monkeypatch.setattr("services.question_service.default_client", lambda: _NoLLM())
    monkeypatch.setattr("services.question_service.default_client", lambda: _NoLLM())
    svc = QuestionAnswerService(retriever=_StubRetriever(ctx))
    tracer = _CapturingTracer()
    svc.tracer = tracer
    return svc, svc.retriever, tracer


def test_refuting_material_does_not_reach_response(monkeypatch):
    """只有反驳材料 → 响应里 evidence_ids 必须为空，但 Trace 留痕"""
    c = _claim("c1")
    e = _evidence("e1")
    pkg = KnowledgePackage(
        package_id="pkg_t", query="测试问题",
        claims=[c], evidence=[e],
        claim_evidences=[ClaimEvidence(claim_id="c1", evidence_id="e1", relation="refutes")],
    )
    svc, _, tracer = _service(pkg, RetrievedContext(claims=[c], evidence=[e]), monkeypatch)

    data = svc.ask("pkg_t", "这个问题怎么解释", request_id="req_1")

    assert data.grounding == "inference"
    assert data.evidence_ids == []
    assert data.claim_ids == ["c1"]
    assert tracer.traces[0].refuting_evidence_ids == ["e1"]
    assert "反驳" in tracer.traces[0].reason


def test_unknown_when_retriever_returns_nothing(monkeypatch):
    """A 未接入 → 诚实 unknown，不编造"""
    pkg = KnowledgePackage(package_id="pkg_t", query="测试问题")
    svc, _, tracer = _service(pkg, RetrievedContext(), monkeypatch)

    data = svc.ask("pkg_t", "任意问题")

    assert data.grounding == "unknown"
    assert data.evidence_ids == []
    assert data.claim_ids == []
    assert "没有足够依据" in data.answer
    assert tracer.traces[0].grounding.value == "unknown"


def test_evidence_path_carries_supporting_ids(monkeypatch):
    """有被采信的 supports → evidence，且只带支持项"""
    c = _claim("c1")
    e_yes, e_no = _evidence("e1"), _evidence("e2")
    pkg = KnowledgePackage(
        package_id="pkg_t", query="测试问题",
        claims=[c], evidence=[e_yes, e_no],
        claim_evidences=[
            ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports"),
            ClaimEvidence(claim_id="c1", evidence_id="e2", relation="refutes"),
        ],
    )
    svc, _, tracer = _service(pkg, RetrievedContext(claims=[c], evidence=[e_yes, e_no]), monkeypatch)

    data = svc.ask("pkg_t", "这怎么解释")

    assert data.grounding == "evidence"
    assert data.evidence_ids == ["e1"]
    assert "e2" not in data.evidence_ids
    assert tracer.traces[0].refuting_evidence_ids == ["e2"]
    assert tracer.traces[0].background_evidence_ids == []


def test_prompt_never_contains_refuting_material(monkeypatch):
    """反驳材料不能出现在模型提示词里 —— 否则模型可能把它写成支持性陈述"""
    c = _claim("c1")
    e_yes, e_no = _evidence("e1"), _evidence("e2")
    pkg = KnowledgePackage(
        package_id="pkg_t", query="测试问题",
        claims=[c], evidence=[e_yes, e_no],
        claim_evidences=[
            ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports"),
            ClaimEvidence(claim_id="c1", evidence_id="e2", relation="refutes"),
        ],
    )
    svc, _, _ = _service(pkg, RetrievedContext(claims=[c], evidence=[e_yes, e_no]), monkeypatch)
    llm = _StubLLM()
    monkeypatch.setattr("services.question_service.default_client", lambda: llm)

    svc.ask("pkg_t", "这怎么解释")

    assert llm.prompts, "应当调用过一次模型"
    prompt = llm.prompts[0]
    assert "[Evidence e1]" in prompt
    assert "[Evidence e2]" not in prompt      # 反驳材料不喂给模型
    assert "测试材料 e2" not in prompt


# ---------------- 判定与答案的一致性 ----------------

def _evidence_package():
    c = _claim("c1")
    e = _evidence("e1")
    pkg = KnowledgePackage(
        package_id="pkg_t", query="测试问题",
        claims=[c], evidence=[e],
        claim_evidences=[ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports")],
    )
    return pkg, RetrievedContext(claims=[c], evidence=[e])


def test_refusal_answer_downgrades_evidence_to_unknown(monkeypatch):
    """判定说有证据、答案却说无法回答 → 必须降成 unknown

    真实出现过：检索因为词面重合捞到了升力材料，判定=evidence，
    模型却如实说我答不了倒飞。徽章写"有依据"、正文写"没依据"，
    用户只会觉得这个产品在骗人。
    """
    pkg, ctx = _evidence_package()
    svc, _, tracer = _service(pkg, ctx, monkeypatch)

    class _RefusingLLM:
        available = True
        def chat(self, system, user, **_kw):
            return "当前知识包没有足够依据回答这个问题。"

    monkeypatch.setattr("services.question_service.default_client", lambda: _RefusingLLM())

    data = svc.ask("pkg_t", "倒飞怎么解释")

    assert data.grounding == "unknown"
    assert data.evidence_ids == []      # 没被用上的依据不再声称
    assert data.claim_ids == []
    assert "降为 unknown" in tracer.traces[0].reason


def test_normal_answer_keeps_evidence(monkeypatch):
    """答案正常作答时不能被误降 —— 守卫只降不升"""
    pkg, ctx = _evidence_package()
    svc, _, _ = _service(pkg, ctx, monkeypatch)

    class _AnsweringLLM:
        available = True
        def chat(self, system, user, **_kw):
            return "机翼上下表面压力差产生升力。"

    monkeypatch.setattr("services.question_service.default_client", lambda: _AnsweringLLM())

    data = svc.ask("pkg_t", "飞机为什么能飞")

    assert data.grounding == "evidence"
    assert data.evidence_ids == ["e1"]


def test_trace_keeps_background_material(monkeypatch):
    """只有背景材料时仍判 unknown，但 Trace 要留下「检到过」的痕迹

    否则排查时只看「unknown + 空 ID」会误以为是检索没召回。
    """
    c = _claim("c1", "insufficient")
    e = _evidence("e1")
    pkg = KnowledgePackage(
        package_id="pkg_t", query="测试问题",
        claims=[c], evidence=[e],
        claim_evidences=[ClaimEvidence(claim_id="c1", evidence_id="e1", relation="mentions")],
    )
    svc, _, tracer = _service(pkg, RetrievedContext(claims=[c], evidence=[e]), monkeypatch)

    data = svc.ask("pkg_t", "这怎么解释")

    assert data.grounding == "unknown"
    assert tracer.traces[0].background_evidence_ids == ["e1"]
    assert tracer.traces[0].refuting_evidence_ids == []


def test_hedged_answer_keeps_inference(monkeypatch):
    """答案既说"依据不足"又给了推断 → 保留 inference

    真实出现过：模型答「材料只有一条待验证线索……但存在争议，
    基于现有材料可以推测……」——这是推断，不是拒答。
    判 unknown 会把已经给出的推断藏起来，反而不如 inference 诚实。
    """
    c = _claim("c1", "disputed")
    e = _evidence("e1")
    pkg = KnowledgePackage(
        package_id="pkg_t", query="测试问题",
        claims=[c], evidence=[e],
        claim_evidences=[ClaimEvidence(claim_id="c1", evidence_id="e1", relation="refutes")],
    )
    svc, _, _ = _service(pkg, RetrievedContext(claims=[c], evidence=[e]), monkeypatch)

    class _HedgingLLM:
        available = True
        def chat(self, system, user, **_kw):
            return ("当前知识包没有足够依据完整回答这个问题。"
                    "材料只有一条待验证线索，但该说法存在争议。"
                    "基于现有材料可以推测，它与升力有关。")

    monkeypatch.setattr("services.question_service.default_client", lambda: _HedgingLLM())

    data = svc.ask("pkg_t", "伯努利原理")

    assert data.grounding == "inference"
    assert data.evidence_ids == []      # 推断仍不带证据 ID
