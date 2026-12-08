# XDSH 0.2 parity matrix

Legend: **green** = ported and verified by an executed gate; **amber** = ported
and unit-green, live 0.2 behavior not yet exercised; **red** = not yet ported.
Evidence lives in `tests/unit` unless a command is shown.

| # | Domain | Capability | Status | Evidence / next gate |
| --- | --- | --- | --- | --- |
| 1 | Identity | XDSH/DSH/SDK aligned pair | green | `test_version.py`, `test_dsh_runtime_compat.py` |
| 2 | Runtime | npm launcher classification | green | `test_dsh_runtime_compat.py` |
| 3 | Runtime | bundled SDK runtime | green | init probe + `test_dsh_runtime_compat.py` |
| 4 | Runtime | generated profile overlay | green | patch inspection + real init |
| 5 | SDK | initialize/run/close | green | real init + smoke |
| 6 | SDK | notification subscription | green | `test_dsh_deferred.py`, runner tests |
| 7 | Sessions | v4 log detection | green | `test_dsh_runner.py` |
| 8 | Sessions | cold generation fencing | green | `test_dsh_runner.py` + smoke |
| 9 | Sessions | cross-runner resume | green | `scripts/smoke_resume_022.py` (context delivered) |
| 10 | Events | text/usage/turn finish | green | real smoke |
| 11 | Events | native command completion | green | `test_dsh_events.py` + smoke |
| 11b | Events | todo events | green | real todo_write smoke (2 items) |
| 12 | Events | tool start/result | green | `test_dsh_events.py` + real bash smoke |
| 12b | Events | artifact events | green | `test_dsh_events.py` + real `present` smoke |
| 13 | Events | subagent started | green | real subagent smoke (started=1) |
| 13b | Events | subagent async finish + deferred | amber | unit-tested; needs jobs-layer deferred context |
| 14 | Context | compaction events (manual /compact) | green | real smoke: 3 CompactionEvents |
| 14b | Context | automatic pressure compaction | green | `smoke_compaction_022.py` (5 events) |
| 15 | Control | cancellation | green | real cancel smoke (cancelled=true) |
| 16 | Control | queue/admission/priority | green | `test_queue*.py` |
| 17 | Control | jobs/deferred results | amber | unit-tested; no live deferred job exercised |
| 18 | Guard | rate limit/guard/retry | green | `test_rate_limit.py`, `test_run_guard.py` |
| 19 | Telegram | text turn via real service + real DSH | green | `scripts/smoke_telegram_022.py` |
| 19b | Telegram | commands/media | amber | /help verified live; media unit-only |
| 20 | HITL | native approval requests | green | bash escalation: reject denied, allow-once ran |
| 21 | HITL | native user questions | green | per-question skip, real smoke without hang |
| 21b | Telegram | question UI card | green | real Telegram card + callback + respond_hitl |
| 21c | Telegram | approval UI card | green | real approval card + callback + allow-once |
| 22 | QQ | transport | amber | unit-tested; no QQ credentials |
| 23 | Channels | Discord/Feishu/WeChat/... | amber | unit-tested; no channel credentials |
| 24 | Memory | profiles/memory/learning | green | `test_memory*.py`, `test_learning*.py` |
| 25 | Skills | builtin/project skills | green | `test_skills*.py`, `test_skill_*.py` |
| 26 | Research | evidence/acceptance flows | green | `test_research_*.py` |
| 27 | Models | gateway/providers/routes | green | `test_provider*.py`, `test_model_*.py` |
| 28 | Ops | doctor | green | real 0.2 probe: overall ok, alignment ok |
| 29 | Ops | bootstrap/setup | green | real bootstrap root + doctor overall ok |
| 30 | Ops | canary | amber | Docker daemon unavailable |
| 31 | Release | export/contract/profile | green | `test_rc2_baseline.py`, `test_public_install.py` |
| 32 | Release | archive build/install | green | export+verify+wheel/sdist+fresh install |
| 33 | Docs | public docs consistency | green | `test_readme_contract.py` |
| 33b | Product | one-shot CLI over real DSH 0.2 | green | `scripts/smoke_cli_022.py` (reply + session + state) |
| 34 | CI | version-tree workflow | green | `.github/workflows/ci.yml` (root) |
| 35 | Forward | DSH 0.2.3-alpha.3 preview | green | SDK 0.2.3a3 + bundled/npm alpha3: 8/8 smoke |

## Promotion rule

A row moves to green only after its named gate is executed on this checkout.
A row may move to amber when the ported code passes its unit tests but no live
DSH 0.2 run has exercised it yet.

## Verdict (2026-12-04)

All rows that can be verified without production channels and Docker are green;
the remaining amber rows are environment-limited and carry their reason. The
executed evidence is in [`ACCEPTANCE.md`](ACCEPTANCE.md).
