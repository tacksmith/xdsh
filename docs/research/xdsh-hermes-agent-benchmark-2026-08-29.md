# XDSH / Hermes Agent Benchmark Pilot

**核查与运行日期：2026-08-29**

这是一轮可审计的纵向 pilot，不是官方 leaderboard 分数。题目正文、答案、
reference solution、隐藏测试和历史轨迹没有进入 Git 仓库，也没有挂载到 agent
容器。仓库只保留题目 ID、来源链接和输入哈希，见
[`agent-benchmark-manifest.json`](agent-benchmark-manifest.json)。3090 上的题目
staging、工作区、DSH/Hermes home 和结果均位于 `~/.xdsh/benchmarks/`。

## 结论

1. 在本轮 3 个 Terminal-Bench 2.0 题目中，XDSH 和 Hermes 都完成了同一个日志
   汇总题并通过官方测试；两者都在 regex 与 SQLite 二进制恢复题上触发了有界
   超时。按“任务完成”计，双方都是 **1/3**；按实际执行官方 grader 的两题计，
   双方都是 **1/2（50%）**。这只是小样本观察，不能外推总体 agent 智力。
2. 唯一共同通过题的本次运行中，Hermes 用时 **53.248 s**，XDSH 用时
   **74.064 s**；Hermes 记录的输入/输出合计为 **12,031 tokens**，XDSH 为
   **14,355 tokens**。这是本次 ARK 路由和启动状态下的效率差异，不是稳定排名。
3. 两个超时都是真实的长链失败，而不是把进程存活误记成成功：regex 在
   300 秒上限后没有产物；SQLite 在 360 秒上限后也没有产物。Hermes 的临时
   容器还分别花了约 188.6 s / 220.2 s 才完成清理，这属于容器生命周期问题，
   不应算作模型解题时间。
4. 当前证据足以验证“同一模型路由、题目隔离、官方 grader、超时与聚合指标”
   这条测量链路；不足以宣称 XDSH 或 Hermes 在 SWE、浏览器、研究、多模态等
   能力上谁更强。下一优先事项是取得可用的 Harbor 任务镜像并完成一个真正
   相同环境的分层 pilot。

## Benchmark 选择与覆盖

