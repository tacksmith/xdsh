# 智能体治理机制：公开技术基线

核查日期：2026-10-05。用途：为一般专利可行性讨论提供公开技术对照，不是专利申请、完整专利检索或确定性法律意见。

本报告只核查公开的一手论文、官方规范、官方文档及公开版本源码；未读取或上传本仓库源码、未公开草稿、凭据或运行数据。没有比较任何私有实现，没有判断新颖性、创造性、侵权或授权概率。下文“未建立”仅指所列资料没有提供该机制的证据，不表示其他公开资料不存在。arXiv 日期是预印本公开记录，不代表评审或录用。未给定申请或优先权日期，因此 2026 年论文是否构成有关时间点之前的公开资料仍需另行核对。

## 1. 自生成工具或技能的批准、评估与升级

| 一手来源与时间边界 | 已有具体机制 | 不能据此认定的完整机制 |
| --- | --- | --- |
| DGM：核查 [论文 v1](https://arxiv.org/html/2505.22954v1)，2025-05-29；[版本历史](https://arxiv.org/abs/2505.22954)列出后续修订。Skill-α：核查 [论文 v1](https://arxiv.org/html/2608.01678v1)，2026-08-03；[版本历史](https://arxiv.org/abs/2608.01678)列出 v2 2026-09-10。 | DGM §3、§5：修改自身代码，以编码基准评估；执行与自修改均在隔离沙箱内，保留可追踪的变体谱系。Skill-α §4.2：逐次编辑技能，在同一锚定问题上对比原技能与编辑后技能的执行结果，形成强化学习奖励。 | DGM 的人工监督与变体档案没有建立“批准绑定某一内容摘要—同一摘要的评估证据—部署前原状态检查—可逆升级”的事务。Skill-α 的 rollback reward 是训练中的对照奖励，不是已部署技能的撤回协议。 |
| TUF：[规范 v1.0.20](https://theupdateframework.github.io/specification/v1.0.20/)，页面明确最后修改于 2021-07-13。 | §2.1、§4.5、§5：角色与签名阈值授权目标元数据；元数据含目标文件长度与摘要；下载时校验；版本、过期时间及 snapshot/timestamp 配合防止过旧或拼接元数据被接受。 | 签名者授权不自动等于某人的人工审阅。TUF 的 rollback attack 防护是拒绝过旧元数据，不是恢复已安装程序或撤销工具副作用；它把目标文件当作不透明内容，不评估智能体行为。 |
| in-toto：[2019 年论文与发表记录](https://www.usenix.org/conference/usenixsecurity19/presentation/torres-arias)；细节核查 [规范 v1.0](https://github.com/in-toto/specification/blob/v1.0/in-toto-spec.md)，该标签首次公开日未核实，不能把全部细节倒推至 2019 年。 | §3–§5：签名 layout 指定步骤、执行者密钥及阈值；link 记录 materials/products 的摘要；MATCH 规则比较跨步骤摘要；客户端执行配置的 inspection。以此连接“谁执行了什么步骤”和“输入输出是否匹配”。 | 位级完整性不等于语义正确性。规范明确排除文件权限、时间戳等附随属性；默认验证不核验 byproducts 内容。定制 inspection 可以承载测试，但不自动提供隔离评估、当前安装原状态检查或回滚。 |
| Sigstore/Cosign：[Cosign 1.0 发布公告](https://blog.sigstore.dev/cosign-1-0-e82f006f7bc4/)，2021-07-28；以下细节据[当前验证文档](https://docs.sigstore.dev/cosign/verifying/verify/)与[bundle 规范](https://docs.sigstore.dev/about/bundle/)，首次支持版本未逐项核实。 | 默认验证容器签名中的摘要与待验证镜像是否一致；blob 验证从提供的产物计算或接受所需摘要，而非仅信任 bundle 内的提示值。验证可约束签名身份及证书签发者，并使用透明日志证明。 | 签名与身份验证没有证明签名人完成内容审阅、产物经过行为评估或部署后的可逆性。关闭 claims 检查时，签名可仍有效而载荷中的摘要声明未被核验；该配置边界不能省略。 |
| SLSA：[v1.0 发布记录](https://slsa.dev/blog)，2023-04-19；核查 [v1.0 产物验证规范](https://slsa.dev/spec/v1.0/verifying-artifacts)。 | 验证 provenance 的签名及 subject 摘要是否匹配产物，核查可信 builder、buildType 与外部参数等期望；可在注册表接收、消费者使用前或监控端验证。§Forming Expectations 还讨论保护期望策略更新的双人控制。 | 来源认证及构建可信度不证明智能体更新有益。v1.0 没有要求 resolvedDependencies 完整或递归验证；也未建立技能的人工摘要批准、当前安装状态比较和可逆部署闭环。 |

“升级前检查原状态”另有直接的传统软件机制：[Git `update-ref` 2.45.0 手册](https://git-scm.com/docs/git-update-ref/2.45.0)规定只有当前引用匹配提供的 old-oid 才更新；事务准备时对引用加锁，任一预期值不匹配则不实施该组修改。单个引用更新原子，但并发读取者仍可能看到多引用更新的一部分。这里支持的是对象引用的比较更新，不是任意文件或外部系统的统一事务；该版本页也不证明机制的首次公开时间。

“保留旧版本并切回”另有[OSTree 内容寻址部署](https://ostreedev.github.io/ostree/introduction/)和[原子回滚文档](https://ostreedev.github.io/ostree/atomic-rollbacks/)作为直接对照：保留可启动文件树，回滚选择此前的启动项。其共享可写状态由上层另行管理。两页均按当前文档核查，首次公开日未核实；它们不证明可以撤销任意工具产生的外部副作用。

本组的明确对照点是：智能体生成与评估、摘要绑定的真实性验证、原状态比较更新、版本切回分别已有具体公开实现。所列资料没有逐项建立同一个升级事务如何把这些步骤共同绑定；不能把“未找到一篇完整闭环资料”当作新颖性结论。

## 2. 人工中断、检查点与对应请求的恢复

| 一手来源与时间边界 | 已有具体机制 | 请求身份与副作用的边界 |
| --- | --- | --- |
| LangChain：[OpenGPTs/LangGraph 人在环中公告](https://www.langchain.com/blog/human-in-the-loop-with-opengpts-and-langgraph)，2024-02-08。 | 保存最后完整步骤的状态；人工中断后继续或用新输入改向；工具调用前暂停，等待确认。 | 这是产品行为及共享状态机制的明确历史公开；文章没有建立批准对工具参数摘要的不可变绑定，也没有给出外部副作用撤销协议。 |
| LangGraph Python：[0.2.57 公开源码](https://github.com/langchain-ai/langgraph/blob/0.2.57/libs/langgraph/langgraph/types.py)，[PyPI 上传记录](https://pypi.org/project/langgraph/0.2.57/)为 2024-12-10；[官方 interrupt 说明](https://www.langchain.com/blog/making-it-easier-to-build-human-in-the-loop-agents-with-interrupt)标注 2024-12-14。 | `interrupt` 抛出可恢复中断；`Command(resume=...)`提供答案。该版本源码按 task ID 寻找已保存的 resume 值，并按节点内中断索引取值；中断携带 checkpoint namespace。说明文档明确恢复会重跑该节点之前的代码，而不重跑先前节点。 | 已有执行任务范围及顺序关联。它不同于认证人工身份、证明答复指向某个不可变操作内容，或自动消除重跑造成的副作用；不能把当前多中断 ID 接口全部倒推到此版本。 |
| LangGraph：[当前 interrupts 文档](https://docs.langchain.com/oss/python/langgraph/interrupts)及[持久性文档](https://docs.langchain.com/oss/python/langgraph/persistence)。页面未给出所有新增细节的首次公开日期。 | checkpointer 保存图状态；同一 thread_id 指向该线程状态；并行中断可以把每个 interrupt ID 映射至对应恢复值。文档明确要求关注中断前操作的幂等性，并建议把副作用放在中断后或独立节点。 | thread_id 是状态定位标识，不是用户认证或内容授权。节点会重跑；RAM checkpointer 不能提供进程重启后的持久性。把副作用移至中断后也不独自证明跨崩溃的 exactly-once 外部效果。 |
| Temporal：[执行标识](https://docs.temporal.io/workflow-execution/workflowid-runid)、[事件历史](https://docs.temporal.io/workflow-execution/event)、[消息机制](https://docs.temporal.io/encyclopedia/workflow-message-passing)，均核查当前官方文档，未据此确定首次公开日期。 | namespace、Workflow Id、Run Id 定位执行；持久事件历史重建状态；Signals/Updates 将外部输入送入正在运行的工作流；Updates 可在进入历史之前由应用验证。 | 执行身份与业务请求身份需要应用映射；旧 Workflow Id 的重用还受策略与保留期影响。定位同一执行不自动验证某次人工批准的内容；工作流状态 reset 不等于撤销外部业务效果。 |
| Temporal：[幂等性与持久执行说明](https://temporal.io/blog/idempotency-and-durable-execution)标注 2024-02-27，但当前内容出现 2026 年标题；以下按当前版本解释，不把全部细节视为 2024 年原文。 | 已记录完成的 Activity 在重放时使用历史结果；Activity 仍可能因失败或超时重试。文档示例使用稳定业务键或 RunId/ActivityId，并把操作键唯一约束与业务修改放在事务内避免重复效果。 | “先查询是否存在、再写入”仍有竞争条件；checkpoint/replay 不是外部 exactly-once 的充分条件。实际保证依赖幂等 API、事务性去重或补偿，不能单靠恢复接口名称推定。 |

本组应分别比较“图状态可恢复”“恢复答案对应哪个任务/中断”“批准对象是否仍相同”“外部动作是否可能重复”。上述资料支持前三类中的部分状态与路由机制，并明确揭示重放风险；所列接口本身没有共同保证不可变内容授权与任意外部副作用的至多一次生效。

## 3. 科学工作流的产物、来源与完成验收

| 一手来源与时间边界 | 已有具体机制 | 语义、单位与完成门槛的边界 |
| --- | --- | --- |
| W3C：[PROV-DM](https://www.w3.org/TR/2013/REC-prov-dm-20130430/)、[PROV-CONSTRAINTS](https://www.w3.org/TR/2013/REC-prov-constraints-20130430/)，均为 2013-04-30 Recommendation。 | 描述实体、活动、执行者、使用、生成及派生；对 provenance 陈述施加唯一性、事件顺序、类型与不可能关系约束。 | 来源关系有效不等于数据本身正确；这些规范没有建立科学产物解析、物理量单位检查或智能体完成事件的运行时门槛。 |
| RO-Crate：[论文版本记录](https://arxiv.org/abs/2108.06503)：v1 2021-08-14、v2 2021-12-06；核查 [1.1 规范](https://www.researchobject.org/ro-crate/specification/1.1/)，当前页面标注 Published 2023-04-26，该日期不是概念首次公开日。 | [数据实体](https://www.researchobject.org/ro-crate/specification/1.1/data-entities.html)用 JSON-LD 描述文件、目录、网络资源；[provenance](https://www.researchobject.org/ro-crate/specification/1.1/provenance.html)可记录 CreateAction、输入 object、输出 result、软件 instrument 与版本。 | 这是结构化描述与包装；允许引用外部文件，也不要求每个文件都有实体描述。记录完成状态并不证明实际文件、科学 schema 或物理单位已经通过验收。 |
| Snakemake：[版本历史](https://snakemake.readthedocs.io/en/v7.18.2/project_info/history.html)记录 ensure 于 7.7.0（2022-05-16）加入；核查 7.18.2（2022-11-10）的固定文档。 | [输出检查](https://snakemake.readthedocs.io/en/v7.18.2/snakefiles/rules.html#ensuring-output-file-properties-like-non-emptyness-or-checksum-compliance)明确在接受 job 成功之前检查已标注输出的非空性或 SHA-256；[JSON Schema 校验](https://snakemake.readthedocs.io/en/v7.18.2/snakefiles/configuration.html#validation)支持配置字典与样本表。 | 这是具体运行时验收，但附加检查需要声明；配置 schema 校验不自动覆盖所有科学输出，也不证明维度、单位或实验结论正确。软件 unit test 的“unit”不能当作物理单位核验。 |
| DeployBench：[版本记录](https://arxiv.org/abs/2606.05238)：v1 2026-06-03、v2 2026-08-30；核查 [v2 §§3.2–3.3、5.3](https://arxiv.org/html/2606.05238v2)。 | 智能体结束后，隐藏验证器在最终虚拟机重跑论文指定实验，检查通用失败条件及任务专属输出；示例包括新生成且非空的训练产物。验证器可以判定已自报成功的运行失败。 | 这是运行后的基准评测，不证明部署中的控制器阻止 finish 动作。任务专属检查也不是通用科学 schema 或单位验证器。 |
| TruthInsightBench：[版本记录](https://arxiv.org/abs/2609.05079)：v1 2026-09-04、v2 2026-09-08；核查 [v2 §3.1、§3.6、§4.1、附录 B](https://arxiv.org/html/2609.05079v2)。 | 冻结执行代码/过程、中间产物与报告；私有核验锚点含重算脚本及容差。评分项具体检查对象、范围及单位一致性、实际执行、关键结论至结果的对应、数值复现及证据一致性。仅提出但未执行的测试不能获得对应分数。 | 固定 LLM judge 评分，后续汇总才是确定性的；文章明确不设置可信发现的硬性通过/失败阈值。它支持产物驱动的评测，不建立确定性的运行时完成门槛。 |

邻近替代：Nextflow [当前官方 process 文档](https://docs.seqera.io/nextflow/process)说明必需输出缺失与声明的 arity 不匹配会失败，optional 输出是例外；arity 的稳定版本标注为 23.10。这里同样支持存在性/数量检查，不能据此推定科学单位正确性。此补充没有用当前 lineage 功能去倒推早期版本。

本组的最直接运行时先例是 Snakemake 的“检查产物后才接受 job 成功”；最接近科学智能体完成声明问题的资料是 DeployBench；结论、证据与单位一致性有 TruthInsightBench 的具体评测项。来源记录、确定性文件检查、LLM 科学评分及运行时阻止完成是四种不同机制，所列资料没有证明它们天然等价。

## 使用与未解决边界

1. 后续比较先确定申请/优先权日期，再选取此前可证明公开的具体版本；发布日期、规范版本、当前网页内容与抓取日期分别记录。
2. 对一个具体机制逐项标出：受检对象、摘要/请求标识、信任主体、成功/拒绝条件、崩溃及重放行为、回滚覆盖范围。不能仅靠“self-improving”“human-in-the-loop”“evidence-grounded”等相同名称比较。
3. 再独立核查相关专利家族与具体权利要求。本文没有检索专利数据库，也没有通过汇总多个来源认定某一完整方案已经被单一资料公开。

未采用的线索：[Agent-Native Research Artifacts for AI Scientists](https://openreview.net/pdf?id=AEC0a1m5Bq)在核查时转向浏览器验证；内容、日期与机制均未验证，不能作为本报告结论的依据。
