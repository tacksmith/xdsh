# S3：科学预期分类与声明式可行性预检

状态：2026-09-29，本地源码与隔离测试已通过，**未部署**。不是科学复现正确率提升的实测报告。

## 1. 范围与根因

本轮只修改仓库源码、测试和文档。不读取或修改真实科研产物，不重放实验，不调用真实模型或
Telegram，不连接远端，不构建/安装发布包，不重启或切换服务。Mac/1080 最后验证构建仍为
r4（wheel `4c2bb278036043c5b7cfbb324974b669a53b21fb2fc4d8340e5a4ac013679859`）；
本轮未查询当前健康状态。S1、S2a、S3 都仍是本地待部署变更。

依据已有 [三系统审计](scanpy-three-agent-audit-20260928.md) 和
[一手来源审计](scanpy-primary-source-audit-20260928.md)，事故混合了两类问题：
模型自行提出的 MS4A1 top-5 / CD34 均值阈值不符，与真正必需产物缺失。
本轮未重新检索论文，不改写既有审计或将历史失败追认为成功。

使用 diagnosing-bugs / tdd 的公开接口测试：`capture_acceptance`、`xdsh-verify`、
`GuardedRunner.run`，以及实际 CLI/Telegram 产品入口（只替换外部 runner/API）。没有调用私有
函数来伪造成功。没有子代理。

最小诊断证据：同一临时 `rank=11`，旧 `numbers` 的 `maximum=5` 返回 `number_mismatch`；
只改为有限值检查 `{}` 就通过。旧协议无法表达非致命的探索性对照。新增分类声明的第一条
回归先失败为 `research_contract_unavailable`（0.10 秒），确认并非在线模型报错或 CLI 与
host 双基线漂移。后续来源定位、版本降级、持久化与用户可见提示也经历红→绿验证。

## 2. 实现

### 2.1 四类声明式预期

JSON 规则新增 `expectations`，按 JSON pointer 声明数字 `bounds` 或 `equals`。

| 类别 | 数值不符的行为 | 来源要求 |
| --- | --- | --- |
| `integrity` | 交付失败 | 冻结的结构约束记录 |
| `user` | 交付失败 | 冻结的实际用户要求记录 |
| `literature` | 记录差异，不因该差异触发自动修复 | 冻结的论文/代码引用与定位 |
| `exploratory` | 记录差异，不因该差异触发自动修复 | 可不提供来源，明确是探索假设 |

非 exploratory 必须给出 `reference.path/pointer`，path 在 `unchanged` 内。引用对象必须包含
一致的 `kind` 和 `bounds/equals`，以及有界、非空的 `citation`、`locator`。预检先校验指针和
目标一致性再冻结；最终校验使用与哈希相同的一次读取字节，不另读可变来源。

所有类别仍要求真实存在的有限数值。缺文件、缺字段、null、布尔、字符串、重复 JSON key、
NaN/Infinity、方法不一致、来源更改等都失败。不存在“把失败值变成 null 就通过”的降级。
来源正文和 citation 不写进默认诊断。`--details` 提供分类、实际值、是否匹配/是否硬门槛；
默认输出也包含差异数量及 `declared_not_independently_verified` 信任说明。

### 2.2 版本边界，不重写旧规则

新自动科研任务携带 `research_revision: 2`，草稿和 CLI 预检必须遵守。revision 2 的
`numbers` 只允许 `{}` 有限值检查；标量数值 equals、非空 minimum/maximum 必须进入分类
expectations。比例计算等结构一致性检查仍有效。显式/历史 revision 1 合同照旧严格执行，
不把旧阈值变成 advisory，也不重写旧失败账本。

host binding 固定最低 revision，snapshot 保存 revision 和 feasibility。CLI 有
`--research-revision 2`，且即使省略参数仍不能绕过绑定版本；显式降级被拒绝。同一 binding
重启保持原版本、阈值与哈希。旧无版本记录仍可恢复；不存在只因升级而重采样原始基线。

### 2.3 可行性为提示，不是新配额

revision 2 要求显式声明范围、计数单位、请求/计划数据量、峰值/可用内存估算、执行策略与
估算依据。数值未知必须为 null，不生成假测量。`full` 需已知且相等的计数；`subset` 需计划量
小于请求量；自相矛盾的全量声明无法通过结构预检。

子集、范围未知、估算不完整、峰值高于可用值、策略未定只产生提示。不会终止任务、调整
Token/时间/内存上限，也不会自动启动 pilot 或安装资源。提示明确标为
`declared_estimates_not_live_measurement`，冻结后不伪称实时资源数据。生成的执行指导要求
先用元数据或授权的小样本估算，再优先考虑流式/分阶段；不得自行扩容、提额或暗改任务范围。

`xdsh-verify --research-example` / `--score-example` 给出新版声明示例；通用 `--example`
保留适用于显式合同的旧数字语法。无需安装 NumPy、执行额外模型请求或审计框架源码才能预检。

### 2.4 提示与答案隔离

`FinishEvent.research_advisories` 仅接受六类有界固定标识。Telegram 最终进度卡按所选语言展示
科研差异/范围/估算提示及“交付通过不等于完整复现”，不向模型答案拼接正文，不污染 JSON-only。
13 种已有界面语言均有标签测试。提示不另发一轮任务，也不把科学差异当 SDK 执行错误。

