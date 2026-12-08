# 3090 container deployment

> Historical build provenance only. The current authorized remote host is
> `ubuntu-1080`; do not operate the historical hosts or routes below.

## Current cutover invariant (2026-09-23)

`switch-test-bot-image.py` supplies a bounded writable `/tmp` tmpfs when the
previous deployment has none; a read-only root without it breaks official
DSH subprocess creation. It preserves existing valid tmpfs settings and
rejects a read-only `/tmp` or an explicit `/tmp` bind for separate review.
Both heartbeat and a real temporary-directory/Bash probe must pass before
acceptance; otherwise the old container is restored.
`verify-execution-environment.cjs` additionally checks official sandboxed
Bash/Python, native file read/write, ripgrep-backed glob/grep and denied
out-of-workspace writes without a model, network or user workspace.

## Historical build inputs

The build context is assembled on the 3090 from XDSH-owned artifacts only:

- this `Dockerfile`;
- the validated Linux XDSH dependency archive and current XDSH wheel;
- the pinned `~/.xdsh/runtime` DSH `0.2.2-rc.5` closure (or a separately
  mounted, validated `0.1.2-alpha.2` profile candidate);
- the 3090's Node `v22.22.3` executable.

`DshRunner` requires an explicit runtime command. The default image remains on
the rc.2 JSON-RPC demo; an alpha.2 candidate uses the official
`@deepseek-ai/dsh/lib/bin.js --profile sdk` command and receives a generated
settings/patch overlay below its isolated `DSH_HOME`. Omitting the command is
a configuration error; the SDK's bundled preview runtime is not a fallback.

The wheel also carries the XDSH-owned foundational Skill bundle and its
SHA-256 manifest resource inventory. On first runner use, DshRunner verifies
that inventory and atomically projects the fourteen read-only product Skills
into the isolated `DSH_HOME/skills` tree. A pre-existing user file is
never overwritten; it is preserved and surfaced as a conflict. This uses
DSH's ordinary native Skill loader and does not add or modify a DSH plugin.

The Telegram container runs as the host user's numeric UID/GID with a read-only
root filesystem, all Linux capabilities dropped, `no-new-privileges`, bounded
CPU/memory/PIDs, and no Docker socket. It mounts only XDSH-owned container state
and approved Telegram workspaces. It publishes no port.

## DSH profile and plugin boundary

DSH Web/CLI remains an independent control plane. XDSH's `/plugins` command reads
the profile's `package.json` and `dsh.profile.bundles` from the same isolated
`DSH_HOME`; it does not maintain or edit a second plugin registry. A change made
through DSH is detected by the runner's bounded profile fingerprint and loaded
by a fresh runtime at the next safe turn. Optional install/remove/sync actions
are delegated to the official `dsh plugin` CLI only after a Telegram approval.
Set `XDSH_DSH_PLUGIN_COMMAND` to an explicit, trusted CLI argv to enable those
mutations. Without it, `/plugins` is read-only. Direct plugin invocation needs
an authenticated gateway capability; RC2's stdio JSON-RPC otherwise lets the
DSH agent call tool plugins inside a normal task. No custom DSH plugin, shell
interpolation, or credential value is accepted by this boundary.

Host networking is required because the reused LiteLLM gateway binds only
`127.0.0.1:4000`. The configured model route is validated as loopback, but host
networking also makes other host-loopback ports reachable from inside the
container. File and process namespaces remain isolated. Replacing host
networking with a dedicated narrow gateway bridge is a later hardening item.

Telegram traffic alone uses the 3090's existing mihomo HTTP listener at
`127.0.0.1:7895`. The application config accepts only an unauthenticated
loopback HTTP proxy, builds a dedicated opener for Telegram, and does not place
proxy variables in the DSH/LiteLLM environment. The launch script verifies the
proxy data path before creating the bot container; XDSH does not own or restart
the shared proxy process.

## Wave 5 external boundary

Web, MCP, and browser access are separate, optional capabilities. They are
disabled when their configuration is absent, and partial configuration fails
startup rather than silently widening access. Every enabled target needs an
explicit host/port allowlist and a `CredentialRef` naming an environment
variable; secret values are never stored in code, audit records, progress
cards, or prompts.

`SafeWebFetcher` validates URL syntax, DNS answers, private/special/metadata
addresses, redirects, response MIME, compressed and decompressed byte limits,
and timeouts. It does not follow redirects outside the allowlist. The MCP
client exposes only the configured tool names and records content-free audit
events. The browser client is deliberately narrow: it can call an explicitly
approved authenticated browser endpoint and target allowlist, while Telegram's
product command is a one-shot open/snapshot workflow rather than a general
remote-control surface.

