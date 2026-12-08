# 检查点来源、所有权变化及过期输出：公开资料定向核验

核验日：2026-10-05。本轮限时约 15 分钟，选择 Temporal、Durable Task SQL、Flink 三组固定历史实现；只研究公开通用技术，不读取本仓库源代码、非公开专利稿、运行状态或凭据，不连接远端主机，不外送未公开方案。与[上轮报告](patent-followup-public-sources-2026-10-05.md)分开保存。

## 1. 结论与命中边界

1. **已有较直接的“当前 Run 改变，旧已完成结果保留原来源”披露。** Temporal 2023 年固定版本重置到新 Run 时分叉旧历史、按旧 events 重建；原活动 Started 中的 attempt／identity，以及 Completed 中的 identity／result 仍在原历史中，不因新的目标 RunID 被重新制造成新 worker 结果。这里直接命中的是历史结果来源，不是所有任意部分输出检查点。[历史构造](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/workflow/history_builder.go#L339)、[分叉](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/ndc/workflow_resetter.go#L552)、[重建](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/ndc/state_rebuilder.go#L110)
2. **数据库事务内保存进展并释放所有权已有明确实现。** Durable Task SQL 2024 年固定版本把状态／custom status、新增历史、后续消息和 LockExpiration 清空放在同一检查点事务内。它不等于取消请求到达时立即原子冻结任意部分输出，亦不等于每个旧租约提交都被拒绝。[检查点事务 L716–1015](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/Scripts/logic.sql#L716)
3. **fail-closed 的直接证据有明确资格边界。** Temporal token attempt 不符／工作流已关闭时拒绝完成；Durable Task SQL 对旧 ExecutionID／非运行实例不入结果队列，对已消费任务的重复完成事务回滚；Flink 按原 ExecutionAttemptID 接受 checkpoint ack，未知或已丢弃检查点不纳入成功状态。它们不统一等价于“仅凭租约时间过期，任意完成或备用输出必定禁止”。[Temporal 完成资格](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/api/respondactivitytaskcompleted/api.go#L66)、[SQL 完成资格及回滚](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/Scripts/logic.sql#L1312)、[Flink ack](https://github.com/apache/flink/blob/b1fe7b4099497f02b4658df7c3de8e45b62b7e21/flink-runtime/src/main/java/org/apache/flink/runtime/checkpoint/PendingCheckpoint.java#L384)
4. **本轮没有核实一个来源同时完整覆盖全部严格关系。** 尤其仍未证明“任意已保存部分结果携带不可改写的原 producer-attempt，取消／移交同时原子保存该部分结果，并对过期持有者所有备用交付路径 fail-closed”的完整统一方案。这个未核实结果不是全球不存在的证明，也不是新颖性／创造性／授权概率或 FTO 判断。

## 2. 来源一：Temporal v1.20.0

### 固定版本与日期

官方 release 的 published_at 为 **2023-02-17 21:47:12 UTC**；tag 对应提交 b313b7f586415f98dde332c6b4d1801e48b187a4。采用这个已发布版本，不把当前文档的后改内容回填到当时。[release](https://github.com/temporalio/temporal/releases/tag/v1.20.0)、[release 元数据](https://api.github.com/repos/temporalio/temporal/releases/tags/v1.20.0)、[tag 元数据](https://api.github.com/repos/temporalio/temporal/git/ref/tags/v1.20.0)

### 原结果来源与新执行身份分开

| 位置 | 可复核事实 | 未覆盖项 |
| --- | --- | --- |
| history_builder.go L154–188 | 明确区分写入 Started 时的 originalRunID、链首 firstRunID；Started 记录 OriginalExecutionRunId／FirstExecutionRunId／Attempt | 并非每个任意结果对象都有独立 producer epoch |
| 同文件 L339–376 | ActivityTaskStarted 存 scheduled event、attempt、identity；Completed 存 started event、identity、result | Completed 通过 StartedEventId 关联 attempt，不直接重复存 attempt 字段 |
| workflow_resetter.go L402–452、L552–572 | 给 resetRunID 生成新 history branch token，ForkHistoryBranch 指向原 branch／fork node；新工作流 key 使用 resetRunID | 分叉不等于重跑旧已完成活动，亦不是复制后改写原 identity 的证明 |
| state_rebuilder.go L110–165、L223–240；mutable_state_rebuilder.go L299–311 | 读取 base branch 的原 events，交给目标 workflow 的 ApplyEvents；活动 Started／Completed 使用原 event 做 Replicate | 重建 mutable state 会设置新的目标执行上下文；不是全部状态字段永远不变 |

表内原始来源：[history_builder.go](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/workflow/history_builder.go)、[workflow_resetter.go](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/ndc/workflow_resetter.go)、[state_rebuilder.go](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/ndc/state_rebuilder.go)、[mutable_state_rebuilder.go](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/workflow/mutable_state_rebuilder.go)。

**事实与推论分开：** 代码明确保留原分支历史，并使用原活动事件。由此可推论，已完成历史结果的 worker 来源不必随 reset 的新 Run 改标；但不能把 event identity 视为经过密码学认证的物理生产者身份，也不能把事件历史泛化成所有用户自定义检查点格式。

### 终止／移交的事务边界与过期完成

resetter L141–153 对当前运行工作流加入 terminate，并形成 mutation；L344–379 将 current mutation 和 reset snapshot 一起送 UpdateWorkflowExecution。SQL 后端 execution.go L354–449 在一个 shard-locked 事务中核对 current Run、更新 old mutation 并创建 new snapshot。这提供了**当前执行状态终止／替换与恢复状态提交**的联动。[终止及 mutation](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/ndc/workflow_resetter.go#L141)、[联合持久请求](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/ndc/workflow_resetter.go#L344)、[SQL 同事务状态更新](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/common/persistence/sql/execution.go#L354)

不能说全部历史数据和外部输出都与该状态更新同一事务：SQL L342–351 先追加 history，再进入状态事务；外部副作用和任意未记账文本不在上述代码的事务对象中。这里的 reset termination 也不能自动等同于合作式 cancel 的全部语义。[先追加 history 的代码](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/common/persistence/sql/execution.go#L340)

RespondActivityTaskCompleted L66–104 先定位 Run、拒绝关闭工作流，再核对活动及 token.Attempt，之后才追加 Completed；attempt 不符返回 ErrActivityTaskNotFound。该 attempt 条件要求 token.ScheduledEventId 非空，按 ID 完成路径不能无条件套用。[完成检查](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/api/respondactivitytaskcompleted/api.go#L66)

**部分 checkpoint 的反例边界：** heartbeat 进度存为 ActivityInfo.LastHeartbeatDetails；重试时 ai.Attempt++，同时记录 RetryLastWorkerIdentity。不能仅凭已完成历史保留 identity，就断言每一份恢复 heartbeat detail 都有独立、不改写的原 producer-attempt 元组。尤其旧 detail 与“当前 attempt”是不同概念。[UpdateActivityProgress L1065–1074](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/workflow/mutable_state_impl.go#L1065)、[retry 更新 L3820–3830](https://github.com/temporalio/temporal/blob/b313b7f586415f98dde332c6b4d1801e48b187a4/service/history/workflow/mutable_state_impl.go#L3820)

## 3. 来源二：Microsoft Durable Task SQL v1.4.0

### 固定版本与日期

官方 v1.4.0 release 发布于 **2024-10-10 18:28:37 UTC**，固定提交 e477b0077a68e88f7955a56da5c319eb05ae61c7。[release](https://github.com/microsoft/durabletask-mssql/releases/tag/v1.4.0)、[release 元数据](https://api.github.com/repos/microsoft/durabletask-mssql/releases/tags/v1.4.0)、[tag](https://api.github.com/repos/microsoft/durabletask-mssql/git/ref/tags/v1.4.0)

### 保存旧历史不是重标成当前 worker 生产

SqlOrchestrationService.cs L348–383 将 Events 与 NewEvents 分开，仅把新事件传给新增历史参数；ReadHistoryEvents L622–650 从数据库恢复原事件，并按 ExecutionID 限定同一历史。HistoryEventSqlType.cs L83–100 使用事件原 Timestamp／TaskID，并能复用已经存在的 payload ID。因此同一逻辑执行被另一个 worker 接管时，已有历史／结果不必重新写成新事件。[新增历史调用](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/SqlOrchestrationService.cs#L348)、[历史恢复](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/SqlOrchestrationService.cs#L622)、[原时间及已有 payload](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/SqlTypes/HistoryEventSqlType.cs#L83)

**重要限制：** 这些记录的 ExecutionID 是逻辑 orchestration 执行身份，不是 worker 的 LockedBy，也不能等同于活动物理 attempt。该历史 SQL 类型的字段本身没有独立原 producer-worker／producer-attempt。因此这是“历史不因接管重写”的证据，不是严格原生产者元数据全部保持的证据。ContinueAsNew 分支还明确删除旧 runtime history，不能说跨全部新执行永远保留旧来源。[历史字段](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/SqlTypes/HistoryEventSqlType.cs#L17)、[ContinueAsNew 删除 L752–774](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/Scripts/logic.sql#L752)

### 原子进展保存／解锁，以及有条件的 fail-closed

| 固定 logic.sql 位置 | 已披露关系 | 不能扩大到 |
| --- | --- | --- |
| _CheckpointOrchestration L716–727、L776–840、L951–1015 | 在同一 BEGIN／COMMIT TRANSACTION 内保存 custom status、状态、payload、新历史／后续消息，同时 LockExpiration = NULL 释放锁 | 任意外部副作用原子提交；cancel 请求瞬间固定所有内存部分结果 |
| _CompleteTasks L1319–1363 | 先 HOLDLOCK 检查 InstanceID、ExecutionID 及 Running／Suspended，合格才保存结果消息 | 每次物理活动 attempt 都有单调 fence；过期时间本身一定令结果无效 |
| 同方法 L1369–1385 | 完成任务删除数不符时 ROLLBACK，已准备的数据库结果／消息不提交 | 撤销已经在外部系统发生的活动副作用 |
| TerminateInstance L458–514 | 取消／终止请求持久为 ExecutionTerminated 消息；之后可由检查点更新终态 | 请求事务与部分进度检查点天然就是同一个事务 |

表内原始来源：[固定 logic.sql](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/Scripts/logic.sql)。Checkpoint 新历史的唯一键冲突被实现注释解释为 split-brain 检测，C# L389–392 将其记录为重复执行，而不是生成替代完成结果。[唯一键保护 L951–953](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/Scripts/logic.sql#L951)、[重复分支](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/SqlOrchestrationService.cs#L385)

不能将该版本概括为所有过期持有者完成 fail-closed：Checkpoint 参数和 Instances 更新条件没有传入／比较 LockedBy 或旧租约；_CompleteTasks 的门槛是逻辑 ExecutionID、状态及任务消费资格，不是简单比较 LockExpiration 是否过期。它防止某些重复／旧执行结果持久化，但不能由此推导“租约一过期，旧 worker 一定不能先提交”。[Checkpoint 参数及更新条件](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/Scripts/logic.sql#L716)、[活动完成条件](https://github.com/microsoft/durabletask-mssql/blob/e477b0077a68e88f7955a56da5c319eb05ae61c7/src/DurableTask.SqlServer/Scripts/logic.sql#L1312)

## 4. 来源三：Apache Flink 1.20.0

官方公告发表于 **2024-08-02**；release-1.20.0 tag 签注时间为 2024-08-01，指向提交 b1fe7b4099497f02b4658df7c3de8e45b62b7e21。技术公开日期采用公告，不把 tag 创建时间直接当公众可取得日期。[官方公告](https://flink.apache.org/2024/08/02/announcing-the-release-of-apache-flink-1.20/)、[tag 对象](https://api.github.com/repos/apache/flink/git/tags/c177558aa3bd23f080ace77d819a01a08aadf570)

StateAssignmentOperation.java L230–269 为当前 execution attempt 分配恢复状态，但 JobManagerTaskRestore 使用的是 **restoreCheckpointId**，不是当前 attempt ID。新执行身份与来源检查点身份明确分开；这不证明每个已恢复结果携带原物理 producer attempt。[恢复赋值 L230–269](https://github.com/apache/flink/blob/b1fe7b4099497f02b4658df7c3de8e45b62b7e21/flink-runtime/src/main/java/org/apache/flink/runtime/checkpoint/StateAssignmentOperation.java#L230)

PendingCheckpoint.java L160–165 按当时 execution.getAttemptId 建立期待 ack 集合；L389–404 先检查 disposed，再按原 attempt 移除等待项，不认识的 attempt 返回 UNKNOWN、已丢弃返回 DISCARDED，不进入状态确认路径。CheckpointMetadata.java L35–62 保存 checkpoint ID、operator states、master states、properties；**该顶层 metadata 没有原 producer attempt 字段**，不能把待确认集合中的 attempt 都当成完整持久来源账本。[期待原 attempt](https://github.com/apache/flink/blob/b1fe7b4099497f02b4658df7c3de8e45b62b7e21/flink-runtime/src/main/java/org/apache/flink/runtime/checkpoint/PendingCheckpoint.java#L160)、[拒绝 ack 路径](https://github.com/apache/flink/blob/b1fe7b4099497f02b4658df7c3de8e45b62b7e21/flink-runtime/src/main/java/org/apache/flink/runtime/checkpoint/PendingCheckpoint.java#L384)、[持久 metadata 顶层字段](https://github.com/apache/flink/blob/b1fe7b4099497f02b4658df7c3de8e45b62b7e21/flink-runtime/src/main/java/org/apache/flink/runtime/checkpoint/metadata/CheckpointMetadata.java#L32)

StopWithSavepointTerminationManager.java L61–87 明确先处理 completedSavepointFuture，再处理执行终止 future。这是有顺序的保存／停止协调，不是“取消标记与任意部分结果同一数据库事务”的证据，也不保证任何失败途中都成功获得新 savepoint。[固定 stop-with-savepoint 流程](https://github.com/apache/flink/blob/b1fe7b4099497f02b4658df7c3de8e45b62b7e21/flink-runtime/src/main/java/org/apache/flink/runtime/scheduler/stopwithsavepoint/StopWithSavepointTerminationManager.java#L61)

## 5. US／CN 原始文献补核：取得与未取得分开

### 5.1 US20260122124A1 及 EP4738141A1 同族

US 公开文本记载申请 18/931,164、申请／优先权 2024-10-30、A1 公开 **2026-04-30**。本轮 USPTO image-ppubs／ppubs PDF 端点返回非 PDF，尝试的公开重印 PDF 也未得到 PDF；Patent Center 数据路径仅返回网页外壳。因此 **US 原始公开 PDF 和官方公开日期的独立复核仍未完成**；2024-10-30 不得当作公开日，Google 的 Pending 不当法定状态。[US 公开文本及日期](https://patents.google.com/patent/US20260122124A1/en)

本轮成功取得 **EPO 官方 EP4738141A1 原始 PDF，共 32 页**。封面直接记载 EP 申请 25211454.1、申请日 2025-10-27、公开日 **2026-05-06，Bulletin 2026/19**，以及 US202418931164 的 2024-10-30 优先权。它确认相关 US 申请标识，但不替代 US A1 公开日期的原始证明，也不能用 EP 日期推断具体 US 特征的有效优先权。[EPO 原始 PDF 封面](https://data.epo.org/publication-server/rest/v1.2/publication-dates/20260506/patents/EP4738141NWA1/document.pdf#page=1)

可直接核验的 EP 位置：PDF 第 18 页 claims 1、3、4；第 19 页 claim 7；第 7–8 页说明段 [0067]–[0070] 解释 FIG.3 中单调 fencing token、资源比较最高已见 token、拒低 token；第 12–13 页 [0145] 起解释 FIG.7 跨服务器取消。[claims 第 18 页](https://data.epo.org/publication-server/rest/v1.2/publication-dates/20260506/patents/EP4738141NWA1/document.pdf#page=18)、[claim 7 第 19 页](https://data.epo.org/publication-server/rest/v1.2/publication-dates/20260506/patents/EP4738141NWA1/document.pdf#page=19)、[FIG.3 说明第 7 页起](https://data.epo.org/publication-server/rest/v1.2/publication-dates/20260506/patents/EP4738141NWA1/document.pdf#page=7)、[FIG.7 说明第 12 页起](https://data.epo.org/publication-server/rest/v1.2/publication-dates/20260506/patents/EP4738141NWA1/document.pdf#page=12)

**新增而不能混同的事实：** EP claim 3 从属 claim 1 或 2，加入取消；EP claim 4 从属任何在先 claim，因此 EP 文本可形成 fencing＋取消＋失效后会话恢复的从属链。上轮 US claim 4 的从属关系不同，不能用 EP 文字替换 US claims。原始 EP PDF 在上述位置尚未给出“恢复部分结果保持原 producer-attempt”或“取消与任意部分结果原子保存”的直接限定。[EP claims 1、3、4 原页](https://data.epo.org/publication-server/rest/v1.2/publication-dates/20260506/patents/EP4738141NWA1/document.pdf#page=18)

可得案卷入口：[USPTO Patent Center（申请 18931164）](https://patentcenter.uspto.gov/applications/18931164)、[EPO Register（EP25211454）](https://register.epo.org/application?number=EP25211454&tab=doclist)。本轮没有读取完整审查通信或形成法定状态结论。

### 5.2 CN121858313A

公开文本记载 CN202512059684.3、申请／优先权 2025-12-31、A 文献公开 **2026-04-14**；Google 收录的 PB01／SE01 项不当作已核验官方法律状态。原始 CN PDF 本轮仍未取得，CNIPA 公报入口 SSL 超时，EPO OPS 全文请求返回 403／fair-use 拒绝，未绕过这些限制。因此 **CN 原始公开公告与真实公开时间的官方复核仍未完成**，不得把申请日等同公开日。[CN 公开文本](https://patents.google.com/patent/CN121858313A/zh)

可见技术位置仍限于转录的 claims 7–9 与图 3、4、6、7：版本比较、持久化完成事件、迟到 Reply 屏蔽和 failover 租约恢复；它们不能证明任意业务检查点的原生产者身份保持。由于原 PDF 未取得，本轮不伪造页码，也不把转录 claims 宣称为已授权范围。[claims／图说明转录](https://patents.google.com/patent/CN121858313A/zh)

可得入口：[CNIPA 专利公布公告系统](https://epub.cnipa.gov.cn/)、[USPTO Global Dossier 的该 CN 申请入口](https://globaldossier.uspto.gov/result/application/CN/202512059684/1)、[Espacenet 公开文献入口](https://worldwide.espacenet.com/publicationDetails/biblio?CC=CN&NR=121858313A&KC=A&FT=D)。入口可链接不等于完整案卷已取得，不能据此作现时法律状态断言。

## 6. 范围、未覆盖项与使用方式

本轮深入核验三组官方固定源码，日期由 release／公告确定；未执行测试，也未对代码作形式化正确性证明。Spark 定向检索未得到本轮足够直接且固定版本的证据，Ray 未完成深入源码核验，不能作为不存在先例的阴性结论。没有穷尽旧版本、所有存储后端、全部专利同族／引证、优先权基础和审查档案。

严格比较时必须分开：当前调度 owner、逻辑 Run／ExecutionID、物理 producer attempt、checkpoint ID、事件历史来源、部分活动进度、外部副作用。**当前 owner 获得使用旧结果的权限，不等于旧结果改成它新生产；保留原 checkpoint ID，也不等于保存每个结果的原 producer attempt。** 本轮证据支持这些区分，但不能证明任意实现都满足严格组合。

本报告只是限定范围的公开技术事实核验，不作全球新颖性、授权概率、侵权／FTO 或审查结论；公开日和优先权日分开，Google 聚合状态不代替法定状态。

下一步（约 2 分钟）：阅读第 2 节“部分 checkpoint 的反例边界”，先确定待比较对象需要证明的是原历史事件来源，还是每份部分结果的独立 producer-attempt 来源。
