# Retrieval optimization implementation — 2026-09-16

The user approved implementing N-01–N-12 after six paired observations and
confirmed the switch to Max. This supersedes the observation-only approval gate,
not the six-trial baseline. Do not modify Hermes, credentials, or old hosts.

## Order and acceptance gates

| Batch | Items | Deliverable | Required evidence | Status |
|---|---|---|---|---|
| 1 | N-02/03/07 | Typed bounded failures, evidence-size/completeness contract, safe availability seam and stopping policy | Red/green real-path tests; no credential disclosure or implicit probe/replay | Implemented/tested; N-03 answer-length acceptance incomplete |
| 2 | N-01/05 | Bounded admission/queue and actual independent batch fetch | Overlapping work, bounded concurrency/queue, cancellation and SSRF regressions | Implemented; deterministic and real RC2 batch evidence pass |
| 3 | N-04/06/09/10/12 | Inline/native skill distinction, source/claim/freshness/schema/estimate boundaries | Prompt composition and provenance regressions plus held-out behavior checks | Implemented; N-10/N-12 semantic acceptance incomplete |
| 4 | N-08/11 | Truthful milestone progress and necessary-only follow-up | Structured event/progress tests and short/no-tool behavior checks | Implemented/tested; reported verification is not independent proof |

Each item needs code-level coverage appropriate to its seam. Policy tests prove
instructions are delivered, not that every model will obey them. Behavioral
improvement requires isolated real-runtime observations and must retain this
distinction. Do not hard-code Python/Node/Volcengine answers or use model output
as proof of underlying provider identity. Do not fabricate Todo completion.

## Validation and release

1. Capture deterministic regressions before changing the implementation.
2. Run relevant pytest groups, lint and typing, then broader regressions.
3. Keep frozen baseline artifacts; verify candidate wheel/source manifests.
4. Use Ubuntu1080 only for isolated RC2 SDK/JSON-RPC acceptance, with separate
   workspace, DSH home and sessions. No Telegram test messages or user workspaces.
5. Record outcomes, incomplete items and any cutover requirements in HANDOFF and
   the observation ledger. Preserve rollback; never interrupt a user task.

See [measured outcomes and retained failures](retrieval-optimization-results-2026-09-16.md).
966 maintenance /305 public tests pass; all 12 mechanisms exist, but
N-03/N-10/N-12 behavior is not accepted. No deployment or universal speedup is
claimed. Candidate remains isolated.

## Next bounded decision

The approved isolated review/style experiments are finished; see
[measured review cost, regressions and paired style results](answer-quality-and-style-2026-09-16.md).
Do not enable the extra review by default: it costs a median5.173s/average952 usage
tokens and still preserves one original quota error. A concise first-pass policy
is implemented and tested separately without a mandatory second call; final
4-case smoke text1050→463 characters, no universal claim. 987/306 tests pass.
N-03 style is improved, not a deterministic guarantee of length or factual quality.
Next quality priority remains evidence-to-first-answer semantics (N-10/N-12),
including held-out correct controls and explicit upstream token-cap verification.
Do not substitute more policy substring tests for real behavior checks.
A separate live-cutover question remains unanswered; even approval does not
override the quality gate or permit interrupting tasks.
