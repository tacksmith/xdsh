# XDSH／Hermes Agent Benchmark 目录（题目隔离版）

**核查日期：2026-08-29**

本目录为 XDSH 与 Hermes 的后续对测准备。目标是用同一个火山引擎路由
`ark-code-latest`，在可复现、可审计、不会把答案泄漏给 agent 的条件下，覆盖
编码、终端操作、工具调用、浏览器、研究、多模态和长任务能力。这里记录的是
官方 benchmark 的元数据和取题办法；不复制答案、参考 patch、oracle、评分
rubric、历史轨迹或 canary 字符串。

## 结论先行

首轮建议按以下顺序执行：

1. **Gaia2 mini**（广泛的动态 agent 行为；前提是接好其 runner adapter）。
2. **Terminal-Bench 2.x**（终端、文件和工具闭环）。
3. **SWE-bench-Live 的固定快照 + SWE-bench Verified**（真实代码修复）。
4. **τ³-bench v1.0.1 的 text/base split**（多轮对话、API 工具、策略遵循）。
5. **BFCL V3/V4 Agentic**（函数调用、多步、记忆和错误恢复）。

BrowseComp、BrowserGym/WebArena、TheAgentCompany 和 OSWorld-V2 需要额外的
浏览器/桌面/联网 adapter；在 adapter 可用前必须报告为 **N/A（接口不可用）**，
不能把 N/A 当作失败或伪造零分。GAIA、HLE、MLE-bench、PaperBench 和
RE-Bench 需要受限数据、额外资源或安全审查，放在第二阶段。

## 统一的反污染规则

### 仓库与运行时的边界

- Git 仓库只保存本目录、版本/commit、task ID、输入哈希和运行脚本；默认不保存
  题目正文。题目在运行时从官方数据源流式读取，或放在一次性只读 staging
  目录。即使某数据集允许公开题目，也不把题目和答案放在同一份 artifact。
- 3090 上的临时状态只允许写入 `~/.xdsh/benchmarks/<run_id>/`；不读取或改写
  `~/.xclaude`。凭据只通过环境变量引用，不写入 manifest、日志或 trace。
- 每个 agent 使用一次性容器/工作区；grader、oracle、参考答案和私有测试在
  agent 进程结束前不可见。grader 在隔离的评测进程或 sidecar 中运行。
- 对加密或 gated 数据集，解密后的题目只存在于 tmpfs/进程内存，运行结束立即
  删除；不把解密 key、答案或私有文件提交到仓库。

### 允许和禁止的字段

允许保留：`benchmark`、精确 `release`/immutable commit、`task_id`、`domain`、
`modality`、`task_ref`、资源级别、输入文件的 SHA-256、是否需要某个 adapter。

禁止进入 agent prompt 或 agent 可读目录：

- `answer`、`final_answer`、`gold`、`reference_solution`、`gold.patch`、
  `test_patch`、expected tool calls、oracle events、评测 rubric、标注员说明；
- 过去运行的成功轨迹、模型输出、grader 输出和任何 benchmark canary；
- 由答案反推的文件名、隐藏状态、提交结果或训练样本。

若官方协议要求题目正文才能运行，正文也只放在临时的 `prompt_ref` 对象，运行
结束清除；manifest 只留哈希。对于明确禁止再分发题目的数据集，完全依照其
gated/加密下载流程，不做本地镜像。

### 统一对测协议

XDSH 和 Hermes 各自使用官方产品默认外层能力，同时另设一个“归一化 harness”
轨道，以免把 UI 差异误算成模型能力差异。两条轨道都满足：

- provider、模型名（精确为 `ark-code-latest`）、endpoint、temperature、最大
  tokens、超时、并发度和每任务工具/turn/token budget 相同；能设 seed 时固定
  seed，不能设时记录随机种子和重试次数；
- 同一任务顺序、同一附件/网页快照、同一工作区初始 commit；每个任务至少
  1 次，首轮抽样任务 3 次以给出方差和 pass@1/pass@3；
- 记录成功率/官方 grader 分数、首个可用输出延迟、总墙钟时间（p50/p95）、
  输入/输出 token、工具调用数、重试和 guard 次数、取消成功率、异常类别、
  任务中止时保留的部分答案；不记录凭据、完整 prompt 或私有答案；
