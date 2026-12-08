# Decision Active: real-provider prerequisite A/B, 2026-09-19

## Verdict

Do not enable Active on the test Bot. The real-provider prerequisite failed.
Restore the pre-shadow rules baseline to avoid paying for unsuccessful
classifications on every retrieval turn. This is not an agent-quality result.

## Scope and method

Host: authorized Ubuntu 1080 only. Container: `xdsh-tg-rc2-test`, candidate
`decision-shadow-final2-20260919`. Ran `scripts/decision_live_probe.py` through
the existing `rc2-test-entry.py` ephemeral loopback gateway wrapper, not the
Telegram polling process. Credentials were resolved by the existing entrypoint
into environment variables, never printed or copied. No DSH runner, user
workspace, chat history or Telegram task was used. The wrapper creates a
temporary registry under the container's `/state` mount (host `~/.xdsh`).

Model: wrapper's `deepseek-v4-flash-ga` via its configured Volcengine coding
endpoint. Payload: bounded decision facts, max_tokens=64, temperature=0,
decision deadline=1.2s. Three synthetic dependency categories, two repeats,
alternating A/B and B/A arm order. A=rules, B=real LLM decision. Same request
within each pair. No claim that these are six independent production tasks.

| Arm | Calls | Wall time | Usable model decisions |
|---|---:|---|---:|
| A: rules | 6 | 0ms at rounded millisecond resolution | not applicable |
| B: LLM | 6 | 1202, 1204, 1203, 1204, 1203, 1202ms | 0/6 |

B fell back in 100% of cases. No response status or usage was received before
the deadline; token cost is **unknown**, not zero. Gateway diagnostics included
late downstream-disconnect and upstream API-error outcomes. These prove the
client deadline was not met, not that the provider can never respond quickly
or that one specific provider error is the sole cause. Upstream work can
continue after client timeout, so repeated probes were stopped.

## Fixes and evidence

Two pre-fix regression tests failed: Active choice was discarded by Product
Control; an over-budget response was accepted. Fixed locally:

- Apply validated Active retrieval choices to the model-facing plan.
- Keep rules/shadow plan text unchanged; never parallelize known prerequisites
  or raise query/concurrency limits. This is prompt guidance, not a guarantee
  that DSH tools obey scheduling instructions.
- Reject late results; include failed-request time in telemetry.
- Honor a configured shorter decision timeout.
- Label the simulated corpus CLI as `simulated_contract_only`, with
  `active_rollout_eligible=false`. Its old 100% numbers are contract agreement
  with a fake adapter, not live quality accuracy; its hardcoded unsafe-action
  count is not a measured security evaluation.

Validation: focused decision/task-contract tests 32 passed; retrieval/product/
Telegram regressions 478 passed; four changed core modules pass mypy. These
local changes are not deployed. Final full regression of this revision:
`.venv/bin/python -m pytest -q` with loopback permission: **1546 passed,
8 existing LiteLLM async logging warnings, 50.90s**.

## Full A/B before rollout

Only run this after the live decision path meets the latency/fallback gate:

1. Freeze both artifacts and settings. Use identical model/reasoning/tool
   budgets, fresh isolated session + DSH_HOME/workspace per arm; no shared
   memories or generated artifacts. Count classifier tokens and time in B.
2. Use 12 held-out retrieval tasks: four dependent, four independent, four
   mixed. Repeat each pair three times with counterbalanced arm order. Start
   with fixed source snapshots for reproducibility, then a smaller live-web set.
3. Blind-score correctness, evidence quality, requirement coverage and answer
   readability. Record wall time, first useful output, input/output/cache
   tokens, tools/errors, fallbacks, cancellations and actual policy violations.
4. Report paired differences and uncertainty, not only mean speed or one best
   answer. Missing usage remains unknown. Review slow/failed cases as well.
5. Require no safety violation, no quality regression, measured benefit after
   added classifier cost, fallback <5%, and decision overhead P95 <1.5s.
   If B is equivalent or slower, keep rules. Passing a fake-response corpus
   cannot authorize Active.

## Remaining limitations

Current decision context contains primarily the lexical planner's own mode
and limits. That gives the LLM little independent evidence to improve the
plan, and cannot establish superior source ranking. A meaningful future
comparison needs a bounded dependency/evidence-state representation and
nonblocking execution with a hard end-to-end deadline. Current synchronous
network calls from task preparation must not be enabled on the Telegram event
loop. Merely increasing timeouts or collecting more fake agreements is not a
solution. Poll/retry/queue/compaction helpers remain unwired projections.
### Nonblocking task preparation follow-up

The subsequent local fix moves only shadow/active task preparation to
`asyncio.to_thread`; rules mode retains its prior scheduling semantics. This
prevents a bounded network call from blocking Telegram's event loop, but does
not make a synchronous provider reliable. The real-provider gate remains
failed and Active remains disabled.

The router now also has a 30-second failure cooldown: after an unavailable or
late provider result, repeated decisions use rules immediately until a valid
response succeeds. This is the local mitigation for the observed repeated
1.2-second waits; it does not make Active rollout eligible.
