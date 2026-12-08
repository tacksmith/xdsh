#!/bin/sh
set -eu

xdsh_root="${HOME}/.xdsh"
env_file="${xdsh_root}/config/telegram.env"
# A preserved worker container may still hold the original poller lock.
# A quiescent state checkpoint must use a distinct mount; never delete that
# lock or start two pollers against the same state root.
state_dir="${XDSH_CONTAINER_STATE_DIR:-${xdsh_root}/container-state}"
if test -L "${state_dir}"; then
    echo "XDSH state root must not be a symbolic link" >&2
    exit 1
fi
state_dir=$(realpath -m -- "${state_dir}")
case "${state_dir}" in
    "${xdsh_root}"/*) ;;
    *) echo "XDSH container state must remain below ~/.xdsh" >&2; exit 1 ;;
esac
workspace_dir="${xdsh_root}/workspaces"
image="${XDSH_TELEGRAM_IMAGE:-xdsh-telegram:0.2.2-rc.5}"
container="xdsh-telegram"
telegram_proxy_url="http://127.0.0.1:7895"
litellm_base_url="${XDSH_LITELLM_BASE_URL:-http://127.0.0.1:4000}"
default_runtime_command="/usr/local/bin/node /opt/xdsh/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"

# Optional managed gateway. Keep the default shared route unchanged unless
# this launcher is explicitly given the independently verified loopback URL.
case "${litellm_base_url}" in
    http://127.0.0.1:*) ;;
    *) echo "The deployed model gateway must use IP loopback" >&2; exit 1 ;;
esac
gateway_port="${litellm_base_url##*:}"
case "${gateway_port}" in
    ''|*[!0-9]*) echo "Invalid loopback gateway port" >&2; exit 1 ;;
esac
if test "${gateway_port}" -lt 1 || test "${gateway_port}" -gt 65535; then
    echo "Invalid loopback gateway port" >&2
    exit 1
fi
set --
if test -n "${XDSH_PROVIDERS_HOST_DIR:-}"; then
    if test -L "${XDSH_PROVIDERS_HOST_DIR}" || ! test -d "${XDSH_PROVIDERS_HOST_DIR}"; then
        echo "The provider registry must be an existing directory, not a symlink" >&2
        exit 1
    fi
    providers_dir=$(realpath -e -- "${XDSH_PROVIDERS_HOST_DIR}")
    case "${providers_dir}" in
        "${xdsh_root}"/*) ;;
        *) echo "The provider registry must remain below ~/.xdsh" >&2; exit 1 ;;
    esac
    set -- "$@" --mount "type=bind,src=${providers_dir},dst=/providers" \
        --env XDSH_PROVIDERS_ROOT=/providers
fi

if test -L "${env_file}" || ! test -f "${env_file}"; then
    echo "missing regular Telegram environment file: ${env_file}" >&2
    exit 1
fi

env_mode=$(stat -c '%a' "${env_file}")
env_owner=$(stat -c '%u' "${env_file}")
if test "${env_mode}" != "600" || test "${env_owner}" != "$(id -u)"; then
    echo "Telegram environment file must be owned by the current user with mode 600" >&2
    exit 1
fi

for required_name in \
    XDSH_TELEGRAM_BOT_TOKEN \
    XDSH_TELEGRAM_ALLOWED_USERS \
    XDSH_LITELLM_API_KEY \
    XDSH_LITELLM_MODEL
do
    if ! grep -Eq "^${required_name}=[^[:space:]]+" "${env_file}"; then
        echo "missing non-empty ${required_name} in Telegram environment file" >&2
        exit 1
    fi
done

# The runtime command is not a credential.  Read only this one key from the
# already validated env file so an alpha.2 profile can be selected without
# sourcing arbitrary shell code.  The image's rc.2 command remains the safe
# default when the key is absent.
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

if docker container inspect "${container}" >/dev/null 2>&1; then
    echo "container already exists; refusing an implicit replacement: ${container}" >&2
    exit 1
fi

install -d -m 700 "${state_dir}" "${workspace_dir}"

if ! curl -4 -x "${telegram_proxy_url}" -sS -o /dev/null \
    --connect-timeout 6 --max-time 12 https://api.telegram.org
then
    echo "Telegram is unreachable through the configured 3090 loopback proxy" >&2
    exit 1
fi

exec docker run --detach \
    --name "${container}" \
    --hostname xdsh-telegram \
    --label com.xdsh.role=telegram \
    --restart unless-stopped \
    --stop-timeout 45 \
    --init \
    --user "$(id -u):$(id -g)" \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges=true \
    --pids-limit 512 \
    --memory 8g \
    --cpus 8 \
    --network host \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777 \
    --mount "type=bind,src=${state_dir},dst=/state" \
    --mount "type=bind,src=${workspace_dir},dst=/workspace" \
    --env-file "${env_file}" \
    --env XDSH_STATE_ROOT=/state \
    --env XDSH_WORKSPACE_ROOT=/workspace \
    --env XDSH_DSH_HOME=/state/dsh-home \
    --env "XDSH_LITELLM_BASE_URL=${litellm_base_url}" \
    --env "XDSH_TELEGRAM_PROXY_URL=${telegram_proxy_url}" \
    --env "XDSH_DSH_RUNTIME_COMMAND=${runtime_command}" \
    "$@" \
    "${image}"
