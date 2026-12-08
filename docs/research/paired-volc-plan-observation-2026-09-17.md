# Same-question observation: Coding Plan V4.1 Flash availability

## Follow-up: approved experience routing failure, reproduced read-only

User asked whether experience was previously saved/approved and why not reused.
Both /workspace project Skills are present with actual approved candidate records:
verify-model-plan-availability (61a587d0, created2026-09-16T01:00:37Z) and
verify-model-availability (d75fda01, created2026-09-16T05:06:06Z). No disabled
Skills in the current product session. Chat learning is enabled with2approved
entries, including a generic official-source/retrieval/uncertainty preference.
Other personal memory content intentionally omitted from this report.

The first actual DSH user/message at1789630612067 contains inline Skills
city-transit-rule-verification and verify-model-availability; it does NOT
contain verify-model-plan-availability or Jina guidance. The latter approved
Skill explicitly contains rendering-proxy guidance and a switch after2shells.
Thus absence of a native Skill tool call was not proof that no Skill was used:
XDSH injects selected project Skills inline by design.

Read-only replay using installed ProductSessionControl._select_skills and
LearningLedger.augment_task, without calling mutating prepare/run operations:

| Selection input | Leading scores and selected names |
| --- | --- |
| Original user question | verify-model-availability2, verify-model-plan-availability1; both selected |
| After memory augmentation | city-transit-rule-verification7, verify-model-availability7; both selected; model-plan Skill3 falls below several irrelevant Skills |
| After evidence gate (actual code path) | Same incorrect selection as augmented input |

Source chain: telegram/service.py augments the task with learning context before
passing it to ProductSessionControl.prepare_task; product_control.py then applies
the evidence gate and computes lexical overlap on the entire enriched task.
Only2Skills are selected, with lexical name tie-breaking. Unrelated explanatory
context therefore displaces actual task intent. Replay matches historical log.
This is NOT an unapproved-candidate, disabled-Skill, missing-file or scope issue
for these two model Skills. No production or local implementation changed.

Priority repair proposal: preserve an explicit original/resolved user-intent
field for Skill/domain routing; use memory/context as supplemental context, not
equal-weight routing text. Regression must exercise full memory->prepare seam,
multilingual requests, explicit Skill selection and legitimately merged tasks.
Keep approval and bounded loading; do not solve by injecting every Skill or
copying experience between unrelated workspaces. Add content-free selected/
excluded reason traces. Separate follow-up remains enforcing effective retry/
evidence budgets: the other correctly loaded model Skill already said to stop
after bounded source failures, yet behavior still looped.

Read-only observation requested by owner; no intervention, new prompts, paid
probes by this observer, service changes, or old-host access. Ubuntu1080 only.
Question: whether Volcengine Coding Plan currently includes deepseek-v4.1-flash.

## Measured evidence

XDSH turn d2e7e0ba: started1789630611.2839422, terminal updated1789631313.0677035;
completed after701.784s. Native first text after66.156s. Runtime session logs show
80 web_search and15 web_fetch calls,95 total,9 isError tool results. Sum of
individual tool durations242.203s is NOT wall-clock tool time (overlap possible).
Final progress reports cumulative input459.9k/output14.4k, peak context99.4k,
native compaction completed with one retry and~32.9k summary tokens. Cumulative
input is NOT the context size of a single request. Final answer: unconfirmed;
explicitly distinguishes provider release, platform listing, plan and account.

Hermes user message1083 timestamp1789630915; final assistant1103
timestamp1789631059.5365376:144.537s to recorded final answer. Session
20260917_074143_9ce0124d reports12 tool calls,8 API calls and model
deepseek-v4-flash-ga; session usage76669 input/4944 output, not independently
reconciled as per-turn usage. Reads2 pre-existing specialized Skills, fetches
known official source pages via Jina, examines plan-specific pages, queries
model listing, performs2 model-ID calls to Coding Plan, then patches its Skill.
Both recorded calls returned UnsupportedModel. Observer did NOT execute them.

