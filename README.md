# XDSH

**Use DeepSeek Harness from Telegram, QQ Official Bot, or your terminal—with
managed sessions, visible progress, approval-gated memory and bounded task
execution.**

[English installation guide](docs/public/README.md) ·
[简体中文](docs/public/README.zh-CN.md) · [繁體中文](docs/public/README.zh-TW.md)

This tree pairs **XDSH 0.2.2-rc.5 with DSH 0.2.2-rc.5** (SDK `0.2.2rc2`).
The Python package spells it `0.2.2rc5`.

> **Port status:** the runner seam, version contract, unit suite and an isolated
> real-runtime smoke are green. Telegram approvals/user questions and several
> live gates are still in progress; see [status](docs/STATUS.md) and the
> [port plan](docs/PORT-PLAN.md). Do not point the live `xdsh-mac` deployment at
> this tree yet. Do not install DSH `latest` for this tree.
[Exact compatibility](docs/public/COMPATIBILITY.md).

Running a Bot on a laptop? Optional [service-scoped keep-awake](docs/public/KEEP_AWAKE.md)
prevents automatic idle sleep on supported native hosts without changing permanent
power settings. Containers and WSL require host-side configuration.

## What is it?

XDSH (**eX**ternal DeepSeek Harness) is an external product layer around the official DeepSeek Harness runtime.
DSH executes agent tasks; XDSH manages how you submit, follow, resume and govern
them. It is not a new language model, a DSH fork or a custom DSH plugin.

Delegate coding and workspace tasks, collect and summarize information with
configured retrieval tools, or continue a named task from your phone.
Results depend on the selected model, enabled tools and granted permissions.

## Why we built it

We wanted an agent that is practical beyond a single terminal: clear progress
on a phone, persistent sessions, controlled memory changes, and partial results
when a provider fails. Keeping these responsibilities outside DSH lets us evolve
the product without replacing its execution engine. Runtime upgrades still
require explicit compatibility testing.

## Why use XDSH instead of DSH alone?

| User need | What XDSH adds |
| --- | --- |
| Delegate remotely | Telegram/QQ Official Bot/CLI sessions and model/session controls; Telegram also provides queue/interrupt/merge controls |
| Understand running work | Separate progress and answers, grouped tool activity, reported Todo state |
| Govern useful knowledge | Local memory and scoped search; approval-gated memory/Skill changes and verifiable Skill rollback |
| Avoid runaway work | Retry/token/stall guards, context protection and partial-output retention |
| Bring your models | TUI/Telegram provider onboarding; optional LiteLLM gateway for multiple API families |

These are benefits of the combination, not claims that each feature is unique
or that every model becomes faster. DSH's CLI/Web UI and official plugin manager
remain independently usable. Plugin discovery does not mean every RC2 Host-only
plugin action can be called remotely.

## Deployment: four parts, one host to start

### Deploy with an AI agent

Paste this into an agent with access to the checkout and your intended host:

```text
Deploy this XDSH source release on the host I authorize. Read README.md and
docs/public/{README,COMPATIBILITY,PROVIDERS,SECURITY}.md first; use WSL.md or
CONTAINER.md for the chosen deployment path. Briefly plan, then execute.
Pin XDSH/DSH to 0.2.2-rc.5 (Python 0.2.2rc5); never use DSH latest.
Check Python/Node, existing services and ports. Preserve other installations;
do not reuse another product's credentials, expose public listeners or disable
safety controls. Ask only for missing host/provider/exact model ID/allowlist choices.
Use masked/local secret entry or env references; never print or commit keys.
Install in isolated XDSH-owned paths. Start the loopback model gateway first,
then configure the exact DSH runtime command and independent Telegram Bot.
Run doctor, a tiny CLI task, same-session continuation and an isolated write/read
check. Ask me to send /start and a tiny Bot task for channel acceptance.
Keep a rollback before replacing a service. Report versions, changed paths,
commands, actual results and missing prerequisites. Do not declare templates
a working deployment, invent download URLs, silently swap models or publish.
```

### Manual deployment

```text
Telegram / QQ Official Bot / terminal
        ↓
XDSH → DshRunner → official DSH RC2
                          ↓ Anthropic Messages
               loopback model gateway
                          ↓ provider-specific API
                 local model or online provider
```

Run XDSH, DSH and the gateway on one authorized host for the simplest setup.
An online model does not require a local GPU. A local model server is a
separate component; XDSH does not download model weights automatically.

1. **Prepare:** extract this source release; use Python 3.10–3.13 and native Node
   22.19.0+ with npm for your host (Mac tools on macOS; Linux tools on Linux/WSL).
   Windows users work inside Ubuntu WSL, not PowerShell.
2. **Install the pinned pair:** follow the [install guide](docs/public/README.md)
   or [WSL guide](docs/public/WSL.md). Keep DSH in an XDSH-owned prefix; preserve
   other installations.
3. **Connect a model:** reuse a loopback Messages gateway, or install
   `.[gateway]` and use `xdsh-providers tui` plus `xdsh-model-gateway`.
   [Provider setup](docs/public/PROVIDERS.md) explains exact model IDs and keys.
4. **Connect a remote channel:** for Telegram, create an independent Bot with
   BotFather and put its token,
   numeric user allowlist and gateway/runtime settings in an owner-only env file.
   For QQ, install `.[qq]`, create an official QQ Bot application, and configure
   exact user OpenID allowlists; QQ uses an outbound WebSocket and needs no public
   callback URL. A Bot credential alone cannot execute tasks.
5. **Verify:** run doctor, a tiny task, continuation and isolated tool checks.
   Only then configure a persistent service or [container](docs/public/CONTAINER.md).

Installation time depends on dependency downloads and your network. Setup
generates templates, not provider credentials or a ready-made Bot.

## Boundaries and documentation

Credentials and private host state are not bundled. Services bind to loopback;
use a secured tunnel/reverse proxy where needed. Telegram is the primary remote
workflow; QQ Official Bot is the additional packaged outbound gateway. Other
messaging adapters require separate official applications,
credentials and platform validation—not plug-and-play equivalence.
[Channels](docs/public/CHANNELS.md) · [Security](docs/public/SECURITY.md).

Answer shortening is conservative and best-effort, not a guarantee of arbitrary
character limits or factual correctness. Model support, reasoning levels,
plugin invocation and recovery have documented limits.

For scientific or file-producing tasks, [artifact checks](docs/public/ACCEPTANCE.md)
verify declared JSON values, arithmetic, input hashes, numeric arrays and selected
effective Python arguments. Recognized Chinese/English research-execution requests
automatically require a bounded checklist; other tasks can use explicit contracts.
`xdsh-verify` offers a read-only self-check. Neither model-authored checks nor a
completed Todo certify scientific correctness or full requirement coverage.

[Installation and usage](docs/public/README.md) ·
[Models](docs/public/PROVIDERS.md) · [Compatibility](docs/public/COMPATIBILITY.md) ·
[Contributing](docs/public/CONTRIBUTING.md) · [Support](docs/public/SUPPORT.md)

Maintainer evidence lives in `HANDOFF.md` and `docs/research/`; historical private
deployment details are not user prerequisites. Publish the sanitized public
export, not the maintainer workspace and its local artifacts.

## License

XDSH uses [Apache License 2.0](LICENSE). DSH, LiteLLM and other dependencies
retain their own licenses and terms.
