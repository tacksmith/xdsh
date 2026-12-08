# Local NVIDIA readiness gate

This optional host-side drop-in prevents a CUDA-enabled local model service
from silently falling back to CPU execution during boot. It is independent of
DSH and does not grant a container access to the GPU or host systemd.

The deployed layout is intentionally split:

- `%h/.xdsh/bin/wait-for-nvidia-ready` contains the bounded, read-only probe;
- `%h/.config/systemd/user/llama-local.service.d/98-xdsh-gpu-ready.conf`
  adds that probe as an `ExecStartPre` check.

The supplied 3090 profile waits up to 120 seconds for GPU 0 and at least
23,000 MiB free memory. If the gate times out, service startup fails. An
existing `Restart=on-failure` policy can then retry instead of accepting a CPU
fallback. Operators using another model or GPU must set an appropriate memory
threshold.

After installation, verify the effective unit and runtime rather than relying
on HTTP health alone:

```bash
systemd-analyze --user verify llama-local.service
systemctl --user show llama-local.service -p ExecStartPre -p Restart
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
```

Rollback is removal of only the named drop-in followed by `systemctl --user
daemon-reload` and one controlled service restart. The original service and
launcher are never edited.
