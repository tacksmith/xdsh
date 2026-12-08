from xdsh.core.evidence import with_evidence_decision_gate


def test_gate_keeps_unknown_meanings_separate_from_observed_values() -> None:
    task = 'JSON字段published_at没有定义, 能不能认作构建时间?'
    result = with_evidence_decision_gate(task)
    assert "naming convention is not a field definition" in result
    assert "meaning remains unverified" in result
    assert result.endswith(task)
    assert with_evidence_decision_gate(result) == result


def test_gate_preserves_positive_definitions_and_does_not_force_tools() -> None:
    result = with_evidence_decision_gate("文档定义字段 built_at 是UTC构建完成时间。请解释。")
    assert "Use explicit definitions when supplied" in result
    assert "does not require extra tools" in result


def test_gate_does_not_add_cost_to_unrelated_conversation() -> None:
    assert with_evidence_decision_gate("你好") == "你好"
    assert with_evidence_decision_gate("Hello Springfield") == "Hello Springfield"
    task = "只把JSON字段名published_at直译成中文"
    assert with_evidence_decision_gate(task) == task


def test_gate_repeats_only_complete_unambiguous_literal_without_changing_it() -> None:
    literal = '{"x": "2026-04-12", "precise": 1.00000000000000001}'
    result = with_evidence_decision_gate("JSON " + literal)
    assert result.count(literal) == 2
    for source in ('{"x":{"nested":1}', '{"x":1,"x":2}', '{"x":1} {"y":2}'):
        assert "Verbatim JSON" not in with_evidence_decision_gate("JSON " + source)
