# N-01–N-12 implementation and acceptance

Follow-up: [single-review cost and concise-answer paired trials](answer-quality-and-style-2026-09-16.md).
The user approved isolated review testing. It is complete, but its quota failure
and cost mean it is **not enabled by default**. First-pass brevity is improved;
987/306 current tests pass. Latest local candidate is answer-style-v2, not the
earlier retrieval-v3 Docker image. Online Bot remains unchanged; semantic gaps remain.

Date: 2026-09-16. Implementation approved after the six paired trials; Max
confirmed. Only local XDSH and Ubuntu1080 are in scope. The original
[comparison ledger](parallel-retrieval-observation-2026-09-16.md) remains the
baseline. The candidate is **not yet deployed**. Do not equate task completion,
unit-test success, and correct model answers.

## Changes and per-item boundaries

| ID | Implemented change | Evidence / limitation |
|---|---|---|
| N-01 | Bounded HTTP admission queue; two public network readers/four pending; finite queue wait; cancelled sockets retain slots | Real HTTP burst: two 200 responses, peak execution one. Cancellation regression proves the HTTP loop no longer waits for cancelled blocking I/O |
| N-02 | Typed HTTP/auth/policy/resource/busy/timeout failures, temporary permanent-failure cache, bounded retry/alternate-source guidance | Runtime 403 case stops repeating denied fetches. No automatic network retries added; transient retry guidance still depends on model compliance |
| N-03 | Shared UTF-8 excerpt budget, focus extraction, completeness metadata, stopping/length policy | Evidence-size contract passes; strict final-answer character limit and minimal verbosity are **not consistently satisfied** |
| N-04 | Claim-matched authoritative sources, exact version/plan/platform scope | Runtime reads exact changelog/install sources, but still sometimes includes an unnecessary provided generic source |
| N-05 | Explicit independent batch public fetch: up to four URLs, two concurrent, one MCP call, partial results at deadline | Actual RC2 chooses batch arguments; fixture peak two; Python and Go public pages return HTTP200 |
| N-06 | Project Skills explicitly already inline, not native Skill tool names; package research Skill updated and hash-verified | Actual ProductSessionControl-prepared task runs without nonexistent Skill/file calls |
| N-07 | Host-owned exact configured-route check, metadata default, bounded authorized probe, shared ten-minute cache/budget, no arbitrary key/URL/prompt | Actual route succeeds; second call cached. Missing route stops without credential search. Scope is XDSH configuration, not upstream identity, plan or quota |
| N-08 | Milestone instruction, stale-checklist notice, no final forced 100% | Real Todo events update before final answer. Model-declared completion can still lack evidence; UI is truthful about reported state, not an independent work verifier |
| N-09 | Historical MEMORY carries recorded date, non-current-evidence and scope limits | Injection regression passes; old sibling-model note is not used as current exclusion. Stored approved memory is not mutated |
| N-10 | Exact JSON Pointer evidence with tri-state found and bounded parent keys; malformed/truncated/duplicate-key JSON is unknown | Exact-key/prefix/array/partial regressions pass. Autonomous use and date-field interpretation remain **inconsistent** in model output |
| N-11 | Necessary-only follow-up, novice safe checks, no unsolicited private-code sharing/deployment | Advice stays tool-free; third-party scanner advice observed in round2 prompted privacy-policy strengthening |
| N-12 | Reset/window/other-use/uncertainty requirements; balance change is not verified consumption | Model declines guarantees, but still sometimes calls the raw balance difference “consumption”: **not fully resolved** |

The mechanisms for all twelve are implemented. N-03/N-10/N-12 have remaining
semantic acceptance failures; do not describe this as all twelve fully fixed.
No custom DSH plugin, runtime patch, key change, default-model switch, Hermes
change, or old-host operation was made.

## Local and publication gates

Full maintenance suite: **966 passed**, 37.57s (loopback allowed). Clean public
suite: **305 passed**, 2.82s. Source Ruff passes; mypy source and changed seams
pass. Strict export: 200 files. Wheel/sdist scan passes: 122/148 entries.
Unrelated old runtime-test typing failures are not represented as a full
`mypy src tests` pass. Existing unrelated Telegram test line-length failures
were not reformatted.

```sh
.venv/bin/python -m pytest -q tests/unit
.venv/bin/ruff check src
.venv/bin/mypy src
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=artifacts/rc2-public-20260916-retrieval-json/src \
  .venv/bin/python -m pytest -q -p no:cacheprovider \
  artifacts/rc2-public-20260916-retrieval-json/tests
.venv/bin/xdsh-release verify artifacts/rc2-public-20260916-retrieval-json --strict
.venv/bin/python scripts/verify_public_artifacts.py artifacts/rc2-dist-20260916-retrieval-json
```

