#!/bin/sh
set -eu

# Run exactly one immutable Terminal-Bench-Science task through XDSH.  The
# official task has an 8h suite timeout. This long-horizon derivative keeps the
# task, inputs, and verifier unchanged, selects an estimated 10-24h task, and
# deliberately has no wall-clock deadline because local-model throughput varies.

xdsh_root="${HOME}/.xdsh"
source_env="${xdsh_root}/config/telegram.env"
task_release="terminal-bench-science-v0.1.0-f81afac"
task_slug="sparse-network-assimilation"
benchmark_id="terminal-bench-science/${task_slug}"
benchmark_commit="f81afac4f11048e77a15dfc8fb1dbfb897fea0ce"
task_root="${xdsh_root}/benchmarks/${task_release}/${task_slug}"
image="${1:-}"
run_id="${2:-science-$(date +%Y%m%d-%H%M%S)-$$}"
expected_duration_hours="${3:-18}"
run_root="${xdsh_root}/benchmarks/runs/${run_id}"
container="xdsh-science-${run_id}"
model="qwen-3.8-27b-draft-mtp"
stream_idle_timeout_seconds=900
required_dsh_version="0.2.2-rc.5"
runtime_command="/usr/local/bin/node /opt/xdsh/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"

case "${image}" in
    xdsh-science-benchmark:*) ;;
    *) echo "usage: $0 xdsh-science-benchmark:<candidate-tag> [run-id] [estimated 10-24 hours]" >&2; exit 2 ;;
esac
case "${run_id}" in
    ""|*[!A-Za-z0-9._-]*) echo "run-id contains unsafe characters" >&2; exit 2 ;;
esac
case "${expected_duration_hours}" in
    ""|*[!0-9]*) echo "estimated-duration-hours must be an integer between 10 and 24" >&2; exit 2 ;;
esac
if test "${expected_duration_hours}" -lt 10 || test "${expected_duration_hours}" -gt 24; then
    echo "estimated-duration-hours must be an integer between 10 and 24" >&2
    exit 2
fi
# Duration is selection metadata, not a kill deadline. Activity-aware RunGuard
# limits below still stop stalled, retry-looping, or resource-runaway tasks.
task_timeout=0
host_uid=$(id -u)
host_gid=$(id -g)

if test -L "${source_env}" || ! test -f "${source_env}"; then
    echo "missing regular XDSH environment file: ${source_env}" >&2
    exit 1
fi
if stat -c '%a' "${source_env}" >/dev/null 2>&1; then
    env_mode=$(stat -c '%a' "${source_env}")
    env_owner=$(stat -c '%u' "${source_env}")
else
    env_mode=$(stat -f '%Lp' "${source_env}")
    env_owner=$(stat -f '%u' "${source_env}")
fi
if test "${env_mode}" != 600 || test "${env_owner}" != "$(id -u)"; then
    echo "XDSH environment file must be owned by the current user with mode 600" >&2
    exit 1
fi
key_count=$(awk -F= '$1 == "XDSH_LITELLM_API_KEY" && length(substr($0, index($0, "=") + 1)) > 0 { count += 1 } END { print count + 0 }' "${source_env}")
if test "${key_count}" != 1; then
    echo "expected exactly one non-empty XDSH_LITELLM_API_KEY" >&2
    exit 1
fi

verify_file() {
    expected_hash="$1"
    path="$2"
    if test -L "${path}" || ! test -f "${path}"; then
        echo "missing regular immutable task file: ${path}" >&2
        exit 1
    fi
    if ! printf '%s  %s\n' "${expected_hash}" "${path}" | sha256sum -c - >/dev/null 2>&1; then
        echo "immutable task file hash mismatch: ${path}" >&2
        exit 1
    fi
}

verify_file f75d7f5ee9cbb83a128ae879ebf5bfcd71f0413d1d67d669b99d9e36b3c6f245 "${task_root}/instruction.md"
verify_file 0b7e9008dcc9d3d6c678121b522b914a21767331a4d0c4f669977d321e3906af "${task_root}/environment/Dockerfile"
verify_file 8ec63f2a1fcdde47be1be13e5230fe538aa0e6de2f77873e0d8dd70456d4936c "${task_root}/environment/data/check_outputs.py"
verify_file cba87e094d30bbebb6a25bd34f604c588fa18b82f28a15a4380485c5f57d433b "${task_root}/environment/data/proxy.npz"
verify_file 1643a3c012e96aeb62a8bf98937cdd168bd0afd55748b53629661de9cee52b22 "${task_root}/environment/data/spec.json"

