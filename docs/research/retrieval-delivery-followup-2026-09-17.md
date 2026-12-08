# Retrieval and delivery follow-up

## Locked baseline (before this repair)

XDSH203ff7f6, fresh session825901e4:276.784s,19outer tool calls (8search,
8fetch,1bash,2todo). Correct two model Skills and retrieval efficiency guidance
actually injected. First batches succeeded; at133.9s,19nonempty individual
queries had only7distinct ordered source lists, one repeated10times. Todo
remained0/4 until final4/4. Input175.1k/output7.0k is cumulative usage.
Earlier same short task took547.974s: observed wall time decreased49.5%, about
1.98x faster, but this is sequential observation, not matched external conditions.

Hermes20260917_090921_2270f539, messages1105-1120:124.94s to recorded final
assistant answer,9tools,5API calls, modeldeepseek-v4-flash-ga. Session usage
42778input/4930output. It read two existing Skills, used known official URLs,
and performed account probes. XDSH/Hermes observed ratio2.22, not exact Telegram
delivery latency. Starts differ103.55s; account-probe permissions and prior
Skills/source knowledge are not controlled. Neither answer should be treated
as ground truth: both infer global exclusion too strongly from limited evidence;
Hermes also predicts rollout timing without official commitment.

Delivery8e5c68ff belongs to earlier failed turnce540bcd, NOT this completed test.
Created1789634531.503674, unknown-state updated1789635817.665921, no Telegram
message ID, six-character text payload. This proves missing acknowledgement,
not whether Telegram received it. Existing logs inspected did not establish the
exact network/cancellation cause. Preserve it pending explicit user resolution.

## Ordered worklist

1. IMPLEMENTED / regression passed: prevent task cancellation from interrupting an in-flight outbox
   send before its acknowledgement is recorded; retain bounded shutdown and
   unknown/no-replay semantics. Improve concise recovery notice without claiming
   guaranteed delivery. Reproduce cancellation window before implementation.
2. IMPLEMENTED / regression passed: tool-level batch quality feedback: exact model identifier and
   result-list overlap, bounded source excerpts, explicit strategy-change hint.
   No cross-user cache, no network-policy bypass, no claims of semantic certainty.
3. GUIDANCE IMPLEMENTED / live behavior pending: lightweight preflight: exact target claim, two-query probe budget,
   relevant approved source routes first, explicit evidence/uncertainty exit.
   Avoid extra LLM call and expanding one question into unnecessary account probes.
4. GUIDANCE STRENGTHENED / not proven fixed: Todo milestone behavior: preserve truthful state; strengthen per-step
   update contract, never manufacture completion from final answer. Model update
   compliance requires behavioral retest, not just a UI test.
5. DEPLOYED / fresh paired retest pending: full regression, isolated installed
   candidate and idle1080cutover complete. Hermes and model services unchanged.

## Implementation and evidence

Cancellation-window regression first failed: cancelled parent interrupted the
API before its delayed acknowledgement, leaving sending->unknown on reconcile.
Send+acknowledgement now run as a shielded child under the same per-chat lock,
with35s maximum cancellation grace. Successful receipt settles delivered;
expired grace cancels/joins the child and marks unknown with one deduped notice.
Proven-not-submitted failures remain pending/backed off; genuinely uncertain
sends are never blindly replayed. Tests cover successful late receipt and
timeout, existing recovery, and no duplicate resend. Hard process loss or actual
Telegram read-timeout can still be unknowable; no exactly-once promise.
Specific8e5c68ff remains unresolved and was not resent/dismissed automatically.

Quality assessment is deterministic and scoped to one search batch. Identical
full source lists (including snippets) are compacted with sources_from_query;
same URLs with different excerpts remain intact. Exact version-like identifier
absence is flagged, not interpreted as semantic irrelevance or unavailability.
Single search also gets quality feedback. No cross-user query cache or new model
calls. This does not fix upstream search-engine ranking or enforce a task-wide
semantic no-progress stop. Further original-task tests remain necessary.

Validation:1501passed,8existing LiteLLM warnings45.60s (full loopback-enabled
suite); changed-file Ruff and mypy112source files pass. Installed verifier uses
synthetic results and temporary ledger with no network/user mounts/credentials.
First full run failed one test because it expected the old recovery-notice text;
updated its notice recognition and reran the entire suite successfully.

Live image xdsh-test:0.1.1-rc.2-retrieval-quality-20260917 confirmed running,
all six changed loaded module hashes match local; heartbeat11.99s. Rollback
xdsh-tg-rc2-test-before-retrieval-quality-20260917 retained stopped. No test
prompt sent to the user's Bot; behavioral improvement awaits fresh-session run.