The DSH-facing adapter is a stateless `RestrictedMcpGateway` on an explicit
`127.0.0.1` socket. It requires Bearer authentication, rejects non-loopback
Host/Origin values, requires bounded `application/json` requests with a fixed
`Content-Length`, applies a bounded request-read and dispatch timeout, limits
concurrency and response/tool schemas, and advertises only approved XDSH tools.
The official `@deepseek-ai/dsh-mcp-client` Cordis
composition is conditional on `XDSH_INTERNAL_MCP_ENABLED=1`; it connects only
to this authenticated loopback gateway. No raw upstream MCP endpoint is
mounted into DSH, and no custom DSH plugin is used.

The default production env leaves the external clients and internal adapter
off until an independently approved provider and credential are supplied. The
Wave 5 release tests use synthetic credentials and a fake loopback transport;
they prove the boundary and official rc.2 wiring without reading or reusing
any co-located service secret. `preflight-external-security.py` is network and
credential free; `smoke-official-mcp.py` is the isolated live adapter probe.

The approval-gated learning reviewer also uses only the loopback LiteLLM
Anthropic Messages endpoint. It sends no tool schema and cannot mutate files.
Memory candidates live below `/state/telegram/learning`; procedural candidates,
before-state snapshots, hashes, and content-free audit events live below
`/state/telegram/skill-evolution`. `XDSH_LEARNING_REVIEW_MODEL`,
`XDSH_LEARNING_REVIEW_INTERVAL`, `XDSH_SKILL_REVIEW_INTERVAL`, and
`XDSH_LEARNING_REVIEW_TIMEOUT_SECONDS` are optional. Defaults are the selected
task model, ten successful turns, fifteen successful tool calls, and 45
seconds. Credentials remain environment references; evidence is bounded and
never persisted as raw transcripts or tool arguments/results. A Skill proposal
remains inert until Telegram diff review and explicit approval, and only
agent-approved project Skills can be patched or rolled back.

Long-task protection is enabled without adding credentials or writable paths.
The optional `XDSH_GUARD_*` settings control model-step, tool-call,
identical-call, tool-error, retry, accumulated-token, event-silence, optional
total-time, warning-ratio, and cancellation-wait bounds. Built-in defaults are
documented in the project README. A blank/zero/`off`/`none`/`unlimited` total
runtime means healthy long-running tasks have no wall-clock ceiling; invalid or
negative numeric limits fail startup. `/doctor`
reports the effective step/tool/token/stall/runtime ceiling without exposing
task content. The guard consumes normalized SDK/JSON-RPC events and monotonic
time only. Official tool-call deltas become content-free liveness heartbeats,
so no container log, raw argument, or stdout parsing is required.

## Low-token safe tool concurrency

XDSH sets the official DSH agent-loop scheduler to four calls per model step.
Only tools whose runtime definition explicitly declares concurrency safety may
run together; writes, installs, state changes, dependent work, and unknown
tools remain serial. Search should prefer one batch-capable call with up to
four non-overlapping queries, while repository search should combine related
patterns when that preserves meaning. This shares one model turn and bounded
result budget rather than creating extra agents. Override with
`XDSH_MAX_PARALLEL_TOOL_CALLS=1..8`; `/doctor` reports the active limit.

## Upstream 429 protection

Every adapter composes the runner-neutral `RateLimitedRunner` beneath its
transport. It paces each provider/model route, bounds concurrent turns, honors
an upstream `Retry-After` value only up to the configured cap, and stops a
structured 429 retry storm before it can become an unbounded DSH execution.
The official DSH `dsh-llm-retry` policy receives the same bounded retry and
backoff values in both the rc.2 Cordis composition and the alpha profile
overlay. Defaults are five retries per consecutive failure episode, with waits
of 5/10/20/40/80 seconds before 10% jitter (155 seconds total), two in-flight
turns, a 250ms route interval, and a 120-second per-wait/queue/cooldown ceiling.
The generic retry guard does not double-count an inner protected 429 episode.
RC2 pi-ai may discard the provider Retry-After hint; the fallback backoff window
does not depend on it. Explicit existing environment overrides are preserved.

