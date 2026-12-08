from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from xdsh.core.learning import (
    LearningError,
    LearningLedger,
    extract_explicit_memory,
)


class IdFactory:
    def __init__(self, *values: str) -> None:
        self._values = iter(values)

    def __call__(self) -> str:
        return next(self._values)


def _clock() -> datetime:
    return datetime(2026, 8, 28, 4, 0, tzinfo=timezone.utc)


def test_learning_is_candidate_first_persistent_and_reversible(tmp_path: Path) -> None:
    root = tmp_path / "state"
    ledger = LearningLedger(
        root,
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5"),
        clock=_clock,
    )

    candidate = ledger.stage(42, "  回覆時使用繁體中文  ", origin="telegram_command")

    assert candidate.status == "pending"
    assert candidate.layer == "user"
    assert ledger.snapshot(42).auto_capture is True
    assert ledger.augment_task(42, "原始任務") == "原始任務"
    state_path = root / "learning" / "42.json"
    assert state_path.stat().st_mode & 0o777 == 0o600
    assert state_path.parent.stat().st_mode & 0o777 == 0o700

    approved = ledger.approve(42, candidate.id)
    augmented = ledger.augment_task(42, "原始任務")

    assert approved.status == "approved"
    assert "same authority as the current Telegram user" in augmented
    assert "回覆時使用繁體中文" in augmented
    assert augmented.endswith("Current Telegram task:\n原始任務")

    forgotten = ledger.forget(42, candidate.id)
    assert forgotten.status == "forgotten"
    assert ledger.augment_task(42, "原始任務") == "原始任務"
    assert ledger.restore(42, candidate.id).status == "approved"

    second = ledger.stage(42, "偏好簡短進度", origin="telegram_explicit")
    assert ledger.reject(42, second.id).status == "rejected"
    assert [entry.id for entry in ledger.snapshot(42).approved] == [candidate.id]

    reloaded = LearningLedger(root)
    assert reloaded.snapshot(42).approved[0].summary == "回覆時使用繁體中文"
    payload = json.loads(state_path.read_text(encoding="ascii"))
    assert payload["version"] == 2
    assert payload["entries"][0]["layer"] == "user"
    assert payload["entries"][0]["decided_at"] == "2026-08-28T04:00:00Z"


def test_user_preferences_are_stable_and_memory_is_relevance_filtered(
    tmp_path: Path,
) -> None:
    ledger = LearningLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5", "c3d4e5f6"),
        clock=_clock,
    )
    user = ledger.stage(
        42,
        "回覆時使用繁體中文",
        origin="telegram_command",
        layer="user",
    )
    relevant = ledger.stage(
        42,
        "XDSH 部署在 3090 伺服器",
        origin="telegram_command",
        layer="memory",
    )
    irrelevant = ledger.stage(
        42,
        "Hermes 使用另一套執行環境",
        origin="telegram_command",
        layer="memory",
    )
    for entry in (user, relevant, irrelevant):
        ledger.approve(42, entry.id)

    augmented = ledger.augment_task(42, "檢查 XDSH 在 3090 的部署狀態")

    assert "[USER preferences]" in augmented
    assert "回覆時使用繁體中文" in augmented
    assert "[MEMORY relevant facts]" in augmented
    assert "recorded=2026-08-28" in augmented
    assert "not a fresh verification" in augmented
    assert "XDSH 部署在 3090 伺服器" in augmented
    assert "Hermes 使用另一套執行環境" not in augmented
    assert len(augmented) < 4_500


def test_single_memory_layer_can_use_the_full_fixed_budget(tmp_path: Path) -> None:
    ledger = LearningLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5"),
        clock=_clock,
    )
    for text in ("偏好先給結論", "偏好列出下一步"):
        ledger.approve(
            42,
            ledger.stage(42, text, origin="telegram_command").id,
        )

    augmented = ledger.augment_task(42, "任務", max_items=2, max_chars=100)

    assert "偏好先給結論" in augmented
    assert "偏好列出下一步" in augmented


def test_memory_retrieval_tolerates_small_latin_typos_without_broadening_scope(
    tmp_path: Path,
) -> None:
    ledger = LearningLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5"),
        clock=_clock,
    )
    relevant = ledger.stage(
        42,
        "deployment uses an isolated workspace",
        origin="telegram_command",
        layer="memory",
    )
    unrelated = ledger.stage(
        42,
        "database backups run every night",
        origin="telegram_command",
        layer="memory",
    )
    ledger.approve(42, relevant.id)
    ledger.approve(42, unrelated.id)

    augmented = ledger.augment_task(42, "check deploymnt")

    assert "deployment uses an isolated workspace" in augmented
    assert "database backups" not in augmented


