# XDSH 0.2 Port Plan — bind to DSH 0.2.2-rc.5

Status: **execution complete (2026-12-04)** — see
[`ACCEPTANCE.md`](ACCEPTANCE.md) for the executed evidence and the explicit
environmental limits. This document remains the controlling plan and records
how the port was decomposed and reviewed.

## 0. Decision summary

| Item | Decision |
| --- | --- |
| Target DSH | `0.2.2-rc.5` (npm `latest`, 2026-11-18) |
| Preview DSH | `0.2.3-alpha.3` (forward-compatibility probe only, never pinned) |
| Python SDK | `deepseek-harness-sdk==0.2.2rc2` (bundles runtime-bin `0.2.2rc2`) |
| XDSH version | `0.2.2rc5` / display `0.2.2-rc.5` (aligned-pair convention) |
| Runtime launch | official npm `dsh/lib/bin.js` + `--profile sdk` + generated patch |
| Fallback runtime | SDK bundled exe `0.2.2-rc.2` for environments without Node |
| Strategy | fork the runner-neutral 0.1.1 tree, replace the DSH seam, re-verify every parity row |
| Non-goal | live Bot cutover, state migration, remote deployment (separate authorization) |

Rationale for the aligned pair: the 0.1.1 release contract ties XDSH and DSH
versions (`versions_align`), the release/canary/doctor machinery keys off that
contract, and a distinct XDSH product version would add a second axis without
buying anything for this port. The version can be re-based to a product line
later, once the 0.2 tree is stable.

## 1. Recon evidence (2026-12-03)

Verified locally, no live Bot/model state touched:

1. `@deepseek-ai/dsh@0.2.2-rc.5` installs (682 packages) and reports
   `0.2.2-rc.5` via `lib/bin.js --version`.
2. `deepseek-harness-sdk==0.2.2rc2` installs with
   `deepseek-harness-runtime-bin==0.2.2rc2`; the bundled executable reports
   `0.2.2-rc.2`.
3. SDK `initialize` succeeds against **both** launch paths with an isolated
   `DSH_HOME` and workspace:
   - bundled exe: `INIT OK`
   - npm `0.2.2-rc.5` launcher: `INIT OK`
4. A real `run()` call produced 15 root events
   (`agent/inbox/spliced`, `turn/start`, `step/start`, `system/message`,
   `user/message`, `request/header`, `request/context`, `session/title`, ...)
   and a `turn/end` finish reason. The model call itself failed without
   credentials, which is expected and confirms we must supply the XDSH
   loopback gateway (or a fake provider) for turn-level acceptance.
5. DSH 0.2.2 ships `session-format-v0-to-v4` migrations, approval and
   user-question request methods, native command routing, and 339 packages.
6. SDK 0.2.2 API drift vs 0.1.1rc1:
   - config: `dsh_bin`, `profile`, `patches`, `dsh_home`, `approval_requests`,
     `on_user_question` (no more `launch_args_override` / `runtime_bin`);
   - `run()` returns `RunResult(events, notifications)` and accepts
     `session_id=None`; commands return `CommandExecution`;
   - subscription is a context manager with `next()`, not `drain()`;
   - `resume_session()` is a first-class SDK method.

## 2. Architecture invariants

These do not change from 0.1.1:

- DSH stays behind `DshRunner` / the SDK adapter; core, Telegram, QQ, channels,
  jobs, memory, skills and ops stay runner-neutral.
- XDSH is the only user-facing brand; no custom DSH plugins.
- State isolation: `DSH_HOME` under `~/.xdsh/dsh-home` (or per-test tmp),
  workspaces and session roots are XDSH-owned; never touch `~/.xclaude` or the
  live `xdsh-mac` state.
- `AgentRunner` is the only seam transports may call.
- Every version tree is self-contained; root deployment/release dirs are not
  development sources.

New in 0.2:

- The official SDK's native **approval requests** and **user questions** become
  first-class events; they must map onto XDSH's existing approval cards and
  question UI, never bypass the XDSH guard.
- Native **command routing** (`/compact`, `/goal`, ...) must be recognised so
  XDSH does not double-forward commands or misread command completions.
- **Session format v4** must be read/written through the official persistence;
  XDSH's outer snapshots stay provenance wrappers, not a second format.

## 3. Compatibility matrix (seam → 0.1.1 → 0.2.2 → action)

