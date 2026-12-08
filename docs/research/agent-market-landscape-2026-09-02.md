# XDSH 与常见 Agent 的横向比较

**快照日期：2026-09-02**  
**用途：** 为 XDSH 的定位、发布说明和后续优先级提供一个可复核的市场
比较。本文比较的是产品控制面和工程成熟度，不是模型智力排名。

## 结论

XDSH 目前不是所有场景的替代品，而是一个定位清楚的“安全、可自托管、多
渠道的 DSH 产品壳”。在共享服务器或不完全可信的代码任务中，它的长任务
保护、部分结果保留、审计链、loopback/容器边界和 Telegram 进度体验是明显
优势；在原生工具数量、多通道成熟度、跨进程原生续话、模型供应商自由度和
社区生态方面，Hermes、OpenHands 或专注终端的头部工具更强。

按下文公开权重的控制面评分，XDSH 为 **78.5/100**。这个分数的正确解读
是“当前发布候选的工程能力组合”，不是任务成功率、答案质量、SLA、成本或
安全认证。与另一套权重相差小于约 3 分时，应视为同一梯队，而不是精确排名。

## 对本次短板反馈的工程核对（2026-09-02）

反馈中指出的四项风险有三项是有效的产品缺口，另一项已经在本 checkout
中完成了第一轮缓解：

| 反馈点 | 核对结果 | 当前处理与边界 |
|---|---|---|
| 模型耦合、工具能力差异 | **有效，已缓解** | `ModelProfile` 保留 supported/unsupported/unknown 三态；生产 selector 可显示 `settings.json` 中明确声明但被 LiteLLM `/model/info` 隐藏的 route，且用有界执行 probe 标记健康。RC2 不伪造通用 tool-calling fallback，直接 OpenAI-compatible provider 仍是后续版本。 |
| XDSH 到 DSH 插件的调用路由 | **有效，安全路由闭环已完成，RC2 原生能力仍受限** | `/plugins` 读取一次性一致的官方 profile inventory；安装/移除/同步有审批。可选 direct gateway 必须通过 `xdsh-plugin-invoke-v1` 握手并准确声明 package；稳定 reason code 区分 direct、agent-tool、unavailable 与 invalid，结果脱敏且限长。RC2 stdio JSON-RPC 仍没有 Host invocation method；无 authenticated typed gateway 时保持 fail-closed，不把命令拼成 prompt。 |
| 大规模记忆检索 | **有效，有界本地方案已闭环** | SQLite FTS5 采用 bounded AND-first、有限 OR/拼写近似候选、至少两个词覆盖和确定性排序，保留 chat/session scope、脱敏与 retention 上限；批准的 MEMORY 事实也使用有界词法容错。`/memory index` 提供无内容容量诊断。没有引入向量服务或额外凭据；真正语义 embeddings 仍是未来可选、显式授权的 adapter。 |
| 开源生态与上手门槛 | **有效，已补齐发布材料但仍需社区验证** | 三语 README、兼容矩阵、`xdsh-setup`、doctor、settings 示例和可复现发布检查已在仓库；第三方插件/教程/公开重复 benchmark 仍不是代码一次提交就能填满的生态变量。 |

因此本次工程迭代的目标是“消除静默失败、把未知状态显式化、给用户安全的
扩展入口”，而不是宣称 RC2 已经拥有 Hermes 的全部原生广度。剩余最高价值
工作是：在不改变 RC2 稳定契约的前提下，等待或接入带版本/能力协商的官方
DSH Host adapter，再为 direct plugin invocation 和更广 provider 路径补上
真实适配器与负向测试。

最简决策：

1. 需要成熟的单机编码体验：优先 Claude Code、Codex CLI 或 Aider。
2. 需要长期运行的自托管多渠道 Agent：优先 Hermes；若安全边界、可审计性
   和受控队列更重要，XDSH 是更保守的选择。
3. 需要可编排 SDK、工作区沙箱和 Web 控制台：优先 OpenHands；XDSH 更轻量，
   但能力面窄一些。
4. 需要把本地模型和任意 OpenAI-compatible 路由混用：Aider、OpenHands、
   Hermes 当前更灵活；XDSH 首个稳定线仍固定在 LiteLLM 的 Anthropic Messages
   路径。

## 比较边界与证据等级

### 纳入的产品

选择标准是：公开记录了 agent loop、工具执行或扩展机制，并且能和 XDSH
在“任务执行”层面形成可比关系。纳入 Claude Code、Codex CLI、Gemini CLI、
Aider、OpenHands、Hermes 和 OpenClaw。它们覆盖终端 coding、SDK/服务端、
多渠道 gateway 和开放模型路由等不同产品形态；因此表格不能被理解为同类
产品的单一排行榜。

