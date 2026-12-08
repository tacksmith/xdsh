ARG PYTHON_IMAGE=python:3.10.18-slim-bookworm@sha256:445b9efb2c047a7ccdb30d293fd6b1aa0f62a55062dc2b69051df91e10848749
FROM ${PYTHON_IMAGE}

ARG XDSH_UID=1002
ARG XDSH_GID=1002
ARG XDSH_VERSION=0.2.2rc5
ARG XDSH_RELEASE_VERSION=0.2.2-rc.5
ARG DSH_RUNTIME_VERSION=0.2.2-rc.5
ARG DSH_RUNTIME_COMMAND="/usr/local/bin/node /opt/xdsh/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js"
ARG DSH_CLI_ENTRY=/opt/xdsh/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js

LABEL org.opencontainers.image.title="xdsh-telegram" \
      org.opencontainers.image.version="${XDSH_RELEASE_VERSION}" \
      com.xdsh.package-version="${XDSH_VERSION}" \
      org.opencontainers.image.description="Containerized XDSH Telegram and DeepSeek Harness runtime" \
      com.xdsh.dsh-runtime-version="${DSH_RUNTIME_VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/xdsh/python-site \
    NODE_PATH=/opt/xdsh/runtime/node_modules \
    PATH=/opt/xdsh/python-site/bin:/opt/xdsh/runtime/node_modules/.bin:/usr/local/bin:/usr/bin:/bin \
    HOME=/state/home \
    XDG_CACHE_HOME=/state/cache \
    XDSH_STATE_ROOT=/state \
    XDSH_WORKSPACE_ROOT=/workspace \
    XDSH_DSH_HOME=/state/dsh-home \
    XDSH_DSH_RUNTIME_COMMAND="${DSH_RUNTIME_COMMAND}" \
    XDSH_LITELLM_BASE_URL=http://127.0.0.1:4000

COPY --chmod=0555 node /usr/local/bin/node
# BuildKit applies this mode while unpacking the npm tree.  The source is
# staged below an owner-only ~/.xdsh prefix, so a plain COPY would leave the
# non-root service UID unable to read DSH's JavaScript modules.
COPY --chmod=0555 runtime/ /opt/xdsh/runtime/
COPY python-site.tar.gz /opt/xdsh/build/python-site.tar.gz
COPY xdsh-0.2.2rc5-py3-none-any.whl /opt/xdsh/build/xdsh-0.2.2rc5-py3-none-any.whl

RUN set -eu; \
    mkdir -p /opt/xdsh/python-site; \
    # The runtime contains package code only; credentials never enter the
    # build context.  COPY --chmod above makes it readable by UID 1002. \
    tar -xzf /opt/xdsh/build/python-site.tar.gz -C /opt/xdsh/python-site; \
    rm -rf /opt/xdsh/python-site/xdsh /opt/xdsh/python-site/xdsh-*.dist-info; \
    python -m pip install --no-cache-dir --no-compile --no-deps --upgrade \
        --target /opt/xdsh/python-site \
        /opt/xdsh/build/xdsh-0.2.2rc5-py3-none-any.whl; \
    rm -rf /opt/xdsh/build; \
    printf 'xdsh:x:%s:\n' "${XDSH_GID}" >> /etc/group; \
    printf 'xdsh:x:%s:%s:xdsh:/state/home:/bin/bash\n' \
        "${XDSH_UID}" "${XDSH_GID}" >> /etc/passwd; \
    ln -s "${DSH_CLI_ENTRY}" \
        /usr/local/bin/dsh; \
    test -x /bin/bash; \
    test "$(/usr/local/bin/node --version)" = "v22.22.3"; \
    python -c "import deepseek_harness, xdsh"; \
    xdsh-smoke --help >/dev/null; \
    xdsh-telegram-health --help >/dev/null; \
    xdsh-compaction-probe --help >/dev/null; \
    python -m xdsh.ops.rate_limit_probe >/dev/null; \
    dsh --version | grep -Fx "${DSH_RUNTIME_VERSION}"

USER ${XDSH_UID}:${XDSH_GID}
WORKDIR /workspace

STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-m", "xdsh.ops.telegram_health", "--max-age", "90"]

CMD ["python", "-m", "xdsh.telegram.service"]
