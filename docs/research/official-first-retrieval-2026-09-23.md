# Official-first retrieval policy — 2026-09-23

## User requirement and behavior

All retrieval tasks must consult relevant official sources before other
sources. The ordering is by evidence source, not search-engine branding:
search engines and saved Skill links are discovery leads. Check ownership,
exact entity, applicability and freshness before treating a page as official.
An official claim can still be wrong or outdated. After the official-source
stage, consult other sources as needed for gaps or independent cross-checks;
inaccessible official evidence is a gap, not proof of absence.

Independent reads remain bounded and parallel **within** a source stage;
dependent work remains sequential. No extra classifier/model request, domain
allowlist relaxation, search budget increase or forced secondary search is
introduced. Stop when the requested evidence is sufficient.

## Implementation

1. Runner-neutral execution policy carries the order on every task, including
   languages not recognized by the optional lexical retrieval planner.
2. Deterministic, shadow, active and integrated planning retain the same source
   stages. Previously the integrated independent-read prompt omitted even the
   explicit official-source preference.
3. Approved Skill links no longer take priority merely because they are saved:
   verify ownership before including them in the official-source stage.
4. The deep-research, unified-evidence and direct-execution built-in Skills use
   the same rule. Bundle `2026.09.23` updates their versions and SHA-256 hashes;
   user-edited copies remain protected by existing conflict handling.

## Verification and limits

Before implementation, the selected regression command produced **21 failed,
1 passed**. It exercises product prompt preparation across four decision modes
and three dependency shapes, the real DshRunner launch seam with multilingual
tasks, packaged Skill reads and the saved-link reminder. After implementation,
the complete focused set including cutover and retrieval regressions passes
**170/170**. The main execution policy remains below 4,500 characters.

These are executable **prompt/packaging contract tests**, not proof that any
model always obeys source ordering. No domain-name heuristic labels arbitrary
pages as official, no opaque third-party search service's internal scheduling
is controlled, and no real-model latency or accuracy improvement is claimed.
## Verified initial rollout

Full local regression: **1613 passed, 8 existing LiteLLM teardown warnings**
in 49.23s. Ruff passes; mypy passes 225 files including the deployment probes.
Clean public export: 225 files, strict audit passes; exported tests:
**539 passed** in 3.76s. Wheel/sdist archive verification passes 140/168 entries.

The idle-only cutover to
`xdsh-test:0.1.1-rc.2-official-first-20260923` succeeded. Its wheel SHA-256 is
`30c744200f3ea81559d9a40bef7d35f71ad66bc3065d3f489fdcbe330e3b2a6d`; sdist is
`ea3af9771bc65ebc5400efc1883eb12690a72ca1ba75fcbb0d40e10f5b59d112`.
Both the network-disabled candidate and the running Bot matched all 140 wheel
files and passed the 12 planner-shape/mode checks. The Bot also passed the
actual confined native-file, Bash/Python and ripgrep probes. No model or
Telegram test message was sent. The stopped rollback is
`xdsh-tg-rc2-test-before-official-first-20260923`; remote staging is under
`~/.xdsh/official-first-20260923` plus Docker storage. A subsequent same-day
progress-freshness candidate retains this policy; see HANDOFF.md for the
latest image rather than treating this initial rollout as always current.
