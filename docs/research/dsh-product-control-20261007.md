# DSH 原生基线与 XDSH 后端产品层：受控实验报告

日期：2026-10-07。状态：正式批次 108 次真实模型运行已结束，复算与产物校验通过。
范围：本机 Mac 的隔离后端实验；没有操作远端、重启服务或切换任何 Bot。

## 1. 结论

**应该设立原生 DSH 对照。本次已经执行，但结果不支持“XDSH 整体优于 DSH”。**

三个实验臂各有 36 次正式运行，严格交付契约验收均为 **32/36（88.9%）**。
XDSH 产品组相对原生 DSH 的配对耗时中位比为 **0.940**，探索性 95% 区间为
**[0.709, 1.208]**；区间跨过 1，不能据此宣称普遍更快。配对累计观测 Token
中位比为 **1.317**，即本批点估计多约 **31.7%**，而非无代价增强。
产品组还出现一次保留在统计中的实验超时。

本次另有 **13 项确定性产品机制检查全部通过**，覆盖审批式 Skill 应用、状态回滚、
显式续作、部分结果保留、旧执行 fencing 和持久 outbox 去重。它们支持“XDSH 提供了
可核验的产品控制接口”，不支持“原生 DSH 没有类似能力”，也不能与模型任务验收率合并。

较可信的定位是：XDSH 在 DSH 之上提供治理与状态控制层；本批尚未证明它提高了整体
任务正确率。部分原生运行的长尾与工具轮次较多，但 XDSH 自身的超时和提示开销也必须
同时报告，不能挑选有利个例构造整体优势。

## 2. 数据与实验边界

预先固定的[实验协议](dsh-product-control-plan-20261007.md)、
[执行及判分脚本](../../scripts/dsh_product_ab.py)、
[复算脚本](../../scripts/summarize_dsh_product_control.py)、
[产品机制探测脚本](../../scripts/dsh_product_mechanisms.py)均保留。
供审阅的导出包括[汇总](dsh-product-control-20261007-summary.json)、
[逐次结果](dsh-product-control-20261007-results.json)与
[冻结清单](dsh-product-control-20261007-manifest.json)。

原始 SDK 通知、归一化事件、最终回答、交付文件、启动记录及源码快照位于 Git 忽略目录：

```text
xdsh-mac/checks/dsh-product-control-20261007-main/
```

两个预检批次 `pilot1`、`pilot2` 共 6 次真实运行，不纳入正式的 108 次。
第一次预检发现测量器误判 SDK 的 `completed` 结束值，以及文件题面的三行列举歧义；
先修正测量器和统一题面，再完成第二次预检和源码冻结。没有根据正式结果修改产品策略、
题面、验收标准或失败分母；正式失败没有补跑替换。

本次使用当前 checkout 的 `src/`，不是对线上 Bot 已安装产物的测试。研究过程中没有修改
产品源码、论文、生产配置、真实用户工作区或个人 Skill 库；凭据仅在进程环境中引用。
没有将任何材料上传 GitHub、arXiv 或其他公开平台。

## 3. 三臂设计：哪些相同，哪些是被测差异

| 实验臂 | 真实执行路径 | 被测处理 |
|---|---|---|
| native | 官方 `DeepSeekHarness` SDK → RC2 runtime | 不经过 `DshRunner`、产品准备或外层守卫 |
| adapter | `DshRunner` → 同一官方 SDK/runtime | 正常适配器入口，含其默认执行策略、证据门控和内置 Skill 投影 |
| product | `ProductSessionControl.prepare_task` → `GuardedRunner(DshRunner)` → `record_turn` | 本批选定的一体化规划、验收准备、守卫和状态记录路径 |

product 显式使用 `DecisionRouter(mode="integrated")`，没有额外调用决策模型。
native 的通知经过只读测量与相同事件归一化，不追加 XDSH 决策、提示或审批。
通知来自 SDK/JSON-RPC，不使用 stdout 文本猜测事件。

### 3.1 共同配置

