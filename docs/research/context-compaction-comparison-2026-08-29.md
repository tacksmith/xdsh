# XDSH context compaction investigation (2026-08-29)

## 2026-09-05 production correction

The original 60%/70%/16% policy below proved too late for the production RC2
Telegram workload and is retained only as historical context. A privacy-safe
inspection of the interactive `xdsh-telegram` instance (excluding the separate
science/long-task instance) found recent Ark DSH generations with approximately
143K–603K request-surface characters, 20–153 model calls, repeated exact
`TIMEOUT` terminals, and no successful structured native-compaction lifecycle.
The surrounding Telegram turns had a 293-second median, roughly 2,998-second
P95, and 4,677-second maximum. Cold DSH initialization remained sub-second in
the recent samples, so startup and Telegram delivery were not the primary
bottlenecks.

Official rc.2 source explains the mismatch: every model step/retry reconstructs
the current complete model-visible surface; the unanchored token meter estimates
four JavaScript characters per token and explicitly underprices CJK/JSON; a
300-second iterator idle timeout becomes `TIMEOUT`; and the default retry path
can resend essentially the same large surface. `TIMEOUT` does not activate
context-overflow compaction.

The corrected product defaults are therefore: 20% warning, a 50% ratio with a
64K-input-token absolute trigger ceiling, 8% native retention, and a 20% outer
fallback target. On the configured 262,144-token route the ceiling makes the
effective native trigger 24.4%. A static `automatic_compaction` capability no
longer suppresses the outer defense: only an observed successful structured
native lifecycle does. Otherwise XDSH checkpoints bounded product history and
advances the DSH generation at the next safe boundary. The provider stream-idle
window is 900 seconds, but `TIMEOUT` is excluded from retryable codes; the
independent 600-second true-silence guard retains partial output and prevents a
dead stream from lingering. This is a request-size fix first and a timeout
policy second; raising timeout alone cannot restore low TTFT.

The official rc.2 source audit and line-level references are recorded in
`dsh-rc2-context-latency-root-cause-2026-09-05.md`.

## Finding and root cause

The old XDSH path only warned about a large request and offered a manual
`/compact`. Its outer product ledger could trim successful history, but the
latest structured usage value was not connected to an automatic decision. The
custom Cordis file also omitted DSH's official `dsh-token-meter`,
`dsh-compaction-basic`, and tool-result-pruner services. That combination
explains why a Telegram card could remain near 200K tokens without a native
compaction event.

The observed 200,000 / 262,144 = **76.3%** is already over the policy selected
for XDSH. DSH's package default is 80%, so an unmodified rc.2 composition would
not yet trigger at that value. XDSH now explicitly passes a lower 70% policy
to the official plugin and shows the boundary in `/context` and the progress
card.

## Shipped policy

| Stage | Default | Meaning |
|---|---:|---|
| Soft warning | 60% | Warn before context growth becomes expensive. |
| Automatic trigger | 70% | Give the next model request and tool pair headroom. |
| Native retained surface | 16% | DSH's recent verbatim surface budget; tool-call/result pairs stay balanced. |
| Outer fallback objective | 50% | Expected bounded resume payload after a generation reset. |
| Cooldown | 1 completed turn | Prevent duplicate fallback resets at one checkpoint. |
| Confirmed overflow retry | 1 | Let DSH perform one bounded recovery after a canonical context-limit error. |

For a 262,144-token window these are approximately 157K (warning), 184K
(trigger), and 42K (native retained surface). The trigger is based on the
peak structured context footprint (`input + cache-read + cache-write`) rather
than only an uncached input field. The Telegram progress card and `/context`
label this value as the **most recent turn's peak**, because a native DSH
compaction event does not itself carry a post-compaction token sample. An
absolute early trigger can be supplied
with `XDSH_AUTO_COMPACT_THRESHOLD_TOKENS` when a route's real usable window is
smaller than its advertised capacity. The same cap is converted to the lower
native DSH ratio, so the two paths do not silently disagree.

## Native-first execution

The default XDSH Cordis composition now mounts the official rc.2 services:

1. `dsh-token-meter` measures the canonical logged envelope and current model
   surface, including system prompt, tools, tool results, and buffered context.
2. `dsh-compaction-tool-result-pruner` performs a cheap bounded head/tail
   rewrite of oversized tool results before a summary call.
3. `dsh-compaction-basic` checks pressure at `agent/pre-step`, keeps whole
   balanced units, summarizes the old surface through the selected LiteLLM
   Anthropic Messages route, and recovers a confirmed provider overflow with a
   bounded retry. The official backend rejects a non-shrinking summary and
   leaves the original surface intact when a summary/close attempt fails.

