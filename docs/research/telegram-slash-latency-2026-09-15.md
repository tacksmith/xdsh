# Telegram Slash latency audit — 1080 RC2

## Ordered work list

- [x] Reproduce language delay with separately blocked acknowledgement and menu API.
- [x] Concurrent, bounded callback acknowledgement; background/coalesced language menus.
- [x] Deploy and verify the language fix on the isolated 1080 test Bot.
- [x] Audit every command/action and callback dependency before first reply.
- [x] Fix shared network/catalog/diagnostic latency; add regression coverage.
- [x] Verify replacement test image; record remaining real-network limits.

## Evidence

Old language path: answerCallbackQuery (15s timeout), setMyCommands (15s),
then sendMessage. Previous replay fix moved acknowledgement before execution
without decoupling it. Both blocked-API regressions failed before this change.
New path persists language then sends one confirmation; acknowledgement runs
concurrently (2s bound); one menu worker per chat coalesces latest language.
136 Telegram tests pass, including rapid selection and prior replay coverage.

Live, read-only API timing on the existing container proxy:
getMe 6.871s; getMyCommands 5.314s; getMe 5.102s. These are API round trips,
not measured phone-to-confirmation latency and not a Hermes comparison.

## Audit categories

| Paths | Pre-response dependency / treatment |
| --- | --- |
| Every inline callback | Shared acknowledgement now concurrent and bounded |
| language | Immediate persisted confirmation; background menu refresh |
| model, reasoning, thinking, fallback | Repeated catalog reads; optional execution probes need inspection |
| doctor | Health reconciliation then catalog, metrics; bound independent diagnostics |
| help/start, status, queue display, new, session list, goal, plan, permission, feedback, cost, context, learn, memory, cron, media | Local state/render + Telegram send; no LLM needed for basic forms |
| search, memory index, skill stats/curator | Local indexing already offloaded; assess large-state bounds |
| compact, clear, session restore, cancel, queue handoff | Runtime mutation; never claim success before confirmed result |
| jobs, background | Durable scheduling/cancellation; preserve side-effect ordering |
| review, web, MCP, browser, plugin invocation/install | Genuine long work; distinguish acknowledgement from completion, retain approval/security limits |
| export, skill diff | File transfer can take longer; no blind replay |

The table covers dispatch families, not a claim that every argument combination
has been live-tested. Real integration must not execute destructive commands
or install plugins just to measure latency.

## Shared fixes and limits

- Production Telegram now uses an HTTPX connection pool (8 connections, 60s
  keepalive, explicit proxy, no environment proxy inheritance, no redirects or
  automatic mutation retries). HTTPX token-bearing request INFO logs are filtered.
  Upload/download paths retain their existing bounded transport.
- All callback actions execute concurrently with the cosmetic acknowledgement;
  prior expired-ack replay regressions remain covered.
- Production selectors no longer run `ProbedModelCatalog` execution probes.
  Metadata remains live; explicit unavailability/shadowed-route restrictions
  remain enforced. Unprobed health is unknown, not a claim of executable readiness.
  Independent explicit probe callers retain the old default behavior.
- Catalog lookup and doctor health reconciliation each have a 2s async deadline.
  Existing lower-level socket/subprocess bounds remain; a timed-out threaded
  socket operation may finish later but cannot delay that command's fallback.
- Command completion logs include canonical command name and elapsed milliseconds,
  never arguments, callback payloads, user IDs or credentials.

Same-proxy transport experiment: old fresh connections 4.805 / 4.932 / 6.065s;
pooled cold connection 6.217s, warm 0.599 / 0.608s. Warm network time improved
approximately 8–10x in this sample, not an end-to-end Telegram/Hermes benchmark.
Cold connections and remote outages can still be slow.

Tests: all 37 bare Slash forms return text/rich text/document without invoking
the fake model runner. Six setting callback types reply while ack is blocked.
Five pool tests cover reuse, close, no token log exposure, redirects, 400/429/500
classification and no automatic retries. 157 sources passed mypy.
Full suite: 837 pass / one intermittent 5s shell-fixture timeout; isolated GPU
fixture + public-install rerun 35 passed. No GPU or legacy host was accessed.

## Next measurement, not a blanket completion claim

Deployment: `xdsh-tg-rc2-test` now runs
`xdsh-test:0.1.1-rc.2-slash-fast-20260915`; healthy heartbeat 6.2s.
Actual shipped client probe: legacy 7.531 / 6.151 / 4.655s;
pooled cold 7.388s, warm 0.601 / 0.596s. Wheel SHA-256:
`14889aa41245b59067da5c55266da1d4ee4be2310337e9ba695daaa38ee30e78`.
Public tests: 191 passed; package scanning and offline lock validation passed.
Previous test containers are stopped rollback points; no other service changed.

Remaining task list, in order:

1. Measure real incoming user commands with the new command duration logs.
2. Exercise parameterized long operations in isolated fixtures (not production
   plugin installation, live external writes or user workspaces).
3. Design durable command dispatch so long calls do not starve polling, preserving
   per-chat ordering, approvals, cancellation and ambiguous-outcome recovery.
4. Add true end-to-end click-to-confirmation samples; report cold and warm separately.

User phone-to-response timing remains to be collected on the actual running Bot.
The current audit proves base forms and shared paths, not every argument branch.
True long operations (review/install/external tool calls/runtime resets) retain
their actual completion semantics and may still hold the poll handler while
running. A separate durable command-worker design is needed before detaching
mutating operations safely; do not spawn untracked tasks or blindly replay them.