首轮以 Terminal-Bench 2.0 为可执行切片。Harbor 文档把它定义为终端 agent
评测的官方 harness，入口是
[`harbor run`](https://www.harborframework.com/docs/tutorials/running-terminal-bench)；
任务仓库在
[`harbor-framework/terminal-bench-2`](https://github.com/harbor-framework/terminal-bench-2)。
它能直接观察终端、文件、调试和长链工具闭环，最贴近当前 XDSH/Hermes 的共同
能力面。

全面矩阵已在
[`agent-benchmark-catalog.md`](agent-benchmark-catalog.md) 登记，当前状态如下：

| 能力面 | Benchmark | 本轮状态 | 不能运行的原因 |
|---|---|---|---|
| 终端/文件/调试 | Terminal-Bench 2.0 | **pilot：3 题，2 题有 grader 结果** | 官方 task image 拉取遇到 registry mirror HTTP 403；本轮使用同一缓存基础镜像和手工审计的确定性 fixture，不能冒充完整 Harbor 环境 |
| 真实代码修复 | SWE-bench Verified / Live | 待接入 | 需要 repo-container、固定 commit 和隐藏 grader；数据字段中的 patch/test_patch 必须留在 grader 侧，参见 [官方数据指南](https://www.swebench.com/SWE-bench/guides/datasets/) |
| 多轮 API/政策/错误恢复 | τ³-bench 1.0.1 | 待接入 | 需要 simulator、policy 和 reward adapter；版本必须固定，参见 [官方仓库](https://github.com/sierra-research/tau2-bench) |
| 函数调用/多步工具 | BFCL V4 Agentic | 待接入 | 需要 schema executor；expected calls 和 AST reference 不得进入 prompt，参见 [官方数据说明](https://github.com/EnlightenedAI/BFCL/blob/main/berkeley-function-call-leaderboard/bfcl_eval/data/README.md) |
| 动态网页/浏览器 | Gaia2 mini、BrowserGym/WebArena Verified | N/A | 尚无同一隔离浏览器/simulator adapter；不把 N/A 当失败。来源：[Gaia2](https://huggingface.co/datasets/meta-agents-research-environments/gaia2)、[BrowserGym](https://github.com/ServiceNow/BrowserGym)、[WebArena](https://github.com/web-arena-x/webarena) |
| 桌面 GUI | OSWorld-V2 | N/A | 需要一次性 VM/桌面控制，不使用生产桌面；来源：[OSWorld](https://github.com/xlang-ai/osworld) |
| 多环境 agent | AgentBench | 资料登记 | 需要其 8 环境的独立 adapter；来源：[THUDM/AgentBench](https://github.com/THUDM/AgentBench) |
| 加密/受限研究题 | BrowseComp、GAIA、HLE | 暂缓 | 题目加密或 gated，不在未经授权时下载明文；只记录数量/hash |

## 题目与反污染边界

本轮从官方 Terminal-Bench 2.0 仓库取得了三个 task-only 输入：

| task ID | 领域 | agent 可见内容 | 不可见内容 |
|---|---|---|---|
| `regex-log` | 正则/文本文件 | `instruction.md`、`task.toml`、空 workspace | `tests/`、参考解、grader 输出 |
| `log-summary-date-ranges` | 日志统计/文件生成 | `instruction.md`、`task.toml`、官方确定性日志生成器生成的输入日志 | `tests/`、expected 值、grader 输出 |
| `sqlite-db-truncate` | 二进制调试/数据恢复 | `instruction.md`、`task.toml`、官方 `trunc.db` 输入 | `tests/`、expected 行、参考解 |

每个输入文件的 SHA-256 和官方来源 URL 只写入 manifest。grader 单独挂载到
无网络、只读、capability-dropped 的 sidecar，并且只输出整体通过/失败。没有
保存题目答案、完整模型文本、工具参数/结果、canary 或历史成功轨迹。

本地 benchmark runner 的 hermetic gate 为 **252/252 tests**，Ruff、严格 mypy
和 credential-free external security preflight 均通过。

## 统一运行协议与已知偏差

- **模型**：两套系统都显式指定 `ark-code-latest`。这是本次 benchmark 的
  归一化 override；3090 LiteLLM `/model/info` 的当前静态列表没有这个 ID，
  但 Anthropic Messages 和 OpenAI-compatible 请求都由 loopback gateway 返回
  200，说明该路由由网关的动态映射接受。不能把它描述成两套产品当前的全局
  默认值。
- **XDSH**：官方 DSH Python SDK / rc.2 JSON-RPC，provider
  `litellm-anthropic`，现有 Anthropic Messages Cordis，显式 rc.2 runtime。
- **Hermes**：官方 `nousresearch/hermes-agent:v2026.8.18`，独立
  `HERMES_HOME`，`custom:xdsh-benchmark` 指向同一 LiteLLM 的
  `/v1/chat/completions`，工具集限定为 `terminal,file`。
- **容器**：UID 1002、只读 root、drop all capabilities、
  `no-new-privileges`、8 CPU / 8 GiB、一次性 workspace/home；只使用
  `benchmark-placeholder` 占位 key。为让两个 agent 访问 3090 loopback
  LiteLLM，本轮使用 `--network host`，因此这是 pilot 的已知暴露面，不是最终
  生产隔离方案。
- **镜像可用性复核（3090 重启后）**：公开的
  `python:3.13-slim-bookworm` 基础镜像可以拉取；Terminal-Bench 任务声明的
  `alexgshaw/*:20251031` 完整镜像仍经配置的 registry mirror 返回 HTTP 403。
  因此本轮没有把基础镜像成功误报成 Harbor 官方 task image，后续仍需取得并
  锁定完整 task image digest 才能做正式同环境对测。
- **预算**：regex 300 s；日志汇总双方均为 8,192 max tokens（任务远早于
  上限结束）；SQLite 双方均为 16,384 max tokens / 360 s。Hermes CLI 的
  teardown 可能在进程收到 timeout 后继续，故另记录“策略上限”和“实际墙钟”。
- **工具面偏差**：XDSH 的 Cordis 还挂载 Todo、filesystem search、jobs 等
  官方能力，Hermes pilot 只开 terminal/file；结果因此是产品切片比较，不能
  当作纯模型 A/B。

## 实测结果

### 控制组（不计入 Terminal-Bench 分数）

| 系统 | 控制 | 结果 | 时间 | 其他聚合证据 |
|---|---|---:|---:|---|
| XDSH | 官方四案例 smoke：one task / multi-turn / tool / cancel | **4/4** | 3.541 / 4.205 / 4.421 / 8.346 s | 结构化 `text/tool_start/tool_result/usage/finish` 事件均可见 |
| Hermes | 独立无工具 one-shot control | **1/1** | 20.147 s | 1 API call，13,105 input / 45 output tokens |

Hermes 的 multi-turn、tool、cancel 控制案例尚未用同一 CLI harness 重跑，故这三
项记为 N/A，而不是推断失败。

### Terminal-Bench pilot

| task | XDSH | Hermes | 官方 grader / 可比结论 |
|---|---|---|---|
| `regex-log` | 300.130 s 到时；0 tool；0 workspace 文件；`finish=exception` | 300 s 策略上限；退出清理后墙钟 488.577 s；无 usage/产物 | 未评分（双方没有可评产物）；双方均 timeout |
| `log-summary-date-ranges` | **通过**；74.064 s；10,692 in / 3,663 out；7 structured tool calls；8 usage steps；165 文件 | **通过**；53.248 s；10,163 in / 1,868 out；7 API calls；165 文件 | 官方 `test_summary_file_exists` 与 `test_summary_structure_and_counts` 均通过；正确性打平，单次效率 Hermes 较快 |
| `sqlite-db-truncate` | 360.037 s 到时；1 retry；4 tool calls；保留 173 字符 partial 统计；无 `recover.json` | 360 s 策略上限；实际墙钟 580.197 s；无 usage/`recover.json` | 官方 `test_json_data` 对双方均失败；双方未完成 |

`succeeded` 字段只表示 runner 收到明确 complete reason，不能替代 grader。此前
一次 8,192-token SQLite 探索运行收到 `max-tokens`，但没有产物；benchmark runner
现已把 `max-tokens`、`guarded` 等 bounded stop 正确标为非成功，避免把终止误报
成通过。

### 数量化汇总（仅本 pilot）

| 指标 | XDSH | Hermes | 解释 |
|---|---:|---:|---|
| 任务完成（3 题） | 1/3 = 33.3% | 1/3 = 33.3% | timeout 算未完成；regex 无 grader |
| 有实际 grader 的通过率 | 1/2 = 50% | 1/2 = 50% | 只对 log-summary 与 SQLite 计分 |
| 共同通过题时间 | 74.064 s | 53.248 s | Hermes 本次快约 28.1%，样本 n=1 |
| 共同通过题 tokens | 14,355 | 12,031 | Hermes 少约 16.2%；provider cache/CLI 计量口径仍不同 |
| 真实 timeout 题 | 2/3 | 2/3 | 不能区分是模型、工具面、任务环境还是 lifecycle |

## 解释、风险与下一步

### 可以据此确认的事

- 两套系统确实调用了同一个 `ark-code-latest` loopback route，而不是各自的
  生产默认模型。
- XDSH 的聚合 runner 能在超时前保留结构化事件、retry 计数和 partial 长度；
  不需要读取 stdout 猜事件。
- Hermes 在这次成功任务上有较低 token/墙钟开销，但没有足够重复次数形成
  稳定效率结论。

### 不能据此确认的事

- 不能把 1/3 视为 Terminal-Bench 官方总分，也不能将手工复现环境与 Harbor
  leaderboard 横比。
- 不能从 regex/SQLite 的共同 timeout 断定两个模型能力相同；两个任务都可能
  受 task image、工具策略、模型循环和网关延迟影响。
- 不能把当前“XDSH 4/4 smoke”与“Hermes 1/1 one-shot”合并成一个分数；控制
  集并不相同。

### 唯一下一优先事项

在 3090 上取得并锁定 Harbor/Terminal-Bench 官方 task image（或可验证的等价
镜像 digest），实现一个 runner-neutral Harbor adapter：同一任务、同一工具
白名单、同一 timeout/token/网络策略，对 XDSH 与 Hermes 各跑至少 10 个分层
任务并重复 3 次；随后按同一 adapter 顺序接入 SWE-bench、τ³-bench 和 BFCL。
在该门槛完成前，不增加综合“能力总分”，也不把 N/A 项伪装成零分。

## 可复跑入口

本地代码新增了聚合-only CLI（不会把 prompt、答案或模型文本写入结果）：

```bash
uv sync --all-groups
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/mypy src tests

# 在一次性、隔离容器内调用；路径和凭据必须是测试专用值
xdsh-benchmark-task \
  --prompt-file <staged-instruction.md> \
  --workspace <isolated-workspace> \
  --dsh-home <isolated-dsh-home> \
  --output <aggregate-result.json> \
  --session-id <fresh-id> \
  --model ark-code-latest \
  --provider litellm-anthropic \
  --max-tokens 16384 \
  --task-timeout 360
```

3090 的实际题目与结果仍在 `~/.xdsh/benchmarks/terminal-bench-2/`，包括
`regex-log`、`log-summary-date-ranges`、`sqlite-db-truncate` 的 task-only
输入和隔离运行目录。生产 `xdsh-telegram`、生产 Hermes 容器、LiteLLM 配置和
所有 `~/.xclaude` 路径均未修改、未重启、未读取凭据。
