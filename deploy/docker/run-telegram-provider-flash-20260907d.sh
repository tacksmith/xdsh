#!/bin/sh
# Private 3090 deployment; retains the current RC2 state and model selection.
set -eu
export XDSH_CONTAINER_STATE_DIR="${HOME}/.xdsh/container-state-backpressure-20260907c"
export XDSH_TELEGRAM_IMAGE=xdsh-telegram:0.2.2-rc.5-provider-flash-20260907d
export XDSH_LITELLM_BASE_URL=http://127.0.0.1:4001
export XDSH_PROVIDERS_HOST_DIR="${HOME}/.xdsh/config/providers"
exec sh "${HOME}/.xdsh/container/provider-flash-20260907d/run-telegram.sh"
