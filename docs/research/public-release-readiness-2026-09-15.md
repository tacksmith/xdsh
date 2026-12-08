# XDSH RC2 公开发布就绪审查 — 2026-09-15

## 结论与范围

建议先发布 RC2 兼容线，不以适配 DSH 0.1.5 为前置条件。本报告记录的扫描、文档导出和安装入口问题已修复；历史冻结包仍只作为历史证据。当前最终包已完成全新导出、归档、安装矩阵和 Ubuntu 1080 运行实例验收。

本轮起始内容是审查记录；后续修复在本地隔离目录完成，并在 Ubuntu 1080 测试 Bot 上验证候选代码。没有上传 GitHub、使用生产凭据或覆盖历史发布归档。

版本范围：XDSH `0.1.1rc2`（显示 `0.1.1-rc.2`），DSH runtime `0.1.1-rc.2`，独立版本的 Python SDK `0.1.1rc1`。许可文件为 Apache-2.0。版本固定不等于稳定性已经得到充分验证，不承诺兼容其他 DSH 版本。

## 原审查阻塞项及当前状态

### 1. 发布安全扫描跳过环境配置示例 — 已修复

位置：`src/xdsh/ops/release.py:37,180-182`；`scripts/verify_public_artifacts.py:64,216,236`。

两个扫描器按扩展名白名单扫描文本，`.env.example` 的最终扩展名是 `.example`，未被覆盖。此类文件恰是容易误填真实凭据的发布内容。

已复现：只在隔离副本的 `examples/telegram.env.example` 中放入合成的、能匹配现有 API-key 规则的测试字符串，然后重新 export、strict verify、build、archive verify，全部错误地通过。独立、不按后缀排除文本的扫描能检出该测试字符串；sdist 包含该文件。重新生成的 manifest 验证通过不能弥补扫描缺口。

这证明扫描器存在漏检，**不代表发现了真实凭据泄漏**。对正常干净导出的 178 个文本文件进行独立的有限凭据模式扫描，结果为零匹配；这也不等于完整安全审计。

修复验收：覆盖所有发布文本，包括环境示例和无扩展名文件；加入源导出与 wheel/sdist 两层拒绝测试，保留正常占位符通过测试，不输出匹配的秘密值。

### 2. 安装与模型接入路径不完整 — 已修复

- `docs/public/README.md:167` 和两份中文 README 的第 113 行引用 `PROVIDERS.md`，但 `src/xdsh/ops/release.py:321` 的文档导出清单缺少它。独立相对链接检查发现 6 处断链：根目录和 `docs/public/` 各三份 README。
- 英文 README 第 55 行、两份中文 README 第 65 行使用 `pip install 'xdsh[channels]==0.1.1rc2'`。本次读取官方 PyPI JSON 端点 `https://pypi.org/pypi/xdsh/json` 返回 `Not Found`，无法把它作为当前可用的首装入口。
- 当前公开矩阵已更新为 31 个测试文件、515 个导出测试；维护套件数量随环境变化，不作为 README 固定承诺。

修复验收：导出模型接入指南并检查所有相对链接；GitHub 首发提供经验证的源代码或 Release wheel 安装路径。发布 PyPI 可以另行授权，不应成为 GitHub 首发的必要条件。同步测试数量与适用范围，不承诺未经实测的平台支持。

### 3. 历史冻结包不等于当前实现 — 当前包需重新生成

`releases/publication-xdsh-0.1.1-rc.2/` 的两个归档仍与原 SHA256SUMS 一致，未损坏。但与本次干净包的 `xdsh/` 文件内容比较，当前包新增 11 个文件、修改 49 个、删除 0 个。

新增包括 providers、model gateway、配置 UI、Telegram provider setup、i18n、semantic、skill curator、efficiency audit、soak 和渠道命令模块。不能上传旧归档却宣称包含这些后续成果。

修复验收：保留旧归档作为历史证据；修复发布阻塞后，从选定源码重新生成不可变候选包、哈希、清单与对应测试记录。历史 RELEASE.json 中“仅剩发布授权”的结论只适用于当时快照，不能沿用为当前验收结论。

### 4. 当前发布包的真实验收 — 已完成（2026-09-22）

2026-09-15 的原始审查只通过 macOS Python 3.12 的本地测试、隔离模拟服务、构建及安装验证。安装矩阵的 doctor 使用 DSH 版本桩，不会启动真实 DSH；进度回压测试使用虚拟 Telegram RTT，不是 Telegram 网络测速。该限制属于历史候选，不应再用于描述当前最终包。

