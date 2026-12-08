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

The canary reuses the existing loopback LiteLLM gateway and its credential,
reads no production Telegram token, and shares no session/queue/history with
`xdsh-mac`.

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