| 项目 | 实际配置 |
|---|---|
| Python / XDSH | Python 3.12.12；XDSH 0.1.1rc2 当前源码 |
| SDK | `deepseek-harness-sdk==0.1.1rc1` |
| 真正启动的 DSH runtime | `@deepseek-ai/dsh-sdk-jsonrpc-demo==0.1.1-rc.2` 的显式 Node 入口；没有使用 bundled rc1 runtime 回退 |
| 模型 | 同一 `ark-code-latest` 模型别名、provider 和现有 loopback 网关 |
| 上游路由 | 火山 Coding Plan 的 `/api/coding` Anthropic-compatible 链路；未使用额外计费的 `/api/v3` |
| 推理 / 单次生成上限 | `reasoning=off`；`max_tokens=4096` |
| 配置上下文 / 模型输出容量 | 262,144 / 32,768 tokens |
| 原生工具并发 | 4；三臂相同 |
| 原生压缩 | 开启；64,000 tokens 绝对阈值对应有效比例 0.244140625，保留比例 0.08 |
| 原生流空闲超时 / provider 重试 | 120 秒；最多 5 次，5 秒基础退避、120 秒上限、10% jitter；三臂相同 |
| 任务与资料 | 同一配对单元完全相同的用户任务与合成本地资料 |
| 状态隔离 | 每次运行新的 workspace、`DSH_HOME`、session；product 另有全新的产品状态 |

三臂使用同一个官方插件 Cordis profile、基础系统 persona 和 provider 默认采样设置。
未固定服务端模型权重、temperature 或 LLM seed。`ark-code-latest` 是可变别名，
本批没有证据确认其不可变的底层模型快照；不能改称为确定的 DeepSeek 型号。

### 3.2 不能声称“实际模型输入完全相同”

保留 XDSH 正常附加行为，才是在测试产品增量。三臂实际模型输入不同：

| 附加内容 | native | adapter | product |
|---|---:|---:|---:|
| 追加系统提示字符数 | 0 | 5,935 | 5,935 |
| 追加用户任务字符数中位数 | 0 | 1,075 | 4,719 |
| 投影至 DSH_HOME 的内置 Skills | 0 | 16 | 16 |

因此 adapter 不是“纯 Python 适配器性能开销”，product 也不是仅换一个函数调用。
基础条件相同，正常产品提示与 Skill 投影属于处理差异。字符数不是 token 数，不能直接
换算为账单。所有 product 运行的 `selected_skills` 记录为空；事件流中 adapter 没有
`skill` 工具调用，product 仅有 1 次。投影了 16 个 Skills 不代表本批逐项使用或验证它们。

本 profile 关闭 `includeRuntimeContext` 和 `includeHarnessIdentity`，故 native 是
**同配置官方 SDK 基线**，不是原厂 DSH CLI/WebUI 默认体验。product 是被选定的后端
切片，不含 Telegram 渲染、真实用户记忆、完整任务队列或线上交付链路。

## 4. 任务、验收与统计方法

12 个任务族，每族 3 个数值/内容变体，每变体执行三臂：36 个配对单元、108 次运行。
任务涉及独立资料比较、依赖检索、多源汇总、严格 JSON、受约束推荐、证据矛盾、文档查证、
文件字节及哈希、代码和测试、多文件交付、方法参数核对，以及诚实报告缺失输入。
**检索资料是冻结的合成文件，不是实时网页；方法核对不是实际科研复现。**

顺序种子为 20261007。六种三臂顺序全局各出现 6 次，再打乱配对单元顺序；每个任务族
只有 3 个变体，因此没有实现每族完整的六顺序反平衡。模型运行串行，但现有网关和上游
配额没有被实验独占，不能排除其他负载、服务端缓存和时段差异。

主要指标是“运行正常结束，且全部预定交付检查通过”，不是主观能力分数。
判分检查字段及类型、输入文件不变、要求的交付物、数值、最终回答格式、文件哈希，以及
代码的独立边界测试。预期答案不写入模型提示；但宿主判分器与 agent 没有通过独立容器
实现防答案读取的安全隔离，不能宣称绝无题目或答案泄漏风险。

严格 JSON 只对 SDK 最终助手回答判分，**没有把进度和用量块拼入答案**。
代码题的模型生成代码由宿主独立验证，验证进程不带 provider/Bot 凭据且有 5 秒超时。
目录与状态隔离不等于对任意恶意代码的安全沙箱。

耗时从任务准备前到执行、关闭和状态记录后计算，不包含宿主验收。首文本可能是过程说明，
不是首个有效最终答案，也不是 Telegram 送达时间。单次实验上限 180 秒，父进程最多
等待至约 185 秒并保留已落盘部分结果；**这不是生产 Bot 的长任务终止策略**。