2026-09-22 已用最终 wheel/sdist 完成隔离安装与归档校验，并在授权 Ubuntu 1080 的 `xdsh-tg-rc2-test` 完成空闲窗口切换；容器运行中、重启次数为 0，Telegram heartbeat healthy，队列为空。GitHub CI 仍未在 GitHub 云端执行 Python 3.10–3.13 矩阵，这不阻塞本地 RC2 发布包，但不应表述为云端矩阵已通过。

验收方案已落地：使用专用状态目录和测试 Bot 验证安装、模型配置、心跳、首个响应路径和服务收发状态；没有连接历史主机，也没有读取生产凭据。本报告不授权外部 GitHub/PyPI 上传。

## 已完成验证

下表汇总同一次审查在手动推理强度切换前已完成的测试；切换后复核了导出断链、归档差异与候选 SHA256，没有把旧测试冒充重新运行。

| 检查 | 实际结果 | 边界 |
| --- | --- | --- |
| 维护树 pytest | 755 passed，30.51s | 允许 loopback 后完整通过；最初沙箱运行 748 passed / 7 skipped |
| 维护树 Ruff / mypy | 通过 / 154 source files | 静态检查，不是运行时兼容证明 |
| 干净导出与 strict verify | 178 文件，0 错误/警告 | 扫描盲点见问题 1 |
| 干净导出 fresh environment pytest | 173 passed，1.08s | 导出后的公开测试子集 |
| 干净导出 Ruff / mypy | 通过 / 108 source files | 独立环境 |
| wheel / sdist archive verify | 114 / 138 entries，通过 | 扫描盲点见问题 1 |
| wheel / sdist 全依赖 fresh pip install | 两者各 9 项检查通过 | doctor 为版本桩，未调用真实模型 |
| 二次导出与构建 | 两个包逐字节一致 | 本地可复现构建证据 |
| 429 probe | bounded_storm / queue_timeout 通过 | 模拟限流；验证取消与部分答案保留 |
| external security preflight | 5 组通过 | SSRF/私网、凭据/loopback、MIME/压缩炸弹、schema、资源上限 |
| progress backpressure | 通过 | 虚拟 6s、首进度 3s、最终答案保留；未使用 Telegram 网络 |
| shell syntax | 通过 | 两个 Docker 脚本及 WSL 安装脚本；不是 WSL 实装 |
| 独立发布内容检查 | 正常包零凭据模式匹配；6 处文档断链 | 有限正则检查，非完整安全保证 |

## 主要测试命令

在仓库根目录执行。下列路径属于本次隔离审查，不是发布目的地；pytest 重跑应换一个新的 basetemp 子目录。

```sh
REVIEW_ROOT="$PWD/artifacts/release-readiness-20260915-FlDRmO"

env LITELLM_LOCAL_MODEL_COST_MAP=True PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH=src TMPDIR="$REVIEW_ROOT" \
  .venv/bin/python -m pytest -q --basetemp="$REVIEW_ROOT/pytest-loopback-rerun"
.venv/bin/ruff check .
.venv/bin/mypy src tests scripts/verify_public_artifacts.py scripts/public_install_matrix.py

.venv/bin/python -m xdsh.ops.release verify "$REVIEW_ROOT/public" --strict
.venv/bin/python scripts/verify_public_artifacts.py "$REVIEW_ROOT/dist" --json
.venv/bin/python -m xdsh.ops.rate_limit_probe
.venv/bin/python deploy/docker/preflight-external-security.py
.venv/bin/python deploy/docker/preflight-progress-backpressure.py --root "$REVIEW_ROOT/progress-probe"

env -u PYTHONPATH PIP_CONFIG_FILE=/dev/null \
  PIP_INDEX_URL=https://pypi.org/simple PIP_EXTRA_INDEX_URL= \
  PIP_CACHE_DIR="$REVIEW_ROOT/pip-cache" LITELLM_LOCAL_MODEL_COST_MAP=True \
  PYTHONDONTWRITEBYTECODE=1 TMPDIR="$REVIEW_ROOT" \
  .venv/bin/python scripts/public_install_matrix.py "$REVIEW_ROOT/dist" \
  --keep "$REVIEW_ROOT/install-matrix-rerun" --json
```

公开测试从 `public/` 目录使用 `public-venv/bin/python -m pytest -q -p no:cacheprovider tests/unit` 执行；独立环境由 `uv sync --locked --all-groups --project .../public` 建立。构建使用 `uv build --offline --out-dir .../dist .../public`，缓存限定在仓库 `.uv-cache`。涉及 loopback 和官方包下载的检查在获得沙箱权限后通过，首次权限失败未计为产品失败。

