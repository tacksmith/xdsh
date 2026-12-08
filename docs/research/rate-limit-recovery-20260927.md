# 429 recovery window — 2026-09-27

Scope: shared source and isolated tests only. No Bot deployment, restart,
remote operation, task replay or live provider request in this change.

## Checklist

1. [x] Reproduce early exhaustion: defaults allow only 1+2+4=7 seconds;
   a fourth structured 429 cancels the task before recovery.
2. [x] Inspect installed official RC2 retry executor and adapter (no edits).
3. [x] Implement a bounded minute-scale window and coordinate retry guards.
4. [x] Verify native executor, cancellation, exhaustion and non-429 failures.
5. [x] Validate shared/public builds and record remaining limits.

## Acceptance

- Normal mode, explicit RATE_LIMIT only; default five retries with 5s initial
  exponential backoff, 120s per-wait cap and 10% jitter (155s nominal total).
- Count consecutive failure episodes, never cumulative retries across a long
  task. Keep existing output; no whole-task or completed-tool replay.
- Dedicated 429 protection owns that retry budget. The generic retry guard
  still bounds other failures and bounds 429 when no dedicated guard exists.
- Structured scheduled delay is visible independently from Retry-After.
- Respect explicit operator overrides. Never enable native `always` mode.

## Installed RC2 findings

`@deepseek-ai/dsh-llm-retry` 0.1.1-rc.2 uses a cancellable native timer and
emits `llm/retry` before waiting, then `llm/retry-started`. Retry budgets are
keyed by turn/step/provider/policy. A finite `failure.providerRetryAfterMs`
overrides exponential backoff; a hint larger than maxDelayMs terminates normal
recovery instead of retrying sooner than the provider permits.

However, `dsh-llm-pi-ai` RC2 `mapStopReason` constructs failure with only code
and message, dropping Retry-After metadata on its terminal error-event path.
Preserving the gateway hint does not prove this adapter honors it. The new
default fallback window therefore must work without that hint. Do not patch
installed packages or reconstruct structured events from stdout.

## Evidence

Initial regression command:
`python -m pytest -q tests/unit/test_rate_limit.py -k 'minute_boundary or four_429s'`
failed both cases (7s < 60s; delegate cancelled after fourth 429).

The generic guard also reproduced an early stop on the sixth retry even when
the dedicated policy allowed eight. It now defers only the explicit 429
counter to the inner protection; other retry counts are not forgiven by an
interleaved 429. Standalone generic protection remains intact. A later typed
TIMEOUT/AUTH/INVALID_REQUEST/QUOTA_EXCEEDED no longer inherits an earlier 429
as its terminal classification. This does not add retries for those failures.

| Check | Final result |
| --- | --- |
| Four focused test files (rate limit, events, guards, runtime compatibility) | 112 passed |
| `python -m pytest -q tests/unit` | 1880 passed, 52.29s; 8 existing LiteLLM cleanup warnings |
| Exported-source test profile | 701 passed, 8.15s (subset of the above, not extra unique cases) |
| `ruff check src tests`; `mypy src tests` | Passed; 229 source files type-checked |
| `python -m xdsh.ops.rate_limit_probe` | Storm bounds/partial retention and queue admission passed |
| Actual RC2 retry executor + virtual timers | 9 scenario groups passed; zero live provider requests |
| Public export and strict hash verification | 248 files; 36 test files; passed |
| Fresh final wheel installation without dependencies | Default policy and normalized retry event import/assertions passed |

The native executor harness calls the installed official module, not a
reimplementation. Only its event store, failure payloads and clock are test
doubles. The one-minute quota fixture resumes the same failed step on request 5
at virtual t=75s (waits 5+10+20+40); persistent failure exhausts five waits at
t=155s. A new step starts at retry 1. Typed 90s Retry-After, over-cap refusal,
eight non-retryable error codes, caller cancellation, runtime disposal and both
jitter boundaries also passed. This is **not** a live ARK quota measurement or
an end-to-end proof that the pi-ai adapter preserves Retry-After.

Reproduce that probe from the repository with an independently installed RC2
npm prefix (the path is an explicit argument; no configuration or secrets read):

```sh
.venv/bin/python -c 'import json; from dataclasses import asdict; from xdsh.core.rate_limit import RateLimitPolicy; print(json.dumps(asdict(RateLimitPolicy())))' | node scripts/native_retry_probe.mjs <npm-prefix>
```

The initial full/public attempts inside the tool sandbox had 9 failures at
`socket.bind(127.0.0.1)` plus loopback-related skips. Re-running with permission
for isolated loopback fixtures produced the all-pass results above; no source
workaround, real provider credentials or production network calls were used.

## Changed areas

1. Core policy, retry event and guard coordination: `core/rate_limit.py`,
   `core/events.py`, `core/run_guard.py`.
2. Official RC2 configuration and notification adapter:
   `runners/anthropic_litellm.cordis.yml`, `runners/dsh_events.py`.
3. Visible scheduled delay: `telegram/render.py`; no synthetic stdout events.
4. Bootstrap templates, all three public READMEs, provider/container guidance
   and environment examples agree with the new defaults.
5. Four regression test files, `scripts/native_retry_probe.mjs`, this evidence,
   handoff and parity status record the acceptance and deployment boundary.

## Final artifact and deployment boundary

Candidate version remains `0.1.1rc2`, compatible with the pinned RC2 runtime.
Final artifacts are under
`/private/tmp/xdsh-rate-recovery-20260927.qblKcU/dist-final/`:

- Wheel SHA-256:
  `1a41eb4f15407e16917178bf8a3b909c20ac7b34e63ac43d566708d62c869c8c`.
- Source archive SHA-256:
  `d1d3994ebc9d859441b1d8a6b6fff6e81b54f58be43c52f65e8b0212616cea0f`.

This supersedes the earlier local R2 candidate, **not the running Bots**. No Mac
or 1080 install/restart and no remote reads/writes occurred. The older live
wheel identity in HANDOFF remains last-verified identity, not a current health
check. Old artifacts/state/workspaces are untouched; no failed research task
was restarted. The native probe read only the official installed RC2 package.

Next deployment must be explicitly authorized for its target, check for idle
work, retain rollback, and inspect numeric `XDSH_RATE_LIMIT_*` overrides without
printing secrets. Existing explicit shorter policies intentionally win over
new defaults; an upgrade alone cannot silently overwrite them. Running tasks
keep captured settings. Verify `/doctor` shows the intended effective policy.
Persistent quota exhaustion, source-adapter hint loss and unclassified timeouts
remain limits, not grounds for unbounded or whole-task replay.
