# 1080 Telegram reasoning / memory incident — 2026-09-16

## Scope and authorization

Only `ubuntu-1080`, XDSH test Bot `xdsh-tg-rc2-test`, and isolated test
directories beneath `~/.xdsh`. User authorized cutover after verification.
No Hermes, other DSH deployment, old hosts, model service or user workspace
was changed. Credentials are referenced through the existing secret-owning
entrypoint/environment; no credential contents were read into this report.

## Evidence, not assumptions

- Turn `8d88f99f`: 129.898 seconds, DSH log explicitly reports
  `pi-ai stream idle timeout after 120000ms`. This proves the stream-idle
  mechanism fired, **not** why the upstream stopped producing events.
- Turns `193f5fe3` / `c6ecbfc0`: failed within 0.747 / 0.099 seconds with
  provider HTTP 400 / `INVALID_REQUEST`, after reasoning was set to Medium.
- Installed LiteLLM 1.86.0 rejects reasoning on unknown OpenAI model names
  without an explicit parameter allowlist. In addition, raw Messages
  `thinking` triggers an internal switch to Responses even when the global
  Chat Completions option is enabled. Credentials are not the established cause.
- RC2's **actual** request contains
  `thinking={type:enabled,budget_tokens:8192,display:summarized}`.
  An initial candidate only accepted type/budget and therefore failed its
  isolated live test before reaching the SDK. This candidate was NOT deployed.
  Regression coverage was expanded to include the real display field.
- Earlier memory requests attempted to edit the host learning ledger via
  sandbox tools. DSH cannot grant arbitrary host permissions from that chat.
  XDSH's existing host-side candidate/approval ledger is the correct route.

## Implemented fixes

1. Translate OpenAI-compatible Messages thinking into reasoning effort **before**
   LiteLLM chooses its endpoint. Preserve the chosen model and explicitly allow
   the reasoning field. No model fallback, credential change, or parameter-drop retry.
   Accept RC2's default `display=summarized`; do not manufacture reasoning or
   summaries. Other display/summary options still fail explicitly.
2. Recognize explicit durable-memory requests (`请永久记住：…`,
   `請持久保存：…`, `remember permanently: …`) at the Telegram host before a
   model call. Create a pending candidate only; existing user approval is still
   required. Normal conversational recall is not silently persisted.
3. The exact “为会话启用审批服务” request now explains the host memory approval
   route and shows pending candidates instead of asking the model to install or
   bypass a sandbox service. System instructions document `/learn add user`
   and `/learn add memory`, and prohibit direct host-ledger edits.
4. TIMEOUT and INVALID_REQUEST responses now include localized `/doctor`
   recovery guidance; failed turns no longer append an empty-thinking notice.
   Partial answers remain preserved. No automatic replay of possibly executed tools.

## Real isolated acceptance

Same installed RC2 runtime, candidate package via independent PYTHONPATH,
fresh DSH_HOME/session/workspace, existing Volcengine route
`deepseek-v4-flash-ga`, explicit Medium. No Telegram messages were sent.

| Case | Result | First text | Total |
| --- | --- | ---: | ---: |
| Synthetic code remembered, reply READY, no tools | Pass | 3.516s | 3.533s |
| Same session: recall code, write file, read back | Pass | 3.361s | 6.658s |

Second case emitted 2 tool starts and 2 tool results; independent file read
matched BLUE42, and tool-result evidence confirmed readback. No private
reasoning contents or credentials were recorded. These two fixtures do not
prove general latency parity with Hermes or permanent upstream reliability.

## Remaining limits

- Historical upstream silence is not fully explained. The exact approval
  command now bypasses the LLM, eliminating that unnecessary timeout exposure;
  arbitrary provider stalls remain possible. Do not claim all TIMEOUTs fixed.
- Installed LiteLLM normalizes sub-2000 thinking budgets to low for unknown
  model IDs (minimal is not guaranteed). Medium=8192 is verified. Chat
  Completions has no Anthropic display-summary control; actual structured
  reasoning depends on the provider. Non-default display controls are not faked.
- This is memory approval, not general operating-system privilege escalation.

## Verification / deployment

Local commands: `python -m pytest -q tests/unit`, `ruff check src/xdsh`,
`mypy src`, `uv build --cache-dir .uv-cache --offline --wheel`.
Eight loopback-dependent tests were separately rerun with listener permission
(51 tests in their four files passed). Initial full run: 994 passed /8 skipped;
final run and cutover evidence are recorded below after completion.

Final verification: **999 passed, 8 skipped** (the skipped loopback cases passed
in the separate 51-test run). Source Ruff passed; mypy passed for99 source files
and the2 new regression/smoke files with `MYPYPATH=src`. Seven installed-LiteLLM
logging-worker teardown warnings remain in the real-SDK parameterized unit tests;
they are not hidden and did not fail assertions.

Deployed image: `xdsh-test:0.1.1-rc.2-reasoning-memory-final-20260916`.
Old container retained stopped: `xdsh-tg-rc2-test-before-reasoning-memory`.
Idle-gated switch succeeded; heartbeat age5.2s. Installed gateway/service SHA256
matched local source exactly. No user session reset or model/effort setting change.

Post-cutover smoke using the **installed** package (no candidate PYTHONPATH):
Medium reply3.549s (first text3.479s), resumed write/read7.629s (first text3.501s).
Both passed;2 tool starts/results and BLUE42 file/readback verification retained.

Final wheel SHA256:
`bab3068874cd5c1328a2d65e0b883ed1cb0b07ae784268985c828250498e159e`.

Work followed the diagnosing-bugs skill: reproduce, capture actual interface
evidence, add failing regression cases, repair, rerun, isolate live acceptance,
and only then deploy. No generic sandbox approval plugin was added.

Remote candidate artifacts: `~/.xdsh/repair-reasoning-memory-20260916/`.
Isolated state: `/state/repair-reasoning-memory-20260916`, `/state/gateway-*`,
`/state/reasoning-smoke-*` (all within the existing ~/.xdsh bind mount).
Docker additionally stores the candidate image/container metadata in its normal
system storage, as authorized. No rollback point was deleted.
