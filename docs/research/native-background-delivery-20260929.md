# S2 — 原生后台迟到结果交付

状态：**S2a 后台补充报告的本地实现与回归完成，未部署**（2026-09-29）。
S2b「所有必需原生 Job 的独立终态验收」仍未完成，不能把 S2 整项标为完成。
只操作源码、隔离测试和文档；不重跑科研、不修订旧实验结论、不切换 Bot。

## 验收与顺序

1. [x] 用 SDK 订阅语义 → Runner → Telegram 的隔离测试复现漏送。
2. [x] 保留官方结构化通知订阅，接收前台结束后的后台唤醒报告。
3. [x] 报告先进入可靠 outbox；稳定去重、原任务关联、取消/重置隔离。
4. [x] 重复通知、跨任务归属、重启后 outbox、收尾竞态的隔离回归。
5. [x] 最终全量结果与交接记录；Bot 切换另行进行，不把本地验证写成线上验收。

## 已复现与接口证据

`python -m pytest -q tests/unit/test_native_background.py`：前台答案正常，
后台报告出现次数为 0，预期 1。使用无网络 SDK 边界替身，未调用模型或 Bot。
控制测试证明持续订阅可接收后台通知；原前台 callback 已停止；已有 outbox 去重测试通过。

核验对象：本机已安装官方 **`deepseek-harness-sdk==0.1.1rc1`** 的 `Session.run`、
`subscribe_session_notifications` 与 `NotificationSubscription.drain`；官方
RC2 `dsh-sdk-jsonrpc-server`、`dsh-tool-jobs` 和 `dsh-agent-loop` 发布源码。
Python SDK 与 Node runtime 独立发布：当前组合是 SDK rc1 + runtime `0.1.1-rc.2`，
与仓库 `version.py`、`pyproject.toml` 一致；本轮没有升级或替换二者。
`Session.run` 在首次 `session.status=idle` 时结束并关闭订阅；XDSH 原来只消费
这段前台事件流，因而没有承接之后的官方 `tool-jobs` 唤醒轮次。

## 必须保留的边界

- 不开发自定义 DSH 插件，不从 stdout 或工具回覆文字猜测 Job ID/状态。
- RC2 的 SDK 没有 jobs list/get 通道；原生 tool/result 没有保留工具私有返回值。
  `tool-jobs` 的 inbox notice 可证实后台通知来源，但不携带结构化 Job ID/退出码。
- 因而本轮交付的是**后台唤醒轮次的报告**，不是独立 Job 全生命周期、结果真实性
  或整篇论文已复现的证明。多个前台任务可能产生后台工作时，不猜测唯一父任务。
- 不自动重做命令、补跑实验或生成新的模型请求。订阅只观察既有运行时。
- outbox 的持久去重不等于 Telegram 网络端 exactly-once；送达不明仍沿用人工恢复。
- 宿主崩溃前尚未落盘的通知，RC2 无 replay API，不承诺恢复。已落盘 outbox 可恢复。

## 设计

runner-neutral 的任务局部接收上下文贯穿现有 wrappers；DSH 适配器在运行时存活
期间保留官方通知订阅。只接受目标会话、当前 generation、严格递增序号以及
`tool-jobs` 结构化来源的迟到轮次。宿主把报告作为追加通知保存，不能改写原先
任务的成功/失败/取消状态、验收基线或已交付答案。取消、重置和关闭撤销订阅。

### 已完成行为与回归

