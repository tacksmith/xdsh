#!/bin/sh
set -eu

# Run one bounded native-compaction probe without replacing the production bot.
# The caller must provide an XDSH-owned image; all persistent output stays below
# ~/.xdsh. The Telegram env file is referenced by Docker only and bot-specific
# variables are shadowed so this container cannot start polling.

xdsh_root="${HOME}/.xdsh"
env_file="${xdsh_root}/config/telegram.env"
image="${1:-}"
run_id="${2:-compaction-$(date +%Y%m%d-%H%M%S)-$$}"
probe_root="${xdsh_root}/benchmarks/native-compaction/${run_id}"
container="xdsh-compaction-probe-${run_id}"
default_runtime_command="/usr/local/bin/node /opt/xdsh/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"

case "${image}" in
    xdsh-telegram:*) ;;
    *) echo "usage: $0 xdsh-telegram:<candidate-tag> [run-id]" >&2; exit 2 ;;
esac
case "${run_id}" in
    ""|*[!A-Za-z0-9._-]*) echo "run-id contains unsafe characters" >&2; exit 2 ;;
esac

if test -L "${env_file}" || ! test -f "${env_file}"; then
    echo "missing regular XDSH environment file: ${env_file}" >&2
    exit 1
fi
if test "$(stat -c '%a' "${env_file}")" != 600 || \
   test "$(stat -c '%u' "${env_file}")" != "$(id -u)"; then
    echo "XDSH environment file must be owned by the current user with mode 600" >&2
    exit 1
fi

# Read only the one non-secret runtime setting. Do not source the env file:
# it may contain provider credentials. This keeps the probe usable for both
# the frozen rc.2 launcher and the validated alpha.2 sdk profile.
runtime_command="${XDSH_DSH_RUNTIME_COMMAND:-}"
if test -z "${runtime_command}"; then
    runtime_command=$(awk -F= '$1 == "XDSH_DSH_RUNTIME_COMMAND" {
        print substr($0, index($0, "=") + 1)
        exit
    }' "${env_file}")
fi
if test -z "${runtime_command}" ||
   test "${runtime_command}" = "replace-with-official-dsh-jsonrpc-command"; then
    runtime_command="${default_runtime_command}"
fi
case "${runtime_command}" in
    *[![:print:]]*)
        echo "DSH runtime command contains non-printable characters" >&2
        exit 1
        ;;
esac

# The env file is also used by the production bot and may intentionally point
# at a different route (for example a local qwen model). A probe must not
# silently claim to exercise its caller's model while Docker keeps the
# env-file value. Read the model by name only, then pass the selected value
# explicitly so an operator can run a bounded candidate check with
# ``XDSH_LITELLM_MODEL=ark-code-latest`` without editing credentials.
model="${XDSH_LITELLM_MODEL:-}"
if test -z "${model}"; then
    model=$(awk -F= '$1 == "XDSH_LITELLM_MODEL" {
        print substr($0, index($0, "=") + 1)
        exit
    }' "${env_file}")
fi
case "${model}" in
    ""|*[!A-Za-z0-9._:/+-]*)
        echo "XDSH_LITELLM_MODEL is missing or contains unsafe characters" >&2
        exit 1
        ;;
esac
if docker container inspect "${container}" >/dev/null 2>&1; then
    echo "probe container already exists; refusing replacement: ${container}" >&2
    exit 1
fi
if test -e "${probe_root}" || test -L "${probe_root}"; then
    echo "probe root already exists; choose a fresh run-id" >&2
    exit 1
fi

install -d -m 700 "${probe_root}"
host_user="$(id -u):$(id -g)"
exec docker run --rm \
    --name "${container}" \
    --hostname "xdsh-compaction-probe" \
    --label com.xdsh.role=compaction-probe \
    --init \
    --user "${host_user}" \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges=true \
    --pids-limit 128 \
    --memory 4g \
    --cpus 4 \
    --network host \
    --tmpfs /state:rw,noexec,nosuid,nodev,size=1g,mode=0700,uid=$(id -u),gid=$(id -g) \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=256m,mode=1777 \
    --mount "type=bind,src=${probe_root},dst=/probe" \
    --env-file "${env_file}" \
    --env XDSH_TELEGRAM_BOT_TOKEN= \
    --env XDSH_TELEGRAM_ALLOWED_USERS= \
    --env XDSH_STATE_ROOT=/state \
    --env XDSH_WORKSPACE_ROOT=/probe/workspace \
    --env XDSH_DSH_HOME=/state/dsh-home \
    --env XDG_CACHE_HOME=/state/cache \
    --env "XDSH_LITELLM_MODEL=${model}" \
    --env "XDSH_DSH_RUNTIME_COMMAND=${runtime_command}" \
    "${image}" \
    python -m xdsh.ops.compaction_probe \
    --root /probe/run
