"""Credential-free container acceptance for Wave 2 knowledge and Skill metrics."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from xdsh.core.knowledge import SessionKnowledgeStore
from xdsh.core.learning import LearningLedger
from xdsh.core.metrics import RunMetric, RunMetricsStore


def _run(root: Path) -> dict[str, object]:
    state = root / "state"
    knowledge = SessionKnowledgeStore(
        state / "knowledge",
        max_turns_per_session=2,
        max_turns_per_chat=3,
    )
    knowledge.record_turn(
        chat_id=42,
        session_id="telegram-chat-42",
        created_at="2026-08-28T06:00:00Z",
        user_text="檢查 XDSH 3090 部署 TOKEN=super-secret-value",
        assistant_text="XDSH 3090 部署健康",
        model="test-model",
    )
    current_results = knowledge.search(
        chat_id=42,
        query="XDSH 3090",
        session_id="telegram-chat-42",
    )
    cross_chat_results = knowledge.search(
        chat_id=7,
        query="XDSH 3090",
        session_id=None,
    )

    ids = iter(("a1b2c3d4", "b2c3d4e5", "c3d4e5f6"))
    learning = LearningLedger(state, id_factory=lambda: next(ids))
    entries = (
        learning.stage(
            42,
            "回覆時使用繁體中文",
            origin="live_preflight",
            layer="user",
        ),
        learning.stage(
            42,
            "XDSH 部署在 3090 伺服器",
            origin="live_preflight",
            layer="memory",
        ),
        learning.stage(
            42,
            "Hermes 使用另一套執行環境",
            origin="live_preflight",
            layer="memory",
        ),
    )
    for entry in entries:
        learning.approve(42, entry.id)
    augmented = learning.augment_task(42, "檢查 XDSH 在 3090 的部署")

    metrics = RunMetricsStore(state / "metrics.sqlite3")
    metrics.record(
        RunMetric(
            finished_at=1_000.0,
            model="test-model",
            succeeded=True,
            finish_reason="completed",
            duration_ms=1_000,
            first_event_ms=100,
            cold_start_ms=80,
            cold_start_retries=0,
            tool_calls=2,
            total_tokens=120,
            selected_skills=("bounded-research",),
        )
    )
    outcome = metrics.summary(since=0).skill_outcomes
    knowledge_bytes = knowledge.path.read_bytes()
    result = {
        "passed": (
            len(current_results) == 1
            and not cross_chat_results
            and b"super-secret-value" not in knowledge_bytes
            and "[USER preferences]" in augmented
            and "[MEMORY relevant facts]" in augmented
            and "XDSH 部署在 3090 伺服器" in augmented
            and "Hermes 使用另一套執行環境" not in augmented
            and len(outcome) == 1
            and outcome[0].skill == "bounded-research"
            and outcome[0].runs == 1
            and outcome[0].succeeded == 1
        ),
        "fts_results": len(current_results),
        "cross_chat_results": len(cross_chat_results),
        "credential_absent": b"super-secret-value" not in knowledge_bytes,
        "user_layer_present": "[USER preferences]" in augmented,
        "relevant_memory_present": "XDSH 部署在 3090 伺服器" in augmented,
        "irrelevant_memory_absent": "Hermes 使用另一套執行環境" not in augmented,
        "skill_outcomes": len(outcome),
        "database_modes": {
            "knowledge": oct(knowledge.path.stat().st_mode & 0o777),
            "metrics": oct(metrics.path.stat().st_mode & 0o777),
        },
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    if root.exists():
        raise SystemExit("preflight root must not already exist")
    root.mkdir(mode=0o700, parents=True)
    try:
        result = _run(root)
        print(json.dumps(result, sort_keys=True))
        if not result["passed"]:
            raise SystemExit(1)
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    main()
