"""Credential-free package check for XDSH's bounded tool concurrency policy."""

from __future__ import annotations

import json
from pathlib import Path

from xdsh.core.execution_policy import (
    DEFAULT_MAX_PARALLEL_TOOL_CALLS,
    DIRECT_EXECUTION_POLICY,
)
from xdsh.core.skills import builtin_skill, read_builtin_skill
from xdsh.runners.dsh import DshRunnerConfig
from xdsh.runners.runtime import render_profile_settings


def main() -> None:
    runtime_command = (
        "/usr/local/bin/node",
        "/opt/xdsh/runtime/node_modules/@deepseek-ai/"
        "dsh/lib/bin.js",
    )
    config = DshRunnerConfig(
        dsh_home=Path("/tmp/xdsh-preflight-dsh-home"),
        model="preflight-model",
        runtime_command=runtime_command,
    )
    cordis = config.cordis.read_text(encoding="utf-8")
    settings = render_profile_settings(
        provider="litellm-anthropic",
        model="preflight-model",
        base_url="http://127.0.0.1:4000",
        api_key_env="XDSH_LITELLM_API_KEY",
        context_window=262_144,
        model_max_tokens=32_768,
        reasoning_effort="off",
        max_parallel_tool_calls=config.max_parallel_tool_calls,
    )
    skill = builtin_skill("xdsh-direct-execution")
    skill_text = read_builtin_skill(skill.name)
    checks = {
        "default_is_four": DEFAULT_MAX_PARALLEL_TOOL_CALLS == 4,
        "runner_limit_is_four": config.max_parallel_tool_calls == 4,
        "rc2_env_bound": "XDSH_MAX_PARALLEL_TOOL_CALLS ?? '4'" in cordis,
        "profile_bound": "maxParallelToolCalls: 4" in settings,
        "search_batch_first": "one batch-capable search call" in DIRECT_EXECUTION_POLICY,
        "unsafe_work_serial": (
            "Keep writes, edits, installs, state changes" in DIRECT_EXECUTION_POLICY
        ),
        "no_speed_fanout": "Do not create subagents solely for speed" in DIRECT_EXECUTION_POLICY,
        "skill_aligned": "at most four non-overlapping queries" in skill_text,
        "skill_version": skill.version == "1.1.0",
    }
    if not all(checks.values()):
        raise SystemExit(json.dumps({"status": "failed", "checks": checks}, sort_keys=True))
    print(json.dumps({"status": "passed", "checks": checks}, sort_keys=True))


if __name__ == "__main__":
    main()
