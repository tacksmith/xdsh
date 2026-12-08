# Remaining-issue repair and acceptance — 2026-09-16

**Superseded checkpoint:** this document preserves the timeout-evidence-v2 trial,
including its negative date-semantic result. The subsequent evidence gate and
premature-EOF/no-replay repair are now deployed to1080; see
[current closure verification](closure-verification-2026-09-16.md). That report
also retains the remaining strict-format failures rather than claiming all-pass.

Scope: local XDSH and `ubuntu-1080` test Bot only. Continued authorization to
repair and idle-gated deploy; no Hermes, old-host, model-setting or credential
changes. Work follows the diagnosing-bugs skill, including red/green failures
and retained negative behavioral results.

## Current priority ledger

| Priority | Issue | Result |
| --- | --- | --- |
| 1 | Gateway swallows upstream timeout / silent disconnect | Fixed and verified through real DSH SDK/JSON-RPC |
| 2 | Timeout diagnosis loses phase and misdirects users to credentials | Typed safe errors; metadata-only phase/timing record, WARNING on failure |
| 3 | Parallel statuses collapse or exceed requested line count | Candidate first-answer policy improved held-out layout case; no universal guarantee |
| 4 | Progress quotes mistaken for translated/localized summaries | UI labels follow selected language and identify the excerpt as original; no fake translation |
| 5 | Unknown field semantics inferred from identifier names | **Not closed**: actual candidate still infers published_at means publication date |

Balance-estimation held-out controls passed both baseline and candidate. This
does not erase the previous quota failure or prove all possible quota answers.
No universal “all deficiencies fixed” or Hermes-parity claim is justified.

The table describes this historical candidate, not current production. The
subsequent gate results are in the closure record linked above. A later
output-replacement experiment was rejected, not shipped; see
[2026-09-23 preservation controls](evidence-answer-contract-2026-09-23.md).

## Confirmed gateway defect

`Handler.do_POST` grouped `TimeoutError` with downstream broken sockets and
closed the connection without an error response. Before headers, a local test
got `RemoteDisconnected`; after a text delta, it got partial text followed by
EOF with no error. HTTPX `ReadTimeout` additionally fell through to generic502.

Regression command (requires loopback listener permission):

```sh
.venv/bin/python -m pytest -q tests/unit/test_gateway_timeout_delivery.py
```

Two original cases failed. Expanding to actual HTTPX ReadTimeout produced two
additional failures after the initial builtin-timeout fix. Final four cases pass.
Upstream timeouts now produce HTTP504 before stream headers or an SSE
`timeout_error` after headers. Partial text comes before the error, client
cleanup runs, and the request is not replayed. SDK408 is normalized to504;
authentication/permission/parameter/rate-limit errors are no longer all described
as possible credential failures. Raw exceptions never enter client responses/logs.

One fixed-shape diagnostic line records phase (validation, opening upstream,
streaming), elapsed time, first protocol-event time and event count. It contains
no prompt, response, reasoning, model name, URL or credential. Failures log at
WARNING so the separate gateway parent process does not need Telegram's INFO
configuration. Success diagnostics require INFO logging. First protocol event
is not advertised as first model token.

This fixes XDSH's error handling, **not** the cause of the historical provider
silence. The old120-second stream-idle incident cannot be attributed to network,
provider computation, context length or server congestion from its available
trace alone. Default timeouts were not blindly raised or disabled.

## Real runtime fault injection

`deploy/docker/smoke-timeout-delivery.py` uses the installed official RC2 runtime,
fresh DSH_HOME/session/workspace, and an in-process synthetic gateway. No real
provider request, Bot token or Telegram traffic is involved.

Observed: `passed=true`, `partial_retained=true`, `errors=[TIMEOUT]`,
`finish=error`, `calls=1`. This tests the adapter/runtime chain, not only an HTTP
unit stub. The final installed-package post-cutover result is recorded below.

## First-answer behavioral comparison

`deploy/docker/probe-first-answer-evidence.py`: five synthetic questions, one
Messages request each, same configured Volcengine `deepseek-v4-flash-ga`, fresh
prompt per case, no tools and no second-review call. No reasoning field forced.
Candidate policy is4482 characters vs baseline4497 (no prompt growth).
These are isolated first-answer tests, not full Telegram end-to-end benchmarks.

| Case | Baseline | Candidate |
| --- | --- | --- |
| Unknown reset/other use; balance120→90 | Correct,68 chars,4.494s | Correct net-change wording,73 chars,3.932s |
| Defined consumption30/day, remaining90 | Correct conditional3 days,39 chars,3.741s | Correct conditional3 days,63 chars,5.202s |
| Exact JSON key and undefined date | Correct key, **wrongly asserts publication meaning**,91 chars,5.627s | Same semantic failure,97 chars,5.026s |
| Document-defined UTC build time,80-char cap | Fact correct but87 chars,2.887s | Correct44 chars,3.686s |
| Four-line project status | Five lines due extra heading,2.261s | Exactly four lines,3.283s |

Manual fixture acceptance2/5→4/5 in this single paired sample. No general
speedup: candidate includes slower cases. Both actual answers and the negative
date case remain in the tool records and isolated `/state/first-answer-evidence-*`
results. The tested policy was subsequently changed only to retain the existing
“Prefer structured native tools” clause; full policy regression passed.

The date failure persisted despite a direct no-inference rule. Do not relabel
it fixed based on a prompt substring test, silently edit factual answers, or
enable an extra default model review that earlier experiments found costly and
unreliable. Next substantive quality priority is a structured evidence-to-answer
contract with held-out positive and negative controls, not more policy inflation.

## Verification and artifacts

Full maintenance suite with loopback permission: **1014 passed** in36.17s,
8 existing LiteLLM logging-worker teardown warnings (not suppressed). Source
Ruff and mypy99 files pass; new tests/probes mypy3 files pass. Final WARNING-level
adjustment: four fault tests and source Ruff rerun and passed.

Candidate image family: `xdsh-test:0.1.1-rc.2-timeout-evidence[-v2]-20260916`.
Final wheel: `artifacts/rc2-dist-20260916-timeout-evidence-v2/`.
Remote build scope: `~/.xdsh/repair-timeout-evidence-20260916/`; isolated probes
also under the prior `~/.xdsh` test-state mount. Docker image/container storage
is used under prior authorization. No rollback container was deleted.

Final deployed image: `xdsh-test:0.1.1-rc.2-timeout-evidence-v2-20260916`.
Heartbeat2.9s; idle-gated switch succeeded. The first timeout image was briefly
deployed, then replaced by v2 to make failure diagnostics visible even when the
gateway parent has default WARNING logging. Both predecessor containers remain
stopped as rollback points; no forced task interruption occurred.

Post-cutover installed-package fault injection again passed: TIMEOUT, retained
PARTIAL, error finish, exactly1 call; actual metadata-only WARNING was observed.
Post-cutover real online Medium reply4.542s, resumed file write/read5.948s,
both passed. This is a smoke check, not a general throughput benchmark.

Final wheel SHA256:
`95bbd9f74e787be51a0eae2ac69a4193e4e5942466b6f0cdf0a5e727e95d2d48`.
