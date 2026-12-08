# Interactive Telegram: model alias shadowing and stream timeout

Scope: the interactive RC2 Telegram instance only. No independent long-task
instance, Hermes state, reserved legacy file, shared gateway configuration,
GPU service, or network service was changed. Direct SSH timed out; the 3090's
own Cloudflare path worked. All generated probes used fresh XDSH-owned roots,
synthetic prompts, and no Telegram credential.

## User test and authoritative measurements

The user's post-backpressure test `ce86802f` failed after 152.434 seconds.
The first meaningful normalized model event was at 23.089 seconds; four tools
took approximately 0.6 seconds in total. Step three started at 32.339 seconds
and failed at 152.425 seconds with `TIMEOUT`, specifically
`pi-ai stream idle timeout after 120000ms`. Native terminal-to-host bookkeeping
was about 23 milliseconds. The first persisted terminal message reached
Telegram about 2.95 seconds after creation; the second about 6.09 seconds.
Maximum event-consumer lag was 23 milliseconds. This is not the previous
forty-minute Telegram progress backlog.

## Confirmed model-routing bug

The requested route name is **not** proof of the actual model. The gateway's
Anthropic response echoes the requested model even when a wildcard deployment
handles it. Matching the response's `x-litellm-model-id` to `/model/info`
identified these actual deployments:

| Requested name | Actual gateway deployment | Configured upstream |
| --- | --- | --- |
| `deepseek-v4-flash` | `*` | loopback local `openai/qwen-local` |
| `ark-code-latest` | `*` | loopback local `openai/qwen-local` |
| `deepseek-v4-pro` | explicit `deepseek-v4-pro` | Anthropic-compatible Volcengine ARK |

The explicit Qwen route has `chat_template_kwargs.enable_thinking=false`;
the catch-all has it set to `true`. Both report
`merge_reasoning_content_in_choices=false`. Thus the alleged online Flash/Ark
samples can actually use a different local model and a different reasoning
configuration. A small `OK` response and a matching echoed model name did not
detect this. Previous alias-only "real Ark" smoke claims are **not verified
model-identity evidence**. Their protocol/timing measurements remain recorded,
but must not be used as confirmed Ark-vs-local or XDSH-vs-Hermes comparisons.
This does not establish that the gateway configuration was identical on every
historical date.

The user explicitly requires **Flash to mean Flash**; switching to Pro or
silently falling back to Qwen is not an acceptable fix.

## Stream experiments and limits of the conclusions

`deploy/docker/diagnose-streaming.py` provides an isolated actual DshRunner
probe, optionally with a byte-preserving loopback HTTP observer. It records
event types/counts/timings and request sizes, not prompts, model text, tool
arguments, headers containing credentials, or reasoning contents.

- A fresh ordinary-text test requesting the Flash alias completed in 14.938s
  with text events, but its **actual deployment is the local catch-all**.
- A single long literal tool-argument request in an empty workspace reproduced
  `TIMEOUT` at 30.560s with zero text/tool-argument activity. The shortened
  30s idle limit belongs to the isolated probe, not production's 120s setting.
- The observed medium-effort request was only 22,971 bytes / two messages.
  The gateway sent HTTP 200, `message_start`, and `content_block_start`, but no
  subsequent increment before timeout. Therefore a 200K-token history is not
  necessary to reproduce this symptom. Disabling effort on that same invalid
  alias also failed; it does not establish that the catch-all's hard template
  option was overridden.
- The explicitly configured online Pro route streamed 3,284 thinking deltas
  with approximately 1.32s first activity and no comparable stream-idle gap.
  The intentionally bounded 75s probe stopped it before artifact completion.
  This is **not a completed task or a Flash result**.
- A long auto-tool request through the explicit Qwen route at medium effort
  also reached the probe's 30s idle limit. Therefore correct route admission
  alone is not evidence that every local reasoning workload is fixed.
- Three small forced-tool controls (no actual tool execution) received the
  first argument increment in 0.715s directly from local llama.cpp, 0.286s
  through gateway Chat Completions, and 0.702s through gateway Anthropic
  Messages. Each observed 16 increments. **A universal gateway/DSH inability
  to stream tool arguments is disproven.** Chat Completions was a diagnostic
  control only; the product protocol was not switched.

Actual installed packages: DSH `0.1.1-rc.2` and
`@earendil-works/pi-ai 0.82.1`. The live DSH build imports this pi-ai namespace,
not the older namespace in prior research. Its installed adapter does map
text, thinking and tool argument increments and applies an iterator-idle
watchdog. Public source was consulted as secondary context:
[DSH adapter](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/adapter.ts).
Related LiteLLM reports
[tool-argument buffering](https://github.com/BerriAI/litellm/issues/38926) and
[empty-tool-list text loss](https://github.com/BerriAI/litellm/issues/25172)
are hypotheses, **not confirmed explanations for this deployment**.

## Implemented protection

1. `ModelDirectory` preserves gateway routing names separately from labels.
   An unconfigured alias behind `*` is unavailable, not a healthy online model.
2. Settings overlays preserve that provenance. Cached no-tools probes cannot
   override a known routing rejection or spend requests to bless a catch-all.
3. A cached metadata-only admission check runs before DSH initialization,
   session writes or tools. It rejects known substitutions with
   `MODEL_ROUTE_UNVERIFIED` and retains the rejection during catalog outages.
4. This configuration error never silently activates a fallback model.
   Telegram's selector explains that a real route is missing, not merely that
   a text-generation health probe failed.

Metadata checks do not cryptographically attest an upstream model. Gateways
without routing metadata remain unknown for compatibility; a requested/echoed
name is never sufficient evidence for a model comparison. Existing explicit
routes are preserved; no timeout or reasoning default was increased/disabled.

## Remaining deployment dependency

XDSH's own existing environment files contain only its Bot token and gateway
access-key references, not an independent ARK credential. The shared gateway
process references the reserved legacy root; that root was not opened and its
gateway was not modified. A genuine Flash route needs either an independently
authorized XDSH credential reference or an owner-managed explicit gateway
route. The user was asked for an existing environment-variable/file reference,
not for a key to paste in chat. Do not mark Flash repaired or substitute Pro.

Remote probe writes are confined to
`~/.xdsh/container/diagnose-streaming-20260907.py` and
`~/.xdsh/benchmarks/streaming-20260907a/`, plus disposable Docker metadata.
Production state and the current image remain unchanged at this checkpoint.

## Follow-up: independent credential and genuine Flash verified

The earlier credential search was incomplete: the authorized local process
already contained `VOLCENGINE_CODING_PLAN_API_KEY`. It was reused without
accessing sibling runtime state. An independent XDSH-owned exact-route gateway
on loopback 4001 now sends Flash directly to the official Coding Plan Messages
endpoint; actual upstream `deepseek-v4-flash-ga-260731` and the matching route
fingerprint were verified, first text 1.395s / total 1.452s. All four real DSH
smoke cases passed (2.779–4.104s per case). A medium-effort small write/read
task passed in 7.409s without changing the user's reasoning preference.

The larger 160-sentence medium-effort probe remained actively thinking until
its 75s test ceiling and did **not** complete; its off-effort control completed
in 63.569s with 2,765 tool-argument activity events. This resolves the wrong
route and confirms incremental large-argument activity, but is not a promise
of instant responses for all reasoning workloads or a new Hermes comparison.
For the latest actual Bot cutover state and exact write boundaries, use
`HANDOFF.md` and `provider-onboarding-2026-09-07.md` rather than the historical
pre-credential checkpoint above.
