# Model identity repair and usable provider onboarding

## Ordered acceptance checklist

1. [x] Recover an already authorized credential without exposing it. A minimal
   direct Coding Plan call using the existing environment reference returned
   `deepseek-v4-flash-ga-260731` in 1.664 seconds. This is a small connectivity
   check, not a completed agent benchmark.
2. [x] Add an XDSH-owned, explicit-route LiteLLM Messages gateway. Preserve the
   DSH Messages contract; never modify the existing shared gateway. Reject
   unknown model names instead of wildcard substitution.
3. [x] Share endpoint/credential-reference/model validation between a terminal
   wizard and Telegram `/model add`; require confirmation before persistence
   or sending a credential to the selected endpoint. Never put keys in model
   prompts, task queues, callback data or diagnostic output.
4. [x] Verify routing, streaming, tools, continuation and cancellation on the
   real Flash route in isolated roots; test malformed URLs, schema, auth,
   limits, duplicate/replayed approvals and secret redaction locally.
5. [x] Cut over only the interactive Telegram instance when idle, preserve
   state and rollback, then record evidence and remaining limitations.

## Implementation boundary

Presentation-only provider labels are not provider connections. Store real
connections independently from the existing credential-free model settings.
Every public connection references an environment key; newly entered keys are
stored separately in an owner-only environment file after explicit approval.
Use LiteLLM's public Messages SDK for protocol adaptation. Do not introduce a
DSH plugin or forward caller-supplied `api_base`, credentials, provider or
fallback options. Only registered exact model IDs may execute.

The terminal wizard and Telegram share the same registry and controller.
New connections are visible without restarting the model gateway or DSH.
Public HTTPS endpoints and explicitly selected loopback endpoints are
supported; plaintext remote/private endpoints, URL credentials and redirects
must not provide a path to leaking an existing key.

Protocol references:
[LiteLLM Messages API](https://docs.litellm.ai/docs/anthropic_unified),
[DeepSeek API](https://api-docs.deepseek.com/).
Support for a protocol family is not evidence that every model, tool mode,
cloud-specific IAM flow or provider subscription has been live-tested.

## Credential recovery and actual route evidence

The authorized key was already present in the development process environment
as `VOLCENGINE_CODING_PLAN_API_KEY`. The prior search of remote XDSH env files
alone was incomplete. No sibling product configuration or conversation token
was read. The value was transferred by SSH stdin into a new owner-only
XDSH gateway env file; tool output, source, public artifacts and Bot smoke
containers never contained the value or the production Bot token.

Candidate `provider-flash-20260907d` uses an XDSH-owned listener on loopback
4001, ten exact routes and no wildcard. Flash and `ark-code-latest` go directly
to the official Coding Plan Messages endpoint; the other eight previously
explicit names retain the shared gateway as their upstream. The shared
gateway on 4000 remains unchanged. Its actual upstream deployments are not
re-attested by this Flash test.

The stream returned `deepseek-v4-flash-ga-260731`, deployment fingerprint
`8bbf155f1a979d37193bc7ed3f1ab0bc`, first SSE 1.350s, first text 1.395s,
completion 1.452s, 20 events and a final `message_stop`. Unlike the old
echoed-alias check, this matches an explicit direct official endpoint route.

The isolated real RC2 four-case smoke passed: one task 3.004s, multi-turn
continuation 2.888s, tool call 4.104s, cancellation 2.779s. These are small
synthetic tasks, not a fresh matched-Hermes benchmark or a promise of the
same latency on existing large conversations.

## Bugs caught before switching the Bot

1. LiteLLM 1.86.0 exposes native Messages through `acreate`; its synchronous
   entry point rejects this route. Use one service-owned event loop and the
   documented SDK adapter rather than private response parsing.
2. Native stream wrappers import proxy auth/types. The complete pinned
   `litellm[proxy]` extra is required, not the bare package or an ad-hoc list
   of missing imports. No new LiteLLM public/admin server is enabled.
3. Native Messages and OpenAI adapters accept different HTTP client types.
   Both now use redirect-disabled, environment-proxy-independent transports;
   OpenAI-compatible providers use Chat Completions, not implicit Responses.
4. Adding an actual configured route duplicated the configured model under
   another provider. The catalog now checks routing provenance before adding
   that fallback presentation entry; a red-first regression covers it.
5. SDK background logging workers outlived per-request event loops. A shared
   loop with explicit shutdown now passes RuntimeWarning-as-error tests.

Local validation: 748 passed / 7 loopback skips; all seven skipped cases have
passing explicit loopback runs (one related additional case also passes).
Ruff and strict mypy over source and tests (152 files) pass. Full native SDK
fixture coverage includes Anthropic, OpenAI Chat Completions, Azure and Gemini
paths, plus credential-redirect refusal. The Telegram service-boundary test
proves credentials never reach a runner or the durable task/state store and
replayed approval creates only one route.

## Large-write probe: do not confuse thinking with a dead stream

The original 160-sentence literal tool-argument task was rerun unchanged with
medium effort and the original 75s **test-only** ceiling. It received 6,096
structured reasoning events, no tool/text events, and ended at 75.041s with
`PROBE_DEADLINE`. It did not complete and is not a passed large-file case.
Crucially, the old silent 30s stream-idle timeout did not recur. The current
Telegram selection remains Flash / medium / thinking shown / fallback off;
no user reasoning preference is silently reduced to make timing look better.

The same prompt with effort `off` completed in 63.569s: first text 1.874s,
first argument activity 2.337s, 2,765 argument activity events, one tool call,
one tool result, one artifact and successful finish; no errors. This is an
explicitly separate control, not a claim that the medium run passed. The
fixed adapter now carries incremental activity while large arguments are
generated. Choosing an expensive thinking mode can still delay the final
answer; longer genuine work is not forcibly labeled a silent stall.

A separate short write/read task at the user's unchanged `medium` effort
passed in **7.409s**: first model activity 1.571s, first text 7.384s, two tool
calls/results, 107 reasoning events, exact artifact and readback verified.
The first version of this probe used an arbitrary two-tool minimum and failed
without sufficient diagnostics; it was corrected to require actual readback
and artifact evidence, allowing a combined write/read operation. Its first
run is not counted as a pass and has no timing claim.

## Final deployment

After a transient CF SSH failure, a finite test through the already configured
Mac 7897 proxy succeeded. No network service/config was changed. The staged
idle-safe cutover then passed. Both the interactive Bot and private gateway
are running/healthy with zero restarts on the candidate's manifest
`sha256:ad0c1c85b5704e1b2d4269f4ab612d6965bc2124dd0937037da2935bfaa990d7`.
The old Bot is stopped/restart-disabled; its code and a 66MB quiescent state
checkpoint are retained. The active state mount is unchanged from the
backpressure deployment. Flash / medium / thinking shown / fallback off is
preserved, and the provider registry is mounted writable for confirmed setup.

A post-cutover request from the new Bot container through gateway 4001 again
confirmed genuine Flash: first text 1.389s, full small response 1.427s. This
synthetic check used only the gateway key, never the production Bot token or
conversation state. The pre-existing ambiguous delivery was handled by the
normal non-replay reconciler; three historical pending records remain and
were not falsely marked delivered. `/model add` is now enabled; a human
Telegram interaction is the next acceptance step, not a test secretly injected
into the production chat. Public release archives remain unchanged.