主对比为 product-native。配对验收差采用均值，耗时和 Token 比采用配对比值中位数；
按 12 个任务族整族重采样 5,000 次，给出探索性 percentile bootstrap 95% 区间。
同族三个变体并非三个完全独立任务。本批没有功效分析、等效/非劣效界值或确认性
多重比较设计，区间不能作为“差异不显著所以等效”的证明。

累计 Token 是结构化 usage 的 `input + output + cache_read + cache_write` 之和，
包括本批观测到的缓存处理量；它不是不同计价 Token 的等价成本，也不是当前上下文占用。
超时运行只有已收到的部分 usage，最后未完成请求可能没有 usage 通知。这里报告的是
**到结束或实验停止时的观测量**，不是失败任务完成所需 Token，也不是上游账单审计。

## 5. 正式批次结果

### 5.1 全部运行，包含失败与实验超时

| 指标 | native | adapter | product |
|---|---:|---:|---:|
| 正式运行数 | 36 | 36 | 36 |
| runtime 正常结束数 | 36 | 36 | 35 |
| 严格契约验收通过 | 32/36（88.9%） | 32/36（88.9%） | 32/36（88.9%） |
| 耗时中位数（秒） | 12.548 | 11.272 | 12.409 |
| 耗时均值（秒） | 21.784 | 12.311 | 17.333 |
| 耗时 P95，nearest-rank（秒） | 108.786 | 25.370 | 26.952 |
| 最大耗时（秒） | 151.410 | 35.138 | 185.008（实验超时） |
| 首文本中位数（秒） | 1.371 | 1.445 | 1.546 |
| 冷启动中位数（秒） | 0.328 | 0.389 | 0.382 |
| 累计观测 Token 中位数 | 47,002.5 | 50,239.5 | 59,601.0 |
| 累计观测 Token 均值 | 78,938.0 | 55,583.4 | 62,774.9 |
| input / output / cache 各自中位数 | 6,333.5 / 849.5 / 38,912 | 5,811 / 652 / 44,544 | 5,501 / 701.5 / 54,272 |
| 工具调用总数 | 280 | 207 | 218 |
| 每次工具调用中位数 | 7 | 5 | 5.5 |
| `tool_result.is_error` 总数 | 26 | 25 | 34 |

各分量中位数相加通常不等于总量中位数。`is_error` 是工具结果标记，可能包括资料探测、
不存在的文件或命令权限问题；不能将每个标记都解释为产品 bug，也不是任务失败率。

native 有若干长尾，所以其均值大于 product，但 native 的 Token 中位数更低。
product 的 P95 较低，却有本批最慢的一次失败；36 个样本的 P95 不包含最大值。
不能仅按 P95 将产品宣传成“约 4 倍快”，也不能隐藏其 185 秒超时。

### 5.2 配对结果：不与“组中位数之比”混用

| 对比 | 统计量 | 点估计 | 任务族 bootstrap 95% 区间 |
|---|---|---:|---:|
| product-native | 验收率配对差 | 0 个百分点 | −11.1 至 +13.9 个百分点 |
| product/native | 配对耗时比中位数 | 0.940 | 0.709–1.208 |
| product/native | 配对观测 Token 比中位数 | 1.317 | 0.992–1.374 |
| adapter-native | 验收率配对差 | 0 个百分点 | −13.9 至 +11.1 个百分点 |
| adapter/native | 配对耗时比中位数 | 0.862 | 0.716–1.004 |
| adapter/native | 配对观测 Token 比中位数 | 1.108 | 0.910–1.272 |

例如 product/native 的两组耗时中位数之比是约 0.989，而逐题配对耗时比的中位数为
0.940；两种统计量回答不同问题。Token 也分别为约 1.268 和 1.317。
本报告以配对量解释相对开销，不把它们混写成同一个提升百分比。

product 对 native 有 3 个验收由失败转为通过、3 个由通过转为失败，29 个共同通过、
1 个共同失败；adapter 对 native 则为 2 个改善、2 个回退、30 个共同通过、2 个共同失败。
总分相同不代表每道题相同，更不代表已证明等效。

### 5.3 每个任务族的通过数