When the bound is reached, XDSH emits `RATE_LIMIT_EXHAUSTED` and one
`finish(reason=rate_limited)` while retaining the partial checkpoint. It never
replays a task automatically after a 429, and the fallback model is suppressed
by default because routes commonly share an account quota. Set
`XDSH_RATE_LIMIT_ALLOW_FALLBACK=1` only after verifying that the alternate route
has an independent quota. A task that waits past the queue deadline ends as
`RATE_LIMIT_QUEUE_TIMEOUT` without starting DSH. All controls are environment
only (`XDSH_RATE_LIMIT_*`); no credential or provider body is persisted.

Before a candidate image is cut over, run the credential-free synthetic gate:

```bash
python -m xdsh.ops.rate_limit_probe
```

It injects typed 429 notifications into an in-memory runner and checks that
the retry storm is bounded, the partial answer is retained, no task replay is
started, and a saturated route times out before DSH starts. The command emits
aggregate JSON only; it makes no network request and writes no state.

## Automatic context compaction

The XDSH-owned Cordis composition mounts the official rc.2
`dsh-token-meter`, `dsh-compaction-basic`, and
`dsh-compaction-tool-result-pruner` services. With the defaults in
`telegram.env.example`, the runtime warns at 20% of the configured context
window, compacts at 50% or 64K input tokens (whichever comes first), keeps an 8%
recent surface, and retries one confirmed context-window overflow. The absolute
cap compensates for rc.2's approximate unanchored CJK/JSON token estimate.
Pruning is model-free (head/tail bounded); a summary
uses the selected LiteLLM Anthropic Messages route and is never copied into a
Telegram progress message. The SDK receives the runtime's structured
`compaction/*` notifications unchanged.

`XDSH_AUTO_COMPACT_THRESHOLD_TOKENS` is an optional absolute early cap. When
present, XDSH passes the lower effective ratio to native DSH as well as using
it for the compatibility policy. The native retained ratio is adaptively capped
below half of that effective trigger for very large advertised windows.

`/context` reports whether the selected composition is `DSH native` or the
runner-neutral fallback. The fallback is deliberately retained for custom
Cordis files that omit either required official service: it checkpoints bounded
redacted product history and advances the DSH generation between turns. A static
capability declaration is insufficient: only a successfully completed structured
native lifecycle suppresses this defensive fallback. The default outer target is
20%. Capability detection is fail-closed and reads only the XDSH-owned Cordis file.

The interactive provider stream-idle window defaults to 120 seconds, while `TIMEOUT` is not
in DSH's retryable-code set. A full idle timeout therefore cannot replay the same
large prefix multiple times. XDSH's independent 600-second true-silence guard
also protects tool/runtime silence and retains partial output. A longer explicit
idle setting for a slow local model does not impose a total task time limit.

Telegram updates are published asynchronously as one coalesced latest-state
card, never awaited for every SDK chunk. The two-second edit interval starts
after the previous HTTP request completes, and typed `Retry-After` delays are
honored. Final answers enter the durable outbox independently of progress I/O.
Use `preflight-progress-backpressure.py --root <fresh-isolated-root>` against
both the current and candidate images: it replays 200 chunks with a virtual
three-second Telegram RTT and must not replay hundreds of obsolete edits.
Adding `--model <gateway-alias>` exercises real DSH with a slow recording
Telegram adapter; neither mode uses a bot token or a live chat/workspace.

If an old container must remain alive for user-owned background workers, merely
freezing its Telegram process retains its lifetime state lock. Do not remove
the lock to force a new poller into that same root. Quiesce the service/runtime,
checkpoint its state into a distinct directory below `~/.xdsh`, and explicitly
set `XDSH_CONTAINER_STATE_DIR` when invoking `run-telegram.sh`. The launcher
rejects symlink roots and resolved paths outside `~/.xdsh`. Record that active
state selection for all future recreates; Docker restarts retain their mount.

### Native compaction probe

Before a candidate image is cut over, run one bounded pressure check with
`run-compaction-probe.sh`. It creates a fresh root below `~/.xdsh`, uses a
16K-window/50%-trigger answer-free workload, and reports only structured event
 counts, token measurements, terminal reasons, and elapsed time. A passing
 result requires a complete `start → (prune)* → summary → end` lifecycle and a
 post-compaction usage sample below the trigger. The probe container has no
 Telegram token, uses no Docker socket, drops capabilities, and never replaces
the `xdsh-telegram` container. A failed probe leaves its bounded logs in the
run directory for inspection and must block cutover. `compactionRetries` is
bounded per pressure trigger: the report may contain one recovered
`end(error)` attempt for each independent trigger, but a consecutive retry
burst above the configured limit still fails the gate. Set
`XDSH_LITELLM_MODEL` in the invoking shell to override the model read from the
validated env file; the script passes that choice explicitly to Docker and
never sources the credential file.

