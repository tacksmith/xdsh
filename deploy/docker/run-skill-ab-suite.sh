#!/bin/sh
set -eu

usage() {
    echo "usage: $0 IMAGE RESULT_ROOT ENV_FILE [MODEL]" >&2
    exit 2
}

[ "$#" -ge 3 ] && [ "$#" -le 4 ] || usage

image=$1
raw_result_root=$2
env_file=$3
model=${4:-ark-code-latest}
benchmark_root=$(realpath -m -- "$HOME/.xdsh/benchmarks/builtin-skills-ab")
result_root=$(realpath -m -- "$raw_result_root")

case "$image" in
    xdsh-telegram:|xdsh-telegram:*[!A-Za-z0-9._-]*)
        echo "unsafe candidate image" >&2
        exit 2
        ;;
    xdsh-telegram:*) ;;
    *) echo "unsafe candidate image" >&2; exit 2 ;;
esac
case "$model" in
    *[!A-Za-z0-9._:/+-]*|'') echo "unsafe model name" >&2; exit 2 ;;
esac
case "$result_root" in
    "$benchmark_root"/*) ;;
    *) echo "result root must stay below ~/.xdsh/benchmarks/builtin-skills-ab" >&2; exit 2 ;;
esac
[ "$env_file" = "$HOME/.xdsh/config/telegram.env" ] || {
    echo "unexpected environment file" >&2
    exit 2
}
[ -f "$env_file" ] && [ ! -L "$env_file" ] || {
    echo "environment file is unavailable or unsafe" >&2
    exit 2
}
[ ! -L "$raw_result_root" ] && [ ! -e "$result_root" ] && [ ! -L "$result_root" ] || {
    echo "result root must be fresh" >&2
    exit 2
}

host_user=$(id -u):$(id -g)
image_user=$(docker image inspect -f '{{.Config.User}}' "$image")
[ "$image_user" = "$host_user" ] || {
    echo "candidate image user does not match the deployment account" >&2
    exit 2
}

install -d -m 700 "$result_root"
state_tmpfs="rw,noexec,nosuid,nodev,size=256m,mode=0700,uid=$(id -u),gid=$(id -g)"

run_case() {
    label=$1
    task=$2
    condition=$3
    run=$result_root/$label

    install -d -m 700 "$run"
    printf 'RUN=%s TASK=%s CONDITION=%s\n' "$label" "$task" "$condition"

    docker run --rm --no-healthcheck \
        --network none --read-only --cap-drop ALL \
        --security-opt no-new-privileges=true --pids-limit 64 --memory 1g \
        --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
        -v "$run:/bench:rw" \
        "$image" xdsh-skill-ab-case stage --task "$task" --root /bench/case

    docker run --rm --no-healthcheck \
        --network host --read-only --cap-drop ALL \
        --security-opt no-new-privileges=true --pids-limit 512 --memory 8g \
        --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777 \
        --tmpfs "/state:$state_tmpfs" \
        --env-file "$env_file" \
        -e XDSH_TELEGRAM_BOT_TOKEN= -e XDSH_TELEGRAM_ALLOWED_USERS= \
        -v "$run:/bench:rw" \
        "$image" xdsh-skill-benchmark-task \
        --task-id "$task" --condition "$condition" \
        --prompt-file /bench/case/prompt.md \
        --workspace /bench/case/workspace \
        --dsh-home /bench/dsh-home --output /bench/result.json \
        --session-id "skill-ab-$label" --model "$model" \
        --task-timeout 300 --max-tokens 8192

    docker run --rm --no-healthcheck \
        --network none --read-only --cap-drop ALL \
        --security-opt no-new-privileges=true --pids-limit 64 --memory 1g \
        --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
        -v "$run:/bench:ro" \
        "$image" xdsh-skill-ab-case grade --task "$task" --root /bench/case

    docker run --rm --no-healthcheck \
        --network none --read-only --cap-drop ALL \
        --security-opt no-new-privileges=true --pids-limit 64 --memory 1g \
        --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
        -v "$run:/bench:ro" \
        "$image" xdsh-skill-ab-case assess --task "$task" \
        --result /bench/result.json

    printf 'CASE_STATUS=passed RUN=%s\n' "$label"
}

run_case repair-off-r1 repair-and-verify off
run_case repair-on-r1 repair-and-verify on
run_case investigate-on-r1 investigate-with-evidence on
run_case investigate-off-r1 investigate-with-evidence off
run_case synthesis-off-r1 synthesize-conflicting-sources off
run_case synthesis-on-r1 synthesize-conflicting-sources on
run_case explicit-on-r1 explicit-single-skill on

echo "SKILL_AB_SUITE_COMPLETE"