| 场景 | 当前行为 |
| --- | --- |
| 前台先结束，后台之后输出 | 官方通知订阅独立于 `Session.run` 存活，收集后续报告并追加到可靠 outbox |
| 后台报告先于宿主收尾到达 | 等待父任务完成持久化再追加；不抢占/覆盖原答案 |
| 初始化 idle、原前台内部的 follow-up | 以 SDK 实际消费的事件序号排除；不按 idle 时间猜测是否属于迟到结果 |
| 同任务的验收修复段 | runner-neutral 接收上下文保留同一原任务 ID，无需为 wrappers 修改全部 run 签名 |
| 同运行时先后多个宿主任务 | 不猜测哪个任务拥有 Job；通知标注原任务未确认及会话尾缀，不挂到最新任务 |
| 其他会话、来源不符、无序号/重复事件 | 不产生补充报告；每个 runtime generation 独立订阅与去重 |
| 临时写入失败后开始新任务 | 待写报告保留原接收器与原前台事件边界；不改送新任务 |
| 原任务已取消 | 有父任务关联的迟到报告不进入 outbox；直接取消/重置后拒收旧运行时事件 |
| 前台结束后 `/cancel` | 可关闭当前会话尚存的运行时和监听；不删除已保存报告，不宣称外部脱管进程全部被杀 |
| 普通关闭/模型配置换进程 | 先尝试落盘已收到的完整后续轮次；关机阶段不新增 Telegram 发送；失败有内容无关告警 |
| 后续轮次 error/aborted/blocked | 保留正文并标出标准状态码；这是后续模型轮次状态，不是 Job 退出码 |
| SDK 缺少/改变可选订阅接口 | 不破坏原来可用的前台 run；不声称支持后台报告能力 |

新增标题与取消提示覆盖现有13种界面语言，绑定原任务的语言；模型报告原文不另调模型翻译。
报告在入库前脱敏；同一序号只对应一个稳定 dedupe key，发送前落盘，重启不自动重跑实验。
已送达/送达不明的记录不通过重放通知重发。父任务原 outbox 未完成时，追加消息仍保持顺序。

## 验证命令与结果

```sh
.venv/bin/python -m pytest -q tests/unit/test_native_background.py tests/unit/test_delivery.py tests/unit/test_sdk_compat.py tests/unit/test_dsh_runner.py
.venv/bin/python -m pytest -q tests/unit
.venv/bin/ruff check src tests
.venv/bin/mypy src tests
```

- 核心回归 **105 passed / 2.92s**，涵盖 SDK 边界替身 → 真 Runner → 真 TelegramService →
  临时可靠账本的完整调用链；不只测格式化函数，断言模型调用次数仍为1。
- 初次受限全量：2100 passed / 11 failed / 8 skipped；失败及跳过均为沙箱禁止 loopback bind。
  未修改测试掩盖限制。授权临时 loopback 后的中间完整版本为2120 passed / 55.92s。
- 最终全量 **2136 passed / 57.86s，0失败、0跳过**；8条既有 LiteLLM 异步日志协程警告。
- Ruff通过；Mypy **247 source files**通过。没有遗留临时诊断日志、原型或本轮未结束的测试进程。

隔离 SDK 替身依据上述已安装接口构造；这些不是本轮真实模型/Bot/原生后台工具的端到端测试。
没有据此提高科研质量评分、宣布性能倍增或追认历史失败为通过。

## 仍未完成的 S2b 与下一顺序

1. RC2 未向 SDK 提供完整 Job ID、状态、退出码及必需/可选归属。当前不能独立保证
   「所有必需后台计算完成后才宣称整项完成」，也不能把 native completed 当成实验成功。
2. `quiet`、唤醒预算耗尽、仅 inbox 通知而没有后续完整轮次，不在本次报告交付保证内。
   原生自动唤醒本身已有的模型调用与预算策略不因此改归 XDSH 前台 guard 管理。
3. 崩溃或不可写存储导致尚未入库的事件无法由官方 SDK replay；正常关闭只处理已收到的报告，
   不等待或恢复全部后台计算。送达不明仍需 `/queue` 明确处置。
4. 后续应先验证更完整的官方结构化接口或受控 runner-neutral Job 执行契约；不能用轮询 stdout、
   宽权限后台执行器或自动重放实验来补足证据。

本地可立即推进的下一项仍是 **S3：科学预期的来源分类与可行性预检**，不因 S2b 官方接口
边界停止其他修复。S4最终产物/方法来源与检查点、S5技能/来源层级/上下文效率继续排队。

修改范围：`core/deferred_results.py`、`core/delivery.py`、`runners/dsh_deferred.py`、
`runners/dsh.py`、`runners/sdk.py`、`telegram/deferred.py`、`telegram/service.py`；
`test_native_background.py`、`test_delivery.py`、`test_sdk_compat.py` 与交接/公开长任务文档。
Mac/1080最近已验证部署仍是r4；本轮没有重新查询实时健康或进行任何远端写入。
