#!/bin/sh
# Private 3090 launcher: preserve this state selection during later recreates.
set -eu
export XDSH_CONTAINER_STATE_DIR="${HOME}/.xdsh/container-state-backpressure-20260907c"
exec sh "${HOME}/.xdsh/container/build-context-telegram-backpressure-20260907a/run-telegram.sh"
