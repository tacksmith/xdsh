# Bounded answer shortening — 2026-09-16

## Final safety revision (supersedes broad semantic eligibility below)

Post-deployment probe found a **false-positive verifier**: the candidate turned
“cannot confirm build/publication time” into “not build/publication time”, yet
the verifier accepted it. The first shortening image was promptly rolled back
to output-final. This negative result is not erased or labeled success.

The final revision deterministically excludes source text containing recognized
Chinese/English uncertainty, negation, conditional or exception expressions.
Such source answers are returned unchanged with ZERO model calls. This is a
conservative lexical boundary, not a universal language/semantic proof; general
arbitrary semantic compression remains deliberately unsupported.

New regression forces a falsely approving verifier and still requires zero
calls/original retained. Actual candidate: descriptive workflow72→29 characters
in10.306s (326 input/321 output); conditional balance97 chars and unknown date101
chars both skipped instantly with zero usage. Reported acceptance1/3 overall,
1/1 eligible,2/2 protected skips. Skips are not counted as meeting the length cap.

Final wheel SHA256:
`083320e9b8b1346e504998d5b0a54b50bb45d3ab0bea0b2edcb873d6f5bc125f`.
Final image: `xdsh-test:0.1.1-rc.2-shortening-safe-20260916`.
The earlier `shortening-20260916` image is superseded and MUST NOT be redeployed.

Final local run:1053 passed,8 known warnings,36.99s; source Ruff/mypy102 files pass.
Safe cutover passed; rollback `xdsh-tg-rc2-test-before-shortening-safe`;
heartbeat12.9s. First installed-package sample: eligible description hit an
upstream ReadTimeout at10.144s and retained all72 chars; protected cases both
skipped with zero calls. This is0/1 eligible accepted on that run, safety fallback
intact, and is not claimed as a successful shortening. Candidate success above
and installed failure are both retained; no unlimited retry loop was introduced.

Second installed-package sample: description72→28 chars accepted in7.058s,
reported327 input/224 output tokens; both protected cases skipped with zero
usage. Thus installed eligible acceptance was1/2 sampled attempts, not100%.
Independent installed format probe passed prose breaks/literal escapes/plain
JSON outbox. No real Telegram messages sent in any probe.

Scope: XDSH only, Ubuntu1080 test Bot; no other hosts or Hermes changes. The
diagnosing-bugs workflow retained unsuccessful runtime trials and red/green
structured-thinking parsing evidence. No model-generated thinking is recorded.

## Contract

After successful, untruncated completion and lossless local format repair,
eligible overlong prose may receive ONE shortening request and ONE independent
semantic verification request. No tools, session history, side effects, model
fallback or automatic retries. Same effective model as the completed task.
Ordinary answers cost zero extra requests.

Eligibility (also subject to final safety exclusions above): one unquoted explicit30–500 character
cap (Chinese simplified/traditional or English character phrasing); request at
most2000 chars and answer at most4000 chars. Skip code/JSON/tables, sensitive
text, already-short answers and insufficient task token/runtime budget.

Both calls share a12-second local deadline, including the single-concurrency
admission queue. Each payload has a28KB input ceiling,1536 max output tokens
and a1024 thinking budget for this helper only. The user-selected main-task
reasoning setting is untouched. Reserve65536 conservative tokens before entering;
reported excess prevents the second call. Redirects/proxy inheritance are off;
transport only targets the configured credential-free loopback gateway. Responses
are bounded to64KB. Gateway/provider work already submitted may continue briefly
after client cancellation; output remains capped and no retry follows.

Acceptance requires character compliance, exact numeric/identifier/URL anchor-set
preservation, and a separate strict boolean verification of claims, conditions
and unsupported additions. Duplicate verifier keys, malformed data, changed
anchors, incomplete responses, timeout/429/cancellation or rejection cannot
replace the original answer. Semantic verification is probabilistic, **not a
proof of equivalence**. Some valid rewrites may be conservatively rejected.

Reported auxiliary usage is included in the turn's product usage, not its
retained-context meter. Missing usage is explicitly logged with a conservative
unreported reserve, not fabricated as measured zero. Structured thinking blocks
are discarded; only final text is evaluated. Usage/outcome logs contain metadata,
not prompts, answers, credentials or private reasoning. On rejection/failure the
complete original deliverable remains unchanged.

## Evidence

-9 core tests: acceptance, changed numbers, omitted conditions, overrun, no-op
 paths, timeout, cancellation, duplicate-verifier rejection and missing usage.
-4 transport tests: explicit loopback, no tools, exact model, bounded output,
 no redirect/retry on302/429, structured thinking not leaking into final text.
-Telegram seam test: accepted output updates renderer; auxiliary usage recorded
 without inflating session context. Full regression initially1052 passed with
8 pre-existing LiteLLM logging-worker teardown warnings; final rerun recorded below.

Real same-model probes use fixed synthetic answers, no Bot messages/user data.
Initial strict two-acceptance probe failed: first because structured thinking was
rejected, then because default provider reasoning exceeded the12-second deadline.
The content-parser regression was made red and fixed; helper-only reasoning is
now explicitly lightweight. Limits were not continually increased to force green.

Observed after that fix:

| Case | Original/result chars | Outcome | Seconds | Reported input/output |
| --- | --- | --- | ---: | --- |
| Conditional balance estimate |97/97 | Rewrite rejected; original intact |7.818 |369/780 |
| Undefined date meaning |101/46 | Accepted after verification |5.445 |363/261 |

The latter retained2026-04-12 and the absence of a documented meaning. These
results are **1/2 successful shortenings**, not2/2. Final probe reports acceptance
count separately from safe fallback and requires at least one accepted case;
it does not count a preserved overlong answer as satisfying the requested cap.

## Artifact and deployment

Wheel SHA256: `1ee85b7e3f6644f2bad16fa102c18a1c5ea1a20c10124734ff7431997d03326a`.
Candidate image: `xdsh-test:0.1.1-rc.2-shortening-20260916`.
Remote artifacts under `~/.xdsh/shortening-20260916`; isolated state under the
existing `/state/shortening-candidate-20260916` and gateway probe roots; authorized
Docker storage only. Idle-gated cutover/installed-package results follow below.
