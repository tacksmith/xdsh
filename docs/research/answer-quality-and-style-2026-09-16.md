# 答案校验与简洁排版：隔离验收

日期：2026-09-16。关联 [N-01–N-12 验收](retrieval-optimization-results-2026-09-16.md)。
用户批准了「最多一次额外答案校验」的隔离实验，另要求改善冗长与排版。
这不是默认追加模型调用或公开发布的授权。用户随后批准了 Ubuntu 1080
测试 Bot 的空闲/陈旧任务恢复切换；该测试部署已完成。

## 结论与决策

1. **采用首轮简洁表达策略作为待体验候选**：结论先行，简答默认 1–3 句或最多
   3 个要点，以约 200 中文字符/100 词为软目标；短段落、空行、不重复总结、
   不汇报字数或「我没有调用工具」。不硬截断；用户指定的详细说明、代码、格式
   和必要证据/限定条件优先。这是 runner-neutral 策略，不增加一次模型调用。
2. **不默认启用额外答案校验**：14 个样本均得到完整可见答案，12 个有明确字数
   上限的样本均在限额内，但原有额度题仍把 80→70 说成「一天消耗10」。同一模型
   编辑旧答案存在锚定风险，额外一轮不能作为正确性保证。
3. **不宣称十二项全修好或已经超过 Hermes**：本轮没有 Hermes 重跑，也没有
   向 Telegram 发测试消息。N-03 的表达明显改善，N-10/N-12 的语义验收仍未闭环。

## 一次校验实验

`deploy/docker/answer_review_experiment.py`，通过原有 secret-owning entrypoint 使用
同一配置路由 `deepseek-v4-flash-ga`。4 个冻结失败样本、4 个新反例、4 个正确对照、
1 个来源注入对照、1 个啰嗦排版样本。源材料均为虚构 fixture，不含用户历史和凭据。
不把参考答案/评分规则放进模型输入。

每题一次、串行、30 秒客户端期限、不自动重试；输入含系统提示最多16,000 UTF-8字节，
响应最多65,536字节，请求 `max_tokens=1024`。禁止重定向、环境代理和任意远端入口。
原文保留，错误/截断不替换，实验结果从不自动用于发送。

正式14题结果保存在 `artifacts/answer-review-20260916-results.json`：

| 指标 | 观测值 |
|---|---:|
| 额外耗时中位数 | 5.173 秒 |
| 平均 / 最小 / 最大 | 7.572 / 2.716 / 29.283 秒 |
| 返回 usage 输入 / 输出合计 | 7,212 / 6,116 tokens |
| 每题平均返回 usage 合计 | 952 tokens |
| 4 个正确对照逐字不变 | 3/4 |
| 原始额度错误是否消除 | 否 |

这些是**额外一轮**的计数，不是 DSH 整个任务的总成本。一次输出 usage 为2,061，
超过请求的1,024；上游/适配器是否分别计算推理与可见输出尚未核实，不能把请求参数
当作已验证的硬费用上限。后续脚本显式标记此情况，绝不裁掉 usage 隐藏成本。

保留的负证据：

- 字段题纠正了无文档定义的「发布时间」推断；但新日期题仍额外做了不必要的假设换算。
- 原始额度题仍说「一天消耗10、若速率不变约7天」；另一个补发/多设备反例答对了。
  说明是行为不稳定，不是所有额度问题都已修复。
- 正确键名对照由29字增长到59字，未逐字保留；无需改写的答案也可能膨胀。
- 冗长样本182→101字，但仍是一段；短不等于排版已经优于另一产品。

首轮诊断14次中1次超时、13次被实验解析器拒绝。另一次单题形状探针确认响应为
`thinking` + `text`，解析器错误地只接受纯 text。修复并补红/绿回归后才跑上述正式轮；
这不是 DSH SDK 不兼容。只记录类型，不保存/输出推理正文。首轮失败不能记为通过，
其额外开销不包含在正式14题表内，超时调用的服务端费用未知。
远端保留 `answer-review-sa4lnq95`、`answer-review-jw6wxepu`、`answer-review-l7weps6l`。

## 不追加模型调用的首轮表达 A/B

`deploy/docker/verify-answer-style.py`，官方 RC2 SDK/JSON-RPC，每题/每组独立
DSH_HOME、workspace、session；使用相同模型、请求 reasoning=off、相同输出参数。
AB/BA 顺序交替，未调用工具。旧规则来自冻结的 retrieval-json 候选；新规则仅在
实验子进程中替换。原生工具/SDK没有改动，没有后台监听器留在运行中。

首版只有「简洁、短段落」等定性规则，解释题仍有583字，判定不足；该轮记录保留于
`artifacts/answer-style-20260916-first.json`。加入明确软目标后，第二轮结果：

| 题目 | 旧字符数→新字符数 | 旧秒数→新秒数 |
|---|---:|---:|
| 简短状态 | 73→34 | 6.000→3.932 |
| 简要解释独立读取/顺序写入 | 582→141 | 17.419→8.072 |
| 60字三项状态 | 28→28 | 4.551→3.603 |
| 明确要求详细三步与代码 | 367→260 | 9.619→4.235 |

