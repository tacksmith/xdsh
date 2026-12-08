#!/bin/sh
# Explicit, single-instance cutover with a same-state automatic restore path.
set -eu
xdsh_context="${HOME}/.xdsh/container/provider-flash-20260907d"
xdsh_state="${HOME}/.xdsh/container-state-backpressure-20260907c"
xdsh_checkpoint="${HOME}/.xdsh/container-state-pre-provider-flash-20260907d"
xdsh_previous=xdsh-telegram-pre-provider-flash-20260907d
xdsh_failed=xdsh-telegram-failed-provider-flash-20260907d
xdsh_expected=sha256:ecd0c55eacd69e3ac8b09a61778635063d70e747dca1674bc03a5786c5f6c357
test "$(docker inspect --format '{{.Image}}' xdsh-telegram)" = "${xdsh_expected}"
test ! -e "${xdsh_checkpoint}"
test ! -L "${xdsh_state}"
test "$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/state"}}{{.Source}}{{end}}{{end}}' xdsh-telegram)" = "${xdsh_state}"
if docker inspect "${xdsh_previous}" >/dev/null 2>&1 || docker inspect "${xdsh_failed}" >/dev/null 2>&1; then
    echo "Reserved rollback name already exists; refusing replacement" >&2
    exit 1
fi
docker exec -i xdsh-telegram python - < "${xdsh_context}/inspect-interactive-cutover.py"
docker exec -e XDSH_LITELLM_BASE_URL=http://127.0.0.1:4001 -i xdsh-model-gateway \
    python - < "${xdsh_context}/probe-flash-route.py"

xdsh_restore_needed=0
restore_previous() {
    if test "${xdsh_restore_needed}" = 1; then
        if docker inspect "${xdsh_previous}" >/dev/null 2>&1; then
            if docker inspect xdsh-telegram >/dev/null 2>&1; then
                docker update --restart no xdsh-telegram >/dev/null
                docker stop --timeout 45 xdsh-telegram >/dev/null
                docker rename xdsh-telegram "${xdsh_failed}"
            fi
            docker rename "${xdsh_previous}" xdsh-telegram
        fi
        docker update --restart unless-stopped xdsh-telegram >/dev/null
        docker start xdsh-telegram >/dev/null
        echo "Cutover did not pass; previous code restored with current state preserved" >&2
    fi
}
trap restore_previous EXIT
xdsh_restore_needed=1
docker update --restart no xdsh-telegram >/dev/null
docker stop --timeout 45 xdsh-telegram >/dev/null
cp -a -- "${xdsh_state}" "${xdsh_checkpoint}"
docker rename xdsh-telegram "${xdsh_previous}"
xdsh_started=$(date +%s)
sh "${xdsh_context}/run-telegram-provider-flash-20260907d.sh"
xdsh_attempt=0
while test "${xdsh_attempt}" -lt 12; do
    xdsh_attempt=$((xdsh_attempt + 1))
    if test "$(docker inspect --format '{{.State.Status}}' xdsh-telegram)" = running &&
        test "$(docker inspect --format '{{.RestartCount}}' xdsh-telegram)" = 0 &&
        test "$(stat -c '%Y' "${xdsh_state}/telegram/heartbeat")" -ge "${xdsh_started}" &&
        docker exec xdsh-telegram python -m xdsh.ops.telegram_health --max-age 20
    then
        docker image tag xdsh-telegram:0.2.2-rc.5-provider-flash-20260907d xdsh-telegram:0.2.2-rc.5
        xdsh_restore_needed=0
        trap - EXIT
        echo "Cutover passed: current heartbeat, running, zero restarts; previous container and state checkpoint retained"
        exit 0
    fi
    sleep 4
done
exit 1