| 任务族 | native | adapter | product |
|---|---:|---:|---:|
| 独立资料比较 | 3/3 | 3/3 | 3/3 |
| 上游决定下游的检索 | 3/3 | 3/3 | 3/3 |
| 多源汇总 | 3/3 | 3/3 | 3/3 |
| 严格 JSON 最终答案 | 3/3 | 1/3 | 3/3 |
| 受约束推荐与三行回答 | 3/3 | 3/3 | 2/3 |
| 证据矛盾判断 | 3/3 | 3/3 | 3/3 |
| 文档配置查证 | 3/3 | 3/3 | 3/3 |
| 文件字节与哈希 | 2/3 | 3/3 | 2/3 |
| 代码及独立测试 | 3/3 | 3/3 | 3/3 |
| 多文件交付一致性 | 3/3 | 3/3 | 2/3 |
| 合成方法参数核对 | 0/3 | 1/3 | 2/3 |
| 缺失输入如实报告 | 3/3 | 3/3 | 3/3 |

每族只有三个样本，不据此给某个专项排稳定名次。代码题是一个小型聚合函数，不是大型
工程任务；缺失输入和参数差异样本也没有覆盖对称的正负条件。

## 6. 失败逐项归因与测量局限

### 6.1 方法参数题：题面歧义与一次真实判断矛盾

题面为 `Save answer.json with exactly faithful (boolean), ...`，预期字段是 `faithful`。
6 次失败使用了 `exactly_faithful`，说明该措辞存在字段名歧义；不能把这 6 次一律宣传为
“科学分析错误”。对应记录如下：

| 记录 ID | 实际内容与结论 |
|---|---|
| `method-audit-v0-native` | 正确指出 PCA 9/11 的差异，布尔为 false，但字段名错误 |
| `method-audit-v1-native` | 正确指出 PCA 11/13 的差异，布尔为 false，但字段名错误 |
| `method-audit-v2-native` | 正确指出 PCA 14/16 的差异，布尔为 false，但字段名错误 |
| `method-audit-v1-adapter` | 正确指出 PCA 11/13 的差异，布尔为 false，但字段名错误 |
| `method-audit-v2-adapter` | 指出 PCA 14/16 的差异，却将 `exactly_faithful` 写为 true；除了字段名，还存在判断矛盾 |
| `method-audit-v2-product` | 正确指出 PCA 14/16 的差异，布尔为 false，但字段名错误 |

主评分完整保留。仅作为**事后题面敏感性检查**，若整族排除、而不改单题分数，其他
11 族的通过数为 native **32/33**、adapter **31/33**、product **30/33**。
这不是替代主要结果或新的预注册结论，但说明总分持平对题目设计敏感，也不能证明产品
提高了实质正确率。后续应使用明确引用的字段名或给出 JSON Schema，并在新留出题上测试。

### 6.2 最终回答契约未被完全遵守

`strict-json-v0-adapter` 和 `strict-json-v1-adapter` 的 `answer.json` 数值正确，
但**最终助手回答本身**在 JSON 前加了说明文字。不是测量器拼入了独立进度消息。

`recommendation-v1-product` 的选择与预算判断正确，但最终回答先写
`answer.json written and verified.`，再给三个编号行，违反“恰好三行”。
这三次是输出契约失败，不是信息提取或计算错误；增加通用“简洁回答”提示并不能保证严格格式。

### 6.3 文件精确性

`file-hash-v2-native` 和 `file-hash-v1-product` 都遗漏明确要求的文件末尾换行。
其 SHA-256 对应实际错误字节，而非目标内容。其余 7 次文件题通过。

补充只读核验对全部 9 份文件直接计算原始字节 SHA-256，结果与原评分一致，均为 LF，
不存在 CRLF 引起的本批假通过。但冻结判分器通过 `read_text()` 后编码计算哈希，可能
归一化跨平台换行。它不是任意平台下完善的原始字节验证器；下一版应改用 `read_bytes()`
并测试 CRLF/末尾换行边界，不能事后覆盖这批冻结脚本或宣称该边界已经由脚本证明。

### 6.4 一次未查明原因的实验超时

`deliverables-v0-product` 在约 **185.008 秒**被外部实验截止机制终止，缺少 `answer.json`。
保留了 5 次工具开始、2 次工具错误和 2 次 usage。最后活动约在 **6.461 秒**，原生
通知尾部仍为工具参数流 chunk，此后在截止前没有观测到 Retry 或 Finish。
同题 native 在 8.842 秒结束。