第二轮文本合计1,050→463字符（少55.9%），仅表示这四题的一次采样结果，
不是普遍节省比例或产品整体提速。字数统计包含换行、Markdown、代码与链接。
详细题仍完整保留三步编号、原样代码块和验证注意事项；未通过把整条答案裁短来达标。

**质量边界**：详细题仍额外将示例输出与「原文件内容」做比较，原题没有提供该关系；
这条内容推断未通过语义审查。首句仍有不必要的「本消息不执行命令」。解释题缩短后
对读取无副作用的描述仍应限定在题设的独立安全读取，不能推广至任意读取工具。
这些不是“排版通过即内容全对”的证据。复杂任务/其他语言仍需实际使用验收。

SDK usage 输入计数在新会话之间波动较大；原因未在本轮核实，不据此宣称总输入
Token节省或缓存命中率。直连校验返回了 thinking 块，不将请求设置/缺省设置等同于
上游实际关闭推理。

本地从最终事件到 Telegram Rich Markdown 发送接口验证了空行、列表、粗体、代码块
和链接原样保留；没有发现该路径主动合并段落。客户端实际显示仍待用户体验。

## 文件、验证和交付状态

- 产品变化：`src/xdsh/core/execution_policy.py`；规则总长4,497字符（原4,240），
  不引入默认审校器、不改模型/Token上限、不硬截断输出。
- 回归：`tests/unit/test_execution_policy.py`、`tests/unit/test_telegram.py`；实验安全
  覆盖：`tests/unit/test_answer_review_experiment.py`（18项）。
- 两个实验脚本只在 `deploy/docker/`；公开 wheel/sdist **不包含**诊断脚本与样本。

最终本地全量 **987 passed, 37.40s**；公开契约 **306 passed, 2.82s**。
Source Ruff、mypy src/修改的测试通过。严格导出200文件，wheel122/sdist148项审计通过。
未重新声称历史不通过的 `mypy src tests` 全库检查已通过。

```sh
.venv/bin/python -m pytest -q tests/unit
.venv/bin/ruff check src
.venv/bin/mypy src tests/unit/test_answer_review_experiment.py tests/unit/test_execution_policy.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=artifacts/rc2-public-20260916-answer-style-v2/src \
  .venv/bin/python -m pytest -q -p no:cacheprovider artifacts/rc2-public-20260916-answer-style-v2/tests
.venv/bin/xdsh-release verify artifacts/rc2-public-20260916-answer-style-v2 --strict
.venv/bin/python scripts/verify_public_artifacts.py artifacts/rc2-dist-20260916-answer-style-v2
```

最终候选归档（只构建，未发布/部署）：

- wheel SHA256：`5e37fa2bfffc7d1751c2072146a33fd24570bc0fb3ec855dcf6174ebfbddb167`
- sdist SHA256：`80de356f28941366718680f2f2caa83ca6c0ba15aa3252c2b6e87ba533e89767`
- 策略源码 SHA256：`34dc09d09b45f35a12ccf8f4de237ce7cde89deaf35f9b5f30516e1a632a4998`

较早的 `answer-style` 导出及第一轮实验是中间版本，不是最终 `answer-style-v2`。
上一轮 Docker retrieval-v3 镜像不含本轮表达改动，不得误当最终候选进行切换。

远端仅1080：写入 `~/.xdsh/rc2-telegram-test-20260915/state/diagnostics/`
的既定诊断目录，以及隔离的 `state/answer-review-*`、`state/answer-style-*`、
`state/gateway-*`。无凭据复制；无用户会话/工作区、Hermes或旧主机操作。
Ubuntu 1080 测试 Bot 已切换为
`xdsh-test:0.1.1-rc.2-answer-style-v2-20260916`。启动后 heartbeat 9.5 秒、
已安装 XDSH `0.1.1rc2`、策略4497字符及 SHA256
`e57e3bd59275fc3b1367a3654e322ee9521719b437cdff2917b6b06676f9fb40` 均已核对。
旧容器 `xdsh-tg-rc2-test-before-answer-style-v2` 保留停止状态，以便直接回滚。
后续测试 Bot 切换可直接使用 `deploy/docker/switch-test-bot-image.py`：它先创建
候选容器、再次检查账本状态、切换名称并验证新 heartbeat；启动失败时恢复旧容器。
普通活跃任务会阻止切换；本次显式授权的陈旧任务恢复使用了3600秒双重陈旧阈值。

切换前发现一个无更新约2小时51分钟的 running turn；用户明确要求直接中断。
新的服务按既有恢复协议将它变为 `unknown`，保留4,493字符部分输出，不自动重跑。
账本状态为54 completed、4 cancelled、2 failed、1 unknown；历史 outbox 有6条 unknown，
不将其误报为本次新问题。测试 Bot 的实际 Telegram 对话体验仍由用户验证。

下一质量优先事项：在原始证据到答案的**首轮路径**继续处理字段/额度推断边界，
而不是默认追加一个会锚定旧错误的审校模型。当前1080测试 Bot 已可体验简洁排版，
保留原镜像回滚且不启用额外校验。