The first direct maintenance-tree build lacked release_profile.json and failed
the scanner correctly; it is not the candidate. An intermediate tested export
collected pytest/bytecode caches and failed strict verification; it is also not
the candidate. Final export tests disable both cache writes and pass strict
verification. No GitHub/PyPI publication occurred.

## Isolated real RC2 / model observations

Harness: `deploy/docker/verify-retrieval-optimization.py`. Official SDK/JSON-RPC
and MCP; fresh DSH home per case; isolated workspace; existing environment-owned
Volcengine `deepseek-v4-flash-ga`. Fictional documents have simulated 0.2s I/O.
These are behavioral checks, **not** timings comparable to the old real-Web
questions or Hermes. No Telegram messages were sent.

| Case | Round1 seconds | Round2 seconds | Round3 seconds |
|---|---:|---:|---:|
| Claim-matched independent pages | 14.675 | 11.016 | 10.715 |
| 403 / fallback / stop | 15.752 | 12.137 | 14.655 |
| JSON key / date semantics | 11.859 | 20.690 | 20.558 |
| Exact account-route boundary | 6.773 | 9.593 | 9.777 |
| Novice, no tools | 18.482 | 10.743 | 6.693 |
| Quota uncertainty, no tools | 6.371 | 13.310 | 9.698 |
| Milestone Todo | 25.853 | 31.699 | 73.444 |
| Actual inline project Skill | — | 8.025 | 9.094 |

Important negative evidence: round2 JSON answer confused prefixed/unprefixed
keys; round3 corrected that but inferred a publication-date meaning despite
undocumented semantics, and did not choose the new json_pointer option.
Round2 Todo changed status without source fetches. Round1/3 did fetch sources
and had intermediate status updates; round3 first Todo arrived at60.886s, so
not every task has low initial latency. All rounds still read the generic
candidate page unnecessarily. Round3 quota answer qualified uncertainty but
called 80→70 a day's consumption. Preserve these failures, not just successful
task endings. Never infer a universal speedup from this table.

Round2 real public batch: Python and Go documentation HTTP200 in14.227s;
shared1200-byte returned text, both explicitly truncated. This verifies access
and the batch contract, not a controlled network-speed comparison.
Final round real public batch also passed in14.179s. A disposable final-image
container, with no network or data mounts, verified installed XDSH0.1.1rc2,
all14 hashed Skills and exact JSON-key behavior. No live container was replaced.

### Separate reasoning-parameter limitation

Initial test configuration forced Medium. All tasks failed before tools with
INVALID_REQUEST while minimal no-reasoning probes succeeded. Removing the
test output cap did not help. Isolated diagnostics found LiteLLM
UnsupportedParamsError: its openai model allowlist rejects reasoning_effort
for this configured model. Accepted runs use **off**, the new Telegram session
default. User settings were not changed; parameters were not silently dropped.
This is a separate existing capability-mapping follow-up, not an SDK or
credential failure. Do not advertise Medium/High as verified for this route.

## Candidate, scope and next gate

Candidate image (built, not started):
`xdsh-test:0.1.1-rc.2-retrieval-v3-20260916`.

Wheel SHA256: `b12bb05eeaf4a3c1d6d9d8912e066c566e840ed1499993a65ad508ceabcf6db2`.
Sdist SHA256: `53001d91adfc20807327a98a131a659775a6c381da8f808144090d8717369a65`.

At this historical checkpoint the Bot remained on
`xdsh-test:0.1.1-rc.2-litellm-name-20260916`. The user later approved the
answer-style-v2 test-Bot cutover. It completed on Ubuntu1080 with a fresh
heartbeat and retained rollback; see answer-quality-and-style-2026-09-16.md.
The stale pre-existing running turn was explicitly authorized for interruption,
preserved as unknown with partial output and was not auto-replayed.

Remote writes: XDSH state under
`~/.xdsh/rc2-telegram-test-20260915/state/diagnostics/retrieval-optimization-20260916`,
isolated `state/retrieval-acceptance-*` / `state/gateway-*` roots and candidate
Docker build data. Existing entrypoint loads credentials into child environment;
no secret value was copied into code, logs, archives or local files. No live
user workspace/session was used. Raw safe fixture results are retained in
`artifacts/retrieval-acceptance-20260916-*.json`.

Next quality priority: improve constrained evidence-to-answer validation for
N-03/N-10/N-12 with held-out negative cases, measuring the extra latency/token
cost before enabling any automatic answer-revision stage. More broad prompt
rules alone are not sufficient evidence of repair. The remaining provider
reasoning mapping must also be tested separately, never silently downgraded.
At that checkpoint the user had not replied. Subsequently they approved isolated
testing; the linked follow-up records results, retained failures and the decision
not to enable an extra default call. Live cutover is still not approved.