Observed recorded completion ratio701.784/144.537 =~4.86. Boundaries differ
(XDSH host terminal vs Hermes assistant record); Telegram delivery latency was
not independently observed. This is not a transport benchmark or general speed
claim. Prompts started~304seconds apart. Effective upstream identity, parameters,
tools, history and initial Skills were not matched. In particular Hermes had
specific page URLs and a documented SPA extraction workaround before the task.

## Findings and priority candidates (not implemented)

1. Retrieval quality gate: many XDSH query variants return the same irrelevant
   generic results (including geological volcano pages). Diagnose provider/raw
   query handling, ranking, result overlap and exact model-token preservation.
   Current public_web.py uses Bing HTML with URL-encoded query; logs alone do
   not prove query truncation/encoding defect or upstream fault.
2. Evidence-progress limit: stop near-duplicate query loops and repeated same-
   page fetches with different max_bytes/focus. Current run_guard.py fingerprints
   exact tool name+arguments, so changed queries naturally have different hashes.
   Activity/stall protection does not detect absence of new useful evidence.
   Switch strategy or deliver bounded uncertainty, not kill legitimate long work.
3. SPA extraction fallback: XDSH repeatedly recognizes JS-only shells but does
   not obtain real document text. Add an explicitly configured, security-checked
   renderer/provider fallback; never silently forward private URLs/credentials
   to an external renderer, remove SSRF controls, or treat a proxy as origin.
4. Reusable official-source knowledge: package generic provider/plan/model/
   account distinction, source discovery and expiring known-good source routes.
   Do not hard-code today's availability as timeless knowledge. Hermes' prior
   knowledge is a confounder and also a useful product lesson.
5. Safe exact-route availability workflow: optional authorized tiny probe with
   bounded IDs/budget and provenance. Two UnsupportedModel results show those
   account/endpoint/ID combinations failed then, not universal unavailability.

## Balanced answer assessment

XDSH's uncertainty is appropriate for evidence actually gathered, but gathering
cost is disproportionate and final answer does not resolve the user's need.
Hermes gathered much stronger evidence rapidly. Its claim of definite global
Coding Plan absence is broader than the observed endpoint probes warrant;
its forecast of availability in a few days is speculative. Automatic persistence
of this time-sensitive universal negative in a Skill risks stale conclusions.
Do not copy its unrestricted shell/approval behavior or simplistic minimum-page-
size/mandatory-four-sources rules. Rendering quality, not byte count, is evidence.

Next implementation should prioritize retrieval-quality/evidence-progress and
SPA fallback, followed by same-input matched-tool regression and fresh-session
paired retest. No candidate was marked fixed at the time of that observation.

## 2026-09-17 follow-up: approved Skill selection regression

Read-only inspection confirmed both `verify-model-plan-availability` and
`verify-model-availability` were already approved, present and enabled. The
recorded task instead received `city-transit-rule-verification` and
`verify-model-availability`. Project Skills are injected inline by XDSH; absence
of a native Skill tool call does not itself prove they were unused.

Installed-code replay isolated the cause: scoring the original question chose
both model Skills (scores 2 and 1). After approved-memory/context augmentation,
city-transit and generic model verification scored 7 each, while model-plan
verification scored 3. With a two-Skill cap, irrelevant context displaced the
more appropriate Skill. Approval and file persistence were not the failure.

Fix: `ProductSessionControl.prepare_task` accepts a separate `routing_task`.
Telegram foreground and background jobs pass the original/resolved user task,
before memory augmentation. Skill selection and task-specific evidence gates
use that intent; approved memory remains available to the model. Explicit
supported Skill invocations rank first, without bypassing disabled-Skill or
filesystem boundaries. No extra model call is introduced. Continuations resolve
against the interrupted goal; user-controlled text delimiters are not parsed to
recover intent.

