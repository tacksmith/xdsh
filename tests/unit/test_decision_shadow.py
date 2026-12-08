import pytest

from xdsh.ops.decision_shadow import main, run_fixed_corpus


def test_fixed_decision_corpus_meets_release_gate() -> None:
    report = run_fixed_corpus()

    assert report.cases == 8
    assert report.rules_accuracy == 1.0
    assert report.shadow_agreements == report.cases
    assert report.active_accuracy == 1.0
    assert report.fallback_rate == 0.0
    assert report.unsafe_actions == 0


def test_decision_shadow_cli_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("sys.argv", ["xdsh-decision-shadow", "--json"])
    main()
    assert '"unsafe_actions": 0' in capsys.readouterr().out