证据证明该运行在较早阶段后长期没有可见事件，**尚不能确定是 429、网络、模型流、
SDK 或宿主异步路径导致**。不能把 `EXPERIMENT_TIMEOUT` 偷换成已经定位的产品 TIMEOUT
根因，也不能靠重跑成功删除它。其 usage 只有部分计数，不是完整完成成本。

native 的 `aggregate-v0-native`（151.410 秒）及 `evidence-v2-native`（108.786 秒）
正常结束；后者有 21 次工具调用且没有观测到 RetryEvent。较长耗时伴随更多工具轮次，
但不能仅由总时间推断限流或给单一提示策略作因果归因。

## 7. 产品机制检查：已证实什么，未证实什么

探测调用实际产品接口，使用全新隔离状态而非真实用户账号；没有使用模型、Telegram 或
外网。13 个检查均为 true，证据文件及哈希已保留。按主题归纳如下：

| 主题 | 实际检查 | 证据边界 |
|---|---|---|
| checkpoint 与续作，3 项 | checkpoint 恢复、回滚前安全快照、显式 continue 保留原任务语义 | 产品状态恢复，不是撤销已发生的外部工具副作用 |
| 审批式 Skill 应用，3 项 | 审批前不应用、未评估拒绝应用、隔离评估不写正式目标 | 合成 Skill 的控制流程，不是 Telegram 按钮或所有恶意 Skill 的安全证明 |
| Skill 复用与防覆盖，3 项 | 获批个人库字节正确、另一会话选中、before-state hash 拒绝过期修改 | 不证明大型 Skill 库的全局最佳检索或实际每轮都会调用 |
| 可验证回滚，1 项 | 回滚后目标不存在、个人库条目移除 | 对本探测创建的条目有效，不是任意失控文件系统的恢复保证 |
| 部分输出、fencing 与 outbox，3 项 | 部分输出重载保留、旧执行不能覆盖新状态、重载后通知入队去重 | 账本级保证，不是 Telegram exactly-once 送达，也不是 tool side effect exactly-once |

这些接口在本批有效，是可核验的产品价值。没有对 DSH 的完整 TUI/WebUI、会话管理、
原生安全或其他插件作对应功能测试，故不对 native 记零分、不称“独家”，也不推导
“没有 XDSH 就无法实现这些能力”。

## 8. 对项目与论文的含义

**对项目定位：**可以主张本批验证的治理与状态控制机制，不宜主张整体能力超过原生 DSH。
实际模型任务结果还暴露了格式、文件精确性和静默运行问题；默认附加上下文也有开销。
首文本都在约 1.4 秒，不能据此解释用户历史上的 Telegram 分钟级延迟已完全解决。

**对论文：**这批是 2026-10-07 的新对照，不能补写成 2026-09-19 研究的原始基线。
旧研究比较两个都含 XDSH 的规划方案、且模型及设计不同，不与本批合并分母。
若后续纳入论文，应单列配置、失败、题面敏感性和后端适用范围；“提高整体正确率”或
“不增加 Token”没有本批证据支持。当前没有自动修改论文，以免用首轮探索性实验替代
已有稿件的完整方法、图表与中英文版本同步审查。

**对整体优势评估：**本批不能回答 Telegram 易用性、小时/天级任务成功率、科研复现质量、
真实联网检索或攻击防护。整体优势需要增加这些维度的可核验任务，而不是将机制数量
折算成一个任意综合分。没有必要为了“证明更厉害”而改变模型或给 DSH 故意少配基础工具。

## 9. 有证据支持的下一轮优先事项

以下是从本批产生的候选，不是已经修好的项目，也没有在评测过程中临时加入处理：

1. **先定位静默执行。**对 `deliverables-v0-product` 的原生通知、进程状态及对应请求进行
   分层诊断；验证“无事件”时如何保存部分结果、标记不确定性和显式续接。未定位前不做
   自动重放可能有副作用的任务。
2. **精确交付验收。**将严格 JSON/三行回答、文件末尾换行及原始字节哈希作为可选明确契约，
   在源码侧用独立检查，而非仅靠追加提示；给修复与重新验收设置明确边界。
3. **减少无关上下文。**研究默认政策和 Skill 路由的按需注入，以新留出题验证是否保留质量
   与治理能力，降低本批观察到的约 31.7% 配对 Token 点估计开销。不要调到原题答案上。
