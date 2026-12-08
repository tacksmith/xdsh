# Output repair task ledger

Scope: local XDSH and Ubuntu1080 test Bot only. Preserve settings, sessions,
credentials and rollback. Never test through a production Telegram token.

| Order | Work | State | Acceptance |
| --- | --- | --- | --- |
| 1 | Rich Markdown collapses prose newlines | Fixed; red→green and standard renderer verified | Preserve visible prose breaks; protect code, tables, literal escapes and fallback |
| 2 | JSON-only answers gain code fences | Fixed for complete valid wrapper; installed-image probe passed | Unwrap only one complete valid JSON envelope for explicit JSON-only requests; no factual reserialization |
| 3 | Explicit answer length caps exceeded | Conservative helper deployed; arbitrary hard semantic limits remain unsupported | At most2 no-tools calls/12s; protected uncertainty/conditions skip; original retained on failure |
| 4 | Reasoning-effort compatibility | 14/14 real RC2 reply/tool-resume probes passed | Seven UI selections accepted by current Volcengine route; not seven distinct effective levels |
| 5 | Full regression and1080 cutover | Latest safe helper:1053 tests pass; heartbeat12.9s; installed fallback/format pass | Idle-gated switch complete; prior output version retained stopped |

Earlier acceptance: closure image has1029 passing unit tests, real Medium
reply/tool-resume passes, TIMEOUT/incomplete-stream preserve partial text with
one request.18 semantic controls were correct but16 strict-format controls
passed (one length overrun, one JSON code fence). These residuals remain open
until verified here. Historical upstream silence lacks sufficient evidence for
retroactive attribution. Existing8 LiteLLM logging-worker test teardown warnings
are also tracked; not an observed production failure or silently suppressed.

## Findings and scope of repair

Telegram sendRichMessage takes GFM-like Markdown. CommonMark softbreaks can
render as spaces. The previous adapter escaped HTML but did not promote prose
newlines to hard breaks. The repair adds Markdown's two trailing spaces only
on conservative prose lines, not blanket double newlines or decoding literal
backslash-n. Fenced/indented code, tables, inline multiline code, existing breaks
and headings are protected. Plain-text rejection fallback remains original text.
The model not emitting any actual newline is a separate generation issue.
References: https://core.telegram.org/bots/features and
https://spec.commonmark.org/spec#hard-line-breaks .

Output contracts apply only to successfully completed, untruncated answers,
before product-history recording and durable delivery. JSON-only answers use
plain delivery so underscores/escaping are not interpreted as Markdown. The
normalizer validates exact JSON (rejects duplicate keys and nonfinite constants)
before removing a single fence; original bytes/precision/escape sequences remain.
Ambiguous, incomplete, mixed-prose or unrequested code examples are unchanged.

Initial lossless repair removes dispensable prose numbering/whitespace when doing
so meets an explicit Chinese-character cap. It preserves all claims and skips
code, JSON, tables and explicitly requested lists. If content itself is too long,
the original remains intact unless the new bounded shortening passes verification.
See [bounded shortening evidence](bounded-shortening-2026-09-16.md): at most two
accounted no-tools requests under a shared deadline, with exact-anchor and
semantic acceptance checks. This does not guarantee every arbitrary cap can be
met safely; rejected rewrites preserve the original rather than silently truncating.

The first broad helper was rolled back after its verifier approved a polarity
change. Final `shortening-safe-20260916` excludes recognized uncertainty and
conditional language before calling a model. Candidate workflow72→29; first
installed sample timed out and retained72. Preserve these limitations and
negative trials; a skip/fallback does not count as satisfying the requested cap.

## Actual reasoning probes

Same configured deepseek-v4-flash-ga, independent workspace/home/session per
effort, synthetic READY/BLUE42 write-read tasks; no Telegram/user files touched.

| Selected effort | Reply seconds | Resume/tools seconds |
| --- | ---: | ---: |
| off | 3.941 | 6.901 |
| minimal | 3.706 | 7.651 |
| low | 3.056 | 5.228 |
| medium | 3.367 | 41.088 |
| high | 2.864 | 7.034 |
| xhigh | 2.678 | 6.914 |
| max | 3.657 | 8.562 |

All14 completed with verified artifact; no INVALID_REQUEST. One41s outlier is
retained, not represented as seconds-only performance. RC2 thinking budgets map
to low/medium/high through this route; minimal may normalize to low and the
largest selections map to high. No claim that the upstream offers seven levels,
or that every provider/model combination has been tested.

## Verification and deployment artifact

Final `python -m pytest -q tests/unit`:1038 passed,8 existing warnings,38.17s.
Final code-protection change plus additional renderer test:9 targeted tests pass.
Source Ruff passes; mypy100 source files passes; probe typing passes.
Offline candidate container `smoke-output-format.py` passes newline, literal
escape and plain-JSON durable-message checks without network/Telegram traffic.
Wheel SHA256: `a07e80c3b5ed3696bf72aff7c66d58be13d7ce33005e8e003181c08aaa4febf8`.
Image: `xdsh-test:0.1.1-rc.2-output-final-20260916`.
Remote writes: `~/.xdsh/output-20260916`, existing isolated `/state` probe roots,
authorized Docker storage only. Rollback: `xdsh-tg-rc2-test-before-output`.

Cutover completed and installed-package probe passed; heartbeat5.7s. A probe
started before cutover completion hit the old closure image and failed the new
newline expectation; it is retained as timing evidence, not attributed to the
new candidate. Confirmed new image then passed the same assertion.