Cursor、GitHub Copilot、Devin 等 IDE 或云端产品没有硬塞进同一分数：它们的
主要价值在托管模型、IDE 工作流或云端执行，缺少与 XDSH 相同的可自托管运行
时边界。需要评估这些产品时，应另建“IDE/云端开发”指标，而不是把缺失的
自托管能力当成零分。

### XDSH 的当前基线

- 当前 checkout 和 RC2 发布候选为 `0.1.1-rc.2`，兼容 DSH
  `0.1.1-rc.2`；本地回归为 **630 passed, 1 skipped**（唯一 skip 是测试沙箱
  不允许 loopback listener）。版本和架构见 [README](../../README.md) 与
  [HANDOFF](../../HANDOFF.md)。
- 当前源码命令目录为 37 项（含 `/language`），内置 runner-neutral Skill 为 14 项；最新
  production 读回记录曾使用 35 项菜单，因此“36”是 checkout/catalog 数，
  不是未经重新读回的线上 Bot 数。这个差异不影响下表能力判断，但应在发布
  前重新做一次 Bot API readback。
- DSH 通过官方 Python SDK/JSON-RPC 接入；XDSH 已验证结构化事件、命名会话、
  FTS5 搜索、上下文压缩、fallback、run guard、durable jobs/outbox、队列策略、
  Skill 审批式演化、受限 Web/MCP/browser 和 native-safe media 边界。DSH RC2
  没有原生跨进程 resume、protocol-level cancel 和完整 Host 命令面，这些不
  用 prompt 文本伪造。
- 首个公开线仍使用 LiteLLM Anthropic-compatible gateway；provider/model
  selector 默认以 live metadata 为基础，但生产配置可通过显式、无凭据的
  settings 声明补充被 `/model/info` 隐藏的 route，再由 bounded probe 标记
  健康。直接 OpenAI-compatible provider 仍是后续工作。生产安全边界默认
  fail-closed，凭据只通过环境变量引用。

### 证据等级

- **A：** XDSH 本地或隔离 live 验证；
- **B：** 固定源码、测试或 release artifact；
- **C：** 竞争项目的官方文档/官方仓库，证明能力契约但不证明某个用户的
  配置已经启用。

竞争项目的分数主要是 C 级证据；XDSH 的分数同时使用 A/B。因此这是一份
“能力成熟度估计”，不是对每个产品运行同一任务后的统计结果。

## 量化方法

每个维度按 0–5 分评估：

| 分数 | 含义 |
|---:|---|
| 0 | 不存在或明确不支持 |
| 1 | 仅概念/实验，用户无法稳定使用 |
| 2 | 窄幅可用，主要依赖手工或外部拼装 |
| 3 | 可运行且有基本控制，但覆盖有限 |
| 4 | 成熟、可配置，有较强官方或 live 证据 |
| 5 | 广泛、成熟、跨场景，并有强实证 |

权重固定为：coding 20%、工具/扩展 15%、context/session/memory 15%、长任务
可靠性 15%、渠道/UI 10%、模型/provider 10%、安全/审批/隔离 10%、部署/运维
5%。计算式为 `Σ(维度分 × 权重) / 5`，结果四舍五入到 0.1 分。

### 控制面矩阵（0–5 分）

| 产品 | Coding | 工具/扩展 | Context/会话 | 长任务/恢复 | 渠道/UI | Provider | 安全/隔离 | 运维 | 加权总分 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **XDSH + DSH RC2** | 3.5 | 3.2 | 4.2 | 4.6 | 4.0 | 3.5 | 4.6 | 4.3 | **78.5** |
| Claude Code | 4.8 | 4.7 | 4.3 | 4.2 | 4.2 | 3.7 | 4.3 | 3.5 | **86.7** |
| OpenHands | 4.6 | 4.8 | 4.3 | 4.2 | 3.8 | 4.4 | 4.6 | 4.4 | **88.3** |
| Hermes | 4.3 | 4.8 | 4.6 | 4.3 | 4.8 | 4.6 | 3.9 | 4.1 | **89.0** |
| OpenClaw | 3.8 | 4.6 | 4.4 | 4.1 | 4.8 | 4.2 | 3.8 | 4.1 | **84.2** |
| Codex CLI | 4.5 | 4.3 | 4.0 | 4.2 | 2.7 | 3.0 | 4.7 | 4.0 | **80.3** |
| Gemini CLI | 4.3 | 4.4 | 4.1 | 3.8 | 2.7 | 3.2 | 4.3 | 3.8 | **78.3** |
| Aider | 4.5 | 3.2 | 3.8 | 3.2 | 2.1 | 4.8 | 3.0 | 2.8 | **71.2** |

