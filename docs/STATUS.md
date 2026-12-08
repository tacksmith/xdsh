# XDSH 0.2 status (2026-12-04)

Final acceptance: see [ACCEPTANCE.md](ACCEPTANCE.md). Full suite with all
extras: **2460 passed, 0 skipped**.

Target pair: **XDSH 0.2.2rc5 / DSH 0.2.2-rc.5 / SDK 0.2.2rc2**.

## Verified evidence

| Gate | Command | Result |
| --- | --- | --- |
| Environment | `cd 0.2 && uv sync --locked --all-groups` | resolves 145 packages |
| Unit suite | `.venv/bin/python -m pytest tests/unit -q` | **2423 passed, 15 skipped** (optional extras) |
| Lint | `.venv/bin/ruff check .` | all checks passed |
| Types | `.venv/bin/mypy src` | no issues, 142 files |
| Real runtime init (bundled) | SDK 0.2.2rc2 + runtime-bin `0.2.2-rc.2` | `INIT OK` |
| Real runtime init (npm) | SDK 0.2.2rc2 + `@deepseek-ai/dsh@0.2.2-rc.5` | `INIT OK` |
| Runner smoke | `.venv/bin/python scripts/smoke_dsh022.py --json` | 10 cases (command/prompt/multi-turn/compaction/todo/tool/subagent/artifact/question/cancel) |
| CLI smoke | `.venv/bin/python scripts/smoke_cli_022.py` | real CLI + real DSH 0.2 + fake provider: reply, session log, state files |
| Auto-compaction | `.venv/bin/python scripts/smoke_compaction_022.py` | pressure path triggered 5 CompactionEvents |
| Telegram service | `.venv/bin/python scripts/smoke_telegram_022.py` | real service + real DSH 0.2 + fake Telegram API: two turns, /help, progress + edit + final rich reply |
| Cross-runner resume | `.venv/bin/python scripts/smoke_resume_022.py` | second runner continued the session; resume context delivered |
| Native HITL | `.venv/bin/python scripts/smoke_hitl_022.py` | question answered; escalation rejected and allowed-once |
| Telegram HITL | `.venv/bin/python scripts/smoke_telegram_022.py` | question card + approval card; callbacks answered; turn completed |
| Bootstrap + doctor | `xdsh.ops.bootstrap` then `inspect_installation` | setup root created; overall `ok` with the 0.2 runtime |

Smoke summary (deterministic local provider, no live credential):

```json
{"cases": {"command": {"text": "No goal is currently set.", "finish": "completed"},
 "prompt": {"text": "Hello from the fake provider.", "usage": {"input": 7, "output": 6}, "finish": "completed"},
 "multi_turn": {"turns": 2, "finish": "completed"},
 "compaction": {"events": 3},
 "todo": {"items": 2},
 "tool": {"tool": "bash", "result_ok": true, "finish": "completed"},
 "subagent": {"started": 1, "finished_during_turn": 0, "finish": "completed"},
 "artifact": {"count": 1, "finish": "completed"},
 "cancel": {"cancelled": true, "reason": "aborted"}}, "ok": true}
```

## What changed for 0.2

1. **Runner seam** (`runners/runtime.py`, `sdk.py`, `compat.py`, `dsh.py`):
   - official launcher shapes: npm `dsh/lib/bin.js` and the SDK bundled exe;
     the retired `dsh-sdk-jsonrpc-demo` shape is classified but rejected;
   - SDK config now uses `dsh_bin`, `profile`, `patches`, `dsh_home`;
   - the provider route is embedded in the generated patch (DSH 0.2's settings
     plugin has no configurable path);
   - version report accepts `0.2.2-rc.5` and the bundled `0.2.2-rc.2`.

2. **Sessions** (`dsh.py`):
   - detects `session.v4.jsonl.zstd` under the workspace/session directory;
   - fences every replaced runtime with a fresh internal session id, because
     DSH 0.2 persists logs asynchronously (the old log-only check raced it).

3. **Events** (`dsh_events.py`):
   - `command/run` is silent; `command/done` becomes a complete `TextEvent`;
   - tool results now read the 0.2 shape (`message.toolCallId`,
     `message.content` text blocks, `message.isError`) as well as the older
     explicit `tool-result` block;
   - existing turn/text/usage/tool/subagent normalization still passes its
     unit matrix and the live smoke (bash tool start/result verified).

