# Skill relevance routing — local implementation

Status: source implemented and focused checks passed. Subsequently deployed on
Ubuntu 1080 as `xdsh-test:0.1.1-rc.2-skill-routing-20260924a` after SSH became
usable. All 139 installed wheel files match and the isolated routing probe passes.
No live task-quality benchmark was run. Mac installation remains unchanged.

## Change

`core/skill_routing.py` ranks validated, enabled project/personal Skill metadata.
Explicit invocation wins; an explicit exclusion suppresses that Skill for the
turn. Scores use corpus term rarity, name weighting and metadata-length
normalization. Common boilerplate is removed. A bounded alias dictionary bridges
English, simplified and traditional Chinese for common workflow concepts.
Single broad-word matches cannot automatically select a multi-topic procedure.
Up to two Skills are selected; the second automatic selection must add evidence
not covered by the first. Same-name project precedence and approval/disable
boundaries remain in product-control discovery. Skill bodies are never relevance
features. Host discovery still reads/validates files; this is not a disk-index
performance optimization.

The selected bodies enter the task before execution. The prompt asks the model
to check applicability and reuse the primary procedure and relevant acceptance
checks. Native built-in Skills remain selected through DSH/model behavior, now
with explicit strong-match preference in the runner policy. They are not claimed
to be host-ranked by this implementation.

The proposal-isolation gate still tests selection against its summary. Generic
"Create workflow" no longer counts as relevance evidence. The positive fixture
now uses a meaningful summary; both unrelated and generic summaries are tested
to block approval. No approval gate was bypassed to make the new matcher pass.

## Validation

- Product control, new routing cases, Skill evolution, execution policy and DSH
  runner: **131 passed**.
- Targeted routing/Skill/policy tests including Telegram: **96 passed**.
- Changed-file Ruff passed; `mypy src` passed (120 files).
- Fixed synthetic comparison: seven candidate Skills, fifteen English/SC/TC
  tasks. Original overlap ranking top-1: **7/15**; new ranking: **15/15**.
  This is a small implementation regression corpus, not an independent benchmark
  or evidence of universal semantic recall.
- Local routing only, 300 samples on that seven-entry catalogue: p50 **0.535 ms**,
  p95 **0.610 ms**. No additional LLM calls. This is not end-to-end Bot latency.
- Broader product/routing/Telegram run: **478 passed, 5 failed**. Failures concern
  untouched progress rendering tests expecting removed recent-file output, old
  stale-plan wording, and deletion of an unclaimed progress card. These existing
  UI expectation mismatches remain open; no full-suite-green claim is made.

## Limits and index decision

Alias-based ranking is not a multilingual embedding model. Arbitrary domain
synonyms, ambiguous intent, negative instructions beyond the tested patterns,
and specialized Skills sharing the same metadata can still misroute. Scores
are relative relevance values, not calibrated probabilities. Loading a Skill
does not prove model compliance or successful task completion. Live task replay
is still needed before claiming a production quality improvement.

Do not add a separately maintained `skill-index.md` or an extra inventory prompt
for now: selection already consumes metadata before model-side body injection.
The proposed index document additions were withdrawn at the user's clarification.
They have no measured accuracy benefit and would add prompt/state maintenance.
Revisit a content-versioned cache only if catalogue size and measured discovery
latency justify it; semantic routing quality is a separate concern.
