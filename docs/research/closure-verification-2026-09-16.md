# Follow-up closure verification — 2026-09-16

Scope: XDSH and Ubuntu1080 test Bot only. No Hermes changes, old-host access,
user-session resets, model changes, credential disclosure or sandbox expansion.
Diagnosis followed the diagnosing-bugs red/green and retained-evidence workflow.

## Confirmed fixes

1. Premature upstream EOF was previously indistinguishable from an ordinary
   iterator finish. The gateway now recognizes actual SSE termination (including
   fragmented frames), reports `UPSTREAM_STREAM_INCOMPLETE` through the runner,
   preserves partial output and shows an actionable localized recovery hint.
2. Real RC2 fault injection exposed **four** upstream requests after the first
   incomplete stream. Official native retry configuration included SERVER,
   TRANSPORT and EMPTY_RESPONSE. These ambiguous failures are no longer replayed;
   only explicit RATE_LIMIT remains eligible for bounded native retry. This
   deliberately trades automatic transient-server recovery for avoiding duplicate
   generation/cost and repeated state-changing plans. No custom DSH plugin.
3. Unknown field semantics now receive a request-scoped evidence gate, with an
   exact bounded JSON literal when unambiguous. Explicit definitions take priority;
   translation-only requests are exempt. The gate does not add tools, another
   model request, a changing system prompt or a runtime restart. Raw-value lookup
   metadata explicitly does not establish field semantics.

## Local verification

```sh
.venv/bin/python -m pytest -q tests/unit
.venv/bin/ruff check src
.venv/bin/mypy src
uv build --wheel --offline --out-dir artifacts/rc2-dist-20260916-closure-deploy
```

1029 unit tests passed in37.28s. Eight existing LiteLLM logging-worker teardown
warnings remain visible; they are not suppressed or claimed fixed. Ruff passed;
mypy passed99 source files. Regression coverage includes raw fragmented SSE,
timeouts before/after headers, premature EOF, no replay, core task preparation,
stable runtime reuse, exact literal preservation and translation/positive controls.
An existing configuration test initially failed because it required the unsafe
old retry list; it now asserts the intentionally narrowed official contract.

Wheel SHA256:
`7ac0738e2044059301806a4819fa53423ad1140f2c6fb80b066950e6ded6174b`.

## Real model acceptance and remaining limits

`deploy/docker/smoke-evidence-gates.py --repeats 3`: six fresh-session cases,
three repetitions, official RC2 runtime, Volcengine deepseek-v4-flash-ga.
No tools, real user data, Telegram messages or secondary model review calls.
Final candidate: **16/18 strict output contracts**, no execution errors; manual
semantic review passed all18. One otherwise correct original answer exceeded
100 characters; one correct JSON object was enclosed in a Markdown code fence.
These are real residual formatting failures, NOT counted as passes. Strict
arbitrary model-output formatting is not guaranteed by a prompt-only gate.
Answers were not truncated or factually rewritten to make the test green.

Earlier negative trials are retained: unsupported publication semantics before
the gate; one raw-date substitution before verbatim evidence; extra JSON nesting
and keys before fixtures explicitly required exact top-level output; repeated
length overrun. Scoring distinguishes qualified discussion of a word's literal
translation from an actual assertion of an undocumented field definition. It
still rejects the original unsupported “can only be publication time” claim.
No universal factual-accuracy, all-shortcomings-closed or Hermes-parity claim.

Historical provider silence cannot be attributed conclusively from the old
trace. Its missing evidence cannot be reconstructed by increasing timeouts;
current gateway phase/timing diagnostics and explicit errors address observability.

## Deployment

Candidate built offline from the prior live image plus the verified wheel:
`xdsh-test:0.1.1-rc.2-closure-20260916`.
Idle-gated switch uses `deploy/docker/switch-test-bot-image.py`; rollback name
`xdsh-tg-rc2-test-before-closure`. Remote artifacts are under
`~/.xdsh/closure-20260916`; isolated probe state is under the existing `/state`
mount, plus authorized Docker storage. The Bot's credentials/settings are reused
in memory by the existing audited deployment helper, never printed.

Post-switch acceptance completed with the installed package (no candidate
PYTHONPATH): heartbeat healthy8.5s; TIMEOUT and UPSTREAM_STREAM_INCOMPLETE each
retained PARTIAL, emitted finish=error and made exactly1 upstream call. Real
Medium reply passed2.956s (first text2.911s); resumed synthetic write/read passed
6.116s (first text1.623s), two successful tools and verified BLUE42 file contents.
The switch helper confirmed a fresh heartbeat and the old container stopped.