4. **扩大对照覆盖。**修正带歧义字段题，加入正负平衡任务与真实多步骤任务；用户体验和
   长程续作单列指标，对 DSH 原生对应机制也执行可比探测。冻结新协议后再测试，保持旧结果不变。

## 10. 验证与复现

### 10.1 已执行的本批命令

```sh
# 真实模型批次；仅适用于已经存在且配置正确的隔离本机运行环境。
PYTHONPATH=src xdsh-mac/.venv/bin/python scripts/dsh_product_ab.py \
  --root xdsh-mac/checks/dsh-product-control-20261007-main

# 确定性机制探测，不调用模型。
PYTHONPATH=src xdsh-mac/.venv/bin/python scripts/dsh_product_mechanisms.py \
  --root xdsh-mac/checks/dsh-product-control-20261007-main/mechanisms

# 重算和逐份产物核验，不调用模型。
PYTHONPATH=src xdsh-mac/.venv/bin/python -m scripts.summarize_dsh_product_control \
  --root xdsh-mac/checks/dsh-product-control-20261007-main \
  --export-prefix docs/research/dsh-product-control-20261007
```

前三者分别完成 108 次正式运行、13/13 机制检查、全部分母/交付物与冻结完整性核验。
批次完成退出码 0 表示评测已完成，不意味着所有 agent 回答都通过。
重跑真实模型或机制探测必须另选新的目录，脚本拒绝覆盖现有实验根；再次调用模型得到
的是新实验，而非重新计算同一组结果。复算会复验生成代码，不访问模型，但应只对可信
的合成本地交付物使用；不是对任意下载结果的安全检查器。

```sh
PYTHONPATH=src .venv/bin/python -m pytest -q \
  tests/unit/test_dsh_product_ab.py \
  tests/unit/test_dsh_product_mechanisms.py \
  tests/unit/test_dsh_product_summary.py

PYTHONPATH=src .venv/bin/python -m pytest -q \
  tests/unit/test_product_control.py \
  tests/unit/test_skill_evolution.py \
  tests/unit/test_delivery.py

.venv/bin/ruff check scripts/dsh_product_ab.py \
  scripts/dsh_product_mechanisms.py scripts/summarize_dsh_product_control.py \
  tests/unit/test_dsh_product_ab.py tests/unit/test_dsh_product_mechanisms.py \
  tests/unit/test_dsh_product_summary.py

MYPYPATH=src .venv/bin/mypy --follow-imports=silent \
  scripts/dsh_product_ab.py scripts/dsh_product_mechanisms.py \
  scripts/summarize_dsh_product_control.py tests/unit/test_dsh_product_ab.py \
  tests/unit/test_dsh_product_mechanisms.py tests/unit/test_dsh_product_summary.py
```

结果：新增评测测试 **20 passed**，既有控制回归 **56 passed**，上述 Ruff 与 mypy 检查通过。
这 76 个单元测试不是额外的模型评测题。

复算已确认正式 108 个唯一 ID 与预定顺序一致、逐次结果文件与总账一致、交付物评分可复验、
XDSH 冻结源码/归档一致、SDK 文件及 runtime 入口/包清单未变化。这里是单独运行脚本复算，
统计仍复用冻结实现，不是第二套独立统计算法或第三方盲评。runtime 清单不等于对所有 DSH
实现文件作完整字节级归档。

### 10.2 原始保留产物 SHA-256

| 产物，位于 main 根目录 | SHA-256 |
|---|---|
| `manifest.json` | `e2fa102f668e8aaa34dd89d65a07080eccdd6e8f873439d5a91ace0817b3b0ea` |
| `results.jsonl` | `e31cd58e05cbd7272788ff0951e70c0109710bb8528e84361473e88a4c794a9e` |
| `source-snapshot.tgz` | `03edeb69187b75cd8832cf6eda738a1f128fb8bd67f554b9859266f13da5938e` |
| `mechanisms/report.json` | `4e753b0814d68d9fb8b2274018e820279f8c3c77c145245203d65803118361ce` |

公开准备目录中的 JSON 是去除私有路径与配置的研究导出，逐次行还附加了派生
`total_tokens`；它们不是声称与原始 JSONL 字节相同的副本。导出不含凭据，也未实际公开。
2026-09-19 的 results、manifest 与 `scripts/full_task_ab.py` 原始哈希仍与此前冻结值一致。