分数不代表“哪个模型更聪明”。例如，Aider 的 provider 分数高，是因为官方
文档明确支持大量云端、本地和 OpenAI-compatible 模型；这不意味着它在同一
模型上一定比其他产品答得更好。Hermes 的渠道和工具分数高，是因为官方文档
记录了多消息面、工具集、cron、delegation 和 MCP；其安全分数没有给满，是
因为能力越广，默认配置、凭据和主机终端的 blast radius 也越大。

## 各产品的可核对事实与限制

### XDSH + DSH RC2

**相对强项**

- runner-neutral 事件和单卡进度把 text、reasoning、tool、todo、usage、retry、
  guard、finish 等状态统一投影；取消或受 guard 保护时保留 partial 结果。
- 有明确的任务预算：重复工具、连续失败、retry、token、停滞和总时长均有
  边界；durable jobs、lease、outbox、unknown/manual-review 语义避免盲目重跑
  有副作用的任务。
- DSH_HOME、工作区、会话和凭据边界独立；容器默认非 root、只读 rootfs、
  drop capabilities、no-new-privileges，外部 Web/MCP/browser/media 先过
  SSRF、MIME、schema、压缩炸弹和资源上限检查。

**限制**

- RC2 的官方 wire 控制面较窄：跨进程原生续话、协议级 cancel、部分 Host-only
  命令和完整 native 多模态仍不可宣称支持。
- 当前原生 coding 工具和渠道面小于 Hermes/OpenHands；其他 provider 仍要
  经过 LiteLLM Anthropic 路径，不能把 catalog 中的模型 ID 自动当成可用。
- 可靠性和安全是 XDSH 的控制面优势，不等于 DSH agent 的任务正确率优势。

### Claude Code

