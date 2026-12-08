#!/bin/sh
set -eu
xdsh_gateway_root="${HOME}/.xdsh"
xdsh_gateway_image="${XDSH_GATEWAY_IMAGE:-xdsh-telegram:0.2.2-rc.5-provider-flash-20260907b}"
xdsh_gateway_env="${xdsh_gateway_root}/config/provider-gateway-20260907b.env"
xdsh_gateway_routes="${xdsh_gateway_root}/config/providers"
test -f "${xdsh_gateway_env}"
test ! -L "${xdsh_gateway_env}"
test "$(stat -c '%a' "${xdsh_gateway_env}")" = 600
test ! -L "${xdsh_gateway_routes}"
if docker container inspect xdsh-model-gateway >/dev/null 2>&1; then
    echo "Gateway container exists; refusing implicit replacement" >&2
    exit 1
fi
exec docker run --detach --name xdsh-model-gateway \
    --label com.xdsh.role=model-gateway --restart unless-stopped \
    --init --user "$(id -u):$(id -g)" --read-only --cap-drop ALL \
    --security-opt no-new-privileges=true --pids-limit 128 --memory 2g --cpus 2 \
    --network host --tmpfs /tmp:rw,nosuid,nodev,size=128m,mode=1777 \
    --mount "type=bind,src=${xdsh_gateway_routes},dst=/providers,readonly" \
    --env-file "${xdsh_gateway_env}" --env XDSH_PROVIDERS_ROOT=/providers \
    --env HOME=/tmp --env HF_HOME=/tmp/hf --env TIKTOKEN_CACHE_DIR=/tmp/tiktoken \
    --health-cmd 'python -m xdsh.ops.model_gateway --check --port 4001' \
    --health-interval 30s --health-timeout 5s --health-start-period 45s \
    --entrypoint python "${xdsh_gateway_image}" -m xdsh.ops.model_gateway --port 4001
