# 通用成果验收与恢复机制的强基线

访问日期：2026-10-06。范围：公开科学／构建工作流的一手资料；未读取本项目源码、交底书、真实工作区或凭据，未连接管理主机。本笔记只比较通用机制，不判断任何方案的新颖性、创造性或可授权性。

结论：对照应允许固定执行定义、相同的实际成果验证器、失败重试／恢复、独立复验和签名验收证明共同使用。把对照限制为退出码、日志或单一 hash，会遗漏已经公开的能力。下文“组合基线”是明确的工程设计建议，不是任一工具的开箱保证。

## 固定版本及实际保证

| 机制与一手来源 | 已公开的能力 | 不能由此直接推出的保证 |
| --- | --- | --- |
| Snakemake **8.30.0**：[ensure／retries](https://snakemake.readthedocs.io/en/v8.30.0/snakefiles/rules.html#ensuring-output-file-properties-like-non-emptyness-or-checksum-compliance)；[固定版 DAG 实现](https://raw.githubusercontent.com/snakemake/snakemake/v8.30.0/snakemake/dag.py) | 生成输出后、认定 job 成功前检查非空或预期 SHA-256；预期值也可由函数给出。可为失败 job 配置 retries，文档明确建议对空文件／校验和失败重试。规则还能运行 Python／外部脚本，所以对照可使用实际语义验证器。 | `ensure` 本身不是任意语义验证 DSL；hash 在预期值可信及抗碰撞假设下证明内容对应，不能证明科学正确性。重试会重新执行工作；没有由此获得副作用幂等或事务回滚保证。不能把生成后检查推断为所有已跳过成果都会持续复验。 |
| Snakemake **8.30.0**：[跨工作流缓存](https://snakemake.readthedocs.io/en/v8.30.0/executing/caching.html)；[环境固定](https://snakemake.readthedocs.io/en/v8.30.0/snakefiles/deployment.html#freezing-environments-to-exactly-pinned-packages) | 缓存以 Merkle 方式纳入上游步骤、参数、软件栈及原始输入；`cache: True`／`all` 纳入软件栈。Conda 显式 pin 可固定到具体包构建。 | 文档限定缓存参数的声明方式，不允许在脚本直接使用未纳入 hash 的 config／全局变量；缓存仍标为实验性。pin 安装失败会回退普通环境定义。规则可修改；缓存 key 和环境文件 hash 都不自动让整个执行定义不可变。 |
| in-toto **spec v1.0**：[规范 §4.3、§5](https://raw.githubusercontent.com/in-toto/docs/v1.0/in-toto-spec.md)；Python **v3.0.0**：[verifylib](https://raw.githubusercontent.com/in-toto/in-toto/v3.0.0/in_toto/verifylib.py) | 签名 layout 定义授权执行者、link 门槛、materials／products 的 `MATCH`、`REQUIRE`、`DISALLOW` 等规则。inspection 在验证时实际运行 layout 指定命令，非零退出中止；可对最终成果重新执行语义检查，不能仅归类为事后日志。 | `expected_command` 不匹配仅告警，既不失败也不证明同名可执行文件相同。实现允许签名校验后代入参数，故固定 layout 还须绑定参数值。inspection 启动进程并可落盘 link；从这些机制推不出禁止文件／网络副作用。artifact 规则约束记录到的对象，不等于全系统访问控制。 |
| SLSA **spec v1.2**：[provenance verification](https://slsa.dev/spec/v1.2/verifying-artifacts)；[BuildDefinition](https://slsa.dev/spec/v1.2/build-provenance#builddefinition)；[VSA](https://slsa.dev/spec/v1.2/verification_summary) | 验签、核对成果 `subject.digest`、可信 builder 与预期 `buildType`／`externalParameters`；L3 要求外部参数完整。VSA 能绑定成果、验证者、策略和 `PASSED`／`FAILED`，支持委托信任；消费者需验签并检查成果、验证者、资源、通过结果和期望级别。 | provenance 表示来源与构建过程，不等于功能／科学正确性。构建依赖完整性到 L3 仍是 best effort。VSA 策略 digest 是 SHOULD，输入证明清单和验证时间可选；不能仅见 `PASSED` 就推定当前策略已复验或新鲜度满足要求。VSA 也不防验证者自身失陷。 |
| Nextflow **v24.10.0**：[固定 tag 的 cache／resume 文档](https://raw.githubusercontent.com/nextflow-io/nextflow/v24.10.0/docs/cache-and-resume.md) | task hash 包括脚本、输入、环境等；恢复须同时保留 task cache 与 work directory。命中后仍检查必需输出存在、退出码有效，否则重执行；不是见缓存就无条件接受。 | 默认文件 key 使用路径、mtime、大小；hash 不是输出内容或语义验收证明。部分 directive 变更不使缓存失效。文档中的恢复条件不构成重新运行语义验证器的承诺；可在恢复后另行复验以构造更强对照。 |

SLSA v1.2 的 [Build L3 隔离要求](https://slsa.dev/spec/v1.2/build-requirements#isolation-strength)约束构建间干扰、签名秘密和缓存污染，但明确区别于 hermetic／禁止网络；也不要求阻止生产者执行有风险的构建。因此“有隔离”不能换成“没有副作用”。

## 本范围内应采用的强组合基线

以下是由上述机制支持的比较器设计，额外的冻结与执行约束须实际实现并验证，不能冒充规范默认行为。

1. **固定完整定义。** 把 workflow、验证器、输入清单、配置、layout 代入值、环境／可执行文件及验收策略纳入一个可核对的 digest 清单；以具体 commit／内容 digest 获取。SLSA 已推荐由服务器从版本控制读取配置并记录 URI 和 digest，见 [BuildDefinition 指引](https://slsa.dev/spec/v1.2/build-provenance#builddefinition)。只固定规则名或容器 tag 不足。
2. **使用相同验收能力。** 给通用对照配置与被比较方法相同的功能／科学验证器，由固定的 Snakemake 规则或 in-toto inspection 实际调用；非空／SHA-256 仅做适用的附加检查。不能通过不给对照配置验证器制造差异，见 [规则能力](https://snakemake.readthedocs.io/en/v8.30.0/snakefiles/rules.html)、[inspection 规范](https://raw.githubusercontent.com/in-toto/docs/v1.0/in-toto-spec.md)。
3. **将恢复与验收分开。** 缓存只减少执行成本；每次重新接纳恢复成果时核对 digest，并运行固定的独立 inspection。新尝试按相同规则验收；历史失败证明保留为失败，不能因存在输出改记成功。这是组合策略，依托 [Nextflow 恢复条件](https://raw.githubusercontent.com/nextflow-io/nextflow/v24.10.0/docs/cache-and-resume.md)、[inspection 执行](https://raw.githubusercontent.com/in-toto/in-toto/v3.0.0/in_toto/verifylib.py)，不是对任一恢复器的默认承诺。
4. **绑定证明再接纳。** 核对授权签名、步骤间对象对应及 inspection 结果；签发 VSA 时主动填入精确策略 digest、完整输入证明 digest、验证器版本与时间，接纳时核对这些字段并拒绝 `FAILED`／缺失必需证据，见 [VSA 字段及验证规则](https://slsa.dev/spec/v1.2/verification_summary)。策略变化或证据不匹配须新验收，不能把旧证明迁移为新策略下的通过。
5. **给予对照常规隔离能力。** 可另加验证器只读输入、独立临时目录、受限网络和幂等发布等约束，且对双方采用相同条件；这些属于待验证的工程措施，不由上述签名／hash／retry 自动产生。尚无本轮运行证据证明其实现；[SLSA 隔离的范围](https://slsa.dev/spec/v1.2/build-requirements#isolation-strength)也不能替代这些约束。

由这些证据可见，成果验证、冻结配置、重试恢复和验收证明均有公开通用构件。剩余差异须通过具体实施与同等强度的对照实验建立；本轮资料不足以判断任何未公开方案是否具有额外技术贡献。

## 证据限制与访问失败

版本标题／tag 路径已核对；未完整核实其发布日期或下载内容 digest。Snakemake、in-toto Python、Nextflow 使用上述固定版本资料；并未声称它们是截至访问日的最新版。SLSA v1.2 页面标为 Approved，而 provenance／VSA 的 `predicateType` 仍用主版本 `/v1`，不能据此混同各 minor 版本，见 [格式说明](https://slsa.dev/spec/v1.2/verification_summary)。

| 尝试 | 结果及本轮处理 |
| --- | --- |
| in-toto v3.0.0 的 GitHub `doc/layout-creation.rst`、RTD `layout-creation.html`、raw `runlib.py` | 浏览读取返回 Internal Error；没有据此判断文件不存在。使用成功读取的 spec v1.0 与 `verifylib.py`，不补造 `runlib` 内部行为。 |
| Nextflow `/docs/24.10/cache-and-resume.html`、`/24.10.0/cache-and-resume.html`、tag 下 `docs/reference/process.md`／`docs/process.md` | 浏览读取失败；改读成功取得的 v24.10.0 `docs/cache-and-resume.md`。未核实其他 cache 模式的具体实现，未把默认模式外推为所有模式。 |
| GitHub tag／release API，Snakemake v8.30.0 release 页面 | API 浏览读取失败；公开 HTTPS curl 因本地代理不可达、直连 DNS 失败而未取得数据。未修网络、未读取代理配置、未连接管理主机；Snakemake 发布时间未核实。 |
| [in-toto spec v1.0 release](https://github.com/in-toto/specification/releases/tag/v1.0)、[Python v3.0.0 release](https://github.com/in-toto/in-toto/releases/tag/v3.0.0)、[Nextflow v24.10.0 release](https://github.com/nextflow-io/nextflow/releases/tag/v24.10.0) | 页面能读取，但提取的月日未含年份，不据此断言发布时间。spec release 指向 `926031f40be8db78f992f02f3e50e97a09db5320`；该 commit 页面／raw 内容访问失败。Python release 指向 `659942bde1cd732b0b9449445f9769b2def6aeb1` 且 commit 页面可读，但未对上述 raw 内容计算 digest；Nextflow commit 读取失败。固定版本 URL 不等同本轮取得不可变内容快照。 |

未安装或运行这些工具，未测试组合基线，未做全量生态或专利检索；规范能力、固定版实现证据与组合设计已经分别标明。
