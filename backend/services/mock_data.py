"""阶段 0–2 用的假数据。

**用 Pydantic 模型构造再 dump**，而不是手写 dict —— 这样假数据天然符合契约，
B 拿它做播放器，等 A 的真数据到位能直接替换，不会因为字段对不上返工。

案例用「飞机为什么能飞」，因为它是五个回归案例里唯一自带真实争议的：
伯努利解释 vs 反作用力解释。一条 supported、一条 disputed、一条 insufficient，
正好覆盖播放器要处理的三种展示状态。
"""

from __future__ import annotations

from models import (
    Analogy,
    Claim,
    ClaimEvidence,
    Controversy,
    Evidence,
    GlossaryItem,
    KnowledgePackage,
    RelatedQuestion,
    Scene,
    Script,
    Viewpoint,
    Visual,
)

QUERY = "为什么飞机那么重，却能飞起来？"


def _ev(eid: str, title: str, content: str, author: str, url: str,
        ctype: str = "answer_excerpt", source: str = "zhihu") -> Evidence:
    return Evidence(
        evidence_id=eid, source_type=source, source_name="知乎" if source == "zhihu" else "网页",
        retrieval_channel="zhihu_search" if source == "zhihu" else "global_search",
        title=title, url=url, author=author, content=content, content_type=ctype,
        published_at="2026-09-22", independence_key=f"url:{eid}",
        credibility="high",
    )


def build_mock_package(query: str = QUERY) -> KnowledgePackage:
    evidences = [
        _ev("ev_zh_001", "几百吨重的飞机为什么能飞起来", 
            "机翼上表面弯曲，气流经过时速度更快、静压更低；下表面压强相对较高。"
            "上下表面的压力差给机翼一个向上的合力，这就是升力的主要来源。",
            "清华大学出版社 IT专栏", "https://www.zhihu.com/question/482015979/answer/1"),
        _ev("ev_zh_002", "飞机升力的另一种解释",
            "机翼把大量空气向下加速，根据牛顿第三定律，空气给机翼一个向上的反作用力。"
            "这个角度和压力差解释并不矛盾，只是从动量角度描述同一现象。",
            "某航空工程师", "https://www.zhihu.com/question/482015979/answer/2"),
        _ev("ev_zh_003", "伯努利原理能完整解释飞机为什么能飞吗",
            "伯努利原理是产生升力的重要机制，但单靠它无法解释倒飞、"
            "以及机翼迎角较大时的气流分离现象。说它「完整解释」是不准确的。",
            "流体力学博士", "https://www.zhihu.com/question/482015979/answer/3"),
        _ev("ev_gl_001", "飞机升力的科普说明",
            "升力的大小与空气密度、速度平方、机翼面积成正比，"
            "因此高原机场需要更长的跑道。",
            "科普中国", "https://www.kepuchina.cn/example", ctype="web_snippet", source="web"),
    ]

    claims = [
        Claim(claim_id="cl_001", claim_text="机翼上下表面的压力差产生向上的升力",
              claim_type="mechanism", topic="飞机升力", scope="常规固定翼飞机巡航",
              origin_evidence_ids=["ev_zh_001", "ev_zh_002"], model_confidence="high"),
        Claim(claim_id="cl_002", claim_text="升力本质是机翼把空气向下加速的反作用力",
              claim_type="mechanism", topic="飞机升力",
              origin_evidence_ids=["ev_zh_002"], model_confidence="high"),
        Claim(claim_id="cl_003", claim_text="伯努利原理可以完整解释飞机为什么能飞",
              claim_type="fact", topic="飞机升力", origin_evidence_ids=["ev_zh_003"],
              model_confidence="medium"),
        Claim(claim_id="cl_004", claim_text="升力与速度平方成正比，所以高原起飞需要更长跑道",
              claim_type="fact", topic="飞机升力", scope="高海拔机场",
              origin_evidence_ids=["ev_gl_001"], model_confidence="medium"),
    ]

    claim_evidences = [
        ClaimEvidence(claim_id="cl_001", evidence_id="ev_zh_001", relation="supports",
                      confidence=0.95, rationale="明确给出上下表面压力差的机制",
                      evidence_quote="上下表面的压力差给机翼一个向上的合力"),
        ClaimEvidence(claim_id="cl_001", evidence_id="ev_zh_002", relation="supplements",
                      confidence=0.88, rationale="从动量角度补充同一现象",
                      evidence_quote="这个角度和压力差解释并不矛盾"),
        ClaimEvidence(claim_id="cl_002", evidence_id="ev_zh_002", relation="supports",
                      confidence=0.92, rationale="明确给出牛顿第三定律的解释",
                      evidence_quote="空气给机翼一个向上的反作用力"),
        ClaimEvidence(claim_id="cl_003", evidence_id="ev_zh_003", relation="refutes",
                      confidence=0.90, rationale="明确指出伯努利不能完整解释",
                      evidence_quote="单靠它无法解释倒飞，说它「完整解释」是不准确的"),
        ClaimEvidence(claim_id="cl_004", evidence_id="ev_gl_001", relation="supports",
                      confidence=0.85, rationale="给出升力与速度平方的关系",
                      evidence_quote="升力的大小与空气密度、速度平方成正比"),
    ]

    pkg = KnowledgePackage(
        package_id="kp_mock_001",
        query=query,
        depth="beginner",
        evidence=evidences,
        claims=claims,
        claim_evidences=claim_evidences,
        consensus=["cl_001", "cl_002"],
        controversies=[
            Controversy(
                controversy_id="ct_001",
                title="伯努利原理能否完整解释升力",
                description="有人认为压力差就是全部答案，也有人指出它解释不了倒飞和大迎角情况。",
                claim_ids=["cl_001", "cl_003"],
                evidence_ids=["ev_zh_001", "ev_zh_003"],
                viewpoints=[
                    Viewpoint(position="压力差足以解释升力", claim_ids=["cl_001"],
                              evidence_ids=["ev_zh_001"]),
                    Viewpoint(position="伯努利只是部分原因，不能完整解释",
                              claim_ids=["cl_003"], evidence_ids=["ev_zh_003"]),
                ],
            )
        ],
        unresolved_questions=[
            "倒飞时升力如何产生，现有解释仍不完整",
            "不同翼型下压力差与动量解释各占多大比重，尚无统一结论",
        ],
        analogy=Analogy(
            title="手伸出车窗感受气流",
            source_domain="把手掌斜伸出飞驰的车窗",
            target_domain="机翼产生升力",
            explanation="手掌会感到一股向上的托举力，和机翼被空气托起是同一类现象。",
            mappings=[{"from": "倾斜的手掌", "to": "带迎角的机翼"},
                      {"from": "迎面气流", "to": "相对来流"}],
            limitations=["手掌周围的流场是二维近似，代表不了机翼的三维涡系",
                         "手掌没有后缘襟翼，无法说明增升装置的作用"],
            related_claim_ids=["cl_001"],
        ),
        glossary=[
            GlossaryItem(term="升力", definition="流体对物体产生的垂直于来流方向的合力",
                         related_claim_ids=["cl_001"]),
            GlossaryItem(term="迎角", definition="机翼弦线与来流方向的夹角",
                         related_claim_ids=["cl_001"]),
            GlossaryItem(term="伯努利原理", definition="流速越快静压越低，用于解释压力差来源",
                         related_claim_ids=["cl_003"]),
        ],
        related_questions=[
            RelatedQuestion(question_id="rq_001", question="倒飞的飞机升力从哪来？",
                            reason="当前解释无法覆盖的情形", source="llm"),
            RelatedQuestion(question_id="rq_002", question="高原机场为什么需要更长的跑道？",
                            reason="升力与空气密度、速度的关系", source="zhihu_discovery",
                            url="https://www.zhihu.com/question/example"),
        ],
        created_at="2026-11-29T20:00:00+08:00",
    )
    return pkg.finalize()