### Ten-hour local-LLM endurance campaign

`run-local-llm-soak.sh` starts a detached campaign that refuses durations below
10 hours and refuses any image not labelled with the frozen DSH
`0.2.2-rc.5` runtime. It uses exactly `qwen-3.8-27b-draft-mtp`, and it checks
both the loopback LiteLLM listener and an RTX 3090-resident `llama-server`
process before creating the container.

The campaign runs two bounded lanes: repeated session continuation and four
concurrent official read-tool calls. It periodically proves process-scoped
cancellation, rotates DSH sessions, enforces a total token budget, and stops
after three consecutive failed cycles. Durable files contain aggregate event
metadata only; prompts, answers, tool arguments/results, and credential values
are not persisted. The launcher shadows Telegram variables, publishes no port,
mounts no Docker socket or user workspace, and writes only below
`~/.xdsh/soak/<run-id>` plus the authorized Docker store.

```sh
deploy/docker/run-local-llm-soak.sh \
  xdsh-telegram:<candidate-tag> \
  local-llm-10h \
  10

docker inspect --format '{{json .State.Health}}' \
  xdsh-local-llm-soak-local-llm-10h
docker exec xdsh-local-llm-soak-local-llm-10h \
  python -m xdsh.ops.soak status --root /soak/run
```

The state is resumable with the identical command and run ID if a stopped
container is removed deliberately. To request a safe stop at the next cycle
boundary, run `python -m xdsh.ops.soak cancel --root /soak/run` inside the
container. Keep the stopped container and `summary.json` until the evidence is
recorded.

The current identical-call default is eight. Fingerprint counts survive
interleaved tools until an authoritative artifact event establishes durable
progress. Cordis also mounts the official 3/5/8 repeat reminder. Although the
official typed Bash tool is mounted, rc.2's SDK JSON-RPC result omits its
exit/sandbox metadata and reports nonzero/denied calls with `isError=false`;
XDSH deliberately does not reconstruct status from tool text.

Cold runtime construction plus the SDK's eager JSON-RPC initialization are
bounded by `XDSH_DSH_COLD_START_TIMEOUT_SECONDS` (default 90 seconds) and
recycle once by default (`XDSH_DSH_COLD_START_RETRIES=1`). Model
time-to-first-event is deliberately not part of that retry stage: the provider
stream-idle timeout and activity-aware run guard bound a genuinely stalled
model without replaying a healthy slow request. Model selection uses minimal
no-tools execution probes with `XDSH_MODEL_PROBE_TIMEOUT_SECONDS` (20 seconds)
and `XDSH_MODEL_HEALTH_TTL_SECONDS` (900 seconds). A transient 429/5xx is
unknown, not a false permanent disable; a confirmed unavailable route cannot
be chosen.

## Hermes-compatible model grouping

The running 3090 Hermes configuration defines a `volc-coding` provider at the
Volcengine ARK endpoint and lists its model IDs. XDSH keeps the required
Anthropic Messages/LiteLLM path: it does not copy that endpoint or its
credential into DSH. When the existing loopback LiteLLM catalog exposes those
model IDs, set the optional environment declaration below to preserve the
same provider grouping in Telegram:

```text
XDSH_MODEL_PROVIDER_ALIASES=volc-coding=ark-code-latest,doubao-seed-2.0-code,doubao-seed-2.0-pro,doubao-seed-2.0-lite,doubao-seed-2.0-mini,glm-5.2,kimi-k2.7-code,deepseek-v4-pro,deepseek-v4-flash,minimax-m3,minimax-m2.7,kimi-k2.6;local-llama=qwen-3.8-27b-draft-mtp
```

The declaration contains only public model IDs. XDSH intersects it with the
live `/model/info` response and still runs a minimal execution probe before a
route can be selected, so it cannot create a phantom model or bypass a failed
provider. If LiteLLM does not expose a model, adding its name here has no
effect. Direct Volcengine/OpenAI-compatible access remains deferred until the
separate provider phase and an independently approved credential.

All DSH launches also receive the runner-neutral direct-execution policy:
briefly plan against the goal and constraints, then take the shortest safe
path, batch independent work, avoid speculative detours/redundant retries, and
stop with a bounded partial report when blocked. The policy is appended after
operator instructions exactly once and never overrides the container, network,
credential, or run-guard boundaries.

