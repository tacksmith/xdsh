# 恢复执行与依赖失效：公开技术近邻核验

核验日期：2026-10-06。范围：三个代表项目的公开一手资料；共四个通用检索查询。未搜索或上传项目私有内容，未读取凭据、生产状态，未连接远程工作站、安装软件或运行模型。本文提供技术比较素材，不作授权概率或法律结论。

## 版本与日期证据

| 代表来源 | 固定版本及本次实际阅读范围 | 日期证据及限制 |
| --- | --- | --- |
| Temporal | SDK-Go `v1.27.0`；`internal/activity.go`、`internal/workflow.go`、`internal/internal_event_handlers.go`；另读当前官方 Activity 定义文档作为语义说明 | 初读[发行页](https://github.com/temporalio/sdk-go/releases/tag/v1.27.0)未取得年份。后续直读[GitHub 发行 API](https://api.github.com/repos/temporalio/sdk-go/releases/tags/v1.27.0)，`published_at=2024-06-13T23:33:32Z`；变更日期未被代用。当前 Activity 文档不能证明历史版本在某日已公开相同措辞。 |
| Snakemake | `v7.32.4`；`snakemake/persistence.py`、`snakemake/dag.py` | [固定版本 CHANGELOG](https://raw.githubusercontent.com/snakemake/snakemake/v7.32.4/CHANGELOG.md)标注 `2023-08-18`；[发行页](https://github.com/snakemake/snakemake/releases/tag/v7.32.4)显示 `18 Sep 14:43`。后续直读[发行 API](https://api.github.com/repos/snakemake/snakemake/releases/tags/v7.32.4)，`published_at=2023-09-18T14:43:30Z`。两类日期不一致保留，不把 CHANGELOG 日期当作 GitHub 发行时间。 |
| Bazel | `7.0.0`；同一 tag 下 `site/en/reference/skyframe.md`、`site/en/remote/caching.md`，属于固定版本官方机制规范 | [官方发行公告](https://blog.bazel.build/2023/12/11/bazel-7-release.html)正文署期 **2023-12-11** 并说明 7.0 已发布；[发行页](https://github.com/bazelbuild/bazel/releases/tag/7.0.0)关联 `7.0.0`。该日期可作为此固定版本的公开发行证据，**不证明这些机制首次出现于该日**。 |

主代理随后通过公开 GitHub tag API 补核完整标识：Temporal [`b376f241c4a55be78a0afbe36a2049030b4b0150`](https://api.github.com/repos/temporalio/sdk-go/git/ref/tags/v1.27.0)、Snakemake [`0998cc57cbd02c38d1a3bbf1662c8b23b7601e20`](https://api.github.com/repos/snakemake/snakemake/git/ref/tags/v7.32.4)、Bazel [`d798ebde6c6394203a87b5f1a6b62ecfc3880991`](https://api.github.com/repos/bazelbuild/bazel/git/ref/tags/7.0.0)，三者返回 `type=commit`。这是2026-10-06当前 tag 指向核验，不是签名历史存证或完整仓库快照，也不单独证明每个特征在发行日的公开支持。搜索抓取时间、当前版权年份及当前网页内容均不作为最早公开日期。

## 近邻一：Temporal 的恢复记录与重试边界

SDK 的 `ExecuteActivity` 将输入、活动 ID、超时及重试策略组成调度命令；`handleActivityTaskCompleted` 从历史完成事件取回结果并完成对应回调。`SideEffect` 在重放时读取已有结果，在首次执行时调用函数，随后生成 marker 命令。它展示的是“历史事实驱动恢复”，并非任意外部动作的事务性提交。[固定版本事件处理源码](https://raw.githubusercontent.com/temporalio/sdk-go/v1.27.0/internal/internal_event_handlers.go)

`StartToCloseTimeout` 的注释明确：服务器通过超时推断活动未及时完成，而非直接检测 Worker 崩溃；`GetHeartbeatDetails` 使重试尝试获得先前报告的进度。这对应“超时/心跳检测 → 调度重试 → 从已报告进度继续”。心跳进度不等于外部系统的提交凭证。[固定版本 Activity 接口](https://raw.githubusercontent.com/temporalio/sdk-go/v1.27.0/internal/activity.go)

官方文档明确，已完成且记录的活动在重放时不重新执行；没有向服务器报告完成的活动可能被重试；幂等键的去重由被调用服务实施。因此“外部动作已生效、完成报告丢失”仍是结果不确定窗口。安全重试依赖外部幂等协议、结果查询或应用补偿，不能仅凭超时认定动作未发生。[当前官方 Activity 定义原文](https://github.com/temporalio/documentation/blob/main/docs/encyclopedia/activities/activity-definition.mdx)

SDK 的 `SideEffect` 文档还指出工作流任务失败后可重新调度执行；该 API 旨在保存随机数等短小非确定性计算的结果。**不能因其名称而推断它替外部写操作提供不重复执行保证。**[固定版本 Workflow 接口](https://raw.githubusercontent.com/temporalio/sdk-go/v1.27.0/internal/workflow.go)

核验边界：本次阅读的是 SDK 历史消费与命令构造路径，没有审计 Temporal Server 的数据库写入、事务边界或故障注入测试；不对服务端端到端持久性作独立源码证明。

## 近邻二：Snakemake 的持久元数据与受影响作业集合

`Persistence.started` 为输出写入未完成记录；`finished` 保存代码、输入集合、参数、环境及可获得的输入校验和，然后删除未完成记录。`_input_changed` 比较的是记录的输入集合，不能误读为任意输入内容的语义变化检测。[固定版本持久化源码](https://raw.githubusercontent.com/snakemake/snakemake/v7.32.4/snakemake/persistence.py)

`DAG.update_needrun` 对较新输入检查旧校验和，按启用的 `rerun_triggers` 检查参数、输入集合、代码和软件环境；再以队列遍历依赖及下游依赖，把作业加入 `_needrun`。缺少校验和或不适用时不会据此认定内容相同；`ancient` 输入存在跳过下游触发的分支。它实现的是配置条件下的作业级局部重执行。[固定版本 DAG 源码](https://raw.githubusercontent.com/snakemake/snakemake/v7.32.4/snakemake/dag.py)

技术边界：规则对输入、参数和环境的声明决定可检测范围；这条已读路径既不理解自然语言证据的真假，也不负责远端不可逆动作去重。未完成记录证明作业未被完整登记完成，不能证明该作业所有副作用都未发生。Snakemake 跨工作流缓存的具体 hash 实现本次未取得，本文不据搜索摘要扩展其保证。

## 近邻三：Bazel 的依赖图失效与缓存复用条件

固定版本 Skyframe 规范要求计算通过 `env.getValue` 登记依赖；输入改变后，失效沿反向依赖的传递闭包传播。7.0.0 规范明确采用自底向上失效，并描述 change pruning：重算节点值与旧值相同时，可恢复仅因该变化而失效的后继节点。局部重执行的粒度是图节点，单节点失效通常整体重算。[7.0.0 Skyframe 规范](https://raw.githubusercontent.com/bazelbuild/bazel/7.0.0/site/en/reference/skyframe.md)

远程缓存规范区分 action hash → 结果元数据的 action cache，以及保存输出内容的 CAS；动作声明输入、输出名称、命令行和环境。复用依赖可复现性。该固定版本的已知问题包括执行期间输入变化污染缓存，以及未跟踪的工作区外工具导致错误共享命中。[7.0.0 缓存规范](https://raw.githubusercontent.com/bazelbuild/bazel/7.0.0/site/en/remote/caching.md)

技术边界：已登记依赖完整且计算确定，才支持上述增量正确性推理；内容寻址解决对象识别，不能证明证据真实、外部服务状态未变化或缓存生产者可信。本次没有取得并审计 Skyframe Java 失效实现，以上关系来自固定版本官方规范，不能称为完整代码验证。

## 可用于技术比较的关系

| 待比较关系 | 已核实近邻 | 比较时应具体描述的差异 |
| --- | --- | --- |
| 保存结果并在崩溃后继续 | Temporal 历史结果/marker/心跳；Snakemake 完成元数据 | 保存的是哪些事实；何时确认；报告丢失如何判定；恢复依赖哪些外部凭证。 |
| 输入变化仅重做受影响部分 | Snakemake 作业下游传播；Bazel 反向依赖闭包 | 证据如何成为节点；动态依赖如何登记；变化类别、传播停止条件和重执行粒度。 |
| 重算后允许保留后继 | Bazel change pruning | 新旧值的等价定义；相同内容但来源、有效期或权限变化时是否仍可复用。 |
| 同输入复用旧产物 | Bazel action cache/CAS；Snakemake 元数据检查 | 键覆盖哪些输入和环境；生产者身份、完整性、时效及未声明依赖如何验证。 |
| 失败后安全重试 | Temporal 超时、重试、外部幂等协议 | 不确定结果是否单列；使用哪个操作键；如何查询、补偿或要求人工确认。 |

**组合启示（研究推断，非声称已有一个来源完成全部组合）**：把恢复记录与依赖图连接时，需要分别保存“历史上确认发生的动作事实”与“当前版本仍可复用的计算产物”。证据变更可使产物和后继判断失效，但不能抹除已确认的外部动作；反过来，动作仍有确认记录，也不代表依赖旧证据的结论仍有效。对于完成未获确认的动作，应先经过查询/幂等/补偿判定，再决定是否把它送入重执行集合。

仅将“持久化 + DAG + 重试 + 缓存”并列不足以说明具体技术贡献；可比较的对象是上述记录、版本、失效及副作用判定之间的因果约束。这是基于三个来源各自保证边界提出的工程比较框架，没有核对本项目实现或任何私有方案。

## 未核实项与取证限制

1. 各机制最早公开日期、每个特征在历史文本中的支持及完整档案快照；Temporal／Snakemake 发行 API 时间已补核，但不能据此宣称最早公开。Snakemake CHANGELOG 与发行页月份冲突保留原样。
2. Temporal 服务端持久化事务、Bazel Java 失效实现以及 Snakemake 跨工作流缓存 hash 源码；没有从名称或其他版本推断能力。
3. 首选 Snakemake v8.0.0 的相关源码请求未取得原文，故技术结论采用已读的 v7.32.4；v8.0.0 的发行页不用于给 v7.32.4 机制定年。
4. 未执行任何框架、恢复测试或性能实验；未形成专利全文检索、权利要求对照或申请日前公开性的法律判断。

补核访问边界：网页工具未能读取上述 GitHub API；普通 shell 首次受无响应本地代理及沙箱 DNS 限制。有限、只读的公开 API 网络访问随后取得上述字段；一次 Snakemake SSL 连接超时后单独重试成功。没有修改网络设置、连接远程工作站或上传私有资料。具体结果进入[本轮内部执行记录](../launch/patent/grant-strengthening-evidence-2026-10-06.json)。

下一步：把候选按“触发变化 → 所依赖记录 → 失效/恢复判定 → 执行动作 → 不确定结果处置”对照；[本轮筛选附录](../launch/patent/grant-candidate-selection-2026-10-06.md)已经完成这一有限比较。正式历史取证仍需完整档案与逐特征日期支持。
