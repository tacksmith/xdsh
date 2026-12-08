# RC2 运行中合并、插队与 Ubuntu 1080 验证方案

实施更新：以下保留 Max 阶段的原始诊断/计划。用户切回 Medium 后，方案已实施；
原始三个复现和新发现的终态保存竞态回归通过，Ubuntu 1080 的真实合并/插队
与四项 smoke 通过。完整本地测试 784 项、公开测试 185 项通过；真正的 Bot API
验收仍等待独立测试 Bot。以[最终验收记录](rc2-1080-acceptance-2026-09-15.md)为准。

日期：2026-09-15。状态：Max 阶段诊断完成，三个缺陷已用本地隔离测试复现；尚未修复产品代码，也未部署。用户要求在进入明确方案后的实施阶段前，先提示并等待手动切换到 Medium。

## 目标与不变边界

| 用户动作 | 应有语义 |
| --- | --- |
| 合并 | B 是 A 的补充或修正；不等 A 自然结束，让 A 按 A+B 继续；B 不单独执行 |
| 插队 | 中止 A 的当前执行段，保存进度，执行独立任务 B，再续接 A |
| 排队 | 不干预 A，按 FIFO 执行 B |
| 替代 | 停止 A，执行 B，不自动恢复 A |
| 移除 | B 不再执行，A 不受影响 |

首发仍只适配 DSH `0.1.1-rc.2`，XDSH 包版本 `0.1.1rc2`。使用官方 Python SDK/JSON-RPC；不开发自定义 DSH 插件，不直接修改 DSH 会话日志，不用 stdout 文本猜测状态。队列策略、切换状态与审计保持 runner-neutral。

只使用本地 XDSH 仓库与 Ubuntu 1080 的专用测试环境。禁止连接任何历史 3090/4090 主机、跳板或模型端点；不修改旁边 1080 项目的正式 Hermes/DSH 部署。新增远端 XDSH 文件放在 `~/.xdsh/`，凭据只在目标机启动流程中引用现有 secret/environment，不复制回本地或进入镜像。

## 已运行的确定性复现

诊断文件：`artifacts/queue-merge-diagnosis-20260915-W0BlaB/test_active_merge_repro.py`。使用现有 FakeTelegramApi、受控 BlockingRunner 和真实 TelegramService.handle_update/callback 路径；不使用 Telegram 网络、模型、生产状态或凭据。

```sh
env PYTHONDONTWRITEBYTECODE=1 LITELLM_LOCAL_MODEL_COST_MAP=True PYTHONPATH=src \
  .venv/bin/python -m pytest -q -p no:cacheprovider \
  artifacts/queue-merge-diagnosis-20260915-W0BlaB/test_active_merge_repro.py \
  --basetemp=artifacts/queue-merge-diagnosis-20260915-W0BlaB/pytest-three
```

结果：**3 failed in 1.72s**。这是预期的诊断红灯，不是已修复结果。重跑请更换 basetemp 子目录。

| 用例 | 实际症状 | 判断 |
| --- | --- | --- |
| `test_merge_changes_active_work_without_waiting_for_original_finish` | `run_calls=1, cancellations=0, queued_modes=['followup']` | 合并没有影响 A；独立重跑两次得到相同结果 |
| `test_old_interrupt_card_does_not_cancel_a_different_active_task` | A 的旧按钮取消了后来运行的 C | 回调缺少父任务身份核对 |
| `test_interrupt_applies_the_configured_cancel_deadline` | 配置 0.02s，取消调用超过 0.2s 仍不返回 | 直接等待 runner.cancel，没有应用超时 |

对照测试 `test_busy_queue_interrupt_runs_b_then_resumes_a_with_partial_checkpoint` 和 `test_replayed_queue_choice_sends_one_confirmation` 通过。说明现有正常 A→B→A 顺序与同进程重复确认抑制有基础，但不能覆盖上述缺陷。

## 根因与接口证据

### 产品侧错误

`src/xdsh/telegram/service.py` 中 `_merge_queued()` 只调用 `set_queue_mode(..., "followup")`。`_start_task()` 直到队列出队才给 B 加入 follow-up 前缀。`core/queue_policy.py` 的推荐理由、按钮说明以及 `test_busy_queue_merge_marks_same_session_followup` 都认可“完成后补充”。这是旧需求解释错误，不是网络或模型变慢。