- “能力分数”和“覆盖率/接口阻塞”分开报表。不同工具面不能合成一个未经
  说明的总分；若必须给综合分，先给每套 benchmark 的有权重分数，再以可执行
  任务数作分母，并同时公布 N/A 项。

建议的 task-only manifest（示例不包含真实题目）：

```json
{
  "benchmark": "terminal-bench",
  "release": "terminal-bench@2.0",
  "task_id": "<official-id>",
  "domain": "terminal",
  "modality": ["text"],
  "task_ref": "official-download://<release>/<id>",
  "input_sha256": "<sha256>",
  "answer_present": false,
  "requires_adapter": "terminal",
  "resource_class": "docker-medium"
}
```

## 推荐 benchmark 矩阵

| 优先级 | Benchmark（应固定的版本） | 覆盖能力 | 官方题目/运行入口（不含答案的取题方式） | 官方评分/许可与限制 | XDSH/Hermes 适用性、污染风险 |
|---|---|---|---|---|---|
| P0 | **Gaia2** `v1.0`；先 `mini`（160），再 full（800） | 动态网页、工具执行、适应性、时间/歧义处理、跨应用 agent | [官方数据卡](https://huggingface.co/datasets/meta-agents-research-environments/gaia2)；[评测指南](https://github.com/facebookresearch/meta-agents-research-environments/blob/main/docs/user_guide/gaia2_evaluation.rst)。只取 scenario ID/config；oracle events 保持在 grader 侧 | hidden oracle events、标准/A2A/noise 三种模式，官方建议 3 次运行；代码 MIT，数据 CC-BY 4.0，Llama 条件和第三方内容另计 | 最全面的首选；需要 Gaia2 adapter。中等污染风险；固定版本并删除 oracle（[官方说明](https://huggingface.co/datasets/meta-agents-research-environments/gaia2#preventing-test-set-leakage)） |
| P0 | **Terminal-Bench 2.x**（例如 `terminal-bench@2.0`，运行前锁定精确 Harbor release） | shell、文件、软件安装、长链工具使用 | [Harbor/Terminal-Bench 2](https://github.com/harbor-framework/terminal-bench-2)；[持续版仓库](https://github.com/harbor-framework/terminal-bench)。把 task ID 和 `instruction.md` 放入临时只读目录；不挂载 tests/oracle | Harbor grader/oracle；仓库 Apache-2.0。任务公开，底层镜像/软件许可逐项审计 | XDSH 当前最容易执行；Hermes 用同一容器 adapter。中等污染风险；禁止暴露 task solution 和 grader |
| P0 | **SWE-bench-Live**（按日期/immutable commit 固定快照） | 多语言真实 issue、代码理解、修改、测试闭环 | [官方仓库](https://github.com/microsoft/SWE-bench-Live)；按 release/commit 下载，manifest 只留 instance ID、repo、base commit、problem hash | 官方 SWE-bench harness；数据集仓库 MIT，但每个上游 repo/issue 许可独立；持续更新，未固定快照不可横比 | 新鲜 issue 降低训练污染；适合两系统 coding track。高运行成本，需隔离 git、网络与凭据 |
| P0 | **SWE-bench Verified**（500；锁定官方 release）及 **SWE-bench Lite**（官方数据指南当前列 534，锁定同一 revision） | 可复现 Python issue 修复 | [官方数据指南](https://www.swebench.com/SWE-bench/guides/datasets/)；[评测说明](https://github.com/SWE-bench/SWE-bench/blob/main/docs/assets/evaluation.md)。只导出 `instance_id/repo/base_commit/problem_statement`；`patch/test_patch` 留在 grader | SWE-bench Docker evaluation；主仓库 MIT，底层代码库许可独立；官方 CLI 支持唯一 `run_id` 和缓存隔离 | 适合固定回归基线；公开 GitHub 造成较高污染风险，必须和 Live 分开报告 |
| P0 | **τ³-bench** `v1.0.1`，`base` split，先 text 的 airline/retail/telecom/banking | 多轮政策遵循、API 工具、任务状态、错误处理；可扩展 voice | [官方仓库/README](https://github.com/sierra-research/tau2-bench)。按 tag 下载任务 schema、policy 和 tool 定义；不提供 expected action/reward/历史轨迹 | `tau2 run` simulator/reward 评测；代码 MIT；1.0.1 改过 grading，旧版分数不可混用 | 适合测工具与对话；两系统需同一 simulator。中等污染风险；严格固定 tag 和 user-simulator 配置 |
| P0 | **BFCL V4 Agentic**（并报告 V3 multi-turn）锁定 leaderboard commit `f7cf735` 或对应 PyPI 版本 | 基础/并行/多函数调用，多步、缺参/缺函数、长上下文、Web-search/Memory agentic | [数据 README](https://github.com/EnlightenedAI/BFCL/blob/main/berkeley-function-call-leaderboard/bfcl_eval/data/README.md)；[官方仓库](https://github.com/ShishirPatil/gorilla)；[可复现提示](https://gorilla.cs.berkeley.edu/leaderboard.html)。JSONL 只保留 ID、用户意图和 function schema；剥离 expected calls/answers | AST 与 executable metrics；代码/数据说明 Apache-2.0（以精确 release 为准） | 很适合衡量 DSH tool wire；V4 Web/Memory 需要相应 adapter。公开题高污染风险；不把 expected call 传给 agent |
| P1 | **BrowseComp**（官方加密 CSV；固定文件 hash） | 深层网页检索、跨页面实体连接、短答案与证据 | [OpenAI benchmark 说明](https://openai.com/index/browsecomp/)；[论文](https://cdn.openai.com/pdf/5e10f4ab-d6f7-442e-9508-59515c65e35d/browsecomp.pdf)；[官方 evaluator](https://github.com/openai/simple-evals/blob/main/browsecomp_eval.py)。按官方 decrypt 流程流式解题；仓库只存 count/hash，绝不存问题或 canary | exact-answer grader；题目加密且官方明确要求不公开示例；simple-evals 代码 MIT，数据条款以 OpenAI 发布为准 | XDSH 只有在 authenticated Web provider 可用后运行；否则 N/A。污染风险高但加密流程可控，禁止训练端点接触明文 |
| P1 | **TheAgentCompany**（官方 175 task images，锁定 image digest） | 模拟软件公司中的代码、文档、协作、网页和多角色工作 | [官方仓库](https://github.com/TheAgentCompany/TheAgentCompany)。只复制 task image ID 与 `/instruction/task.md` 到临时 workspace；不挂 `/utils/eval.py` 或参考状态 | 容器任务 + 官方 `eval.py`；仓库 MIT，外部服务/数据许可另审 | 可测长任务产品体验；需多服务 Docker 和网络。公开任务中高污染风险；grader sidecar 隔离 |
| P1 | **BrowserGym WebArena Verified**（固定 BrowserGym release；task revision） | 浏览器导航、表单、跨站状态、视觉/DOM 操作 | [BrowserGym](https://github.com/ServiceNow/BrowserGym)；[WebArena Verified 说明](https://github.com/ServiceNow/BrowserGym/blob/main/browsergym/webarena_verified/README.md)；[WebArena](https://github.com/web-arena-x/webarena)。manifest 只留 `webarena_verified.<intent>.<task>.<revision>` | 自托管站点 + deterministic task grader；代码 Apache-2.0，站点数据/第三方条款独立 | XDSH 当前无完整 browser adapter，先标 N/A；接入后与 Hermes 使用同一站点快照和隔离账户。中高污染风险 |
| P1 | **GAIA**（官方 gated/private test；不要下载答案字段） | 通用助手、文件附件、工具规划、跨领域问答（level 1–3） | [官方 HF 数据卡](https://huggingface.co/datasets/gaia-benchmark/GAIA)；[论文](https://arxiv.org/abs/2311.12983)。只在获准环境按 `task_id/Question/Level/attachment ref` 流式取题，删 `Final answer` | 官方 leaderboard/private evaluator；数据卡未给可直接假定的开放商业许可，需遵守 gated 条款 | 适合综合 sanity check；需用户明确授权的 HF 访问，不能把 token 写仓库。高污染风险 |
| P1 | **HLE**（`cais/hle` gated release） | 专家级科学/数学、多模态推理（非工具闭环） | [官方仓库](https://github.com/centerforaisafety/hle)；[HF 数据卡](https://huggingface.co/datasets/cais/hle)；[论文](https://arxiv.org/abs/2501.14249)。只留 task ID、模态和输入 hash，绝不导出 `answer` | 官方 simple evaluation/exact answer；代码 MIT，数据访问/许可依 gated 条款 | 作为闭卷推理控制组，不应冒充 agent 分数；高污染风险，模型训练端点禁用 |
| P2 | **OSWorld-V2**（官方推荐 release，例如 `osworld-v2-2026.08.08`） | 桌面 GUI、视觉定位、长流程应用操作 | [官方仓库与 release](https://github.com/xlang-ai/OSWorld-V2)。只保留 task ID/release manifest；gated HF task classes/assets 在 agent 外，grader 取得隐藏状态 | 官方 VM/桌面 evaluator；代码 Apache-2.0，任务 assets gated | 当前 XDSH 无 GUI adapter，标 N/A；运行必须是一次性 VM，不能用生产桌面或共享凭据。高资源、高泄漏风险 |
| P2 | **SWE-Lancer**（offline Diamond/198-task subset，锁定 frontier-evals commit） | freelance SWE 端到端 coding、产品/manager 决策 | [OpenAI 项目说明](https://openai.com/index/swe-lancer/)；[官方评测 README](https://github.com/openai/frontier-evals/tree/main/project/swelancer)。只留 task ID/issue prompt hash；测试和参考 patch 在 grader | 独立测试及管理 rubric；上游工作内容/数据条款需法律审查；离线子集减少网络依赖 | coding 外层体验的补充，不与 SWE-bench 合并；中高污染风险，资源/许可先审 |
| P2 | **MLE-bench**（官方 `lite` 或固定 competition list） | Kaggle ML 工程：数据处理、训练、提交、实验管理 | [官方仓库](https://github.com/openai/mle-bench)；运行入口 `mlebench prepare --lite`。manifest 只留 competition ID；不提供 top kernel、答案或提交文件 | Kaggle submission/grader；仓库代码 MIT，竞赛数据和规则逐项遵守；需要 Kaggle 凭据、准备可能很久 | 仅在单独隔离项目跑；不要自动读取用户 `kaggle.json`，先取得授权。高成本、高污染/条款风险 |
| P2 | **PaperBench**（ICML 2024 replication set；固定官方 release） | 长时科研复现、代码实验、报告和自检 | [OpenAI 说明](https://openai.com/index/paperbench/)；[官方评测代码入口](https://github.com/openai/frontier-evals)。只记录 paper/task ID；原论文代码、rubric、reference implementation 对 agent 隐藏 | rubric + LLM judge；约 20 篇论文、8,316 rubric 子任务（官方页面）；运行昂贵，需额外服务 | 研究能力补充，不适合首轮；judge 结果要单独报告，禁止把 rubric 泄漏到 prompt |
| P2（安全审查） | **RE-Bench**（METR 固定 release） | 开放式 ML R&D、实验设计、科研工具链 | [官方仓库](https://github.com/METR/RE-Bench)；只留 task ID/环境版本，任务文本和受保护 solution 在评测侧 | 任务客观指标 + 人类 baseline；MIT；官方要求防泄漏、不要把材料发给训练型 API，并限制用于 frontier 能力提升 | 先不运行 XDSH/Hermes；必须通过安全/研究伦理审查。高风险、高成本 |
| Baseline | **simple-evals**（只选静态 GPQA/SimpleQA/MATH 等） | 闭卷知识/推理 sanity check | [官方仓库](https://github.com/openai/simple-evals)。按脚本版本取 ID，删除 answer 字段 | 各任务原生 exact/graded evaluator；仓库 MIT，数据许可各异 | 不是 agent benchmark；只作模型控制组，不计入工具/长任务总分 |

## 各套题目的最小落地方式

### 终端与编码（首轮可直接排期）

- **Terminal-Bench**：Harbor 负责创建一次性容器和评分。给 agent 的挂载点只含
  `instruction.md` 与空 workspace；测试脚本、oracle solution 和构建日志在
  agent 完成后由 grader 读取。每次使用新的 Harbor `run_id`，避免官方缓存把
  上一轮结果误当本轮。
- **SWE-bench**：输入只由 issue/problem statement、repo 和 base commit 组成；
  agent 输出 patch 到单独目录。`patch`、`test_patch`、隐藏测试和参考提交不
  进入 agent 容器。Live 版本必须记录快照日期、manifest hash 和上游仓库 commit，
  否则不能与 Verified 的固定集横向比较。
- **SWE-Lancer**：优先使用官方离线 subset，避免实时 Upwork/互联网状态；代码
  任务与管理任务分开汇总。

### 工具、对话与研究

- **τ³-bench**：固定 `v1.0.1` 和 `base` split；agent 与 user simulator 的模型
  角色、temperature、turn limit 分别记录。policy/tool schema 可以暴露，expected
  reward、隐藏数据库和历史轨迹不能暴露。
- **BFCL**：先 V3，再 V4 的 Web/Memory 子集；function schema 作为工具契约，
  expected JSON、AST reference 和 execution output 只由 scorer 使用。报告“合法
  调用率”和“任务成功率”两列，避免只看字符串相似度。
- **BrowseComp**：严格使用 OpenAI 的加密 CSV/decrypt evaluator。明文题目只在
  临时内存存在；不把网页缓存、canary、答案或证据链写入 XDSH telemetry。需先
  验证 XDSH 与 Hermes 都能访问同一 authenticated Web provider，且服务绑定
  loopback/隔离网络。

### 浏览器、桌面和多应用工作流

- **Gaia2**：先跑官方 `mini` 发现 adapter/协议问题，再跑 full；按照官方的
  standard、A2A、noise 三模式分别报分，至少三次试验。oracle events 始终在
  evaluator sidecar。
- **BrowserGym/WebArena Verified**：先用本地固定的 WebArena snapshot，创建每次
  run 的独立账户和数据库；task revision 必须写进 manifest。浏览器 cookie、站点
  访问 token 不进入日志。
- **TheAgentCompany**：每个 task image 使用 digest 锁定；把 `/instruction` 与
  workspace 作为 agent 输入，把 `/utils/eval.py`、NPC 状态和 reference workspace
  只给 grader。
- **OSWorld-V2**：只在临时 VM 中运行。任务 assets 从 gated HF 取用后挂载为只读，
  agent 结束即销毁 VM；如果没有桌面 adapter，维持 N/A，不用文本模拟 GUI。

## 运行分期与通过标准

### Phase 0：环境一致性（先做）

1. 在两套系统各跑一个无工具、一个单工具的合成 control task，确认请求确实到
   同一个 `ark-code-latest` route；只记录模型 route、延迟和 token，不记录密钥。
2. 检查容器用户、loopback 绑定、工作区路径和网络白名单；确认 XDSH 只写
   `~/.xdsh/benchmarks`，Hermes 使用独立 root。
3. 预注册每个 benchmark 的 release/commit、task ID 和输入 hash；manifest 校验
   `answer_present=false`，grader 文件不能被 agent UID 读取。

### Phase 1：纵向切片（可执行集）

按 Gaia2 mini → Terminal-Bench → SWE-bench-Live/Verified → τ³ → BFCL 的顺序，
先抽取每套 10–20 个任务做 adapter 验收，再扩至完整固定集。每项至少产出：

- task-level JSON（只含 ID、状态、grader 分数和资源统计）；
- XDSH/Hermes 相同任务的 p50/p95 延迟、token、工具数、取消/guard 结果；
- `blocked_reason`（例如缺 Web/GUI adapter）与实际 success 分开；
- 失败任务保留最后一条可展示的部分答案/进度，但不保存答案或 grader 细节。

### Phase 2：扩展与压力

接入 BrowseComp、BrowserGym、TheAgentCompany、GAIA、OSWorld-V2 后，增加并发、
长任务、附件和网络故障注入。MLE-bench/PaperBench 先单独预算资源；RE-Bench
只有在书面安全批准后才进入计划。所有 benchmark 的跨版本分数必须重新跑，不能
把不同 grader 版本混算。

## 许可和数据治理检查清单

- MIT/Apache-2.0 通常只覆盖代码仓库，不自动覆盖数据集、上游 GitHub 仓库、网页、
  Kaggle 竞赛内容或模型条款；上线前逐项记录 license、访问条件和归属要求。
- Gaia2 数据卡标明 CC-BY 4.0，同时有 Llama 模型命名条件及第三方内容的独立许可；
  不能只看其 GitHub MIT 就当作全部数据可商用。
- GAIA、HLE、OSWorld-V2 的 gated/private 部分只能在获准账户和官方 evaluator
  内运行；不复制或再分发下载文件。
- BrowseComp 的公开页面明确要求不要在线公开题目示例；不把任何题目、答案或
  canary 写入 issue、日志、截图或训练集。
- RE-Bench 官方要求采取 anti-leak 措施，并避免把评测材料提交给会训练/改进的
  API；这也是本项目暂缓运行该套 benchmark 的硬门槛。
- 所有 provider token、HF/Kaggle 凭据、浏览器 cookie 仅来自运行时环境变量或
  secret mount，运行报告只写变量名和是否存在，绝不写值。

## 官方来源索引

以下均为 benchmark 所属方的论文、数据卡、代码仓库或官方文档：

- [SWE-bench repo](https://github.com/SWE-bench/SWE-bench)、[datasets guide](https://www.swebench.com/SWE-bench/guides/datasets/)、[evaluation](https://github.com/swe-bench/SWE-bench/blob/main/docs/assets/evaluation.md)
- [SWE-bench-Live](https://github.com/microsoft/SWE-bench-Live) 与 [LICENSE](https://raw.githubusercontent.com/microsoft/SWE-bench-Live/main/LICENSE)
- [Harbor Terminal-Bench 2](https://github.com/harbor-framework/terminal-bench-2) 与 [Harbor Terminal-Bench](https://github.com/harbor-framework/terminal-bench)
- [τ³-bench/tau2-bench](https://github.com/sierra-research/tau2-bench)
- [BFCL data README](https://github.com/EnlightenedAI/BFCL/blob/main/berkeley-function-call-leaderboard/bfcl_eval/data/README.md)、[repo](https://github.com/ShishirPatil/gorilla)、[leaderboard reproducibility](https://gorilla.cs.berkeley.edu/leaderboard.html)
- [BrowseComp announcement](https://openai.com/index/browsecomp/)、[paper](https://cdn.openai.com/pdf/5e10f4ab-d6f7-442e-9508-59515c65e35d/browsecomp.pdf)、[simple-evals evaluator](https://github.com/openai/simple-evals/blob/main/browsecomp_eval.py)、[Google anti-leak runner](https://github.com/google-research/budget-aware-agent)
- [Gaia2 dataset card](https://huggingface.co/datasets/meta-agents-research-environments/gaia2)、[evaluation guide](https://github.com/facebookresearch/meta-agents-research-environments/blob/main/docs/user_guide/gaia2_evaluation.rst)、[ARE repo](https://github.com/facebookresearch/meta-agents-research-environments)
- [TheAgentCompany](https://github.com/TheAgentCompany/TheAgentCompany)
- [BrowserGym](https://github.com/ServiceNow/BrowserGym)、[WebArena Verified README](https://github.com/ServiceNow/BrowserGym/blob/main/browsergym/webarena_verified/README.md)、[WebArena](https://github.com/web-arena-x/webarena)
- [OSWorld-V2](https://github.com/xlang-ai/OSWorld-V2)
- [GAIA dataset card](https://huggingface.co/datasets/gaia-benchmark/GAIA)、[GAIA paper](https://arxiv.org/abs/2311.12983)
- [HLE repo](https://github.com/centerforaisafety/hle)、[HLE dataset card](https://huggingface.co/datasets/cais/hle)、[paper](https://arxiv.org/abs/2501.14249)
- [MLE-bench](https://github.com/openai/mle-bench)、[OpenAI project note](https://openai.com/index/mle-bench/)
- [SWE-Lancer project note](https://openai.com/index/swe-lancer/)、[offline evaluation README](https://github.com/openai/frontier-evals/tree/main/project/swelancer)
- [PaperBench project note](https://openai.com/index/paperbench/)、[frontier-evals](https://github.com/openai/frontier-evals)
- [RE-Bench/METR](https://github.com/METR/RE-Bench)
- [simple-evals](https://github.com/openai/simple-evals)（静态 control baseline）

本文件本身没有下载或保存任何 benchmark 题目、答案、参考实现、凭据或远端
运行产物；实际取题和执行应由下一阶段的隔离 runner 按上述协议完成。
