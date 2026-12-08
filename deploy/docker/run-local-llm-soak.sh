#!/bin/sh
set -eu

# Start one detached, isolated 10h+ XDSH endurance campaign against the 3090
# local LLM. The shared env file is handed directly to Docker; this script
# reads only the non-secret DSH runtime command and never sources credentials.

xdsh_root="${HOME}/.xdsh"
env_file="${xdsh_root}/config/telegram.env"
image="${1:-}"
run_id="${2:-local-llm-$(date +%Y%m%d-%H%M%S)-$$}"
duration_hours="${3:-10}"
run_root="${xdsh_root}/soak/${run_id}"
container="xdsh-local-llm-soak-${run_id}"
model="qwen-3.8-27b-draft-mtp"
required_dsh_version="0.2.2-rc.5"
default_runtime_command="/usr/local/bin/node /opt/xdsh/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"

case "${image}" in
    xdsh-telegram:*) ;;
    *) echo "usage: $0 xdsh-telegram:<candidate-tag> [run-id] [duration-hours]" >&2; exit 2 ;;
esac
case "${run_id}" in
    ""|*[!A-Za-z0-9._-]*) echo "run-id contains unsafe characters" >&2; exit 2 ;;
esac
case "${duration_hours}" in
    ""|*[!0-9]*) echo "duration-hours must be an integer between 10 and 168" >&2; exit 2 ;;
esac
if test "${duration_hours}" -lt 10 || test "${duration_hours}" -gt 168; then
    echo "duration-hours must be an integer between 10 and 168" >&2
    exit 2
fi

if test -L "${env_file}" || ! test -f "${env_file}"; then
    echo "missing regular XDSH environment file: ${env_file}" >&2
    exit 1
fi
if stat -c '%a' "${env_file}" >/dev/null 2>&1; then
    env_mode=$(stat -c '%a' "${env_file}")
    env_owner=$(stat -c '%u' "${env_file}")
else
    env_mode=$(stat -f '%Lp' "${env_file}")
    env_owner=$(stat -f '%u' "${env_file}")
fi
if test "${env_mode}" != 600 || test "${env_owner}" != "$(id -u)"; then
    echo "XDSH environment file must be owned by the current user with mode 600" >&2
    exit 1
fi
if ! grep -Eq '^XDSH_LITELLM_API_KEY=[^[:space:]]+' "${env_file}"; then
    echo "missing non-empty XDSH_LITELLM_API_KEY in XDSH environment file" >&2
    exit 1
fi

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

image_dsh_version=$(docker image inspect \
    --format '{{ index .Config.Labels "com.xdsh.dsh-runtime-version" }}' \
    "${image}")
if test "${image_dsh_version}" != "${required_dsh_version}"; then
    echo "candidate image must contain DSH ${required_dsh_version}" >&2
    exit 1
fi
if docker container inspect "${container}" >/dev/null 2>&1; then
    echo "soak container already exists; refusing replacement: ${container}" >&2
    exit 1
fi
if test -L "${run_root}" || { test -e "${run_root}" && ! test -d "${run_root}"; }; then
    echo "soak root must be a regular directory: ${run_root}" >&2
    exit 1
fi
if test -d "${run_root}" && ! test -f "${run_root}/run/state.json"; then
    echo "existing soak root has no resumable state: ${run_root}" >&2
    exit 1
fi

if ! curl -sS -o /dev/null --connect-timeout 3 --max-time 8 \
    http://127.0.0.1:4000/health/liveliness
then
    echo "loopback LiteLLM gateway is unreachable" >&2
    exit 1
fi
if ! nvidia-smi --query-gpu=name --format=csv,noheader | \
    awk 'BEGIN { found=0 } /RTX 3090/ { found=1 } END { exit(found ? 0 : 1) }'
then
    echo "RTX 3090 is not ready" >&2
    exit 1
fi
if ! nvidia-smi \
    --query-compute-apps=process_name,used_memory \
    --format=csv,noheader,nounits | \
    awk -F, '
        BEGIN { found=0 }
        {
            name=tolower($1)
            memory=$2
            gsub(/^[[:space:]]+|[[:space:]]+$/, "", memory)
            if (name ~ /llama-server/ && memory + 0 >= 1024) found=1
        }
        END { exit(found ? 0 : 1) }
    '
then
    echo "local llama-server is not resident on the GPU" >&2
    exit 1
fi

install -d -m 700 "${xdsh_root}/soak"
if ! test -d "${run_root}"; then
    install -d -m 700 "${run_root}"
fi
host_uid=$(id -u)
host_gid=$(id -g)

exec docker run --detach \
    --name "${container}" \
    --hostname xdsh-local-llm-soak \
    --label com.xdsh.role=local-llm-soak \
    --label "com.xdsh.soak.run-id=${run_id}" \
    --restart on-failure:3 \
    --stop-timeout 45 \
    --init \
    --user "${host_uid}:${host_gid}" \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges=true \
    --pids-limit 512 \
    --memory 8g \
    --cpus 8 \
    --network host \
    --log-opt max-size=10m \
    --log-opt max-file=3 \
    --health-cmd "python -m xdsh.ops.soak status --root /soak/run --max-age-seconds 1200 >/dev/null" \
    --health-interval 60s \
    --health-timeout 10s \
    --health-start-period 180s \
    --health-retries 3 \
    --tmpfs "/state:rw,noexec,nosuid,nodev,size=1g,mode=0700,uid=${host_uid},gid=${host_gid}" \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=256m,mode=1777 \
    --mount "type=bind,src=${run_root},dst=/soak" \
    --env-file "${env_file}" \
    --env XDSH_TELEGRAM_BOT_TOKEN= \
    --env XDSH_TELEGRAM_ALLOWED_USERS= \
    --env XDSH_STATE_ROOT=/state \
    --env XDSH_WORKSPACE_ROOT=/soak/run/workspace \
    --env XDSH_DSH_HOME=/soak/run/dsh-home \
    --env XDG_CACHE_HOME=/state/cache \
    --env XDSH_LITELLM_BASE_URL=http://127.0.0.1:4000 \
    --env "XDSH_LITELLM_MODEL=${model}" \
    --env "XDSH_DSH_RUNTIME_COMMAND=${runtime_command}" \
    "${image}" \
    python -m xdsh.ops.soak run \
    --root /soak/run \
    --model "${model}" \
    --required-model "${model}" \
    --duration-hours "${duration_hours}" \
    --cycle-seconds 60 \
    --turn-timeout-seconds 900 \
    --max-total-tokens 10000000 \
    --max-consecutive-failures 3 \
    --session-rotation-cycles 10 \
    --cancel-every-cycles 30 \
    --max-parallel-tools 4 \
    --max-concurrent-requests 2 \
    --resume