## 3. 修改入口

| 文件 | 作用 |
| --- | --- |
| `src/xdsh/core/artifact_acceptance.py` | 分类数值检查、来源定位校验、新旧声明边界、快照恢复 |
| `src/xdsh/core/research_feasibility.py` | 纯本地、有界、声明式范围和资源预检；不执行资源探测 |
| `src/xdsh/core/{research_acceptance,acceptance_store,research_recovery,run_guard}.py` | 默认入口、持久化/修复绑定、终态差异提示 |
| `src/xdsh/core/{events,verification_i18n}.py`、`src/xdsh/telegram/render.py` | 固定事件字段与多语言进度卡；不修改答案 |
| `src/xdsh/ops/verify.py` | CLI policy 版本、来源/差异/可行性输出与示例 |

新增 `tests/unit/test_research_expectations.py`（69 项）；更新研究验收/预检/修复/基线和实际
CLI/Telegram 入口测试桩，使新任务生成新版声明，不改变原有断言要保护的行为。
公共说明见 [ACCEPTANCE.md](../public/ACCEPTANCE.md)。DSH SDK/runtime、provider、部署配置不变。

## 4. 验证结果

| 检查 | 命令/范围 | 实际结果 |
| --- | --- | --- |
| 本轮专项 | `.venv/bin/python -m pytest -q tests/unit/test_research_expectations.py` | 69 项通过，0.15 秒 |
| 验收相关 | artifact/numeric/method/store/research 九文件 + CLI/Telegram 两条实际入口 | 315 项通过，0.76 秒 |
| 完整单元 | `.venv/bin/python -m pytest -q tests/unit` | **2205 通过，57.41 秒**，无失败/跳过 |
| 静态检查 | `.venv/bin/ruff check src tests`；`.venv/bin/mypy src tests` | 通过；Mypy 249 文件 |

完整测试使用获准的临时 loopback HTTP fixtures，不接触真实 Bot/模型/远端。
第一次完整跑为 2201 通过、2 失败：两条旧外部 runner 测试桩仍写 revision 1 的声明；
更新为带 feasibility 的 revision 2 后再次完整运行通过。保留了 **8 条既有 LiteLLM
async logging RuntimeWarning**；本轮未顺带改第三方依赖。
最终补查了可用内存为零的边界：零是实际估算值，不是 unknown 或 unlimited；只提示风险，
不因资源不足让声明变成无效合同。该回归先红后绿，随后再次运行了上述完整测试。

关键否定测试：来源记录没有定位/类别或目标不一致、非法分类/路径/布尔边界、虚构 full
计数、未知资源、不合法策略、持久化重启、CLI revision 降级、源文件修改、旧合同原样失败。
正向隔离案例：rank=11、均值=0.10272657 均不满足探索猜测，但真实缺少 `required-stage.json`
仍独立失败；补齐该测试文件后不再因两个探索差异失败。没有改动历史科研文件或具体科学阈值。

## 5. 不应宣称已解决的事项

1. **来源真假/分类意图尚未独立认证。** 模型可以伪造自洽记录，或错把猜测标成 user/integrity；
   检查 citation/locator 不等于阅读原文，更不等于用户已批准。需要独立审阅/实测，不能保证
   此后不再出现任何错误科研门槛。结构化数组/对象等规则仍是声明一致性，不是语义分类器。
2. **可行性不是在线资源调度器。** 不自动测量内存、识别所有隐藏临时副本或阻止 OOM；声明范围
   不证明实际处理量/所有论文分析均已覆盖。未知估算不会制造新保护上限。
3. **早期冻结不等于预注册。** 仍按工具边界首次有效声明冻结；晚写清单如实记录 capture_point，
   不能证明实验开始前已经确定预期。
4. **未进行真实模型/科研效能测试，未构建或部署。** 本次测试证据是机制/兼容性；不能据此宣布
   比 Hermes 科研更准/更快。未来切换需验证实际 DSH 沙箱读取 host 基线但不能改写的边界。
5. **S2b、S4、S5 未完成。** RC2 完整原生 Job 生命周期证据缺口仍在；下一单一优先项 S4 是
   最终产物与输入 ID、方法/版本/参数、实际 shape/hash 的对应及增量检查点，不是增加装饰性回执。

本轮能力是“让科研差异、真实交付失败和估算未知可分别表达与检查”，不是自动证明科学结论。

## 6. 持续整改清单

| 项目 | 当前状态 | 尚需做什么 |
| --- | --- | --- |
| S1 权威基线 | 本地验证完成，未部署 | 实际 DSH 沙箱读/禁止写 host baseline 的验证 |
| S2 后台闭环 | S2a 本地验证完成；S2b 未完成 | 需可核验的官方 Job 生命周期/退出码/重放接口，不伪造完成 |
| S3 科学预期/可行性 | 本轮声明、检查、提示机制本地验证完成，未部署 | 真实新题验证来源分类与估算质量；不宣称语义正确率已提升 |
| S4 最终证据绑定 | S4a、[S4b](large-artifact-verification-20260929.md) 已本地验证，未部署 | 显式大文件 profiles 已实现；需实际运行环境及 science extra 验收。只覆盖声明对象，不是全 AnnData 或科学正确性认证 |
| S5 Skill/来源/上下文效率 | 未完成 | 严谨来源层级、复现差异模板、日志摘要化及同条件实测 |