image_labels=$(docker image inspect --format '{{ index .Config.Labels "com.xdsh.dsh-runtime-version" }}|{{ index .Config.Labels "com.xdsh.benchmark-id" }}|{{ index .Config.Labels "com.xdsh.benchmark-commit" }}' "${image}")
expected_labels="${required_dsh_version}|${benchmark_id}|${benchmark_commit}"
if test "${image_labels}" != "${expected_labels}"; then
    echo "candidate image labels do not match the pinned XDSH/benchmark pair" >&2
    exit 1
fi
if docker container inspect "${container}" >/dev/null 2>&1; then
    echo "benchmark container already exists; refusing replacement: ${container}" >&2
    exit 1
fi
if test -e "${run_root}" || test -L "${run_root}"; then
    echo "run root already exists; single-task runs are never resumed or overwritten" >&2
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
if ! nvidia-smi --query-compute-apps=process_name,used_memory \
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

install -d -m 700 "${xdsh_root}/benchmarks/runs"
install -d -m 700 "${run_root}"
install -d -m 700 "${run_root}/workspace/data" "${run_root}/state" "${run_root}/output"
cp -R "${task_root}/environment/data/." "${run_root}/workspace/data/"
gateway_env="${run_root}/gateway.env"
(umask 077; awk -F= '$1 == "XDSH_LITELLM_API_KEY" { print; exit }' "${source_env}" >"${gateway_env}")
chmod 600 "${gateway_env}"
printf '%s\n' \
    "benchmark_id=${benchmark_id}" \
    "benchmark_commit=${benchmark_commit}" \
    "task_release=v0.1.0" \
    "mode=long-horizon-derived" \
    "expected_duration_hours=${expected_duration_hours}" \
    "hard_timeout=disabled" \
    "stream_idle_timeout_seconds=${stream_idle_timeout_seconds}" \
    "model=${model}" \
    "container=${container}" >"${run_root}/run.meta"
chmod 600 "${run_root}/run.meta"

exec docker run --detach \
    --name "${container}" \
    --hostname xdsh-science-task \
    --label com.xdsh.role=science-long-task \
    --label "com.xdsh.benchmark-id=${benchmark_id}" \
    --label "com.xdsh.benchmark-commit=${benchmark_commit}" \
    --label com.xdsh.benchmark-derived=long-horizon \
    --label "com.xdsh.benchmark.run-id=${run_id}" \
    --restart no \
    --stop-timeout 60 \
    --init \
    --user "${host_uid}:${host_gid}" \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges=true \
    --pids-limit 512 \
    --memory 4g \
    --cpus 2 \
    --network host \
    --log-opt max-size=10m \
    --log-opt max-file=3 \
    --health-cmd "python3.10 -c \"import json,os,time; f='/output/status.json'; p=json.load(open(f)); assert p['state']=='running'; assert p['last_activity_ms'] < 3900000; assert time.time()-os.path.getmtime(f) < 180\"" \
    --health-interval 60s \
    --health-timeout 10s \
    --health-start-period 180s \
    --health-retries 3 \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777 \
    --mount "type=bind,src=${run_root}/workspace,dst=/app" \
    --mount "type=bind,src=${run_root}/state,dst=/state" \
    --mount "type=bind,src=${run_root}/output,dst=/output" \
    --mount "type=bind,src=${task_root}/instruction.md,dst=/instruction.md,readonly" \
    --env-file "${gateway_env}" \
    --env XDSH_TELEGRAM_BOT_TOKEN= \
    --env XDSH_TELEGRAM_ALLOWED_USERS= \
    --env XDSH_STATE_ROOT=/state \
    --env XDSH_WORKSPACE_ROOT=/app \
    --env XDSH_DSH_HOME=/state/dsh-home \
    --env HOME=/state/home \
    --env XDG_CACHE_HOME=/state/cache \
    --env XDSH_LITELLM_BASE_URL=http://127.0.0.1:4000 \
    --env "XDSH_LITELLM_MODEL=${model}" \
    --env "XDSH_DSH_RUNTIME_COMMAND=${runtime_command}" \
    "${image}" \
    /usr/local/bin/python3.10 -m xdsh.ops.benchmark \
    --prompt-file /instruction.md \
    --workspace /app \
    --dsh-home /state/dsh-home \
    --output /output/result.json \
    --status-file /output/status.json \
    --status-interval 30 \
    --benchmark-id "${benchmark_id}@v0.1.0+long-horizon" \
    --session-id "${run_id}" \
    --model "${model}" \
    --provider litellm-anthropic \
    --runtime-command "${runtime_command}" \
    --task-timeout "${task_timeout}" \
    --stream-idle-timeout "${stream_idle_timeout_seconds}" \
    --reasoning-effort medium \
    --guard-stall-timeout 3600 \
    --guard-max-model-steps 500 \
    --guard-max-tool-calls 2000 \
    --guard-max-same-tool-calls 64 \
    --guard-max-tool-errors 32 \
    --guard-max-retries 12 \
    --guard-max-total-tokens 25000000