## 候选与证据位置

本次隔离根目录：`artifacts/release-readiness-20260915-FlDRmO/`。

- `public/`、`dist/`：2026-09-15 历史候选导出与归档，保留用于审计，不是当前上传件。
- `reexport/`、`dist-reexport/`：二次导出与可复现构建证据。
- `inspect_public.py`：独立链接、有限凭据模式与 wheel 内容差异检查脚本。
- `audit-canary/`、`canary-export/`、`canary-dist/`：故意包含合成凭据形状的负向测试材料，**禁止发布**。

2026-09-15 历史候选 SHA-256（不可作为当前上传件）：

```text
e9b62a5252135dbe37772a414cbec0c37baa636747f374b3f11d6909fb4e1fa8  xdsh-0.1.1rc2-py3-none-any.whl
bc2bc72553836929f9714f42c055329b3ba9182bf5673f3f3fdb616793c08250  xdsh-0.1.1rc2.tar.gz
```

## 2026-09-15 截止时的下一步（已完成）

当时的唯一优先事项是修复发布扫描覆盖与回归测试、修复安装/文档、重新冻结 RC2 候选并进行真实验收；这些事项已在后续闭环中完成。新版 DSH 适配另行推进，不阻塞 RC2；GitHub、PyPI 上传仍需另行明确授权。

## 后续闭环（2026-09-22）

上述“仍需完成”是 2026-09-15 截止状态，不代表当前候选状态。后续已完成：

- 旧的 `releases/publication-xdsh-0.1.1-rc.2/` 保持原样，作为历史证据；其
  14-Skill 归档不再被当作当前发布物。
- 当前最终候选冻结在
  `releases/publication-xdsh-0.1.1-rc.2-final/`，公开导出 225 文件，
  wheel/sdist archive verifier、两归档 fresh-install matrix 以及两次
  `SOURCE_DATE_EPOCH` 构建均通过。
- 原始 2026-09-22 基线回归为 `1575 passed, 8 warnings`；公开 31 个测试文件为
  `527 passed`。后续 runtime-event fence 增量的最新结果见文末 2026-09-22 小节。
- 同一干净 wheel 已在授权 Ubuntu 1080 的 `xdsh-tg-rc2-test` 完成空闲窗口切换；
  Telegram heartbeat healthy，旧容器保留为回滚点。GitHub/PyPI 上传仍需明确的
  发布授权，本文件不把远端验证写成已公开发布。
- 最终切换后的只读核验再次确认：容器运行中、重启次数为 0，心跳 4.5 秒内，
  队列/运行中任务/近期待发送投递均为 0；安装包 134 个 XDSH 文件与冻结 wheel
  完全一致。`docker exec xdsh-doctor` 未加载服务进程的 secret 环境时出现的配置
  警告不代表 Bot 故障，服务入口和 Telegram `/doctor` 使用各自的受控环境。

## 2026-09-22 runtime-event fence 增量

在上述最终候选之后，XDSH 又补上了宿主侧事件来源闸门。实现位于
`src/xdsh/core/events.py`、`src/xdsh/runners/dsh_events.py` 和
`src/xdsh/runners/dsh.py`：每次成功启动的 runtime 获得
`(host_process, session_generation, launch_nonce)` 形式的不透明
`runtime_generation`；SDK 回调、子任务通知和结果型事件都沿用它，normalizer
先拒绝缺失/失配来源，再按 DSH session ID 与同代 `seq` 水位处理。它解决的是
XDSH 自己的旧事件覆盖风险，不是 RC2 wire 的跨进程 replay/resume/cancel。

新的不可变证据快照为
`releases/publication-xdsh-0.1.1-rc.2-final-20260922-r6/`：225 文件严格导出
通过，wheel/sdist archive verify 通过，两次固定 epoch 构建逐字节一致；全量
loopback pytest `1578 passed, 8 warnings`，mypy `223 files` 通过。Ubuntu 1080
空闲窗口原子切换已完成，Bot 镜像为
`xdsh-test:0.1.1-rc.2-runtime-event-gate-20260922`，心跳 `1.0s`、重启 `0`，
旧容器保留。聚焦闸门测试为 `67/67`；A8 真实跨进程 wire replay 仍是
`not_measured`，不应在论文、专利或发布说明中写成已完成。
