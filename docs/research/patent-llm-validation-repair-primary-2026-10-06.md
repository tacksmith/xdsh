# LLM 输出验证、局部重问与有限修复：一手资料核对

访问日期：2026-10-06。范围：公开 Guardrails AI 源码与随版本文档；未读取本项目源码、交底书、真实工作区、生产配置或凭据，未连接远程管理主机，未安装或运行外部项目代码。下载的公开源码仅在内存中解包、读取及作语法树分析。本笔记不判断任何未见方案的新颖性、创造性或可授权性。

**最强的已读证据是 Guardrails AI `v0.2.0` 的实现：字段失败标记、裁剪局部重问范围、合并前轮验证结果、整份 schema 重问开关，以及有次数上限的“确定性修正—再次验证—必要时重问”已经出现在同一固定版本中。** 但这不能直接推出它会自动计算跨字段依赖闭包，或在局部修改后重新验证所有受影响字段。版本源码的技术披露与准确公开日期须分开处理。

## 固定版本与日期证据

本轮成功读取两次 [GitHub `v0.2.0` 源码归档](https://codeload.github.com/guardrails-ai/guardrails/tar.gz/refs/tags/v0.2.0)，归档根目录为 `guardrails-0.2.0/`；以下 GitHub 文件链接对应实际从该归档读取的文件，并非仅依据搜索摘要。使用 tag 固定版本，未将 `main` 或当前文档行为倒推为历史行为。

归档根条目的 mtime 为 `1693503855`，转换为 UTC 是 **2023-08-31 17:44:15**。这只是取得的归档元数据；没有独立核实 tag 创建时间、发行发布时间或最早公众可得时间，也没有取得对应 commit SHA／归档内容 digest。因此本轮能准确报告版本和元数据日期，不能仅凭 mtime 断言“该技术在 2023-08-31 首次公开”。[PyPI `0.2.0` 元数据](https://pypi.org/pypi/guardrails-ai/0.2.0/json)请求失败，未取得上传时间或 wheel／sdist 哈希。

## 已直接阅读的一手证据

| 技术要素 | `v0.2.0` 的具体证据 | 能力边界 |
| --- | --- | --- |
| 字段验证及失败处置 | [output 文档](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/docs/concepts/output.md) L3–8、L235–238、L304–315 给字段规定类型、质量约束与失败动作，列出 `reask`、`fix`、`filter`、`refrain`、`noop`、`exception`、`fix_reask`。 | 这是已有可配置机制，不是“LLM 总能自行修好”的保证。过滤失败字段与保留完整有效对象也不是同一结果。 |
| 局部重问范围 | [reask_utils.py](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/guardrails/utils/reask_utils.py) L101–142 的 `get_pruned_tree` 删除不在失败集合中的叶节点并清理空祖先；L145–192 的 `prune_obj_for_reasking` 仅保留失败对象及祖先结构。 | 保留祖先路径不等于保留依赖字段；该段没有声明字段依赖图或计算传递闭包。见下文的明确推断。 |
| 保留前轮状态与合并局部结果 | [logs_utils.py](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/guardrails/utils/logs_utils.py) L55–64：有前轮日志、不是整份 schema 重问、当前结果不是 `SkeletonReAsk` 时，将前轮 `validated_output` 和本轮结果传给 `merge_reask_output`。 | 直接证据确认“前轮验证结果参与局部合并”的实现路径。完整 merge 函数体在首次大输出中被截断，定向补读又失败；因此本轮未独立核对全部嵌套对象、数组索引、失败残留及覆盖行为，不能声称逐字段不变性已穷尽证明。 |
| 整份重问及有限次数 | [guard.py](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/guardrails/guard.py) L238–250、L415–416 的 `full_schema_reask` 选择重生完整 schema 或仅错误值；提供 BaseModel 时默认 true，否则 false。[run.py](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/guardrails/run.py) L138、L152–162、L404–408：至多执行 `num_reasks + 1` 轮，有失败且次数未耗尽才继续。 | 对 `Guard(...)` 是初次生成加最多 N 次重问；对已有输出的 `parse(...)`，第一轮处理已有输出，不应一律算一次新 LLM 调用。次数上限不等于 token、时间、费用或所有传输重试的统一上限，也不保证最终成功。 |
| 确定性修正后再验收／重问 | [validator_service.py](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/guardrails/validator_service.py) L34–48：`fix_reask` 先取 `fix_value`，实际调用同一 validator 再验证；仍是 `FailResult` 则创建 `FieldReAsk`，否则返回修正值。L51–64另有直接重问、异常、过滤、拒绝返回等路径。 | “修复后再验证”是执行行为，不只是提示词建议；但本段再次调用的是当前 validator，不能外推为重新执行所有跨字段规则。 |

随版本 [guard 文档](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/docs/concepts/guard.md) L53–88 还明确提供 `parse` 的 `num_reasks=0` 纯后处理用法；这与“有限重问”是可配置的两种用法。文档 L94 起另行描述 LLM API 错误的退避重试，不能把该层与验证失败重问的次数混为一谈。

## 跨字段依赖：源码事实与本轮推断

源码事实：`get_pruned_tree` 不仅去掉没有失败的叶节点，还在 L135–140 删除保留树中非失败元素的 `format` 属性。`prune_obj_for_reasking` 同样裁掉通过字段的值。`full_schema_reask` 则明确提供完整重生选项。[局部裁剪实现](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/guardrails/utils/reask_utils.py#L101)、[完整重问开关](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/guardrails/guard.py#L238)

**工程推断，非官方逐字结论：** 如果某字段的有效性依赖本次修改的另一个字段，仅保留该字段的旧值不足以证明它在修改后仍有效。例如总价依赖数量与单价，数量修改后，“先前通过”的总价可能过期。上述裁剪规则不能当作自动依赖闭包和完整对象复验的证据。整份重问给出了较宽的重生范围，但也不能仅凭开关认定正确配置了所有依赖验证器、一定收敛，或保证先前有效字段不会变化。

因此技术对照至少应区分三项：只修失败字段并合并、整份对象重生与验证、局部修改后按明示依赖关系扩大复验范围。本轮已读源码直接支持前两项的机制存在；**第三项没有得到本轮证据证明，也没有经过全面源码审计来证明不存在。** 这一区分比“有无 retry”更接近实际技术问题。

另一个返回语义边界：[guard.py](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/guardrails/guard.py#L484) L484–485、L525–526 的 `parse` 路径在结束后调用 `sub_reasks_with_fixed_values`。随版本 [reask 单元测试](https://github.com/guardrails-ai/guardrails/blob/v0.2.0/tests/unit_tests/utils/test_reask_utils.py#L18) L18–117 包含失败对象被 `fix_value` 替换的断言。因此不能把返回字段名 `validated_output` 或耗尽重问后得到字典，直接当成所有约束最终均通过的充分证明；调用方须核对具体版本的失败状态和返回契约。本轮没有实际运行这些测试。

## 搜索线索与未核实资料

| 资料 | 本轮读取层级 | 可以怎样使用 |
| --- | --- | --- |
| [官方仓库 issue #1592](https://github.com/guardrails-ai/guardrails/issues/1592) | 仅搜索摘要，正文未打开。摘要描述现有局部重问和与先前有效输出合并，并讨论 1.0.0 是否改变该机制。 | 可作为继续核查线索；不能当作 2023 年的证据，不能据此认定提案已实施，也不采用搜索引擎相对时间作为准确发帖日期。 |
| [官方仓库当前功能列表](https://github.com/guardrails-ai/guardrails/blob/main/guardrails-features-list.md) | 仅搜索摘要。 | 摘要列出局部重问、完整重问、`FIX_REASK` 和次数上限；当前可变文件不能替代已读 `v0.2.0` 的历史证据。 |
| [Guardrails 0.2.0 官方发布文章](https://guardrailsai.com/blog/0.2.0-release) | 主研究者转交 URL；本子任务未读取正文或日期。 | 发布日期、ProvenanceV1 及来源验证的具体行为尚不能在本笔记独立断言。 |
| PydanticAI／Instructor | 本轮未进一步检索或读取。 | Guardrails 固定版已直接覆盖局部重问问题；不将其他框架的当前 retry 能力补写成历史局部合并或依赖复验证据。 |

搜索还返回 DeepWiki 等二手解释；本笔记未将其用作技术事实依据。两个过窄搜索未返回结果；这不证明机制不存在。HTTP 首次请求因本地代理不可达失败；在单次请求中跳过代理后成功读到 GitHub 归档，PyPI 仍超时，最后一次定向补读 GitHub 归档也失败。未修改网络设置或连接替代主机。

## 后续补证范围

优先补读 `v0.2.0` 的 `logs_utils.py` L190 起的完整合并函数，并核对正式发布页面／PyPI 上传时间及 tag 对应 commit。只有补齐准确公开日期、具体权利要求和逐项技术映射后，才适合进一步讨论专利层面的相关性；本笔记仅提供已读机制和明确的证据缺口。
