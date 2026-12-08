# LLM 决策模式研究：为什么社区实现通常比“额外分类器”更有效

日期：2026-09-19

修订说明：下文是代表性模式的归纳，不是社区使用比例调查，不能据此断言
“大多数项目一定更快”。当前最新实现、实测与限制见
[integrated-planning-results-20260919.md](integrated-planning-results-20260919.md)。
此前“只观察”描述现已过时：Active 已接到提示计划，一体化模式则复用主模型回合。

## 结论摘要

社区里所谓的“LLM 决策模式”通常不是在每个请求前再串联一个独立、同步的分类器。更常见的做法是把决策放进同一次 agent loop：模型在已有上下文中选择工具、生成下一步或结束；需要明确分流时才增加一次路由调用。这样避免了每轮固定增加一次网络往返，也让决策直接看到工具说明、当前状态和上一步结果。

因此，XDSH 当前 6 次 shadow 调用约 1.2 秒并全部超时，主要不是“LLM 不能做决策”，而是接入形态不利：独立分类请求、极短的 1.2 秒预算、上下文信息刻意裁剪，以及决策结果目前只在检索计划入口观察。社区实践还强调先用确定性路径、只在任务确实需要时升级，并用端到端评估而不是单测分类准确率判断收益。

## 一手资料与可核查事实

### Anthropic：先选择最简单的编排方式

Anthropic 将 workflow 定义为预先规定的代码路径，将 agent 定义为模型动态决定流程和工具使用；同时明确提醒，agent 往往以延迟和成本换取任务表现，应从最简单的方案开始，只有在需要时才增加复杂度。其 routing 模式适用于类别清晰、分类准确且各类别需要不同后续流程的任务，而不是所有请求都强制分类。

来源：[Building effective agents — Anthropic](https://www.anthropic.com/engineering/building-effective-agents)

### Anthropic：路由、并行和循环的适用边界

同一资料把路由、并行、orchestrator-workers 和 evaluator-optimizer 列为不同工作流。路由可以把简单请求交给更快的模型、复杂请求交给更强的模型；并行只适合彼此独立的子任务；搜索等任务可以使用动态编排器分解工作；评估器循环只有在反馈能被客观判断时才值得引入。该资料还要求 agent 从环境中取得工具结果作为 ground truth，并设置最大迭代/停止条件。

来源：[Building effective agents — workflows and agents](https://www.anthropic.com/engineering/building-effective-agents#building-blocks-workflows-and-agents)

### Anthropic：评估应看结果和过程，不应只看固定路径

Anthropic 的多 agent 研究系统指出，多个有效 agent 可能采用不同步骤，所以评估不应要求唯一“正确路径”，而应同时衡量结果是否正确以及过程是否合理，并从小样本持续开始。其 evals 文章建议结合多种 grader，覆盖多轮工具调用和中间状态。

来源：[How we built our multi-agent research system — evaluation](https://www.anthropic.com/engineering/multi-agent-research-system#effective-evaluation-of-agents)

来源：[Demystifying evals for AI agents — Anthropic](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)

### LangGraph：将计划、执行、工具循环放在状态图中

LangGraph 的官方资料把 agent 表达为有状态的图或函数：模型节点决定是否调用工具，工具节点执行，结果写回状态后再次进入模型节点；多个独立工具调用可并行执行。其运行时把 plan、execution 和 update 分开，并支持持久化、流式输出、人机协作和递归/迭代上限。这个结构说明“决策”通常和执行状态共用一个 loop，而不是脱离上下文的独立请求。

来源：[LangGraph reference](https://langchain-ai.github.io/langgraph/reference/)

来源：[LangGraph quickstart — model/tool loop](https://docs.langchain.com/oss/python/langgraph/quickstart)

来源：[LangGraph Pregel — Plan/Execution/Update](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/pregel/main.py)

来源：[LangGraph workflows and agents](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/workflows-agents.mdx)

### Hermes：路由信息和 agent 状态在同一 runner 中维护

Hermes 的公开 `run_agent.py` 将 session source、gateway origin、模型客户端生命周期、流式交付、活动追踪、压缩、会话持久化、工具 guardrail 和 reasoning 参数放在同一个 agent runner。该结构本身不能证明 Hermes 的端到端速度一定更快，但可核查地表明它不会为每个普通请求固定增加一个独立“是否检索”网络调用；决策、工具循环和状态管理共享同一运行上下文。

来源：[Hermes `run_agent.py` — NousResearch](https://github.com/NousResearch/hermes-agent/blob/main/run_agent.py)

## 对 XDSH 的具体诊断

### 当前实现的开销来源

1. **固定串联往返**：shadow/active 在任务准备阶段另发一次 Messages 请求；规则模式几乎为零开销，而额外请求即使最终回退也会付出完整网络延迟。
2. **预算过紧**：`1.2s` 是硬截止，不足以覆盖当前网关实际响应；结果是 6/6 超时，既没有有效决策，也不能产生收益。
3. **上下文过度裁剪**：请求只带受限的检索摘要。分类器看不到完整工具能力、已有检索结果和历史状态，难以作出比规则更好的选择。
4. **收益点太窄**：决策目前只观察/指导检索计划，不能替代模型已有的工具选择，因此额外调用尚未形成端到端节省。

### 社区实现为什么看起来更有效

- 不是每轮都调用路由器：先走确定性/单次模型路径，只有低置信度或任务复杂度达到阈值才升级。
- 决策和主 agent loop 共享上下文；模型一次输出就可以同时决定回答、工具调用或下一步。
- 并行的是独立工具工作，而不是并行多个“是否要工具”的分类器。
- 通过端到端样本比较成功率、工具调用数、首 token、总延迟和成本；不是只比较分类器准确率。
- 保留硬边界：迭代上限、权限审批、超时、取消和 fallback 仍由宿主代码负责。

## 推荐的 XDSH 演进顺序

1. **保持 rules 为默认**；在请求复杂度/不确定性达到阈值时才调用决策模型。
2. **将检索选择合并到主 DSH 请求**，或让决策器复用首个模型请求的上下文；避免固定额外往返。
3. **把决策输入扩展为受控状态摘要**：任务类型、可用工具、已完成步骤、失败原因和预算；仍然禁止凭据、任意用户内容注入和工具副作用。
4. **并行执行独立检索源**，串行执行有依赖的阶段；并发数和资源预算由宿主规则限制。
5. **用固定语料 + 真实影子遥测做 A/B**：报告质量、正确性、来源交叉验证、工具错误率、首 token、P50/P95、Token 和 fallback；达到收益后才对检索开启 active。

## 不能从公开资料推出的结论

公开资料不能证明 Hermes 或 LangGraph 在 XDSH 的同一模型、同一网关和同一任务上一定更快，也不能证明某个固定超时值适合所有部署。上述结论只用于解释架构差异；XDSH 是否获益必须以同模型、同提示、同会话初始状态的端到端 A/B 数据为准。