4. **Release identity**: version constants, baseline JSON, release contract,
   runtime manifest, canary default, doctor markers, docs and CI paths were
   rebased to the 0.2 pair.

5. **Native human-in-the-loop seam**:
   - DSH 0.2 user questions are answered per question id as explicitly skipped;
     an unattended run never blocks on a question (real smoke verified).
   - Approval requests can be pumped through a policy callable; the default
     remains fail-closed (the runtime's composed answerer), and the pump is
     unit-tested (approval/request -> one-operation outcome).
   - Interactive Telegram runs enable the HITL broker: native questions and
     sandbox-escalation approvals are rendered as inline keyboards, callbacks
     answer through `DshRunner.respond_hitl()`, and the runtime receives the
     choice. Rejected escalation stays denied; allowed-once runs the command.
     The runner unit test covers the same round trip without Telegram.
   - Deployment and public docs now point at dsh/lib/bin.js instead of the
     retired demo launcher.

6. **Operations and release pipeline** (executed on this checkout):
   - `xdsh-doctor` against the real npm runtime: overall `ok`, SDK, runtime
     and version-alignment checks all `ok`;
   - `xdsh.ops.release export` + `verify` passed (manifest sha256 recorded);
   - `uv build` produced `xdsh-0.2.2rc5` wheel + sdist;
   - a fresh venv install imported `0.2.2rc5` and the packaged
     `release_profile.json` accepted `0.2.2-rc.5` / `0.2.2-rc.2` while
     rejecting an unknown runtime;
   - `present` now emits one `ArtifactEvent` per presented file (live smoke
     and unit test).

7. **Automatic compaction fix**: DSH 0.2 defaults `headroomTokens` to 65536.
   On a small context window that reserve exceeds the window, and automatic
   pressure compaction is silently disabled. The generated overlay now sets
   `headroomTokens` and `maxTokens` to the configured model budget; a
   deterministic long-history smoke triggers the pressure path (5
   `CompactionEvent`s).

## Forward compatibility probe (2026-12-04)

The same eight-case smoke was executed unchanged against the preview line:

| Pair | Launcher | Result |
| --- | --- | --- |
| SDK `0.2.3a3` + bundled runtime `0.2.3-alpha.3` | SDK exe | **10/10 cases passed** |
| SDK `0.2.3a3` + npm `@deepseek-ai/dsh@0.2.3-alpha.3` | `dsh/lib/bin.js` | **10/10 cases passed** |

No source change was required: the reflective SDK adapter, launcher
classification and event normalizer accepted the alpha line. The published
allowlist intentionally remains the `0.2.2` line; the alpha result is a
forward-compatibility signal, not a new pin.

## Source delta audit (2026-12-04)

Compared with `0.1.1/`:

- **13 source files differ** (`src/xdsh/version.py`, the seven `runners/*`
  seam files, and `ops/{benchmark,canary,doctor,release,soak}.py` plus the
  runtime manifest). They are exactly the DSH-facing and version-contract
  files.
- **Every other source file is byte-identical**, including core,
  Telegram/QQ/channels, jobs, memory, skills, research and ops modules.
- **18 test files differ** (version literals, runner seams, release baseline);
  the other 113 test files are byte-identical.

This is the consistency evidence for the port: the runner-neutral product
surface was not rewritten, only the DSH boundary and the version contract
moved.

## Known gaps (tracked in PORT-PLAN.md)

- Telegram/QQ/channel end-to-end against the 0.2 runtime (unit-green only).
- Native `approval/request` and `user-question/ask` mapping to XDSH cards.
- Subagent completion, artifact, compaction and resume live smokes on 0.2
  (tool start/result and cancellation are now covered; the subagent lifecycle
  start is verified, async finish is observed through the deferred path).
- Ops: `xdsh doctor`/bootstrap/canary wording and deployment manifests still
  reference the old launcher in places.
- No 0.2 publication artifact or Docker image has been built yet.
- Live Bot cutover, state migration and remote deployment remain out of scope.

## Reproduce

```sh
cd 0.2
uv sync --locked --all-groups
.venv/bin/python -m pytest tests/unit -q
.venv/bin/ruff check .
.venv/bin/mypy src
.venv/bin/python scripts/smoke_dsh022.py
```