`_interrupt_with_queued()` 使用 `self._active[chat_id]`，但没有先校验 B 的 `parent_turn_id` 与当前 active turn 一致。虽然入队时已保存父任务 ID，执行动作时并未使用这个绑定。

该方法直接 `await self._runner.cancel(...)`；GuardedRunner 和 RateLimitedRunner 的公开 cancel 都是透传。后面等待 active.task 才使用 cancel timeout，因此 cancel 本身卡住会拖住选择处理。

还需在修复中防止两个已从代码确认的风险：取消后才插入 A 的续接，队列满/落盘失败可能丢掉自动续接；去重目前仅在内存，且失败动作也提前占用了选择票据。它们尚未被本轮三个复现测试覆盖，不算已证实的现场事故。

### RC2 的边界

已读取 Ubuntu 1080 容器中实际安装的 `@deepseek-ai/dsh-agent-loop@0.1.1-rc.2`：`followup()` 投递到 `next-turn`，`steer()` 投递到 `next-step`。内部 agent 的确有 steering，但这不代表外置 SDK 可调用它。

官方固定 RC2 源码的 JSON-RPC server 只接收 `initialize`、`session/prompt`、`shutdown`；`session/prompt` 调用 `agent.followup(message)`，没有选择 steer 的参数。因此，再并发发送一个 session/prompt 仍是下一轮，不能修复当前任务的即时合并。[RC2 官方 server.ts](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/sdk/server/src/server.ts#L119-L189)

本地安装的 Python SDK `deepseek_harness/client.py`、`api.py` 与此吻合。XDSH 的 DshRunner.cancel 通过关闭指定会话的 SDK runtime 实现中止，而非官方 native pause。

**选择的 RC2 方案：checkpoint → 有界停止 → A+B 同会话续跑。** 不等待 A 自然结束；不把 B 留作独立后续任务；不声称修改了已经发出的模型请求或原子暂停了正在执行的工具。已经发生的外部副作用不能撤回，续跑前应检查当前工作区/操作状态，避免盲目重放。

## 明确的实现顺序

### 1. 队列切换事务与身份绑定

在 `core/delivery.py` 或小型 runner-neutral handoff 模块中封装 prepare/commit/abort，不把 SQLite 操作散落在 Telegram 分支。复用现有队列、执行记录和 outbox，不另建通用调度系统。

一次切换绑定 chat、session、父执行 ID、选中 queue ID、动作；父任务和队列状态必须以 compare-and-set 校验。旧卡不能取消当前无关任务；原 A 已完成时，不自动“合并到”C，向用户说明无法合并，保留 B 供重新选择。

停止前完成输入长度、敏感信息、会话存在性、队列容量和存储可用性检查。将涉及的项持久标记为不可自动调度的切换中状态，保证进程崩溃不能把 B 单独执行或盲目重放 A。切换提交后才释放为可执行。未确认的恢复状态保留为 unknown/待处理，并明确告知，不自动重试。

重复点击同一次成功选择只 ACK，不再次执行或发送成功提示；失败前未发生副作用的选择应允许重选。并发的 merge/interrupt/replace/drop 必须串行化到同一聊天的切换边界。数据库操作都要检查当前状态，不能只依赖内存锁。

### 2. 实现真正的兼容式合并

明确流程为 A(active) → 保存当前进度 → 有界 cancel/确认停止 → A+B(continuation)。使用同一会话、工作目录、模型设置与原授权边界；优先调度合并后的续跑，不再把 B 当独立任务。

组合提示保留原目标和完整的新指令，明确新指令修正冲突要求，仅继续未完成部分。绝不能静默截断新指令；超过现有输入界限时，在停止 A 之前拒绝合并并提示缩短。部分结果可按现有有界/redaction 规则保存。

沿用旧 DSH 会话正常持久化，不编辑其日志。给 XDSH 的运行段记录保留父子关系；进度说明这是合并切换，不误报为普通失败，也不额外发送多份取消/成功提示。Todo/已生成内容作为续接依据保留，不能伪造完成百分比。已有 guard、限流与凭据审批保持有效，不为合并放宽安全阈值。

对已批准的敏感任务沿用内存凭据通道；若此实现不能在不落盘、不重复授权的条件下安全续接，就明确拒绝自动合并/恢复，不把原文塞入持久队列。

### 3. 修复插队，加入完整回归

插队继续保持 A→B→A 的逻辑区别，但与合并共用身份验证、有界停止、持久切换与单次确认机制。先保障 A 的续接可提交，再中止它；取消超时、自然完成竞争、队列满、落盘错误不能导致双跑或静默丢任务。

| 回归组 | 必须验证 |
| --- | --- |
| 正常交互 | 合并不等待 A 自然完成；续跑包含完整 A+B；插队仍为 A/B/A；正常 FIFO/替代/移除不退化 |
| 身份与并发 | 旧卡、跨会话、自然完成瞬间、连续两条补充、相互竞争的选择；不得操作错误任务 |
| 异常停止 | cancel false、异常、超时、冷启动阶段；没有确认停止就不启动新的执行段 |
| 持久与安全 | 队列满、commit 失败、prepare 后崩溃、重启后的按钮回放、凭据原文不落盘、长度边界 |
| 呈现 | 只一次选择成功提示；保留部分答案与真实 Todo；切换不是失败；恢复失败必须可见 |

将当前 artifacts 的复现提升为正式 tests，不把依赖临时路径的脚本直接纳入发布测试。替换认可错误 merge 语义的旧测试，扩充公开契约测试后再运行维护树与公开导出的全套门禁。

### 4. Ubuntu 1080 专用容器联调

本轮只读确认：`xdsh-test` 正在运行，镜像 `agent-stack-xdsh-test:dsh-0.1.1-rc.2`；Node 基线来自旁边 1080 项目的部署定义，固定 22.22.3。容器使用 UID/GID 1000、只读根、非 privileged、独立网桥。没有查看 secret 内容。

容器装有 RC2 CLI、JSON-RPC demo 入口，但系统 Python 没有 `xdsh` 或 `deepseek-harness-sdk`，也没有 `/opt/xdsh`。旁边项目 README 明确这是 runtime 测试环境，不是完整 XDSH 产品部署。在检查的 10 个所需官方组件中，顶层缺少 `dsh-sdk-jsonrpc-server` 和 `dsh-agent-spine-demo`，其余检查项没有版本漂移。

实施时基于现有测试镜像构建可回滚候选，安装当前 RC2 XDSH 与固定 SDK，并按仓库的完整 runtime manifest/lock 补齐依赖；检查动态解析的全部 DSH 包版本，不能只 pin 两个包而让 `^` 依赖漂移。保留独立 DSH Web 能力；新增 XDSH 状态、模型网关和会话与它隔离，不共享写同一个 DSH_HOME。

不直接运行包含历史主机代理地址/host-network 默认值的旧启动脚本。使用测试网络现有出站路径；新网关仅在容器 loopback 监听，不映射新的公网端口；不安装 Docker socket、扩大 capability 或关闭只读根。远端新文件仅在 `~/.xdsh/` 与专用候选镜像/容器层，旧测试镜像保留作回滚，正式服务不变。

先用模拟 Telegram transport + 真实 RC2、受限 fixture/model 验证事件与切换，随后使用现有火山 secret 引用做有预算的真实模型 smoke。当前容器只挂载火山 secret，未发现专用 XDSH Telegram Bot secret；不得借用 Hermes 的 Bot。真实 Telegram 收发验收需独立测试 Bot，不能把模拟 transport 通过写成真实 Bot 验收通过。

### 5. 回到 RC2 发布收尾

任务交互验证通过后，继续修复发布扫描覆盖、模型文档/安装入口、重新冻结候选、执行隔离安装与真实 smoke。保留历史 RC2 归档，不升级到 0.1.5，不自动发布 GitHub/PyPI。

## 当前交接点

已完成：三个红灯复现、正常插队/去重两个对照通过、官方 RC2 接口核实、Ubuntu 1080 容器只读盘点、实施顺序确定。新增的是诊断测试和文档，没有产品修复或远端写入。下一步在用户确认切回 Medium 后，从第 1 项开始实施；如实施中出现新的关键架构分歧，再提示切回 Max，不自行改变推理强度。