Regression coverage includes Simplified/Traditional Chinese and English,
foreground/background transport seams, approved-memory retention, explicit and
disabled Skills, merged tasks, continuation and spoofed routing delimiters.
The original foreground test failed before the fix with the missing model-plan
Skill, then passed. This repairs the reproduced routing defect, not arbitrary
semantic ambiguity, retrieval quality, SPA extraction or universal answer speed.
The selector still uses bounded lexical matching; fresh-session paired retesting
is needed before claiming a latency improvement.

## Post-fix fresh-session observation (in progress, not final result)

User manually resent the original short query, NOT the later proposed bounded
300-character prompt. Turn `a33a2ebd`, session suffix `ef117082`, started
1789634553.8799486. Read-only Ubuntu1080 observation only; no interruption or
configuration changes. Both intended model verification Skills are present in
the actual injected task and the prompt includes Jina guidance. This confirms
the routing fix reached the real invocation, not just an offline fixture.

At elapsed 332.0s the task was still running, with 31 tool calls: 15 bash,
9 web_search, 5 read, 1 web_fetch, 1 todo_write. Cold start reports 0.6s.
Progress reports cumulative input158.7k/output7.3k (not single-request context).
The model obtained the Coding Plan overview via a chain of model-list, price,
HTML link extraction and page fetch operations, then continued freshness and
configuration-document cross-checks. This is active retrieval, not evidence of
a stalled runtime. The original four-item todo remained0/4 despite reaching
the plan-document stage; only one todo/write event had been recorded.

Remaining optimization candidates: cache/reuse expiring verified official source
routes; bound low-yield query variants and page-navigation detours; batch
independent fetch/extraction work; distinguish necessary verification from
redundant checks after obtaining sufficient evidence; update todo milestones
as they occur. Correct Skill selection alone has NOT resolved efficiency.
No valid per-tool duration/error aggregate obtained yet (tool results nest
correlation under message content/source rather than top-level callId); do not
interpret preliminary zero values as zero latency/errors. No same-round Hermes
result inspected, so no new paired speed ratio claimed. Prior Hermes144.537s
is historical and has unmatched skill/history conditions.

## Final observation and batch repair

Turn a33a2ebd completed in547.974s with44calls (25bash,11web_search,6read,
1todo_write,1web_fetch). Its first search requested four independent queries
as objects `{query: ...}` instead of canonical strings. The gateway returned
generic -32002 rejection. Later searches were individual calls. Correlation
through tool/result.data.message.source.callId gives peak overlapping tool
invocations1; longest observed Bash call43.62s. Thus batch strategy was attempted
but failed before any parallel search, not simply ignored. No per-query overlap
is inferred from the single outer MCP call. These results supersede incomplete
duration observations above.

Repair regression replays that exact argument shape through gateway.dispatch
and real PublicWebClient.search_many with isolated deterministic search I/O:
before fix -32002; after fix canonical strings and exact `{query:string}` wrappers
both execute with measured inner concurrency2 and deduplication. Unknown fields,
non-string queries, oversized batches, ambiguous single+batch forms and missing/
false independence remain rejected before I/O, now with -32602 and a safe fixed
example. No credential/SSRF/resource bypass. Search catalog advertises the
canonical example and a one-correction recovery instruction. Two concurrent
requests / four-query batches unchanged: increasing limits does not cure schema
failure and risks upstream throttling.

The original short query's `查下` also failed the task-specific retrieval trigger.
Added Chinese variants and English verify; guidance now prioritizes existing
approved source links, refreshes current evidence, batches independent work,
changes strategy after two low-yield variants and uses an expandable initial
four-search/two-page evidence budget for narrow facts. This is model guidance,
NOT enforced semantic novelty detection, an automatic source cache or a hard
task deadline. It does not guarantee model compliance or any particular speedup.

Related requested presentation fix: blank lines before top-level inline bold
sections/list blocks and between major progress-card sections; existing exact
output, code and JSON handling preserved. Regression tests exercise three
locales, idempotence and protected output. Full suite1497passed/8existing LiteLLM
warnings (49.40s), changed-file Ruff pass, mypy112files pass. Installed isolated
candidate verifier also passes with network disabled and no user mounts.
