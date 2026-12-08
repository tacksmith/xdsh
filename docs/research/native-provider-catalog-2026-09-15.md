# DSH RC2 provider catalog → XDSH

## Scope and evidence

Read only the installed 1080 test runtime's public package code:
`@deepseek-ai/dsh-llm-pi-ai@0.1.1-rc.2/lib/index.js`. It imports
`getBuiltinProviders` / `getBuiltinModels` from `@earendil-works/pi-ai/providers/all`.
Calling those static functions returned 37 providers; no DSH user settings or
credential stores were opened. Preset endpoints were taken from those public
model descriptors; Cloudflare placeholders require user-supplied exact URLs.

## Implemented

- All 37 providers appear in five paginated setup pages, plus Volcengine/local
  and Custom. Existing configured models remain a separate switcher.
- 31 entries offer existing Anthropic/OpenAI Chat/Gemini-compatible gateway
  paths. Multi-protocol providers may need Custom for a particular model.
  OpenAI uses Chat Completions, not native Responses.
- Six specialized paths are visibly unavailable, not silently approximated:
  Bedrock SigV4, Azure Responses, GitHub Copilot OAuth, Google Vertex ADC,
  OpenAI Codex OAuth and Mistral Conversations.
- Preset setup skips provider/protocol/base-URL typing, then asks for exact model
  ID and a key/environment reference. Explicit owner-bound confirmation persists
  the connection; no model discovery/execution requests are hidden in listing.
- Test Bot startup now uses the same persistent `/state/providers` registry as
  the live gateway and exports its path for Telegram onboarding. Other smoke
  invocations keep isolated ephemeral registries. Existing default route is not
  overwritten; a conflicting route stops startup rather than changing a model.

## Verification

265 tests passed: provider presets, onboarding/protocol loopback fixtures,
Telegram service and public export. Public candidate 231 tests passed. Ruff and
scoped mypy passed. Wheel/sdist scanning passed (115/140 entries).
The six specialized paths are not implemented. The 31 configuration paths are
not 31 successful live-provider authentications: only the user's configured
Volcengine route is available for real-model verification here.

Deployment completed on `xdsh-tg-rc2-test`, image
`xdsh-test:0.1.1-rc.2-provider-catalog-20260915`. Heartbeat 8.3s; persistent
registry contains the original route with file mode 0600. Isolated real model
smoke: task 2.822s, multi-turn 4.175s, tool 6.537s, cancellation 12.991s, all pass.
Wheel SHA-256: `8bde3f22e29a05832b4246196451aa4ac54449321f18f0309ee9422cddb69378`.

## Remaining work

1. Separate explicit model discovery from settings rendering, with bounded
   provider-specific `/models` support and manual model ID fallback.
2. Add specialized protocols/auth one family at a time; never import another
   application's credentials or claim API keys replace OAuth/cloud signing.
3. Permit provider-scoped aliases for identical upstream model IDs without
   silently substituting models; current registry rejects duplicate model IDs.

No custom DSH plugins, no 3090/4090 access, no sibling service changes.
