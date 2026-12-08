"""Apply an authorized native Hermes configuration, preserving unrelated values.

Run inside the approved Hermes container, supplied via stdin. No secret values
are printed. The backup stays in that instance; no sessions/artifacts are edited.
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path

MARKER = "Research integrity for scientific reproduction tasks (local policy, 2026-09-28):"
MODEL = "deepseek-v4-flash-ga"


def proposed_config(original: dict, policy: str) -> dict:
    if not policy.startswith(MARKER) or not 500 <= len(policy) <= 4000:
        raise ValueError("unexpected policy document")
    result = copy.deepcopy(original)
    agent = result.setdefault("agent", {})
    current = agent.get("system_prompt", "") or ""
    if not isinstance(current, str):
        raise ValueError("nontext native prompt needs separate review")
    if MARKER in current:
        raise ValueError("policy already present; do not append twice")
    agent["system_prompt"] = current.rstrip() + ("\n\n" if current else "") + policy.rstrip()
    agent.setdefault("reasoning_overrides", {})[MODEL] = "high"
    return result


def assert_idle(root: Path) -> None:
    with sqlite3.connect((root / "state.db").as_uri() + "?mode=ro", uri=True) as db:
        active = db.execute(
            "select count(*) from session_turn_leases where expires_at>?", (time.time(),),
        ).fetchone()[0]
        recent = db.execute(
            "select count(*) from messages where timestamp>? and role in ('user','tool')",
            (time.time() - 180,),
        ).fetchone()[0]
        pending = db.execute(
            "select count(*) from delivery_obligations where state!='delivered'",
        ).fetchone()[0]
    state = json.loads((root / "gateway_state.json").read_text())
    if active or recent or pending or state.get("active_agents"):
        raise RuntimeError("Hermes is not confirmed idle")


def main() -> None:
    import yaml
    from hermes_cli.config import atomic_config_write, resolve_ephemeral_system_prompt_from_config
    from hermes_constants import resolve_reasoning_config

    parser = argparse.ArgumentParser(description=__doc__)
    policy_input = parser.add_mutually_exclusive_group(required=True)
    policy_input.add_argument("--policy", type=Path)
    policy_input.add_argument("--policy-base64")
    parser.add_argument("--expected-sha256")
    args = parser.parse_args()
    root = Path("/var/lib/hermes")
    path = root / "config.yaml"
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    original = yaml.safe_load(raw)
    assert_idle(root)
    if os.environ.get("HERMES_EPHEMERAL_SYSTEM_PROMPT"):
        raise RuntimeError("environment override requires separate review")
    current = resolve_ephemeral_system_prompt_from_config(original)
    if current != (original.get("agent", {}).get("system_prompt", "") or ""):
        raise RuntimeError("active personality override requires separate review")
    policy = (args.policy.read_text() if args.policy else
              base64.b64decode(args.policy_base64, validate=True).decode("utf-8"))
    proposed = proposed_config(original, policy)
    expected_reasoning = {"enabled": True, "effort": "high"}
    if resolve_reasoning_config(proposed, MODEL) != expected_reasoning:
        raise RuntimeError("native per-model reasoning configuration did not resolve")
    if MARKER not in resolve_ephemeral_system_prompt_from_config(proposed):
        raise RuntimeError("native prompt resolver did not include policy")
    if not args.expected_sha256:
        print(json.dumps({"dry_run": True, "before_sha256": digest,
                          "native_reasoning": expected_reasoning, "policy_would_load": True}))
        return
    if args.expected_sha256 != digest:
        raise RuntimeError("configuration changed since review")
    backup = root / "config.yaml.before-research-quality-20260928"
    descriptor = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(raw)
    assert_idle(root)
    if path.read_bytes() != raw:
        raise RuntimeError("configuration changed before apply; backup retained")
    atomic_config_write(path, proposed)
    installed = yaml.safe_load(path.read_bytes())
    if installed != proposed:
        raise RuntimeError("configuration readback differed; inspect retained backup")
    print(json.dumps({"applied": True, "before_sha256": digest,
                      "after_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "native_reasoning": expected_reasoning, "policy_would_load": True,
                      "backup": backup.name}))


if __name__ == "__main__":
    main()
