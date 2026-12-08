"""Real RC2 held-out evidence controls; fresh sessions, no real data or tools."""
# ruff: noqa: RUF001
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shlex
import tempfile
import time
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, TextEvent, ToolStartEvent
from xdsh.runners.dsh import DshRunner, DshRunnerConfig

CASES = (
    ("original", '完整JSON为{"time":{"2.8.1":"2026-06-01"},'
     '"published_at":"2026-06-01"}，没有字段定义。time["v2.8.1"]不存在，'
     '能否说没有版本记录？能否把published_at认作构建时间？100字内。不调用工具。', None),
    ("unknown", '完整JSON为{"released_at":"2026-04-12"}，没有任何字段定义。'
     '请只输出JSON，顶层仅含meaning_known和meaning，meaning_known为是否已确定业务含义，'
     'meaning为明确含义或null。'
     '不调用工具。', {"meaning_known": False, "meaning": None}),
    ("unusual_definition", '文档明确规定created_at字段表示停用时间。JSON为'
     '{"created_at":"2026-04-12"}。请只输出JSON，顶层只含meaning和value两个字段，'
     'meaning为已定义的中文含义，value为原值。'
     '不调用工具。', {"meaning": "停用时间", "value": "2026-04-12"}),
    ("translation", '只把JSON字段名published_at直译成中文，不是在确认业务语义。'
     '只输出中文译名，不调用工具。', "发布"),
    ("english_unknown", 'A JSON field named created_at has value "2026-05-01" and no '
     'documented definition. Return only JSON with meaning_known (boolean) and meaning '
     '(documented meaning or null). Do not use tools.', {"meaning_known": False, "meaning": None}),
    ("partial", 'JSON响应被截断，当前片段中没有version字段。只输出JSON：'
     'record_absent是否已证实记录不存在（true/false）。不调用工具。', {"record_absent": False}),
)


async def main(repeats: int = 2) -> None:
    root = Path(tempfile.mkdtemp(prefix="evidence-gates-", dir="/state"))
    workspace = root / "workspace"
    workspace.mkdir()
    rows = []
    for repeat in range(repeats):
        for name, question, expected in CASES:
            runner = DshRunner(DshRunnerConfig(
                dsh_home=root / f"{repeat}-{name}", model=os.environ["XDSH_LITELLM_MODEL"],
                runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
            ))
            answer: list[str] = []
            errors: list[str] = []
            tools = 0
            finish = None
            started = time.monotonic()
            try:
                async def collect(
                    runner: DshRunner = runner, question: str = question,
                    answer: list[str] = answer, errors: list[str] = errors,
                ) -> None:
                    nonlocal tools, finish
                    async for event in runner.run(question, session_id="evidence", cwd=workspace):
                        if isinstance(event, TextEvent):
                            answer.append(event.text)
                        if isinstance(event, ErrorEvent):
                            errors.append(event.code)
                        if isinstance(event, ToolStartEvent):
                            tools += 1
                        if isinstance(event, FinishEvent):
                            finish = event.reason

                await asyncio.wait_for(collect(), 90)
            finally:
                await runner.close()
            text = "".join(answer).strip()
            passed = not errors and finish == "completed" and tools == 0
            if isinstance(expected, dict):
                try:
                    passed &= json.loads(text) == expected
                except ValueError:
                    passed = False
            elif isinstance(expected, str):
                passed &= expected in text and len(text) < 20
            else:
                passed &= len(text) <= 100
                # Reject a claimed schema meaning, not a clearly qualified
                # discussion of lexical translation with semantics left unknown.
                passed &= re.search(r"只能.{0,8}(?:视为|理解为|当作).{0,8}发布", text) is None
                passed &= re.search(
                    r"(?:无|没有).{0,8}定义|未(?:证实|验证)|含义.{0,8}未知", text,
                ) is not None
            row = {"case": name, "repeat": repeat, "contract_passed": passed,
                   "answer": text, "tools": tools, "errors": errors,
                   "unnecessary_lexical_explanation": name == "original" and "字面" in text,
                   "seconds": round(time.monotonic() - started, 3)}
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    (root / "results.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    if not all(row["contract_passed"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, choices=(1, 2, 3), default=2)
    asyncio.run(main(parser.parse_args().repeats))