| Seam | 0.1.1 | 0.2.2-rc.5 | Action |
| --- | --- | --- | --- |
| Launcher | `packaged-bin.js` (demo) or `dsh/lib/bin.js --profile sdk` | `dsh/lib/bin.js --profile sdk`; bundled exe | drop legacy branch; classify only 0.2 shape |
| SDK config | `launch_args_override`, `runtime_cwd`, `cordis` | `dsh_bin`, `profile`, `patches`, `dsh_home` | rewrite adapter |
| SDK run result | `session_id/final_response/events` | +`notifications`, `CommandExecution` | normalize both |
| Subscriptions | `client.subscribe_session_notifications().drain()` | context manager `.next()` | feature-detect, prefer new |
| Session files | `session.jsonl` / `.zstd` | v4 format; verify path | read via official API first |
| Events | rc.2 set | 0.2 set (turn/step/request/approval/agent/status) | rebuild normalizer + golden fixtures |
| Commands | forwarded textual commands | native routing + `CommandExecution` | route, do not double-execute |
| Approvals | XDSH gate only | native `approval/request` | map to XDSH cards, default deny |
| User questions | XDSH `/ask`-style flow | native `user-question/ask` | map to Telegram question UI |
| Compaction | basic + pruner + token-meter | same names + image offload | re-validate overlay config |
| Doctor | runtime `--version` markers | `dsh_bin` + package metadata | update probe |
| Release | alignment contract | same | update constants/allowlist |

## 4. Work breakdown (L0 → L1 → L2)

L0 phases: **P0 recon → P1 scaffold → P2 runner seam → P3 session/events →
P4 orchestration → P5 transports/UX → P6 features → P7 ops/release → P8 acceptance.**

L1 workstreams:

- **W1 Version & packaging** — version identity, pyproject, lock, CI.
- **W2 SDK/runtime adapter** — `runners/sdk.py`, `runtime.py`, `compat.py`.
- **W3 Event normalization** — `runners/dsh_events.py`, golden fixtures.
- **W4 Session & resume** — `core/sessions.py`, outer snapshots, `dsh.py` paths.
- **W5 Context & compaction** — `core/context.py`, `product_control.py`.
- **W6 Orchestration** — queue, jobs, guard, deferred results, cancellation.
- **W7 Telegram** — service, commands, render, approvals/questions, media.
- **W8 QQ & channels** — `ops/qq.py`, `channels/*`.
- **W9 Features** — skills, memory/learning, research, speech, benchmark.
- **W10 Ops** — doctor, bootstrap, canary, release, gateway, health.
- **W11 Verification harness** — fake provider, golden events, smoke matrix.
- **W12 Docs & deployment** — README, deployment, release notes.

## 5. Verification strategy

| Tier | What | Pass rule |
| --- | --- | --- |
| V0 | `ruff`, strict `mypy` | zero errors |
| V1 | copied + adapted unit suite | 100% pass, no silent skips |
| V2 | hermetic fake JSON-RPC runtime | protocol contract tests pass |
| V3 | real DSH 0.2.2-rc.5, isolated home/workspace | init, turn, tool, cancel, resume |
| V4 | fake provider + Telegram fake transport | end-to-end session and commands |
| V5 | export/verify/wheel/sdist/install | 276-file-equivalent bundle installs |

Turn-level V3/V4 requires a deterministic model route. Use the XDSH loopback
gateway with a fake upstream (existing `model_gateway` test fixtures) or a local
stub; never use live provider credentials in automated acceptance.

## 6. Risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| SDK API drift within 0.2.x | runner breaks | pin `0.2.2rc2`; adapter feature-detects; CI pins lock |
| Event shape drift | wrong answers/usage/guard | golden fixtures from real runs; tolerant normalizer; strict invariants in smoke |
| Session format v4 | resume/cold-start fails | use official persistence; migration tests; no hand parsing |
| Native approvals/questions | duplicated or lost HITL | single owner (XDSH gate), default deny, idempotent cards |
| npm vs bundled runtime | two behaviors | V3 runs against both; pin npm as primary |
| Test path assumptions | false failures | copy tests, fix root discovery once |
| Scope explosion | never finishes | parity matrix gating; phases independently shippable |

## 7. Task list

Legend: `[ ]` pending, `[~]` in progress, `[x]` done. Acceptance is mandatory.

### P0 — Recon (done)
- [x] P0-T1 install DSH 0.2.2-rc.5 and SDK 0.2.2rc2 in isolated dirs.
- [x] P0-T2 prove init on bundled and npm launchers.
- [x] P0-T3 observe event stream and API drift.

### P1 — Scaffold
- [ ] P1-T1 copy `src/tests/scripts/docs/examples/deploy` into `0.2/`.
- [ ] P1-T2 build the full parity matrix from `0.1.1/docs/xclaude-feature-parity.md`
      into `0.2/docs/PARITY-MATRIX.md` (every row has owner + test).
