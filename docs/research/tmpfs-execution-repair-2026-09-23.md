# 1080 Bot subprocess EROFS repair — 2026-09-23

## Confirmed cause

The cutover helper forced a read-only container root but only copied an
already-existing `HostConfig.Tmpfs`. The previous writable-root deployment had
no tmpfs. The 2026-09-22 replacements therefore inherited no writable `/tmp`.
The official DSH subprocess runtime failed at `mkdtemp`, before Bash, Python
or ripgrep could start. Native file read/write did not use this path.

Docker metadata corroborated the transition: the retained 2026-09-20 container
had a writable root and no tmpfs; the affected 2026-09-22 containers had a
read-only root and no tmpfs. An unconfined `docker exec` Node probe also returned
`EROFS`, so neither an absent approval service nor the DSH workspace policy was
the cause. No `danger-full-access`, AppArmor disablement or privilege increase
was needed.

The earlier final-build acceptance checked package hashes, events and heartbeat,
not subprocess readiness. Its claim of completed acceptance was too broad for
this failure mode. A healthy heartbeat alone does not establish usable tools.

## Single-variable reproduction

`deploy/docker/verify-execution-environment.cjs` composes the pinned official
RC2 file, sandbox, Bash and subprocess services, plus the actual `runRipgrep`
path. It makes no model or Telegram request and creates only a unique synthetic
workspace that it cleans up. It is not a custom DSH plugin.

The same r5 image was run with no network, a read-only root, non-root UID,
dropped capabilities, no-new-privileges and an isolated temporary workspace:

| Only changed variable | Actual result |
| --- | --- |
| No writable `/tmp` | Native file read/write succeeds; sandboxed Bash fails with `EROFS` |
| Add bounded writable `/tmp` tmpfs | Native files, sandboxed Bash/Python, glob and grep all pass |

The passing run reports `sandbox_enforcement=full`; a file-tool write and a
Python subprocess write outside the unique workspace remain denied. This
checks the user-reported execution path, not merely a generic host shell.

## Repair and rollout

`switch-test-bot-image.py` now supplies
`rw,noexec,nosuid,nodev,size=512m,mode=1777` for `/tmp` when absent, preserves an
existing valid tmpfs, and rejects explicit `/tmp` bind mounts or read-only
tmpfs instead of silently changing them. Its post-start rollback-protected
gate now requires a real temporary-directory creation and Bash subprocess,
in addition to a fresh heartbeat.

The idle-only repair reused image
`xdsh-test:0.1.1-rc.2-sequence-gate-20260922-r5`; no package or model changed.
The previous container remains stopped as
`xdsh-tg-rc2-test-before-tmpfs-repair-20260923`. Persistent state, workspaces,
credentials and sessions were retained. Remote staging writes were confined
to `~/.xdsh/tmpfs-repair-20260923` and Docker container storage.

Post-cutover verification on `xdsh-tg-rc2-test` passed all five actual-tool
checks above, with full confinement. Docker reports root read-only, non-root
UID/GID, `no-new-privileges:true`, bounded `/tmp` tmpfs and zero restarts.
The follow-up heartbeat age was 4.4 seconds.

## Regression evidence

- Initial cutover regressions: **5 failed, 6 passed**, before the fix.
- Final cutover tests: **12 passed**, including automatic rollback after
  heartbeat succeeds but subprocess readiness fails.
- Full suite before the separate official-first policy change:
  **1593 passed, 8 existing LiteLLM teardown warnings**, 48.19 seconds.
- Ruff passes; mypy passes 224 files including the cutover helper.

Re-run the narrow local gate:

```sh
.venv/bin/python -m pytest -q tests/unit/test_bot_cutover.py
```

For an authorized deployment, pipe the verification script into a disposable
network-disabled container with the flags above before cutover; run it after
cutover with `XDSH_EXEC_PROBE_ROOT=/state`, never a live user workspace. The
probe uses only synthetic files under a unique temporary directory. General
model quality, approvals and unrelated tools are outside this result.