Telegram document/photo/voice downloads use official `getFile`, are limited by
`XDSH_TELEGRAM_MAX_ATTACHMENT_BYTES` (default 10 MB, hard maximum 20 MB), and
are written mode 0600 below the active workspace. Known PE/ELF executable
payloads and concatenated gzip streams are rejected; archives are inspected in
memory and never extracted. The rc.2 stdio API has no
attachment upload method, so persistence does not claim native vision,
transcription, or extraction.

The `/review` workspace reviewer uses the same loopback-only Anthropic Messages
route with no tool schema. It builds a local, credential-redacted snapshot of
at most 24 text files and 100,000 characters, excludes state/build/vendor
directories, rejects paths outside the active workspace, and cannot mutate
files. `/init` is a separate approval boundary: it sends a preview first and
uses exclusive creation for `AGENTS.md`, so an existing file is never
overwritten.

Runner-neutral product controls persist below
`/state/telegram/product-control`. They contain bounded redacted conversation
history, usage totals, fallback/goal/plan state, local feedback, Skill toggles,
and pending initialization previews. Cold DSH generations receive history only
through the explicit user-authority resume-context field; XDSH never edits DSH
JSONL. `/export` creates its redacted Markdown payload in memory and uploads it
as a Telegram document without a temporary host file.

Successful product turns are additionally indexed below
`/state/telegram/knowledge` with chat/session-scoped SQLite FTS5. The index
stores only bounded credential-redacted text and has fixed per-session/per-chat
retention. USER preferences and task-relevant MEMORY facts remain in the
version-2 approval ledger under a shared fixed prompt budget. The content-free
metrics database records selected Skill names and terminal outcomes so
`/skills stats` can report observational, not causal, results.

Foreground queue, turn checkpoints, and terminal replies are transactionally
stored below `/state/telegram/delivery`. A task left running or a reply left in
`sending` becomes `unknown` after restart and is never blindly replayed;
Telegram must receive an explicit retry/resolve or resend/dismiss decision.
Only explicitly queued, never-started work and never-attempted reply chunks may
continue automatically. Session restore points live below
`/state/telegram/product-control-checkpoints` as mode-0600 immutable,
SHA-256-verified files. Branch/rollback never copies or edits DSH JSONL, and a
rollback advances the DSH generation after validating that a pre-rollback
safety checkpoint can be written.

Wave 4 durable background work is stored in
`/state/telegram/jobs/board.sqlite3` (mode 0600). `/background` creates an
owner/chat-scoped job before starting DSH; `/jobs` exposes the Kanban-style
state and explicit cancel/retry/resolve controls. Leases, heartbeats,
dependencies, bounded partial results, attempt generations, and manual-review
transitions are append-only/audited. An expired lease or a possibly
side-effecting crash is `unknown` and is never automatically replayed. Terminal
job results enter the existing delivery outbox with a unique deduplication key.

`/cron at`, `/cron every`, and `/cron cron` enqueue the same isolated jobs.
Schedules use `XDSH_TIMEZONE` (default `Asia/Shanghai`), reject intervals below
60 seconds, and coalesce missed interval occurrences once. The independent
scheduler loop is paced by `XDSH_JOB_POLL_SECONDS` (default 15 seconds), keeps
the health heartbeat fresh, and continues during Telegram long-poll errors.
`XDSH_MAX_BACKGROUND_JOBS` bounds concurrent background runs to 1–3 (default
3). `XDSH_GUARD_MAX_PARALLEL_SUBAGENTS` keeps the same maximum for foreground
subagent work; DSH-internal background delegation remains disabled.

`run-telegram.sh` refuses missing, symlinked, incorrectly owned, or non-0600
credential files and refuses to replace an existing container implicitly. It
reads only `XDSH_DSH_RUNTIME_COMMAND` from the validated env file (without
sourcing it), so an alpha.2 deployment can select
`/usr/local/bin/node /opt/xdsh/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js
--profile sdk`; if the key is absent, the image's rc.2 command is retained.

### Isolated alpha.2 Telegram canary

Use `xdsh-canary` for an alpha.2 bot instead of editing `run-telegram.sh`.
The controller requires a preview/candidate image, a separately named
`~/.xdsh/config/telegram-canary-<id>.env` (mode `0600`) with an independent Bot
token, and an explicit `--confirm-canary`. It also requires the image label
`com.xdsh.dsh-runtime-version` to match `--dsh-version` (default
`0.1.2-alpha.2`). It starts only a label-verified
`xdsh-telegram-canary-<id>` container with separate state/workspace/DSH roots,
`--pull=never`, no published ports, a read-only root, dropped capabilities,
and no automatic restart. It writes a content-free mode-0600 manifest below
`~/.xdsh/canary/<id>/` containing the image ID and lifecycle transitions.

