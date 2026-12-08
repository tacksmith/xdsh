from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

from xdsh.ops.efficiency_audit import (
    HermesTurn,
    XdshTurn,
    build_report,
    load_hermes_turns,
    load_xdsh_turns,
    normalize_prompt,
    prompt_digest,
)


def _xdsh_database(path: Path) -> None:
    connection = sqlite3.connect(path)
    connection.execute(
        """
        create table turns (
            id text,
            chat_id integer,
            session_key text,
            session_id text,
            prompt text,
            status text,
            partial_text text,
            started_at real,
            updated_at real,
            queue_id text,
            recovery_notified integer
        )
        """
    )
    connection.executemany(
        "insert into turns values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                "x1",
                1,
                "main",
                "s1",
                "  Inspect\n three files  ",
                "completed",
                "secret response",
                1_000.0,
                1_012.5,
                None,
                0,
            ),
            (
                "x2",
                1,
                "main",
                "s1",
                "still running",
                "running",
                "",
                2_000.0,
                2_010.0,
                None,
                0,
            ),
        ],
    )
    connection.commit()
    connection.close()


def _hermes_database(path: Path) -> None:
    connection = sqlite3.connect(path)
    connection.execute(
        "create table sessions (id text, source text, started_at real)"
    )
    connection.execute(
        """
        create table messages (
            id integer,
            session_id text,
            role text,
            content text,
            timestamp real,
            finish_reason text,
            display_kind text,
            active integer
        )
        """
    )
    connection.execute("insert into sessions values ('h1', 'telegram', 900.0)")
    connection.executemany(
        "insert into messages values (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, "h1", "user", "Inspect three   files", 1_004.0, None, None, 1),
            (2, "h1", "assistant", "", 1_006.0, "tool_calls", None, 1),
            (3, "h1", "tool", "sensitive tool output", 1_007.0, None, None, 1),
            (4, "h1", "assistant", "sensitive answer", 1_009.0, "stop", None, 1),
            (5, "h1", "user", "internal", 1_020.0, None, "internal_notification", 1),
        ],
    )
    connection.commit()
    connection.close()


def test_prompt_normalization_is_stable_without_retaining_text() -> None:
    assert normalize_prompt("  Inspect\n three files  ") == "Inspect three files"
    assert prompt_digest("Inspect three files") == prompt_digest(
        "  Inspect\n three   files  "
    )


def test_loaders_extract_terminal_metadata_only(tmp_path: Path) -> None:
    xdsh_path = tmp_path / "xdsh.sqlite3"
    hermes_path = tmp_path / "hermes.sqlite3"
    _xdsh_database(xdsh_path)
    _hermes_database(hermes_path)

    xdsh = load_xdsh_turns(xdsh_path, since=900.0, min_prompt_chars=8)
    hermes = load_hermes_turns(hermes_path, since=900.0, min_prompt_chars=8)

    assert xdsh == (
        XdshTurn(
            prompt_hash=prompt_digest("Inspect three files"),
            prompt_chars=19,
            started_at=1_000.0,
            duration_ms=12_500,
            status="completed",
        ),
    )
    assert hermes == (
        HermesTurn(
            prompt_hash=prompt_digest("Inspect three files"),
            prompt_chars=19,
            started_at=1_004.0,
            duration_ms=5_000,
            api_calls=2,
            tool_calls=1,
            finish_reason="stop",
        ),
    )


def test_report_pairs_nearest_instances_and_never_serializes_content() -> None:
    digest = prompt_digest("Inspect three files")
    report = build_report(
        xdsh_turns=(
            XdshTurn(digest, 19, 1_000.0, 12_500, "completed"),
            XdshTurn(digest, 19, 2_000.0, 20_000, "completed"),
        ),
        hermes_turns=(
            HermesTurn(digest, 19, 1_004.0, 5_000, 2, 1, "stop"),
            HermesTurn(digest, 19, 2_003.0, 10_000, 3, 2, "stop"),
        ),
        max_start_delta_seconds=60.0,
    )

    assert report["matched_pairs"] == 2
    xdsh_duration = cast(dict[str, float | int | None], report["xdsh_duration_ms"])
    hermes_duration = cast(dict[str, float | int | None], report["hermes_duration_ms"])
    ratios = cast(dict[str, float | int | None], report["xdsh_over_hermes_ratio"])
    pairs = cast(list[dict[str, object]], report["pairs"])
    assert xdsh_duration["median"] == 16_250
    assert hermes_duration["median"] == 7_500
    assert ratios["median"] == 2.25
    assert pairs[0]["start_delta_ms"] == 4_000

    serialized = json.dumps(report, sort_keys=True)
    assert "Inspect" not in serialized
    assert "sensitive" not in serialized
