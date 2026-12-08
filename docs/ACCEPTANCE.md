# XDSH 0.2 acceptance report

Date: 2026-12-04
Pair: **XDSH `0.2.2rc5` / DSH `0.2.2-rc.5` / SDK `0.2.2rc2`**
Tree: `0.2/` (isolated; `0.1.1/` and `xdsh-mac/` untouched)

## Verdict

The XDSH 0.2 tree reproduces the 0.1.1 product surface with the DSH boundary
ported to the 0.2 line. All hermetic gates and live isolated smokes pass; the
remaining unverified items are environment-limited (live Bot tokens, QQ/channel
credentials, Docker daemon) and are listed explicitly below.

## Executed evidence

| Gate | Command | Result |
| --- | --- | --- |
| Full suite (all extras) | `.venv/bin/python -m pytest tests/unit -q` | **2460 passed, 0 skipped** |
| Lint | `.venv/bin/ruff check .` | passed |
| Types | `.venv/bin/mypy src` | 142 files, no issues |
| Runner smoke | `scripts/smoke_dsh022.py` | 10/10 cases |
| HITL smoke | `scripts/smoke_hitl_022.py` | question + approval reject/allow |
| Telegram service | `scripts/smoke_telegram_022.py` | 2 turns + /help + question card + approval card |
| Compaction | `scripts/smoke_compaction_022.py` | 5 CompactionEvents |
| Cross-runner resume | `scripts/smoke_resume_022.py` | context delivered |
| CLI one-shot | `scripts/smoke_cli_022.py` | reply + session log + state |
| Doctor | real 0.2 runtime | overall `ok` |
| Release | export + verify + build + install | 276 files, wheel/sdist, fresh install |
| Forward compat | SDK `0.2.3a3` + bundled/npm `0.2.3-alpha.3` | 10/10 runner + HITL |

## Source delta audit

- 13 `src/` files differ from `0.1.1`: version contract, the seven runner
  seam files, ops doctor/canary/release/benchmark/soak, runtime manifest.
- Every other source file is byte-identical.
- 18 test files differ (version literals/seams); 113 are byte-identical.

## Verification boundary (explicit limits)

These are environmental, not code gaps:

1. **Live Telegram/QQ/channel round trips** — no production Bot tokens or QQ
   credentials were used. The real Telegram service is exercised with the
   repository's fake API and the real DSH runtime; QQ/channel transports are
   unit-tested only. A live cutover is a separate authorized operation.
2. **Deferred subagent completion and DSH jobs** — the observer is unit-tested;
   asynchronous completion after a parent turn is not observed in the smoke
   because it requires a deferred-result context owned by the jobs layer.
3. **Docker/canary images** — the Docker daemon is not running; no image was
   built and no canary container was started.
4. **Live model provider** — all turns use a deterministic local provider; no
   production model credential or quota was consumed.

## Reproduce

```sh
cd 0.2
uv sync --locked --all-extras --all-groups
.venv/bin/python -m pytest tests/unit -q
.venv/bin/ruff check .
.venv/bin/mypy src
.venv/bin/python scripts/smoke_dsh022.py
.venv/bin/python scripts/smoke_hitl_022.py
.venv/bin/python scripts/smoke_telegram_022.py
.venv/bin/python scripts/smoke_compaction_022.py
.venv/bin/python scripts/smoke_resume_022.py
.venv/bin/python scripts/smoke_cli_022.py
```

## Safety statement

No existing XDSH service, Bot token, live workspace or remote host was read,
restarted or deployed. All state used by the gates lives in temporary
directories or `0.2/.venv`.
