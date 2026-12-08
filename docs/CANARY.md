# XDSH 0.2 local canary

Status: **running** (started 2026-12-08 11:27 local)

- Bot: `@Xdsh_mac_2rc_bot`
- XDSH tree: `/Users/hwl985/opencode_projects/xdsh/0.2`
- Pair: XDSH `0.2.2rc5` / DSH `0.2.2-rc.5` / SDK `0.2.2rc2`
- Root: `~/.xdsh-02` (outside the repository)
- Env: `~/.xdsh-02/config/telegram.env` (mode 0600, never committed)
- State: `~/.xdsh-02/telegram/state` (separate DSH home and sessions)
- Workspaces: `~/.xdsh-02/telegram/workspaces`
- Logs: `~/.xdsh-02/logs/telegram.log`
- PID file: `~/.xdsh-02/logs/telegram.pid`
- Model gateway: `http://127.0.0.1:4002` (own registry, separate from the
  production 4001 gateway)
- Gateway logs/PID: `~/.xdsh-02/logs/gateway.log`, `gateway.pid`
- Providers root: `~/.xdsh-02/config/providers` (OpenCode Go routes)

The canary reuses the existing loopback LiteLLM gateway and its credential,
reads no production Telegram token, and shares no session/queue/history with
`xdsh-mac`.

## OpenCode Go (Zen Go) provider

- Endpoint: `https://opencode.ai/inference/go/anthropic` (Anthropic Messages)
- Credential env: `OPENCODE_GO_API_KEY` (stored only in
  `providers/provider-secrets.env`, mode 0600)
- Imported: **30 chat models** (decision and embedding models are not chat
  routes). Each route sends a stable `x-opencode-session` and the
  `xdsh/0.2.2` user agent, as the Go plan requires.
- Per-model settings: context/output limits and the official reasoning effort
  tiers; `/reasoning` only offers the tiers declared for the selected model
  (plus `off`).
- Default canary model: `deepseek-v4.1-flash`.
- `/model` exposes two intermediate groups: **OpenCode Go · Free** (3
  zero-cost models) and **OpenCode Go · Paid** (27 models). Grouping is
  provider metadata in `settings.json`; no extra UI layer is required.
- XDSH does **not** poll the OpenCode Console. Toggling Free Models there does
  not change the registry; re-run the importer to refresh. Use `--no-free` to
  mirror a disabled Free toggle:

```sh
0.2/.venv/bin/python scripts/import_opencode_go.py --root ~/.xdsh-02 --no-free
```

  Two of the three free models (`iceman-contributor-free`,
  `beam-contributor`) additionally require enabling
  "Allow paid endpoints that train on request data" in the OpenCode privacy
  settings; `subq-savant-1.4-free` works without it.

## Go catalog vs Zen Free catalog (important)

Two catalogs exist and must not be confused:

| Catalog | Endpoint | Chat models | Zero-cost chat |
| --- | --- | --- | --- |
| OpenCode Go (included in the Go plan) | `/zen/go/v1/models` | 30 | 3 |
| OpenCode Zen (free tier) | `/zen/v1/models` | 84 | 11 |

The Free tab in the OpenCode console lists **Zen free models** such as
`deepseek-v4.1-flash-free`, `big-pickle`, `flint-40b-free`. They are **not
included in OpenCode Go**: the Go inference endpoint rejects them with
"isn't included in OpenCode Go", and the Zen endpoint answers
`FreeUsageLimitError` for API clients. XDSH imports the Go catalog only; the
11 Zen free models would need a Zen credential and API access, and can be
added as a third group later if that access is confirmed.

The three zero-cost Go models are `iceman-contributor-free`,
`beam-contributor` and `subq-savant-1.4-free`; the first two additionally
require the OpenCode privacy consent for training endpoints.

## OpenCode Go model import

`scripts/import_opencode_go.py` imports every chat model whose protocol XDSH
can bridge (Chat Completions, Anthropic Messages, Gemini generate-content):
context/output limits and the official reasoning effort tiers are written to
`settings.json`. Responses-only, decision and embedding models are skipped and
reported.

The provider credential env is `OPENCODE_GO_API_KEY`; inference stays
unavailable until that key is written to `provider-secrets.env`. Re-run the
importer after refreshing the catalog:

```sh
0.2/.venv/bin/python scripts/import_opencode_go.py --root ~/.xdsh-02
```

## Checks

```sh
0.2/.venv/bin/xdsh-telegram \
  --env-file ~/.xdsh-02/config/telegram.env --check
0.2/.venv/bin/xdsh-doctor --root ~/.xdsh-02 --mode telegram \
  --env-file ~/.xdsh-02/config/telegram.env --probe-runtime --strict
```

## Start

```sh
nohup 0.2/.venv/bin/xdsh-telegram \
  --env-file ~/.xdsh-02/config/telegram.env \
  >> ~/.xdsh-02/logs/telegram.log 2>&1 &
echo $! > ~/.xdsh-02/logs/telegram.pid
```

## Stop / rollback

```sh
kill "$(cat ~/.xdsh-02/logs/telegram.pid)"
# optional full removal: rm -rf ~/.xdsh-02
```

Stopping the canary does not affect `xdsh-mac`; removing `~/.xdsh-02` discards
only canary state.