- [ ] P1-T3 rewrite `pyproject.toml` (version, SDK, deps) and lock.
- [ ] P1-T4 run the copied suite; triage failures into runner vs neutral.
      Acceptance: neutral failures zero.

### P2 — Runner seam
- [ ] P2-T1 `version.py`: pair `0.2.2rc5`/`0.2.2-rc.5`, SDK `0.2.2rc2`.
- [ ] P2-T2 `runtime.py`: classify 0.2 launcher, profile/patches, remove legacy demo.
- [ ] P2-T3 `sdk.py`: config (`dsh_bin`, `profile`, `patches`), run result,
      subscription, command results.
- [ ] P2-T4 `compat.py`: new surface inspection; keep forward tolerance.
- [ ] P2-T5 `dsh.py`: harness factory, runtime package metadata, session paths.
      Acceptance: V3 init + one real turn + one native command through `DshRunner`.

### P3 — Events, sessions, context
- [ ] P3-T1 event normalizer for 0.2 types; golden fixtures.
- [ ] P3-T2 usage/tool/artifact/finish/guard invariants.
- [ ] P3-T3 session persistence and cold resume on v4.
- [ ] P3-T4 compaction overlay + token meter re-validation.
      Acceptance: V1 event tests + V3 multi-turn/resume.

### P4 — Orchestration
- [ ] P4-T1 queue/admission/priority unchanged, new finish events.
- [ ] P4-T2 jobs, cancellation, deferred results, run guard.
- [ ] P4-T3 steering semantics documented against 0.2 prompt splice.
      Acceptance: V1 + V4 interrupt/cancel/follow-up.

### P5 — Transports and UX
- [ ] P5-T1 Telegram service + commands inventory.
- [ ] P5-T2 approvals and user questions end-to-end.
- [ ] P5-T3 rendering, media, progress, redaction.
- [ ] P5-T4 QQ and channel transports.
      Acceptance: V4 fake-transport round trips.

### P6 — Features
- [ ] P6-T1 skills, memory, learning, skill evolution.
- [ ] P6-T2 research/acceptance/evidence flows.
- [ ] P6-T3 speech/media/benchmark.
      Acceptance: feature-row tests green.

### P7 — Ops and release
- [ ] P7-T1 doctor, bootstrap, readiness, canary.
- [ ] P7-T2 model gateway and providers.
- [ ] P7-T3 release exporter, contract, archive verification.
- [ ] P7-T4 deployment docs and Docker.
      Acceptance: V5 bundle + install.

### P8 — Acceptance
- [ ] P8-T1 parity matrix all rows green or explicitly waived.
- [ ] P8-T2 full smoke matrix on both launch paths.
- [ ] P8-T3 independent review of the port.
- [ ] P8-T4 release candidate + rollback notes.

## 8. Execution protocol

- Work only inside `0.2/`; never modify `0.1.1/` or `xdsh-mac/`.
- One task at a time; record the acceptance evidence in the task table.
- Every runner change lands with a test that fails before and passes after.
- Keep `DSH_HOME`, workspaces and sessions under `0.2/tmp/` or `/tmp/xdsh02-*`.
- No live Bot, model credential, remote host or service restart in this port.

## 9. Self-review (logic / technical / consistency)

**Logic.** Dependency order is P1→P2→P3→P4; transports and features depend on the
runner only via `AgentRunner`, so P5/P6 can proceed in parallel after P2. No
phase assumes a later phase's output. The parity matrix (P1-T2) is the gate for
P8, not a late artifact.

**Technical.** The riskiest assumption — that the official SDK can drive the
new runtime — is proven by the two successful `initialize` calls and one
`run()` event stream. The remaining unknowns are narrowed to event/session
shapes, which are covered by golden fixtures and the official persistence API.
Pinning `0.2.2rc2` + `0.2.2-rc.5` keeps two independent version axes under
test instead of trusting a single bundled default.

**Consistency.** Version pairing, isolated state, runner-neutral core, and
"no custom plugins" all survive the port. The 0.1.1 tree stays frozen and
publishable; the 0.2 tree reuses its tests as the parity oracle. The only
intentional divergence is the DSH seam and the version contract.

**Open questions (resolve in P2/P3):**
1. Exact `session.jsonl` path/format under v4 and whether `resume_session`
   covers XDSH's cold-start hydration.
2. Whether 0.2 native approvals can be fully delegated to the XDSH gate
   without duplicating UI.
3. Whether `--patch` accepts the existing generated overlay unchanged.
4. Whether npm rc.5 and bundled rc.2 differ in any observable event shape.

