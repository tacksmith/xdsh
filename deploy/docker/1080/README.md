# 1080 image build

The 1080 runtime is a host-specific image chain: it starts from
`xdsh-test:opencode-go-20261024` because that image already carries the
Ubuntu 3.11 runtime and the host's OpenCode Go / Strata prerequisites.

From the repository root:

```sh
cd 0.2
uv build --wheel --out-dir dist-0.2.2rc5
cp dist-0.2.2rc5/xdsh-0.2.2rc5-py3-none-any.whl deploy/docker/1080/
cd deploy/docker/1080
docker build --network=default \
  --build-arg HTTP_PROXY=http://172.30.108.1:17897 \
  --build-arg HTTPS_PROXY=http://172.30.108.1:17897 \
  --build-arg NO_PROXY=localhost,127.0.0.1 \
  -t xdsh-test:0.2.2-rc.5-<date> .
```

The image pins Node v24.23.0 (DSH 0.2 requires >=24.9), creates an isolated
venv, installs the wheel and the DSH 0.2 runtime, approves npm lifecycle
scripts, pre-seeds the N-API addon, and sets `TMPDIR=/state/tmp` so the
runtime's native cache can be loaded even though the container keeps
`/tmp` mounted with `noexec`.

The entry point lives in this directory and is copied to
`/opt/xdsh/opencode-go-entry.py`; do not hot-patch a copy inside a container
state directory. Provider routes/settings are deployment state and are seeded
separately (see the 1080 deployment record).