def build_mock_script(package: KnowledgePackage, depth: str = "beginner") -> Script:
    """按深度生成假脚本。三档的旁白真的不一样，不是换个语气。"""
    texts = {
        "beginner": [
            ("一架几十吨重的飞机，为什么能飞起来？",
             "机翼像一只倾斜的手掌，把迎面而来的空气压下去"),
            ("空气被压下去，机翼就被托起来。",
             "这就是升力：空气给机翼的反作用力"),
            ("但事情没那么简单。",
             "伯努利原理只能解释一部分，倒飞时它就不够用了"),
        ],
        "advanced": [
            ("升力来自机翼表面的压力分布积分。",
             "上表面流速快、静压低，下表面压力高，形成合力"),
            ("从动量角度看，机翼把空气向下偏转，反作用力同样表现为升力。",
             "两种描述对应同一物理过程"),
            ("单一解释都有边界。",
             "大迎角下的气流分离、倒飞情形，需要引入环量与涡系概念"),
        ],
        "professional": [
            ("升力系数随迎角增大而上升，直到临界迎角发生失速。",
             "压力分布与动量输运是同一控制方程的两种积分形式"),
            ("伯努利方程在定常无粘假设下成立，真实流场需考虑粘性与涡系。",
             "因此不能把压力差解释当作完整因果链"),
            ("工程上以升力系数曲线与风洞数据为准。",
             "理论解释用于理解趋势，不用于定量设计"),
        ],
    }
    visual_types = ["illustration", "diagram", "comparison"]
    scenes: list[Scene] = []
    for i, ((narration, subtitle), vtype) in enumerate(zip(texts.get(depth, texts["beginner"]),
                                                          visual_types)):
        scenes.append(Scene(
            scene_id=f"scene_{i+1:03d}",
            narration=narration,
            subtitle=subtitle,
            visual=Visual(type=vtype, description=f"第 {i+1} 帧示意"),
            highlight_terms=["升力"] if i == 0 else (["伯努利原理"] if i == 2 else []),
            claim_ids=[f"cl_00{i+1}"],
            evidence_ids=[f"ev_zh_00{i+1}"],
            audio_duration_ms=[5200, 4800, 6100][i],
        ))
    return Script(
        script_id=f"sc_{package.package_id}_{depth}",
        package_id=package.package_id,
        depth=depth,          # type: ignore[arg-type]
        title=package.query,
        scenes=scenes,
    ).normalize_order().recalc_timeline()