The runtime emits `compaction/start`, `compaction/prune`,
`compaction/summary`, and `compaction/end` as ordinary session events. XDSH
normalizes only bounded metadata (IDs, counts, token measurements, provider,
and model); the private summary body is never copied into Telegram, XDSH outer
logs, or the runner-neutral event model (it remains in DSH's own session log,
where the official backend needs it for replay). `/context` labels the durable
`compaction_count` as **fallback** count because native events live in the DSH
session and are visible in the active progress card.

The SDK/stdio protocol still has no external per-session `compact` request.
Therefore `/compact` remains an XDSH compatibility workflow, while automatic
native compaction is performed inside the live DSH agent. No fake slash prompt
or fabricated native event is used.

## Safe fallback when native services are absent

`DshRunner.capabilities` now verifies both the Python switches and the selected
Cordis file. If a custom composition omits the official compaction backend or
token meter, the capability is absent and the runner-neutral fallback remains
enabled. At a completed-turn boundary it:

* evaluates the persisted peak usage, including failed/cancelled turns that
  still consumed context;
* writes an atomic, credential-redacted product-history checkpoint;
* advances the internal DSH generation without deleting or editing DSH JSONL;
* injects at most the bounded provenance-preserving resume context on the next
  cold generation.

An in-flight fallback reset is never used to replay a tool boundary, because
that could repeat a side effect. A reset/checkpoint failure is retained as a
pending state and the next task is blocked until the generation can advance.

## Hermes comparison

Hermes' current developer guide enables compression by default with a global
50% threshold, a 20% target ratio, a protected recent tail of at least 20
messages, and the first three messages protected. Its compressor first prunes
old tool results, aligns boundaries so tool-call/result groups are not split,
asks an auxiliary model to summarize the middle, and reassembles head + summary
+ tail. It supports model-specific thresholds and an idle-compaction option.
See the [Hermes context compression and caching guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/context-compression-and-caching.md)
and [compressor implementation](https://github.com/NousResearch/hermes-agent/blob/main/agent/context_compressor.py).

Hermes has richer in-place summarization and a larger fixed message-tail
guarantee. XDSH's native path now has the same important mechanics (structured
measurement, cheap tool pruning, balanced boundaries, a durable checkpoint,
and overflow recovery) while retaining a smaller failure surface: one selected
route, bounded retries, no summary text in the transport, and no unsafe
in-flight reset. XDSH deliberately chooses 70% rather than Hermes' broad 50%
because an rc.2 JSON-RPC generation reset is costly and because the selected
LiteLLM route may have a large system/tool prefix. Operators can lower the
threshold per route without changing code.

Hermes has also had a documented preflight edge case where a message-count gate
could prevent token-based compression for a few very large messages. XDSH's
fallback decision is token-first and counts failed/cancelled turns, so it does
not require a minimum number of successful conversation entries.

## Other agent implementations

* [Context-window documentation](https://code.claude.com/docs/en/context-window)
  describes automatic compaction near the limit, `/context`, and an earlier
  `/autocompact` boundary. Durable project instructions and memory are loaded
  again as needed after compaction.
* [Gemini CLI's compression service](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/context/chatCompressionService.ts)
  uses a configurable token-threshold fraction, estimates the split from
  serialized content, preserves a recent fraction, and replaces older chat
  history with a summary. The exact default has changed across releases, so
  XDSH treats the fraction as deployment configuration rather than relying on
  a remembered Gemini default.

Across these systems the durable invariant is the same: measure actual
structured context, trigger before the hard limit, preserve a recent tail plus
a compact durable representation, keep tool pairs intact, and expose a status
or manual escape hatch. XDSH now follows that invariant on both the official
native path and the bounded compatibility path.

## Validation and deployment boundary

The local regression suite covers threshold/warning/cooldown/absolute-cap
decisions, cache-inclusive peak usage, failed-turn pressure, native lifecycle
normalization, malicious measurement bounds, pruner visibility, custom-Cordis
fail-closed capability detection, Telegram/CLI mode reporting, and fallback
generation reset. The current local gate is recorded in `HANDOFF.md`.

The Cordis YAML was parsed with the official DSH app-boot loader dialect and the
runtime manifest pins all compaction packages to `0.1.1-rc.2`. The outer policy
uses the same `floor(window × thresholdRatio)` boundary as rc.2. No 3090 files,
container, service, credential, or `~/.xclaude` state were changed in this
slice. A real high-pressure 3090 probe and image cutover require a separately
authorized rebuild/deploy; the existing running image therefore still has its
previous behavior until that operation is performed.
