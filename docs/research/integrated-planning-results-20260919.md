# Integrated planning: implementation and bounded A/B

## Why change

Primary-source survey: [routing research](llm-routing-primary-sources-20260919.md).
The useful distinction is not rules versus any use of an LLM. DSH already uses
an LLM for tool selection. The experimental router added a SECOND request with
only the lexical mode and numeric caps, not the user's semantic task/tool state.
Its arbitrary 1.2s deadline tested a latency constraint, not agent usefulness.

Anthropic documents both explicit routing and model-driven tool loops, and
recommends weighing latency/cost against outcomes:
https://www.anthropic.com/engineering/building-effective-agents
LangGraph's model/tool loop makes decisions with tool results in state:
https://docs.langchain.com/oss/python/langgraph/quickstart
These are representative patterns, not a census proving that most community
projects are faster, and not an XDSH-versus-Hermes benchmark.

## Confirmed defects and fixes

1. A separate classifier saw only mode/caps, yet added a network roundtrip.
   Added opt-in `XDSH_DECISION_MODE=integrated`: use the same DSH model turn,
   full existing user task and tool evidence to plan prerequisite vs independent
   reads. No auxiliary model request, prompt copy or new credential.
2. Lexical classification was treated as proven dependency. Integrated mode
   instead explains data dependencies, prioritizes precise/relevant/authoritative/
   fresh sources, and replans only when evidence changes. No mandatory plan
   narration. Existing approval, tool schemas, budget and concurrency enforcement
   are untouched. This remains model guidance, not proof of tool scheduling.
3. Decoder rejected valid thinking+text envelopes. It now ignores reasoning
   blocks and accepts exactly one strictly validated JSON text block. Explicit
   incomplete finish reasons and unknown/tool blocks still fail closed.
4. Removed the speculative heartbeat `sleep(0)` workaround. The regression
   came from moving rules-mode preparation to a thread (new yield), not a proven
   old macOS bug. Rules/integrated stay on their original synchronous local path;
   experimental shadow/active still use the worker path and remain off.

## Complete-response diagnostic

Two calls through the Ubuntu 1080 isolated gateway, existing configured
`deepseek-v4-flash-ga` route, original classifier payload, no tools/Telegram
tasks. A **diagnostic** 20s cap allowed complete responses without changing
production deadlines. No retry or fallback provider.

| Requested output limit | Wall ms | Finish | Blocks | Input/output tokens | Old decoder |
|---:|---:|---|---|---|---|
| 64 | 4572 | end_turn | thinking,text | 206/149 | rejected |
| 256 | 2803 | end_turn | thinking,text | 206/251 | rejected |

This confirms an envelope incompatibility and that complete responses can
exceed 1.2s. It does not prove 256 is faster than 64 generally or prove a
truncation bug. Provider-reported output usage exceeds the first requested
limit; interpretation of reasoning accounting is not inferred here.

## Paired planning-only A/B

Script: `scripts/integrated_planning_probe.py`. Three hypothetical categories,
two repetitions, counterbalanced A/B and B/A order, fresh single-message
requests, same model, gateway, max_tokens=1024, temperature=0, no tools.
Both arms requested thinking disabled, but this route returned thinking blocks
in both arms; therefore this is NOT proof reasoning was actually disabled.
Candidate guidance exported directly from local `retrieval_plan_context` was
passed to the existing isolated gateway via `--guidance-json`; no installed
runtime was modified for this probe. Output includes no private model content.
A=original heuristic prompt; B=integrated prompt. Each has ONE main request.

| Case/repeat | A ms | B ms | A input/output | B input/output | Mode/schema correct |
|---|---:|---:|---|---|---|
| independent/0 | 6621 | 3814 | 206/793 | 290/181 | both |
| dependent/0 | 6906 | 5077 | 212/404 | 296/310 | both |
| mixed/0 | 4305 | 4245 | 205/526 | 287/106 | both |
| independent/1 | 4821 | 1805 | 206/188 | 290/153 | both |
| dependent/1 | 2853 | 3981 | 212/161 | 296/171 | both |
| mixed/1 | 8442 | 3721 | 205/407 | 287/302 | both |

Mean 5658ms -> 3773.83ms (33.3% lower); median 5721ms -> 3897.5ms.
Reported input+output tokens 3725 -> 2969 (20.3% lower). B faster in 5/6
pairs, slower in one. Mode/schema success 6/6 each. No classification latency
is added before either main request. This is a small **planning-only** sample:
no live search, evidence-quality rating, tool count, DSH task or Telegram
delivery latency measured. Do not advertise these numbers as overall speedup.

## Deployment policy

Rules remains the public install default. Integrated can be selected without
another provider/model; it does not enable experimental Active/Shadow or real
Jev. Retain the previous test image and session mounts when switching the 1080
test Bot. Full held-out task A/B is still needed before making integrated the
public default. Safety governors remain deterministic in all modes.

Full regression: 1551 passed, 8 existing LiteLLM warnings, 49.08s. Built and
staged candidate image `xdsh-test:0.1.1-rc.2-decision-integrated-20260919`.
Idle-only cutover refused because a live task was running. The candidate is
NOT enabled on the Bot; no user task was interrupted. A later idle cutover is
required. This distinction supersedes any intended deployment wording above.
