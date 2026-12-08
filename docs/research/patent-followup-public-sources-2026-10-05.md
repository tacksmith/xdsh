# 公开技术定向查新补充：流式进展、世代隔离与恢复边界

检索及核验日：2026-10-05。本文补充[既有公开文献报告](patent-nearest-prior-art-2026-10-05.md)，不重复其已核验的长篇内容。

## 1. 先看结论

1. **“非空工具参数增量算活动，空帧／保活不续内容超时”已有非常直接的公开实现。** AI SDK 在 2026-07-22 合并的固定源码中，将非空 tool-input-delta 纳入输出判定，同时排除空增量、元数据及 raw 等事件；首内容期限和后续内容间隔期限分开管理。[PR #17561](https://github.com/vercel/ai/pull/17561)、[固定源码 L161–209、L1810–1880、L2169–2180](https://github.com/vercel/ai/blob/106ea59106671b9e782d32c1fa2acdbce2ab5057/packages/ai/src/generate-text/stream-text.ts#L161)
2. **“旧实例／旧尝试不能继续写入”不是仅有锁名称的抽象概念。** Temporal 2023 年版本具有数据库内 RangeID 所有权校验，以及活动结果提交前的 attempt 校验；Kafka 2017 年版本将 producer epoch、序号去重／连续性检查、日志写入后状态推进和可恢复快照放在同一实现中。[Temporal v1.20.0](https://github.com/temporalio/temporal/releases/tag/v1.20.0)、[活动结果代码 L88–104](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/api/respondactivitytaskcompleted/api.go#L88)、[Kafka ProducerStateManager](https://github.com/apache/kafka/blob/e18335dd953107a61d89451932de33d33c0fd207/core/src/main/scala/kafka/log/ProducerStateManager.scala)
3. **“检查点安全恢复”不能笼统替代“操作结果未知”。** AWS 发布当日 SDK 已在执行副作用前同步确认 START，并将恢复时的已开始、未记结果步骤交给中断／重试分支；后续固定官方文档明确要求查外部系统，示例返回 unknown。LangGraph 2025 年历史文档也明确：未完成 task 可能重跑，应使用幂等键或核验既有结果。[AWS 固定代码 L91–155](https://github.com/aws/aws-durable-execution-sdk-python/blob/1e60904c9d75d490514a62a50c0c95693a2fc583/src/aws_durable_execution_sdk_python/operation/step.py#L91)、[AWS 历史错误文档 L176–187](https://github.com/aws/aws-durable-execution-docs/blob/eddf871c3e81a6fe07165587b4c09e5b62be9607/docs/sdk-reference/error-handling/errors.md#L176)、[LangGraph 历史文档 L22–30](https://github.com/langchain-ai/langgraph/blob/a01537d1a50728100a64b8f52cc898f8656a3334/docs/docs/concepts/durable_execution.md#L22)
4. **新增专利不只是分散的词语命中。** US20260122124A1 的从属权利要求 3 已将分布式长操作取消附加于权利要求 1 的 fencing 方案；CN121858313A 同一说明书同时讨论版本校验、异步持久化完成事件和客户端超时后屏蔽迟到回执。Oracle 的 US10255141B2／CN108139958B 同族则直接披露输出序号、检查点和恢复去重的联动。[US 权利要求 1、3、7及 FIG.3、7](https://patents.google.com/patent/US20260122124A1/en)、[CN 权利要求 7–9及图 3、4、6、7](https://patents.google.com/patent/CN121858313A/zh)、[Oracle US 权利要求 1、2、5、7及 FIG.4、8](https://patents.google.com/patent/US10255141B2/en)

这些资料会明显改变“各机制单独不常见”或“组合关键词搜不到，所以新颖”的判断基础，但**不等于任何未提供权利要求已被完整预见，也不等于创造性已经被否定**。本文没有读取、评价或外送非公开方案／权利要求。待比较对象的申请日、优先权支持范围及必要特征关系未知，尤其不能默认 2026 年公开资料可用于评价更早申请。

## 2. AI SDK：内容超时与活动／完成分阶段

### 2.1 可确定的历史版本

官方 issue #17315 创建于 2026-07-15，提出按模型调用步骤设置首内容期限：响应头、空开场片段、原始字节及保活并不必然带来内容。issue 正文可能编辑，不能把当前每句话都自动回溯到创建日。[官方 issue](https://github.com/vercel/ai/issues/17315)

实现 PR #17561 于 2026-07-21 创建、2026-07-22 06:58:41 UTC 合并；合并提交为 106ea59106671b9e782d32c1fa2acdbce2ab5057。GitHub release API 给出 ai@7.0.35 的 published_at 为 2026-07-22 19:10:12 UTC。这是本报告采用的公开版本边界，不代表所有历史 AI SDK 版本均有该逻辑。[PR 元数据](https://api.github.com/repos/vercel/ai/pulls/17561)、[合并提交](https://github.com/vercel/ai/commit/106ea59106671b9e782d32c1fa2acdbce2ab5057)、[release 元数据](https://api.github.com/repos/vercel/ai/releases/tags/ai%407.0.35)、[release](https://github.com/vercel/ai/releases/tag/ai%407.0.35)

### 2.2 直接披露的位置

| 公开行为 | 固定源码／测试位置 | 不能扩大解释为 |
| --- | --- | --- |
| isOutputChunk 接受非空 text、reasoning 和 tool-input 增量，也接受 file、tool-call；排除空增量及非输出事件 | stream-text.ts L161–209，尤其 L198–202 | 参数已通过 JSON／schema 校验、调用已执行或业务已有有效进展 |
| 首内容期限 firstChunkMs 与输出间隔期限 chunkMs 分离；首次内容前后分别管理 | stream-text.ts L1810–1880；L2169–2180 在转发内容前清理首内容期限并重设内容间隔期限 | HTTP 收到字节即算有效活动；所有事件都续命 |
| 每次模型调用步骤重新设置首内容期限；取消／错误清理计时器 | timeout.test.ts L212 起、L290 起、L324 起；stream-text.ts L1863–1880 | 取消后每个上游生产者一定停止，或所有旧实例回执均有持久 fencing |
| tool-input-start／delta、tool-input-available、tool-output-available 为不同事件形态 | ui-message-chunks.ts L47–65、L100–103 | 参数流事件就是工具完成事件 |

表内原始来源：[stream-text.ts](https://github.com/vercel/ai/blob/106ea59106671b9e782d32c1fa2acdbce2ab5057/packages/ai/src/generate-text/stream-text.ts)、[timeout 测试](https://github.com/vercel/ai/blob/106ea59106671b9e782d32c1fa2acdbce2ab5057/packages/ai/src/generate-text/stream-text-timeout.test.ts)、[协议类型](https://github.com/vercel/ai/blob/106ea59106671b9e782d32c1fa2acdbce2ab5057/packages/ai/src/ui-message-stream/ui-message-chunks.ts)。本次只阅读测试，未执行它们，不引用 PR 中的测试通过数作为本次验证结果。

源码的“内容”判据主要是事件类型和字符串长度；例如非空空白仍满足 length > 0。因此更准确的表述是**解析后的输出类型活动**，不是通用的“语义有效性证明”。测试 L36–96 直接覆盖空 text／reasoning／tool-input 增量仍会超时，L377 起直接覆盖非输出片段不能重设 chunkMs。L2290–2301 还分别检查是否有终结事件、是否曾有输出，说明二者并非同一状态。[分类函数](https://github.com/vercel/ai/blob/106ea59106671b9e782d32c1fa2acdbce2ab5057/packages/ai/src/generate-text/stream-text.ts#L181)、[空增量测试](https://github.com/vercel/ai/blob/106ea59106671b9e782d32c1fa2acdbce2ab5057/packages/ai/src/generate-text/stream-text-timeout.test.ts#L36)、[不续内容间隔测试](https://github.com/vercel/ai/blob/106ea59106671b9e782d32c1fa2acdbce2ab5057/packages/ai/src/generate-text/stream-text-timeout.test.ts#L377)、[关闭判定](https://github.com/vercel/ai/blob/106ea59106671b9e782d32c1fa2acdbce2ab5057/packages/ai/src/generate-text/stream-text.ts#L2290)

**影响：** 若比较对象仅概括“把工具参数流作为活动、空帧不续内容超时、首输出与后续 idle 分开”，该资料不是远距离类比，而是同一 LLM 工具流场景中的直接实现。是否还存在更具体的校验顺序或跨实例关联关系，需要逐项比较，不能靠改名得出差异。

## 3. 旧实例事件、取消与持久 fencing

### 3.1 Temporal：活动 attempt 与数据库 RangeID

固定为 Temporal v1.20.0，官方 release 于 2023-02-17 21:47:12 UTC 发布；tag 对应提交 b313b7f586415f98dde332c6b4d1801e48b187a4。[release](https://github.com/temporalio/temporal/releases/tag/v1.20.0)、[release 元数据](https://api.github.com/repos/temporalio/temporal/releases/tags/v1.20.0)、[tag](https://api.github.com/repos/temporalio/temporal/git/ref/tags/v1.20.0)

RespondActivityTaskCompleted 的处理使用 namespace／workflow／run 标识定位状态，拒绝已关闭工作流；L99–102 在追加完成事件前检查活动是否仍在运行、是否已开始，以及携带 ScheduledEventId 的 token.Attempt 是否等于当前 attempt。不匹配返回 ErrActivityTaskNotFound，而不是把旧尝试当作当前成功。[完成处理 L66–104](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/api/respondactivitytaskcompleted/api.go#L66)

**边界：** 上述 attempt 条件对 token 中 ScheduledEventId 非空的路径生效；按 ID 完成的路径存在条件差异，不能概括成“所有完成 API 均实施同一 attempt 检查”。这也不是“客户端发取消后立即丢弃所有帧”的完整 UI 实现。[条件原文 L88–104](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/api/respondactivitytaskcompleted/api.go#L88)

在持久层，renewRangeLocked 递增 RangeId，以 PreviousRangeID 调用 UpdateShard；SQL 工作流状态更新通过 txExecuteShardLocked，在同一事务内先调用 readLockShard，读取加锁的 shard 行并核对存储 RangeID，不符返回 ShardOwnershipLostError。它将新所有权与拒绝旧持有者写入连接起来，不只是进程内 generation 变量。[递增／更新 L1156–1191](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/shard/context_impl.go#L1156)、[事务校验 L60–78及更新调用 L354–361](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/common/persistence/sql/execution.go#L60)、[存储比较 L172–194](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/common/persistence/sql/shard.go#L172)

不能把 SQL 的 AssertShardOwnership 方法名当作证据：该版本该方法是空实现，实际证据是事务内 readLockShard。历史节点追加与 mutable workflow state 更新也不应笼统称为全部处于同一个数据库事务。[空方法 L137–142](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/common/persistence/sql/shard.go#L137)、[更新流程 L349–361](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/common/persistence/sql/execution.go#L349)

当前官方文档明确：活动取消通过 heartbeat 传递，无 heartbeat 时可能继续执行，超时也不意味着 worker 的外部操作已经停止。本次未取得这些网页逐句对应的历史快照，仅将其作为 2026-10-05 所见的现行解释；不能回填为 2023 年文档原文。[取消说明](https://docs.temporal.io/encyclopedia/workflow/cancellation-and-termination)、[Activity Execution](https://docs.temporal.io/activity-execution)

### 3.2 AWS Step Functions：活跃、结束与 token 边界

当前 SendTaskHeartbeat 只重设 heartbeat 时钟，不直接生成历史事件，也不延长总 Timeout；SendTaskSuccess 以 taskToken 和输出完成任务。过期或已关闭任务的 token 会导致 TaskTimedOut。这直接区分“仍活着”与“已完成”。[SendTaskHeartbeat API](https://docs.aws.amazon.com/step-functions/latest/apireference/API_SendTaskHeartbeat.html)、[SendTaskSuccess API](https://docs.aws.amazon.com/step-functions/latest/apireference/API_SendTaskSuccess.html)

当前集成文档将 RequestResponse、等待作业的 .sync、等待回调的 .waitForTaskToken 分开；任务超时后生成新随机 token；对 .sync 作业的取消是 best effort，底层作业可能仍运行。随机回调 token 的实例绑定不能自动等同于目标资源实施的单调 fencing。[集成模式、取消及超时 token](https://docs.aws.amazon.com/step-functions/latest/dg/connect-to-resource.html)

历史日期只采用能核实的官方记录：文档历史列出 2018-10-24 改进 TimeoutSeconds／HeartbeatSeconds 描述，以及 2019-05-23 引入 callback token 等待 SendTaskSuccess／Failure。**这些记录证明功能方向的历史存在，不证明当前网页每一条错误／重试细则当日已公开。**[官方文档历史](https://docs.aws.amazon.com/step-functions/latest/dg/document-history.html)

### 3.3 更早的资源侧 fencing：Chubby

Google／USENIX 的 2006 年 Chubby 原始论文第 2.4 节直接讨论：锁已释放并由新持有者取得后，旧请求仍可能迟到；请求携带含 lock generation 的 sequencer，接收服务验证并拒绝旧 sequencer。第 2.6 节还说明 handle 绑定文件实例，删除再创建同名文件不能让旧 handle 生效，以及按 generation 条件写入。[官方论文记录](https://research.google/pubs/the-chubby-lock-service-for-loosely-coupled-distributed-systems/)、[原始 PDF，第 2.4 节，印刷页 339／PDF 第 5 页](https://www.usenix.org/legacy/events/osdi06/tech/full_papers/burrows/burrows.pdf#page=5)、[第 2.6 节，印刷页 340／PDF 第 6 页](https://www.usenix.org/legacy/events/osdi06/tech/full_papers/burrows/burrows.pdf#page=6)

作者自发表的 2016-02-08 技术文章进一步解释：仅在写入前自行检查锁仍可能因检查与写入之间停顿而失效，存储端必须参与并拒绝小于已观察到 token 的写入。它是原作者技术论述，不是专利审查结论。[Making the lock safe with fencing](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)

**影响：** 对“旧实例不能改变新实例账本／目标资源”的宽泛表述，至少已有跨年代的资源侧校验教导和 Temporal 的实际持久实现。fencing 保护的具体资源、在哪一事务边界校验，仍是必要区别；本地丢旧事件并不能撤销已发生的远端副作用。

## 4. 序号去重及校验顺序：Kafka 固定历史实现

Kafka 0.11.0.0 于 2017-06-28 发布；本次固定到 release tag 的提交 e18335dd953107a61d89451932de33d33c0fd207，不使用今天 KIP 页面全文替代 2017 年版本。[官方下载历史](https://kafka.apache.org/community/downloads/#0.11.0.0)、[tag 对象及提交](https://api.github.com/repos/apache/kafka/git/tags/4c7df668b8e2a3c72d1929818d6730f9b1edb078)

| 环节 | 已核验位置 | 精确边界 |
| --- | --- | --- |
| 先验证批大小、CRC，再进入 producer 状态分析 | Log.scala L568–576、L643–649、L810–820 | 是记录格式／完整性校验，不是 LLM 参数业务语义校验 |
| 重复快捷返回要求 producerEpoch、firstSeq、lastSeq 全部匹配 | ProducerStateManager.scala L61–65；Log.scala L743–756 | 不是只见“序号相同”就无条件接受；快捷路径在完整 validateAppend 之前 |
| 普通追加路径先检查旧 epoch、序号重置／连续性，再更新临时 producer 字段 | ProducerStateManager.scala L113–173 | 不能说所有其他事务条件都在任何临时赋值之前验证 |
| 日志追加之后才更新 producerStateManager；snapshot 存储 epoch、序号等并可重载 | Log.scala L660–685；ProducerStateManager.scala L273–299、L434–446、L535–546 | 有保留期／过期及恢复边界，不是无限期任意请求去重 |

表内原始来源：[Log.scala](https://github.com/apache/kafka/blob/e18335dd953107a61d89451932de33d33c0fd207/core/src/main/scala/kafka/log/Log.scala)、[ProducerStateManager.scala](https://github.com/apache/kafka/blob/e18335dd953107a61d89451932de33d33c0fd207/core/src/main/scala/kafka/log/ProducerStateManager.scala)。类注释 L356–369 直接说明 epoch 用于挡住 zombie writers，序号对应最近成功追加，且 producer 状态可能因保留期等因素过期。

重复快捷判定本身仅比较 epoch 和首尾序号，不逐项比对 payload；因此它不证明“同序号但不同业务内容”一定被判为非法。这是与应用级参数校验顺序比较时必须保留的差异。[isDuplicate L61–65](https://github.com/apache/kafka/blob/e18335dd953107a61d89451932de33d33c0fd207/core/src/main/scala/kafka/log/ProducerStateManager.scala#L61)

KIP-98 将稳定 TransactionalId、新实例恢复／终止旧事务、producer epoch 和持久事务日志放在同一设计动机中；但当前页面已后续编辑，具体早期披露采用以上 2017 年固定代码。其 exactly-once 范围是 Kafka 记录／事务及相应处理条件，不覆盖任意外部 API 的不可逆副作用。[官方 KIP-98](https://cwiki.apache.org/confluence/spaces/KAFKA/pages/66854913/KIP-98%2B-%2BExactly%2BOnce%2BDelivery%2Band%2BTransactional%2BMessaging)

**影响：** “校验成功才推进已处理序号”“序号联合世代”“持久状态恢复后仍挡住旧写者”已有有力组合教导；但仍需比较输入验证到底是 CRC、类型／schema、业务结果还是权限，以及去重分支本身是否绕过必要检查。

## 5. 检查点与结果未知：LangGraph 和 AWS

### 5.1 LangGraph 历史文档已提示外部核验

官方 Functional API 介绍发布于 2025-01-29；更直接的 durable execution 文档通过 PR #3355 于 2025-02-19 合并，固定提交 a01537d1a50728100a64b8f52cc898f8656a3334。[官方介绍](https://www.langchain.com/blog/introducing-the-langgraph-functional-api)、[历史 PR](https://github.com/langchain-ai/langgraph/pull/3355)、[PR 元数据](https://api.github.com/repos/langchain-ai/langgraph/pulls/3355)、[固定提交](https://github.com/langchain-ai/langgraph/commit/a01537d1a50728100a64b8f52cc898f8656a3334)

该文档 L16–18 将 checkpointer、thread identifier、单独封装非确定性／副作用 task 联结；L22 说明恢复不是从原代码行继续；L28–30 说明已完成 task 可读取记录结果，但已开始未成功完成的 task 在恢复时可能重执行，并明确要求幂等键或核验已有结果。L145–152 区分同一 thread 恢复、Graph 节点起点与 Functional entrypoint 起点。[历史文档 L16–30](https://github.com/langchain-ai/langgraph/blob/a01537d1a50728100a64b8f52cc898f8656a3334/docs/docs/concepts/durable_execution.md#L16)、[恢复起点 L140–152](https://github.com/langchain-ai/langgraph/blob/a01537d1a50728100a64b8f52cc898f8656a3334/docs/docs/concepts/durable_execution.md#L140)

现行 persistence 文档仅作为当前说明；网页迁移／重定向不能证明每句内容的原始日期。[现行官方持久化文档](https://docs.langchain.com/oss/python/langgraph/persistence)

### 5.2 AWS：START 先落地，未知结果不等于失败后安全重跑

AWS 于 2025-12-02 发布 Lambda durable functions，并公开链接 Python／TypeScript SDK。本次核验发布当日已有的 Python 提交 1e60904c9d75d490514a62a50c0c95693a2fc583，提交时间为 2025-12-02 16:34:46 UTC；该提交不是所有步骤语义的最初引入点，因此不额外声称更早公开。[官方发布文章](https://aws.amazon.com/blogs/aws/build-multi-step-applications-and-ai-workflows-with-aws-lambda-durable-functions/)、[固定提交](https://github.com/aws/aws-durable-execution-sdk-python/commit/1e60904c9d75d490514a62a50c0c95693a2fc583)

step.py 中可直接核验以下关系：

1. L59–80：已记账成功返回缓存结果，已记账失败恢复同一错误。
2. L91–105：恢复看到 STARTED 且为 AT_MOST_ONCE_PER_RETRY，先构造 StepInterruptedError 并交 retry_handler，不直接执行该分支的原步骤体。
3. L113–122：该语义等待 START 检查点确认；调用者步骤体在 L138–139 才执行；成功在 L147–155 记 SUCCEED 后返回。
4. L198–269：retry_handler 按策略可记 RETRY 后挂起，之后仍可能有新 attempt；不重试时记 FAIL 并抛 StepInterruptedError。因此不能说“永远不再执行”。

上述代码关系全部来自[发布日固定 step.py](https://github.com/aws/aws-durable-execution-sdk-python/blob/1e60904c9d75d490514a62a50c0c95693a2fc583/src/aws_durable_execution_sdk_python/operation/step.py#L59)。相关历史测试包含 STARTED／at-most-once、允许重试的挂起，以及禁止重试时的中断错误分支；本次仅阅读，未运行。[历史测试，尤其 test_step_handler_retry_interrupted_error](https://github.com/aws/aws-durable-execution-sdk-python/blob/1e60904c9d75d490514a62a50c0c95693a2fc583/tests/operation/step_test.py#L372)

2026-04-23 固定官方文档将“每 retry attempt 至多一次／至少一次”写明，并明确允许重试时仍会再执行；同一快照的 errors.md L176–187 要求捕获中断后检查外部系统。Python 示例 L20–25 说明步骤开始但结果未记账，并返回 status: unknown。[文档提交及日期](https://github.com/aws/aws-durable-execution-docs/commit/eddf871c3e81a6fe07165587b4c09e5b62be9607)、[idempotency.md L7–25](https://github.com/aws/aws-durable-execution-docs/blob/eddf871c3e81a6fe07165587b4c09e5b62be9607/docs/patterns/best-practices/idempotency.md#L7)、[外部核验 L176–187](https://github.com/aws/aws-durable-execution-docs/blob/eddf871c3e81a6fe07165587b4c09e5b62be9607/docs/sdk-reference/error-handling/errors.md#L176)、[unknown 示例](https://github.com/aws/aws-durable-execution-docs/blob/eddf871c3e81a6fe07165587b4c09e5b62be9607/examples/python/sdk-reference/error-handling/step-interrupted.py#L20)

**必须保留的限制：** 发布日代码 L118 的注释，以及上述文档 L60–61 的 warning，出现了过强的 exactly-once 措辞。本报告不采纳该承诺：START 已确认但步骤体尚未执行时也可能崩溃；禁止重试只能限制重复尝试，不能证明副作用至少发生一次。示例也不是完整的外部对账实现，不能由其简短配置推出所有重试策略下都立即到达 catch 分支。[代码注释](https://github.com/aws/aws-durable-execution-sdk-python/blob/1e60904c9d75d490514a62a50c0c95693a2fc583/src/aws_durable_execution_sdk_python/operation/step.py#L113)、[文档主段与 warning](https://github.com/aws/aws-durable-execution-docs/blob/eddf871c3e81a6fe07165587b4c09e5b62be9607/docs/patterns/best-practices/idempotency.md#L17)

**影响：** 相比笼统“做检查点并重放”，该来源直接公开了先记录开始、后执行、完成记账、中断恢复、未知结果及外部核验之间的顺序。既有报告中的 US11178197B2 则已覆盖输出已到目标但检查点未更新时查目标的另一种恢复路径，二者共同削弱把“未见完成记录”当作“未执行”的前提；并不自动解决任意不可查询／不支持幂等键的外部工具。

## 6. 新增 US／CN 专利：具体 claims、FIG 与日期

### 6.1 US20260122124A1：fencing 与跨服务器长操作取消已有从属关系

名称为 System and method for horizontal scaling of multi-tenant web applications；申请 US18/931,164，记录的申请／优先权日为 2024-10-30，A1 公开日为 **2026-04-30**。同族 EP4738141A1 于 2026-05-06 公开、主张该 US 优先权；这不是第二组独立发明证据。尚未读取优先权原始支持文件或官方审查档案，不能把 A1 每项特征都直接赋予 2024 年有效优先权。[US 文献](https://patents.google.com/patent/US20260122124A1/en)、[EP 同族文献](https://patents.google.com/patent/EP4738141A1/en)

| 位置 | 原文披露的技术关系 | 评价边界 |
| --- | --- | --- |
| 独立权利要求 1、8、15 | 分布式锁、单调递增 fencing token、操作前核验、缓存失效及释放锁 | 多租户共享资源领域，不是 LLM 内容分类 |
| 权利要求 3 从属于 1；10 从属于 8 | 接收长操作取消请求、识别操作、发布取消事件、服务器消费事件并中断操作 | 是同一 claim 的 fencing＋取消组合；未保证中断撤销已发生副作用 |
| 权利要求 7／14；FIG.3，步骤 308–316 | 资源侧仅最新 token 的写入；比较已有 token，提交／回滚 | 要求资源／存储参与，不能只靠客户端本地标记 |
| 权利要求 4／11；FIG.9 | 失效服务器检测，用户状态从外部存储恢复 | 与 claim 3 是不同从属分支，不能说一个 claim 已同时要求全部功能 |
| FIG.7 | 按操作标识跨服务发布／消费取消，说明书使用流式消息协调 | 操作取消通知不等于内容 idle 超时判定 |

表内原始来源为[US A1 的 claims 与 FIG.3、7、9说明](https://patents.google.com/patent/US20260122124A1/en)。本次核验的是公开文献转录文本，未取得 US 原始 PDF；EPO 原始 PDF 获取失败。Google 列出的非专利引用不能被当作本次已核验的审查意见、驳回理由或授权范围。

### 6.2 CN121858313A：版本校验、持久化完成事件及迟到回执屏蔽

名称为《一种分布式锁管理的方法、装置、电子设备和存储介质》，申请 CN202512059684.3；记录的申请／优先权日为 2025-12-31，A 文献公开日为 **2026-04-14**。本次没有取得 CNIPA 官方案卷或原始 PDF，只核验公开文献转录；不能将 A 文献称为已授权权利要求。[公开 A 文献](https://patents.google.com/patent/CN121858313A/zh)

权利要求 1、6 使用锁标识、持有者 ID、锁版本 Epoch 和租约版本 Interval。权利要求 7 在操作前按持有者关系比较版本：不同持有者需更高 Epoch；同持有者需更高 Epoch，或同 Epoch 且 Interval 不小于当前值。权利要求 8–9 讨论 failover 时加载持久租约、按副本剩余期限约束恢复。[claims 1、6–9](https://patents.google.com/patent/CN121858313A/zh)

更重要的组合在同一说明书：图 3 将 Locking／Unlocking 的非稳态与 Locked／Unlocked 稳态分开，通过异步持久化完成事件 ESaveCommited 进入稳态；图 4、6 讨论客户端超时标记，使迟到 Reply 不再被当作有效响应；图 7 的 S701–S703 在操作前基于版本及存储状态校验。它不是仅出现“版本”“超时”“持久化”三个词，而是把响应资格与持久状态转换联系起来。[图 3、4、6、7及相应步骤说明](https://patents.google.com/patent/CN121858313A/zh)

**边界：** 该方案是分布式锁／租约协议，不是模型输出内容判定；Interval 的单调时钟语义与持久 TTL 恢复也不能自动等同于任意应用事件 seq。说明书存在需仔细解释的条件表述，本报告不采纳其性能或完整正确性承诺。

### 6.3 Oracle 同族：US10255141B2／CN108139958B 的序号检查点恢复

US 名称为 Event batching, output sequencing, and log based state storage in continuous query processing。US15/161,043 于 2016-05-20 申请；本案 A1 是 **US20170116089A1，2017-04-27 公开**，不是另一个相近编号的同族文献；B2 于 2019-04-09 公开。原始封面列出三个印度优先权申请 5688／5689／5690/CHE/2015，日期均为 2015-10-22，但本次未取得这些基础文件，具体组合的优先权支持仍未知。[US A1](https://patents.google.com/patent/US20170116089A1/en)、[US B2 原始 PDF 封面](https://patentimages.storage.googleapis.com/37/53/26/fdc7fa59f17fcb/US10255141.pdf#page=1)

US B2 的权利要求 1、9、15 将 checkpoint marker、按间隔／批处理事件、存储输出序号，以及故障后比较当前最后输出序号和最近检查点序号连接起来；2／10 排除已输出事件，5／13 包含完成确认后快照，7 包含快照中的输出序号。FIG.4 以 CP1／CP2、O20／O24 说明恢复时重放输入而避免重复输出；FIG.8 是比较序号和决定输出的恢复流程。A1 的 FIG.4 说明中也能核验该核心关系，不能只用后来 B2 的日期代表首次公开。[B2 claims 与 FIG.4、8](https://patents.google.com/patent/US10255141B2/en)、[A1 FIG.4说明](https://patents.google.com/patent/US20170116089A1/en)

CN108139958B《用于处理事件流的事件的系统和方法》属于上述家族。原始封面确认申请 201680061633.0、申请日 2016-06-03、A 文献公开 2018-06-08、B 文献公告 **2021-10-08**，以及 PCT/US2016/035811、WO2017/069805 的 2017-04-27 公布。CN claims 1、9、14 也将序号／检查点与恢复关联，2／10 涉及排除已输出，6／13 涉及完成确认后快照，8 涉及快照输出序号；CN／US claim 文本并非完全相同。[CN 原始 PDF 封面及权利要求](https://patentimages.storage.googleapis.com/55/20/6f/31f42bb92a9d47/CN108139958B.pdf)、[CN 转录文本](https://patents.google.com/patent/CN108139958B/zh)

**影响：** 对宽泛“以输出序号和检查点共同防重复恢复”的主张，这是直接组合证据。其确定性连续查询输出与 LLM 非确定性工具调用不同，不能推出可以任意重跑副作用；同族 US／CN／WO 的各公开日和权利要求也必须分开，不能累计成多份独立技术来源。

## 7. 可见的组合启示：推论，不是审查结论

以下仅根据公开资料说明为什么存在进一步评价组合的依据；不评价任何未提供的非公开方案，也不声称已经完成法律上的结合动机／成功预期分析。

| 公开问题与组合路径 | 原始依据 | 仍需逐项检验 |
| --- | --- | --- |
| 流连接不断但没有内容 → 按解析事件判断活跃 → 首内容／后续间隔 → 单独完成事件 | [AI SDK issue／PR](https://github.com/vercel/ai/pull/17561)、[AWS heartbeat／success API](https://docs.aws.amazon.com/step-functions/latest/apireference/API_SendTaskHeartbeat.html) | 事件类型、非空／有效的判据，取消后仍接收何种事件 |
| 超时／取消不能保证旧 worker 停止 → 新实例持久世代 → 资源提交时拒旧结果 | [Chubby 第 2.4 节](https://www.usenix.org/legacy/events/osdi06/tech/full_papers/burrows/burrows.pdf#page=5)、[Temporal RangeID／attempt](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/api/respondactivitytaskcompleted/api.go#L88)、[US claim 3](https://patents.google.com/patent/US20260122124A1/en) | fencing 的资源和事务范围，是否有 target-side 校验，而非仅本地过滤 |
| 重试造成重复／旧实例污染 → epoch＋seq → 校验后追加与状态推进 → 快照恢复 | [Kafka 固定状态实现](https://github.com/apache/kafka/blob/e18335dd953107a61d89451932de33d33c0fd207/core/src/main/scala/kafka/log/ProducerStateManager.scala)、[Oracle FIG.4、8](https://patents.google.com/patent/US20170116089A1/en) | 不同校验的精确先后、重复快捷分支、状态过期及重放确定性 |
| 结果未记账不代表副作用未发生 → 分任务记账 → 开始／完成分离 → 中断查外部结果 | [LangGraph 历史 L28–30](https://github.com/langchain-ai/langgraph/blob/a01537d1a50728100a64b8f52cc898f8656a3334/docs/docs/concepts/durable_execution.md#L28)、[AWS 固定 step.py](https://github.com/aws/aws-durable-execution-sdk-python/blob/1e60904c9d75d490514a62a50c0c95693a2fc583/src/aws_durable_execution_sdk_python/operation/step.py#L91)、[AWS 外部核验](https://github.com/aws/aws-durable-execution-docs/blob/eddf871c3e81a6fe07165587b4c09e5b62be9607/docs/sdk-reference/error-handling/errors.md#L176) | 外部 API 能否查询／幂等、查完后旧操作仍完成的竞态、无法判断时是否仍重试 |

推论要点：这里既有**同一公开实现／同一从属 claim 内的联动**，也有由共同故障问题引出的跨资料连接。前者比“分别找到几个词”更强；后者仍须证明适用性、组合动机和时点，不能自动当作单一文献完整披露。Temporal 官方原作者文章也明确指出 read-before-create 可能与仍运行的旧尝试竞态；该网页标注 2024-02-27 发布但正文已更新，本文不把现行细节一律回溯到 2024 年。[原作者官方文章，Check pre-existing results](https://temporal.io/blog/idempotency-and-durable-execution)

## 8. 检索范围、核验等级与未解决项

本次只检索公开通用技术表达，并阅读官方 GitHub 仓库、固定 commit／tag／release 元数据、官方产品文档／原作者论文，以及专利公开文献及可取得的原始 PDF。覆盖 AI SDK 内容超时和工具事件、AWS Step Functions heartbeat／token／取消、Temporal 活动 attempt 与持久 RangeID、Kafka epoch／seq／追加顺序、LangGraph 重放、AWS durable step 中断，以及上述新增 US／CN 文献。未读取仓库源码、非公开专利目录、凭据、Bot 记录或生产状态，未连接任何远端主机，未将未公开方案或权利要求交给外部服务。

| 证据等级 | 本次取得 | 尚未取得 |
| --- | --- | --- |
| 可复核历史代码／文档 | AI SDK、Temporal、Kafka、LangGraph、AWS 的固定提交和相关日期 | 所有机制的最初引入点、所有历史平台差异 |
| 现行官方说明 | AWS Step Functions、Temporal 取消／超时解释等 | 每句话在最早版本中的公开日期 |
| 原始专利 PDF | US10255141B2、CN108139958B 的封面与相关正文／claims | US20260122124A1、CN121858313A 的原始 PDF；所尝试 EPO PDF 未成功取得 |
| 专利案卷／优先权基础 | 公开文献记载的申请／优先权与同族关系 | USPTO／CNIPA 完整审查历史、有效优先权支持、修改过程、当前法律状态／有效范围 |

检索未得到足以单独确认“AI SDK 所有取消路径均以持久实例 fence 丢弃迟到事件”的精确证据；不能把这项未确认解读成技术不存在。部分 GitHub 原始地址／旧 tag 请求失败后已用固定提交核实；未取得的专利原始材料则保留为未核验，而不是用搜索摘要补齐。

本报告没有确定适用申请的真实截止日，没有穷尽 CPC／IPC 分类、全语种同义表达、完整同族及引证网络，也没有核查保密申请、抵触申请规则或各法域的法律差异。因此它是**定向查新和技术事实补充，不是全面正式检索、FTO、无侵权意见、可授权承诺或审查结论**。首次公开日与优先权日分开使用；GitHub commit 时间不能单独证明仓库当时已公开，本文尽量配合公开 PR／release／官方发布文章确定可用时点。

下一步（约 2 分钟）：先核对第 1 节四项结论中哪几项位于待比较申请的真实截止日之前，再决定需要优先调取哪份原始案卷。
