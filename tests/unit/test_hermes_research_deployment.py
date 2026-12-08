"""Configuration-only companion rollout must not overwrite the independent agent."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "deploy/hermes/configure-research-policy.py"
spec = importlib.util.spec_from_file_location("hermes_research_deployment", SCRIPT)
assert spec is not None and spec.loader is not None
deployment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deployment)
POLICY = SCRIPT.with_name("research-integrity.md").read_text()


def test_only_native_prompt_and_selected_model_effort_change() -> None:
    original = {
        "agent": {"reasoning_effort": "none", "system_prompt": "Existing instructions",
                  "reasoning_overrides": {"other-model": "medium"}},
        "providers": {"custom": {"credential_env": "EXISTING_PROVIDER_KEY"}},
        "terminal": {"cwd": "/existing-workspace"},
    }
    proposed = deployment.proposed_config(original, POLICY)
    assert proposed["providers"] == original["providers"]
    assert proposed["terminal"] == original["terminal"]
    assert proposed["agent"]["reasoning_effort"] == "none"
    assert proposed["agent"]["system_prompt"].startswith("Existing instructions\n\n")
    assert proposed["agent"]["reasoning_overrides"] == {
        "other-model": "medium", "deepseek-v4-flash-ga": "high",
    }
    before_agent = original["agent"]
    assert isinstance(before_agent, dict)
    assert "deepseek-v4-flash-ga" not in before_agent["reasoning_overrides"]
    assert before_agent["system_prompt"] == "Existing instructions"


def test_repeated_install_is_rejected_without_duplicate_prompt() -> None:
    once = deployment.proposed_config({}, POLICY)
    with pytest.raises(ValueError, match="already present"):
        deployment.proposed_config(once, POLICY)


@pytest.mark.parametrize("text", ["unreviewed text", deployment.MARKER, "x" * 8000])
def test_invalid_policy_rejected(text: str) -> None:
    with pytest.raises(ValueError, match="unexpected policy"):
        deployment.proposed_config({}, text)


def test_no_xdsh_dependencies_or_task_answers_in_native_policy() -> None:
    assert "xdsh" not in POLICY.lower()
    assert "scrublet" not in POLICY.lower()
    assert "20260927" not in POLICY
    assert "only to relevant research" in POLICY