```bash
xdsh-canary --root ~/.xdsh plan --image xdsh-telegram:dsh-alpha2-compat-20260831f \
  --env-file ~/.xdsh/config/telegram-canary-alpha2.env --run-id alpha2 \
  --dsh-version 0.1.2-alpha.2
xdsh-canary --root ~/.xdsh start --image xdsh-telegram:dsh-alpha2-compat-20260831f \
  --env-file ~/.xdsh/config/telegram-canary-alpha2.env --run-id alpha2 \
  --dsh-version 0.1.2-alpha.2 --confirm-canary
xdsh-canary --root ~/.xdsh status --run-id alpha2
xdsh-canary --root ~/.xdsh rollback --run-id alpha2 --confirm-canary
```

`rollback` refuses an absent or relabeled container and never touches the
production `xdsh-telegram` container. The controller never opens or sources
the env file; Docker receives it only at container start. A canary still needs
the bounded four-case smoke and native-compaction probe before any separately
authorized production decision.

For credential-free release checks, run `preflight-durable-jobs.py` inside an
isolated image. It exercises dependency gating, lease expiry, unknown and
manual-review recovery, explicit fresh-session retry, partial preservation,
Cron calculations/coalescing, outbox deduplication, and file modes. The
`smoke-durable-background.py` script additionally runs one real DSH turn through
the TelegramService `/background` path with an offline fake Bot API; it
overrides the token/allowlist and should report zero Telegram network calls.

For the Wave 5 security gate, run `preflight-external-security.py` in a
`--network none --read-only --cap-drop ALL --security-opt
no-new-privileges=true` container. It must report `ok: true` for SSRF/private
address rejection, MIME/archive-bomb limits, schema validation, resource
limits, and credential/loopback authorization before an image is deployed.
The same credential-free probe is part of `.github/workflows/ci.yml`; CI does
not contact Telegram, a real provider, or a 3090 host.

## Writable paths and confinement diagnosis

The application image is intentionally immutable. `/opt`, `/usr`, and the
rest of the image layer must reject new files with `EROFS`. Runtime writes
belong only in these locations:

- `/workspace`: per-session task files and bounded inbound attachments, backed
  by `~/.xdsh/workspaces`;
- `/state`: Telegram, session, DSH, approval-gated learning state, and the
  content-free mode-0600 run-metrics ledger, backed by
  `~/.xdsh/container-state`;
- `/tmp`: disposable container-local temporary files.

The host's Docker default AppArmor profile remains enforced. Seeing
`docker-default` in `docker inspect` or `/proc/self/attr/current` is not proof
of an AppArmor denial. Before changing confinement, require both a minimal
reproduction under the production launch flags and a matching kernel audit
record containing `apparmor="DENIED"`. Distinguish that from an immutable-root
`EROFS`, an ordinary ownership error, and a DSH `workspace-write` policy
rejection. Do not use `apparmor=unconfined` as a generic workaround.

The 2026-08-28 production-image probe passed Python PTY allocation, DSH's real
`node-pty` dependency, workspace file creation, atomic replacement, named
session creation, and per-session model persistence three consecutive times
under enforced `docker-default`, Seccomp mode 2, a read-only root, dropped
capabilities, and `no-new-privileges`. A complete `DshRunner` task also created
a workspace file through structured Bash tool events. The kernel journal had
no AppArmor denial; a negative control against `/opt` returned the expected
read-only-filesystem error.

DSH Bash children have an additional, intentional boundary. The official
`dsh-sandbox-local` package applies Cordis `workspace-write` confinement (Linux
Landlock in the reproduced container) to the shell and its descendants. The
outer DSH process allocates Bash's first PTY before that restriction is applied,
so normal tool calls work. Starting another `xdsh-smoke` from that Bash is a
nested runtime: its second PTY open and writes outside the DSH workspace, such
as `/state`, are denied by the inherited DSH sandbox. That denial is not a
Docker AppArmor failure and must not be fixed by weakening container security.

`xdsh-smoke` now checks PTY allocation before creating state or contacting the
model. A nested invocation therefore fails immediately with instructions to
run a top-level isolated container, avoiding repeated tool calls and token use.
