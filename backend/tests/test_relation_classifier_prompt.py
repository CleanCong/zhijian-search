from evidence.relation_classifier import MATCH_PROMPT_VERSION, RELATION_PROMPT


def test_prompt_treats_semantically_equivalent_evidence_as_support():
    assert MATCH_PROMPT_VERSION == "v2"
    assert "逻辑等价地表达" in RELATION_PROMPT
    assert "应判 supports，而不是 supplements" in RELATION_PROMPT
