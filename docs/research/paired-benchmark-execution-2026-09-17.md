# Paired XDSH / Hermes evaluation execution ledger

## User-client authorization update

User explicitly approved a Telegram user-client account for sending to dedicated
test Bots. Permission is granted; actual login is still pending. Local named
API ID/hash environment references are absent and Telethon is not installed.
No unrelated account sessions were searched or reused. No phone/code/API hash
has been collected in chat, no remote writes or Telegram requests performed.

`scripts/benchmark_telegram_auth.py` implements bounded login/status, no sign-up,
no outbound messages, no dialog history, no Bot account, no credential echo.
It disables entity persistence, rejects shared/symlinked state files, and creates
session state with private permissions. Both environment variables are required:
XDSH_BENCH_TELEGRAM_API_ID and XDSH_BENCH_TELEGRAM_API_HASH. User enters them in
their own terminal environment, never in source/argv/chat. Obtain from
[Telegram API development tools](https://core.telegram.org/api/obtaining_api_id).

Install evaluator-only dependency into a dedicated virtual environment using
`python -m pip install -r scripts/requirements-benchmark.txt`. This is separate
from production dependency pins. Then run in your own terminal from repo root:

```sh
python scripts/benchmark_telegram_auth.py login --state-dir artifacts/benchmark-private/auth
python scripts/benchmark_telegram_auth.py status --state-dir artifacts/benchmark-private/auth
```

Phone, code and 2FA password use hidden prompts. No session string is printed.
Session files authorize account access: protect them and revoke the session
from Telegram Settings / Devices when finished. Do not commit or share them.
Do not run concurrent clients against the same session file. A required proxy
is not configured automatically; proxy support remains pending if direct access
is unavailable. References: [Telethon login](https://docs.telethon.dev/en/stable/basic/signing-in.html),
[session sensitivity](https://docs.telethon.dev/en/stable/concepts/sessions.html).

Validation:16 auth/planner tests passed; Ruff passed. These are offline tests,
not real Telegram login or end-to-end benchmark acceptance. Sender/collector,
terminal correlation, isolated Bots, graders and budget gates remain pending.

## Scope and status

Approved: script development, read-only Ubuntu1080 checks and user-client
authorization. No paid batches, actual Telegram account login, live prompts,
service restart, or deployment performed.
Current live XDSH image is optimization-v10-20260917; Hermes container image tag
is 0.21.3. Tags are inventory, not proof of effective runtime/model identity.

1. DONE: offline deterministic paired schedule and result aggregation, ten tests.
2. DONE: ten original synthetic pilot prompts (not official benchmark tasks).
3. NEXT: isolated adapter contracts, independent graders, Telegram user transport.
4. BLOCKED before live: authorized user-client session, dedicated test Bot identities,
   effective provider/model attestation, user-approved run/token budget and deadline.
5. LATER: 60-run pilot, assess costs/timing, freeze separate held-out formal set.

This pilot is primarily single-turn calibration. It does not cover multi-turn,
memory, long context, binary artifact delivery, or the 20 interactive UX scenarios.
Those require additional fixtures and adapters before claiming full coverage.

## Reproducible offline command

```sh
.venv/bin/python scripts/paired_benchmark.py plan docs/research/paired-pilot-cases-2026-09-17.json --repeats 3 --seed 8274
.venv/bin/python -m pytest -q tests/unit/test_paired_benchmark.py
```

The planner prints a 60-run metadata-only schedule with a case-content hash.
An operator can save it in an isolated evaluator output directory. The score
subcommand takes schedule JSON and a JSON array of structured records. It does
not call models, log into Telegram, infer terminal status from prose, or grade
correctness. It is not yet an unattended end-to-end execution command.

## Adapter record contract (implementation pending)

Each record supplies id, status (completed/failed/timeout/unknown),
elapsed_seconds, optional first_useful_seconds and optional input/output_tokens.
correct is true/false/null from an independent grader, never the tested agent.
Missing usage remains unknown, not zero. Missing runs remain not_run in the
denominator. Speed ratios use only both-correct pairs and exclude zero duration.
Progress and final answer are distinct message roles. Preserve Telegram message
IDs, edit histories, final delivery evidence and run correlation in a private
evaluator ledger. Raw transcripts are NOT part of the aggregate report.

Before live execution, pin code/image digests, effective model identity and
reasoning parameters, task tools, time/token limits, memory reset state and
workspace fixture hashes. Do not overwrite native system prompts to pretend
contexts are identical. Record cold/warm runs and API 429s separately.

Unknown send/delivery cannot automatically be retried: stop the affected lane
and reconcile first. An elapsed quiet period is NOT sufficient evidence that a
task finished. Test cutoff must cancel only its correlated test task and verify
quiescence before a new task. No reuse of daily user workspaces or bot tokens.

## Grader plan

p01 strict JSON/schema/value assertions, p02 structural/count checks plus human
review, p03 independent evidence rubric, p04/p05 source checks and blind review,
p06 evaluator-owned CSV parser, p07 evaluator-owned independent tests executed
in a disposable sandbox (not simply trusting generated tests), p08 exact file
assertions, p09/p10 action-trace checks plus clarification rubric. Answer keys
and evaluator code must never be mounted in either agent workspace.

Timing and correctness require separate adapter acceptance tests. No performance
claim is supported by the current offline unit tests.
