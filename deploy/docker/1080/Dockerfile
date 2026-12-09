# Ubuntu 1080 deployment image for XDSH 0.2.2rc5 / DSH 0.2.2-rc.5.
# Build context: this directory plus the xdsh wheel (see README.md).
# The base image is the host's existing 1080 runtime (Python 3.11, node_modules
# and OS libraries); the new venv and DSH runtime stay isolated from it.
FROM xdsh-test:opencode-go-20261024
USER root
ARG HTTP_PROXY
ARG HTTPS_PROXY
ARG NO_PROXY
COPY xdsh-0.2.2rc5-py3-none-any.whl /opt/xdsh/build/xdsh-0.2.2rc5-py3-none-any.whl
RUN curl -fsSL https://nodejs.org/dist/v24.23.0/node-v24.23.0-linux-x64.tar.gz -o /tmp/node24.tar.gz \
 && mkdir -p /opt/node-24 \
 && tar -xzf /tmp/node24.tar.gz -C /opt/node-24 --strip-components=1 \
 && rm -f /tmp/node24.tar.gz \
 && /opt/node-24/bin/node --version
RUN python3 -m venv /opt/xdsh/venv-0.2 \
 && /opt/xdsh/venv-0.2/bin/python -m pip install --no-cache-dir --upgrade pip wheel \
 && /opt/xdsh/venv-0.2/bin/python -m pip install --no-cache-dir \
      "/opt/xdsh/build/xdsh-0.2.2rc5-py3-none-any.whl[gateway,channels]" \
 && rm -rf /opt/xdsh/build
ENV PATH=/opt/node-24/bin:/opt/xdsh/venv-0.2/bin:/opt/dsh-0.2/node_modules/.bin:/usr/local/bin:/usr/bin:/bin
RUN mkdir -p /opt/dsh-0.2 \
 && cd /opt/dsh-0.2 \
 && /opt/node-24/bin/npm init -y >/dev/null \
 && /opt/node-24/bin/npm install --omit=dev --no-audit --no-fund @deepseek-ai/dsh@0.2.2-rc.5
# Node 24's npm blocks lifecycle scripts until approved. Rebuild once, then
# pre-seed the ABI-specific addon paths because the runtime cache may be on a
# noexec /tmp; TMPDIR below points at /state/tmp.
RUN cd /opt/dsh-0.2 \
 && /opt/node-24/bin/npm install-scripts approve --all \
 && /opt/node-24/bin/npm rebuild
RUN SRC=/opt/dsh-0.2/node_modules/node-addon-require-builtin-linux-x64-gnu/prebuilt/linux-x64-gnu-napi-v9.node \
 && BASE=/opt/dsh-0.2/node_modules/node-addon-require-builtin/build \
 && mkdir -p "$BASE/nodeabi/node-v137-linux-x64-gnu" "$BASE/napi/napi-v9-linux-x64-gnu" \
 && cp "$SRC" "$BASE/nodeabi/node-v137-linux-x64-gnu/require_builtin.node" \
 && cp "$SRC" "$BASE/napi/napi-v9-linux-x64-gnu/require_builtin.node" \
 && chmod 755 "$BASE"/nodeabi/node-v137-linux-x64-gnu/require_builtin.node \
              "$BASE"/napi/napi-v9-linux-x64-gnu/require_builtin.node
RUN PYTHONPATH=/opt/xdsh/venv-0.2/lib/python3.11/site-packages \
      /opt/xdsh/venv-0.2/bin/python -c \
      "import xdsh; assert xdsh.__version__ == '0.2.2rc5', xdsh.__version__" \
 && /opt/node-24/bin/node /opt/dsh-0.2/node_modules/@deepseek-ai/dsh/lib/bin.js --version \
 && /opt/xdsh/venv-0.2/bin/xdsh-smoke --help >/dev/null \
 && /opt/xdsh/venv-0.2/bin/xdsh-telegram-health --help >/dev/null
COPY --chmod=0555 opencode-go-entry.py /opt/xdsh/opencode-go-entry.py
ENV PYTHONPATH=/opt/xdsh/venv-0.2/lib/python3.11/site-packages \
    TMPDIR=/state/tmp \
    XDSH_DSH_HOME=/state/dsh-home-0.2 \
    DSH_HOME=/state/dsh-home-0.2 \
    XDSH_DSH_RUNTIME_COMMAND="/opt/node-24/bin/node /opt/dsh-0.2/node_modules/@deepseek-ai/dsh/lib/bin.js --profile sdk" \
    XDSH_DSH_PLUGIN_COMMAND=/opt/dsh-0.2/node_modules/.bin/dsh \
    XDSH_PROVIDER_STREAM_IDLE_SECONDS=300 \
    XDSH_DSH_STREAM_IDLE_TIMEOUT_SECONDS=330
USER 1000:1000
