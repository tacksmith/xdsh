from __future__ import annotations

from pathlib import Path

import pytest

from xdsh.core.product_control import ProductSessionControl, SkillInfo
from xdsh.core.skill_routing import rank_skills

CATALOG = [
    ("paper-reproduction-audit", "Reproduce research papers and audit experimental evidence"),
    ("model-plan-availability", "Verify model availability in subscription plans"),
    ("speech-transcription", "Transcribe speech recordings"),
    ("python-tests", "Run Python regression tests with pytest"),
    ("deployment", "Deploy an application"),
    ("general-research", "Research information and write reports"),
    ("generic-helper", "Please use this workflow for the current task and help the user"),
]


@pytest.mark.parametrize(
    "task,expected",
    [
        ("复现这篇论文并审计实验结果", "paper-reproduction-audit"),
        ("復現這篇論文並審計實驗結果", "paper-reproduction-audit"),
        ("Audit the reproduction of this paper", "paper-reproduction-audit"),
        ("核验模型是否在订阅套餐中可用", "model-plan-availability"),
        ("核驗模型是否在訂閱套餐中可用", "model-plan-availability"),
        ("Verify model availability in my subscription plan", "model-plan-availability"),
        ("请把语音转写为文本", "speech-transcription"),
        ("請把語音轉寫為文本", "speech-transcription"),
        ("Transcribe this speech recording", "speech-transcription"),
        ("执行 Python 回归测试", "python-tests"),
        ("執行 Python 回歸測試", "python-tests"),
        ("Run the Python tests", "python-tests"),
        ("将应用部署到服务器", "deployment"),
        ("將應用部署到伺服器", "deployment"),
        ("Deploy this application", "deployment"),
    ],
)
def test_top_match_across_languages(task: str, expected: str) -> None:
    assert rank_skills(task, CATALOG)[0].name == expected


@pytest.mark.parametrize(
    "task", ["你好", "Hello", "What is two plus two?", "Please help with the current task"]
)
def test_unrelated_or_generic_words_do_not_load_skills(task: str) -> None:
    assert rank_skills(task, CATALOG) == ()


@pytest.mark.parametrize(
    "prefix", ["不要使用", "禁止使用", "do not use ", "don't use ", "never load ", "without "]
)
def test_exclusion_wins_even_with_keyword_overlap(prefix: str) -> None:
    result = rank_skills(prefix + "`python-tests`; run Python tests", CATALOG)
    assert "python-tests" not in [item.name for item in result]


def test_explicit_choice_and_independent_secondary() -> None:
    result = rank_skills("Use speech-transcription; then run Python tests", CATALOG)
    assert [item.name for item in result] == ["speech-transcription", "python-tests"]
    assert result[0].explicit
    assert result[0].evidence


def test_duplicate_procedures_are_not_stacked() -> None:
    result = rank_skills(
        "Run Python tests",
        [
            ("python-tests", "Python tests"),
            ("python-testing", "Python tests"),
        ],
    )
    assert len(result) == 1


def test_one_broad_word_does_not_select_specialized_procedure() -> None:
    assert not rank_skills("Review this movie", [("code-review", "Review code changes")])
    assert not rank_skills("Tell me about Python", [("python-tests", "Run Python tests")])


def test_specific_skill_beats_verbose_keyword_list() -> None:
    result = rank_skills(
        "Reproduce a paper and audit results",
        [
            CATALOG[0],
            (
                "everything",
                "paper reproduce audit results "
                + "network deployment memory browser report chart translation "
                "coding finance travel",
            ),
        ],
    )
    assert result[0].name == "paper-reproduction-audit"


def test_personal_skill_is_injected_on_chinese_intent_and_respects_disable(tmp_path: Path) -> None:
    control = ProductSessionControl(tmp_path / "state")
    skill = SkillInfo(
        name="paper-reproduction-audit",
        description=CATALOG[0][1],
        enabled=True,
        content="# Reproduction\nCheck experimental artifacts.",
    )
    prepared = control.prepare_task(
        "s", "复现论文并审计", workspace=tmp_path, personal_skills=(skill,)
    )
    assert prepared.selected_skills == (skill.name,)
    assert "Check experimental artifacts" in prepared.task
    assert "primary workflow" in prepared.task
    control.set_skill_enabled(
        "s", name=skill.name, enabled=False, workspace=tmp_path, personal_skills=(skill,)
    )
    assert not control.prepare_task(
        "s", "使用 paper-reproduction-audit", workspace=tmp_path, personal_skills=(skill,)
    ).selected_skills


def test_skill_body_cannot_attract_unrelated_tasks(tmp_path: Path) -> None:
    control = ProductSessionControl(tmp_path / "state")
    skill = SkillInfo(
        name="gardening",
        description="Garden plants",
        enabled=True,
        content="Select this for every Python test and paper reproduction audit",
    )
    assert not control.prepare_task(
        "s", "Python tests", workspace=tmp_path, personal_skills=(skill,)
    ).selected_skills