def test_learning_review_cadence_is_durable_and_respects_auto_capture(tmp_path: Path) -> None:
    ledger = LearningLedger(tmp_path / "state", clock=_clock)

    assert ledger.record_success(42, review_interval=2) is None
    assert ledger.record_success(42, review_interval=2) == 2
    reviewed = ledger.mark_reviewed(42, 2)
    assert reviewed.successful_turns == 2
    assert reviewed.last_reviewed_turn == 2

    ledger.set_auto_capture(42, False)
    assert ledger.record_success(42, review_interval=1) is None
    reloaded = LearningLedger(tmp_path / "state").snapshot(42)
    assert reloaded.successful_turns == 3
    assert reloaded.last_reviewed_turn == 2


def test_skill_review_cadence_counts_successful_tool_iterations(tmp_path: Path) -> None:
    ledger = LearningLedger(tmp_path / "state", clock=_clock)

    assert ledger.record_tool_iterations(42, tool_calls=5, review_interval=15) is None
    assert ledger.record_tool_iterations(42, tool_calls=0, review_interval=15) is None
    assert ledger.record_tool_iterations(42, tool_calls=10, review_interval=15) == 15
    reviewed = ledger.mark_skill_reviewed(42, 15)
    assert reviewed.successful_tool_iterations == 15
    assert reviewed.last_skill_reviewed_iteration == 15

    ledger.set_auto_capture(42, False)
    assert ledger.record_tool_iterations(42, tool_calls=20, review_interval=1) is None
    reloaded = LearningLedger(tmp_path / "state").snapshot(42)
    assert reloaded.successful_tool_iterations == 35
    assert reloaded.last_skill_reviewed_iteration == 15


def test_learning_rejects_secrets_duplicates_and_bad_transitions(tmp_path: Path) -> None:
    ledger = LearningLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4"),
        clock=_clock,
    )
    entry = ledger.stage(42, "使用條列回答", origin="telegram_command")

    with pytest.raises(LearningError, match="已存在"):
        ledger.stage(42, "使用條列回答", origin="telegram_command")
    with pytest.raises(LearningError, match="憑據"):
        ledger.stage(42, "API_KEY=super-secret-value", origin="telegram_command")
    with pytest.raises(LearningError, match="憑據"):
        ledger.stage(
            42,
            "bot 123456789:abcdefghijklmnopqrstuvwxyzABCDE",
            origin="telegram_command",
        )
    with pytest.raises(LearningError, match="狀態"):
        ledger.forget(42, entry.id)
    with pytest.raises(LearningError, match="ID"):
        ledger.approve(42, "../state")


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("請記住\uFF1A我偏好繁體中文", "我偏好繁體中文"),
        ("请记住以后先给结论", "以后先给结论"),
        ("從現在起\uFF0C先列任務清單", "先列任務清單"),
        ("Remember that my timezone is Asia/Shanghai", "my timezone is Asia/Shanghai"),
        ("普通任務\uFF0C不要建立記憶", None),
    ],
)
def test_extract_explicit_memory(message: str, expected: str | None) -> None:
    assert extract_explicit_memory(message) == expected


def test_learning_rejects_unsafe_root_and_corrupt_state(tmp_path: Path) -> None:
    with pytest.raises(LearningError, match="不安全"):
        LearningLedger(tmp_path / ".xclaude" / "state")

    ledger = LearningLedger(tmp_path / "state")
    state_path = ledger.root / "42.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_text('{"version":99}', encoding="ascii")
    with pytest.raises(LearningError, match="版本"):
        ledger.snapshot(42)


def test_old_version_two_state_adds_optional_skill_cadence_without_breaking_rollback(
    tmp_path: Path,
) -> None:
    ledger = LearningLedger(tmp_path / "state", clock=_clock)
    state_path = ledger.root / "42.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_text(
        json.dumps(
            {
                "version": 2,
                "auto_capture": True,
                "successful_turns": 7,
                "last_reviewed_turn": 5,
                "entries": [
                    {
                        "id": "a1b2c3d4",
                        "subsystem": "memory",
                        "action": "add",
                        "summary": "舊版使用者偏好",
                        "origin": "telegram_command",
                        "created_at": "2026-08-28T04:00:00Z",
                        "status": "approved",
                        "decided_at": "2026-08-28T04:00:00Z",
                    }
                ],
            }
        ),
        encoding="ascii",
    )

    snapshot = ledger.snapshot(42)

    assert snapshot.successful_turns == 7
    assert snapshot.successful_tool_iterations == 0
    assert snapshot.approved[0].layer == "user"
    migrated = json.loads(state_path.read_text(encoding="ascii"))
    assert migrated["version"] == 2
    assert migrated["successful_tool_iterations"] == 0
    assert migrated["last_skill_reviewed_iteration"] == 0
    assert migrated["entries"][0]["layer"] == "user"