官方概览明确列出读取代码库、编辑文件、运行命令，以及 terminal、IDE、桌面
和 web surface；同一产品还提供 MCP、CLAUDE.md/auto memory、skills、hooks、
并行 subagents、Agent SDK、scheduled routines 和 chat channels。官方权限文档
还定义了按工具和路径细分的 allow/ask/deny 规则与 sandbox 交互。见
[overview](https://code.claude.com/docs/en/overview)、
[permissions](https://code.claude.com/docs/en/permissions) 和
[memory](https://code.claude.com/docs/en/memory)。

因此它在单仓库 coding、扩展和跨 surface 体验上得分高；但它是以 Anthropic
产品和账号体系为中心的商业服务，不能直接等同于 XDSH 这种可控制的自托管
gateway。第三方 provider 支持也随 surface 不同，不能按“任意模型”计满分。

### Codex CLI

官方仓库把它定位为 terminal coding agent，并公开 Apache-2.0 代码；其
app-server 文档定义 JSON-RPC thread/turn/item 事件、审批和 sandbox 策略，
Python SDK 还提供 stream、steer 和 interrupt。见
[官方仓库](https://github.com/openai/codex)、
[app-server](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md)。

它的安全和程序化控制面强，coding 也成熟；短板是渠道主要集中于 terminal/TUI/
app-server/IDE，provider 仍明显以 OpenAI 生态为中心，不是现成的 Telegram
多租户产品。XDSH 的长任务账本和多渠道体验更贴近常驻服务，而 Codex 的
JSON-RPC/app-server seam 更适合开发者自行编排。

### Gemini CLI

官方仓库记录了开源 terminal agent、shell/file/web/search、MCP、checkpoint、
JSON/stream-JSON 输出和 GitHub Action；官方 sandbox 文档覆盖 Seatbelt、
Docker/Podman 等隔离方式及 approval modes。见
[仓库](https://github.com/google-gemini/gemini-cli)、
[sandbox](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/sandbox.md)、
[configuration](https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/configuration.md)。

它在开源终端工具和 sandbox 上很强，且较容易脚本化；渠道和常驻任务产品面
不如 XDSH/Hermes，模型路由主要围绕 Google/Vertex/API 配置，跨 provider 的
中立性也不如 Aider/Hermes。

### Aider

官方项目聚焦 terminal pair programming，提供 repo map、git 自动提交/撤销、
lint/test、图片/网页/语音输入，并明确支持云端、本地、Ollama 和
OpenAI-compatible 模型。见 [仓库](https://github.com/Aider-AI/aider)、
[LLM 配置](https://aider.chat/docs/llms.html)、
[repo map](https://aider.chat/docs/repomap.html) 和
[Git 集成](https://aider.chat/docs/git.html)。

所以 Aider 的“改代码—测试—提交”路径非常直接，provider 自由度最高之一；
它不是 durable gateway，缺少 XDSH/Hermes 那种多渠道队列、租约、审计和长期
后台任务，因此不应只用 coding 分数比较。

### OpenHands

官方文档把 Agent Canvas、Python Software Agent SDK、REST/WebSocket Agent
Server 和 sandbox server 分开描述；SDK 支持一次性、例行和多 agent 任务，
workspace 可放在 Docker/Kubernetes。插件可以打包 skills、hooks、MCP、agents
和 commands。见 [介绍](https://docs.openhands.dev/overview/introduction)、
[SDK](https://github.com/OpenHands/software-agent-sdk/blob/main/README.md)、
[runtime](https://docs.openhands.dev/openhands/usage/architecture/runtime) 和
[plugins](https://docs.openhands.dev/sdk/guides/plugins)。

它的可编排性、沙箱和服务端能力非常完整，适合团队平台化；部署组件多、运维
成本高于 XDSH。许可证也不能一概而论：核心仓库与 SDK 的开源范围和 enterprise
目录不同，采用前必须逐项审查，而不能把整个生态简单称为同一种许可证。

### Hermes

官方文档将 Hermes 定位为 self-improving agent，列出 20+ messaging surfaces、
60+ built-in tools、cron、delegation、skills、MCP、web/browser/media，并提供
多种 terminal backend（包括 Docker、SSH 等）。其 memory 文档描述 bounded
USER/MEMORY 与 session FTS5，cron 文档描述 durable execution ledger 和多种
投递目标。见 [文档首页](https://hermes-agent.nousresearch.com/docs/)、
[tools](https://hermes-agent.nousresearch.com/docs/user-guide/features/tools/)、
[memory](https://hermes-agent.nousresearch.com/docs/user-guide/features/memory/)
和 [cron](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron/)。

Hermes 在多渠道、工具广度、自主自动化和 provider 选择上领先 XDSH；代价是
更大的配置和权限 blast radius，且“官方文档宣称的自我提升”是 context/skill
演化机制，不是模型权重自动训练。XDSH 的 approval-first evolution、默认
fail-closed 和任务 guard 更保守，适合共享 3090 的受控场景。

### OpenClaw

OpenClaw 的官方安全文档强调 loopback 默认、pairing/allowlist、DM scope 和
security audit；channel 文档采用 core + plugin 的多渠道策略，session 文档
提供 history/list/search/spawn/yield/subagent 生命周期。见
[security](https://docs.openclaw.ai/gateway/security)、
[channels](https://docs.openclaw.ai/channels) 和
[sessions](https://docs.openclaw.ai/cli/sessions)。

它是强多渠道 gateway 参照，适合消息驱动自动化；但相对 XDSH 的 DSH coding
路径，原生软件工程工具和可复核的 RC2 事件契约不是同一重点。安全能力必须
以实际 allowlist、插件来源和部署参数复核，不能仅凭“有 audit”给满分。

## 已有同模型实测能说明什么

仓库已有一轮 answer-free 的 XDSH/Hermes pilot，双方显式使用同一
`ark-code-latest` 路由、隔离 workspace 和受限工具面。3 个 Terminal-Bench
题目中，双方都完成并通过同一个日志汇总题；双方都在另外 2 题触发有界超时。
共同通过题的单次样本为 XDSH 74.064 秒、Hermes 53.248 秒，Hermes 少约 16.2%
输入/输出 token（计量口径仍有差异）。这只能说明该 pilot 中的一个效率样本，
不能推导总体胜率或模型能力排名。完整边界见
[benchmark pilot](xdsh-hermes-agent-benchmark-2026-08-29.md) 和
[题目目录](agent-benchmark-catalog.md)。

同理，XDSH 的 **630 passed** 是产品层回归，不是“630 个任务胜过竞品”；
竞品没有在同一仓库、同一容器和同一隐藏 grader 下跑过这套测试。

## 场景化判断

| 场景 | 更合适的选择 | XDSH 的位置 | 原因 |
|---|---|---|---|
| 单机仓库开发、快速改码 | Claude Code / Codex CLI / Aider | 次选；若需要消息入口则上升 | 这些产品的 coding loop、编辑器/终端反馈或 repo-map 更成熟 |
| 3090 上的 Telegram 常驻 coding | **XDSH 或 Hermes** | **安全和队列控制优先时首选** | XDSH 的 durable guard/outbox/审计更明确；Hermes 的工具和渠道更广 |
| 多渠道个人自动化 | Hermes / OpenClaw | 次选 | Hermes/OpenClaw 原生 channel、cron、delegate 面更大 |
| 团队平台、REST/WebSocket、沙箱 | OpenHands | 轻量替代 | OpenHands 编排面更完整；XDSH 部署和审计面更小 |
| 任意本地/云端模型混用 | Aider / OpenHands / Hermes | 当前受限 | XDSH 首个稳定线仍经 LiteLLM Anthropic-compatible route |
| 不可信代码、共享主机、需人工审批 | **XDSH** | **最有差异化** | 任务 guard、partial preservation、权限/网络/媒体边界和 approval-first 演化 |

## 对 XDSH 的客观结论与优先级

### 已经具备竞争力的点

1. **可靠性控制面：** 目前是产品差异化最强的部分；它能把“卡住、重复
   重试、超预算、取消、发送不确定”变成可观察且可恢复的状态。
2. **安全可运维性：** 默认最小权限、loopback、隔离 DSH_HOME、内容无关审计
   和回滚，使它更适合共享 3090，而不是只适合开发者自己的笔记本。
3. **消息端体验：** Telegram 上的 session/model/reasoning/thinking、Todo、
   工具聚合、Markdown、队列和后台任务已经形成完整纵向切片。

### 仍然拉低总分的点

1. DSH RC2 的官方控制面限制了原生 resume、cancel、Host command 和部分
   多模态能力；必须等官方接口，不能靠猜 stdout 补齐。
2. Web/MCP/browser/media 目前是受限安全边界，真实 provider/server 需要
   单独启用和验收；不要把“接口存在”写成“开箱即用”。
3. 多模型 capability negotiation 和安全的可选 direct plugin gateway 已有
   契约与负向测试；直接 OpenAI-compatible、RC2 原生 Host 调用以及更多消息
   渠道的真实平台验收仍需后续版本，这是 XDSH 与 Hermes/OpenHands 的广度差。
4. 社区生态、第三方模板和公开重复 benchmark 尚小；现阶段更适合以“安全的
   DSH 多渠道壳”定位，而不是宣称通用 Agent 全面领先。

### 建议的唯一下一步

建立一个不依赖宣传口径的公开评测门槛：固定同一模型、容器资源、工具白名单、
网络策略和隐藏 grader，对 XDSH、Hermes、OpenHands、Codex CLI 各跑至少 10 个
分层任务、重复 3 次，报告成功率、人工介入率、p50/p95 延迟、token、取消恢复
和安全负向用例。门槛达成前，保留上述控制面分数，不发布“全面超过 Hermes”
或“答案质量第一”的结论。

## 官方来源（可复核）

- [Claude Code overview](https://code.claude.com/docs/en/overview) ·
  [permissions](https://code.claude.com/docs/en/permissions) ·
  [memory](https://code.claude.com/docs/en/memory)
- [OpenAI Codex repository](https://github.com/openai/codex) ·
  [Codex app-server](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md)
- [Gemini CLI repository](https://github.com/google-gemini/gemini-cli) ·
  [sandbox](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/sandbox.md) ·
  [configuration](https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/configuration.md)
- [Aider repository](https://github.com/Aider-AI/aider) ·
  [LLM configuration](https://aider.chat/docs/llms.html) ·
  [repo map](https://aider.chat/docs/repomap.html)
- [OpenHands introduction](https://docs.openhands.dev/overview/introduction) ·
  [SDK](https://github.com/OpenHands/software-agent-sdk/blob/main/README.md) ·
  [runtime](https://docs.openhands.dev/openhands/usage/architecture/runtime) ·
  [plugins](https://docs.openhands.dev/sdk/guides/plugins)
- [Hermes docs](https://hermes-agent.nousresearch.com/docs/) ·
  [tools](https://hermes-agent.nousresearch.com/docs/user-guide/features/tools/) ·
  [memory](https://hermes-agent.nousresearch.com/docs/user-guide/features/memory/) ·
  [cron](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron/)
- [OpenClaw security](https://docs.openclaw.ai/gateway/security) ·
  [channels](https://docs.openclaw.ai/channels) ·
  [sessions](https://docs.openclaw.ai/cli/sessions)
