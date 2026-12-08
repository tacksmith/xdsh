# Mac Bot 连续执行失败：根因、修复与上线验收

日期：2026-09-28。范围：共享源码与 Mac Bot；**没有连接、修改或重启1080/Hermes**。

## 结论

自09-25零点起核对32个实际用户任务：26个completed、6个failed；最近五个中
四个失败。这些记录跨越多个构建，不能作为最新构建的失败率。
最新失败是模型响应中途静默300秒；此前另有429、提前EOF及后台轮询误停。
XDSH的RC2配置只允许RATE_LIMIT重试，导致可恢复的模型请求故障直接结束用户任务。
早期修复仅覆盖网关未提交的极短前缀，未覆盖本次已输出内容的流中断。

本次核验官方RC2代码并实际执行，确认**官方重试发生在模型步骤内部**：失败
尝试没有提交assistant/message、没有执行本次新生成的工具；此前已完成的工具
结果保留在会话历史。把这种重试等同于“重跑整个任务”是先前配置过度保守的原因。

第二类产品缺陷是把正常后台任务轮询计入重复操作阈值，几分钟内便可能停止
仍在产出其他结果的任务。已改成依据轮询结果、真实进展和持续静默时间共同判断。

两类修复均已部署至Mac，最终wheel为`c217ad9fd0ef`。真实模型12步依赖任务
33.357秒完成，4项基础smoke全部通过。不能据此保证服务商永不故障、长任务
必然完成或科研正确。

## 待办与完成状态

1. [x] 只读核对最近失败任务、原生事件和网关记录。
2. [x] 建立先失败、后通过的官方RC2复现；核验不重复执行工具。
3. [x] 修复配置、外层恢复预算与重试后的用量去重；完成回归。
4. [x] Mac空闲切换、安装包验收、真实模型验收与健康检查；记录回滚。
5. [x] 追溯更早的轮询误停，完成历史事件只读回放、时间感知修复及最终Bot重载。

## 原始记录核对

来源：Mac独立投递账本、相应DSH session.jsonl和本实例网关日志。未改写这些
记录、原任务状态、工作区或科研产物；没有把旧失败标成成功。

| 任务短ID | 开始时间（北京时间） | 状态/时长 | 已观测直接终止条件 |
| --- | --- | --- | --- |
| 8b594172 | 09-28 09:06:19 | failed / 474.2s | 第20模型步，24次工具已返回；`XDSH_PROVIDER_STREAM_IDLE`/TIMEOUT |
| 867f772b | 09-27 22:45:54 | failed / 3172.0s | 第80模型步，`XDSH_STREAM_INCOMPLETE`/TRANSPORT |
| 9a8c0602 | 09-27 17:18:59 | failed / 1574.6s | 429/RATE_LIMIT，旧三次原生重试策略耗尽 |
| c50394c7 | 09-27 14:19:04 | completed / 2563.5s | 正常完成，不代表科研产物无错误 |
| 68920c94 | 09-27 05:20:53 | failed / 1183.9s | 旧120000ms pi-ai流空闲超时 |
| c310e789 | 09-25 13:48:51 | failed / 2652.8s | 后台job_output轮询触发重复工具4/4保护，仍有其他分析结果产出 |
| 45449499 | 09-25 01:23:41 | failed / 1118.4s | 旧120000ms pi-ai流空闲超时 |

最新一例末步09:09:12.878开始文本块，之后文本分片至09:09:13.302；
09:14:13.438原生turn/end报TIMEOUT。对应网关诊断：
elapsed302.122s、first_event1.512s、last_event2.097s、silence300.025s、88个下游块。
任务错误与保留的部分输出均进入可靠投递，不是“答案已完成但没有发出”。

该任务是普通信息检索，而非新一轮科研任务；它复用了已有会话。没有证据表明
本次由科研交付检查、总时长、Token预算、Bash权限、凭据失效或Telegram离线引起。
观察确认了输出链路停住，**未保留原始上游线流，无法唯一归因于服务商、网络
还是SDK先停止输出**；不把“网关检测到超时”误写成“网关制造了超时”。

后台轮询一例：14:29:54.315至14:33:03.795，约189.48秒内有五次针对同一后台
作业的`job_output`，均报告`(no new output) / [status: running]`。旧守卫把
相同轮询当成重复执行，随后终止整项任务；其间其他Bash分析仍返回新结果。
这里只能确认工具报告running，不能据此断言进程CPU利用率或最终一定成功。

对该事故568个规范化事件做只读回放：上一版守卫在2652.701秒触发
`repeated_tool`（4/4）；新守卫读完2652.736秒的已保留事件，不再触发STOP。
回放只运行事件归一化/守卫，不执行任何历史工具，不改账本或工作区。这证明
该已知误停被消除，不是重新跑完原科研任务。

## 假设与机制验证

按顺序检验：重试白名单过窄、完整结束事件漏识别、真实上游静默。
现有结束帧/碎片化测试通过；实际日志没有成功结束证据。官方
`@deepseek-ai/dsh-agent-loop/lib/index.js`的step实现：

- 每次模型尝试新建BlockAssembler。
- finish为error/aborted时进入`agent/request-error`；官方retry决定后在同一步继续。
- 成功后才追加assistant/message并调用executeToolCalls。
- 前面的已完成步骤不回放；失败尝试的分片仍在审计事件中，不进入新请求历史。

所核对官方文件SHA-256：
`1ca83637892559e88c43b815e8d5d7b065951751e73eee7a7bef99d65a71ad6c`。

复现命令（root必须每次使用新的隔离路径）：

```sh
PYTHONPATH=src xdsh-mac/.venv/bin/python -B scripts/probe_model_step_recovery.py \
  --root <新的Mac隔离检查目录> --runtime '<本实例官方RC2 runtime argv>' \
  --fault timeout
```

修复前：requests=2、finish=error、MODEL_STREAM_IDLE、工具=1、实际写入=1、retry=0。
修复后：requests=3、finish=completed、errors=[]、工具=1、实际写入=1、retry=1。
两次失败步骤请求的payload完全一致；已执行工具结果留在同一历史中。
较晚EOF和“完整工具参数产生后超时”也通过；后者的未提交工具未执行。
这是合成的故障形状复现，不是事故原始网络字节回放。

## 代码与配置变更

1. RC2官方retryPolicy允许RATE_LIMIT、TIMEOUT、TRANSPORT、SERVER、EMPTY_RESPONSE。
   仍是normal有限策略；AUTH、INVALID_REQUEST、ABORTED和未知错误不加入白名单。
   没有修改官方依赖、增加自定义DSH插件或在Telegram层重跑任务。
2. runner-neutral RetryEvent增加白名单化failure_code，不传播原始错误正文。
   RunGuard默认每个模型请求允许2次瞬时故障重试；第三次调度被取消。上限不被
   文字/工具参数碎片/用量活动刷新；新模型步可获得新预算，不限制任务总长度。
   配置`XDSH_GUARD_MAX_TRANSIENT_RETRIES`，CLI和Telegram一致；429保留独立五次策略。
3. 原生llm/retry后清理**同一步的本次尝试去重标记**，避免成功尝试的整条消息/
   用量被失败尝试掩盖。已上报失败尝试的用量保留，不把额外请求当成免费。
4. 网关开头恢复默认由2改为0，避免网关与DSH两层重试相乘；显式启用旧开头策略
   仍可用。Mac网关静默300→120s，DSH330→150s；CLI也设150s。保留网关到DSH的
   错误传递时间。正常持续输出无总时长限制，`/limits off`不关闭故障保护。
5. 后台轮询不再增加普通重复操作计数；待本次结果返回，再判断内容是否变化。
   仅在连续不变且没有真实进展达到`active_tool_stall_timeout_seconds`（默认
   1800秒）后，才允许轮询停滞计数触发停止。新轮询结果、有效产物、成功的
   非计划/非进度工具结果可延长观察；纯文字、thinking、Token分片、用量或Todo
   不延长此宽限。新输出恰在期限到达时返回，也先评估输出，不提前误杀。
   真正工具错误、重复操作和全局无事件停滞保护仍在。

共享包变化仅8文件：core/events.py、core/run_guard.py、ops/cli.py、
ops/model_gateway.py、runners/anthropic_litellm.cordis.yml、runners/dsh.py、
runners/dsh_events.py、telegram/config.py。另有单元测试、两个独立探针、官方
重试探针与公共说明更新。Skill、模型ID、接入协议及依赖没有变更。

## 验证结果（不将子集重复加总）

| 检查 | 结果 |
| --- | --- |
| 完整单元测试 | 1999通过，57.02s；8条既有LiteLLM异步清理警告 |
| 公共导出测试子集 | 813通过，10.50s |
| Ruff / mypy | 通过；mypy239文件（含两个新探针） |
| 公共发布严格校验 | 256文件，无错误/警告，未包含私有主机状态 |
| 官方RC2重试执行器虚拟时钟 | 10组通过，包括限流等待、不可重试错误、取消、瞬时错误类型 |
| 最终安装包官方RC2合成案例 | 7/7通过：超时、EOF、未提交工具、耗尽、取消、AUTH、INVALID_REQUEST |
| 历史轮询误停只读回放 | 最终安装包读完568个规范化事件，STOP=无，历史工具执行数=0 |
| 安装包真实模型smoke | 单任务2.152s；续话4.301s；工具4.501s；取消3.405s，4/4通过 |
| 安装包真实12步依赖任务 | deepseek-v4-flash/xhigh；33.357s；13次模型usage、12次工具调用及结果、0错误、数字复核通过 |

永久超时案例只打开4次请求（首步工具+失败步的3次尝试），随后guarded，不出现
第4次失败步骤尝试；此前写入仍1次。取消案例第二次请求后结束，不发第三次请求。
AUTH/INVALID_REQUEST各只有2次总请求，没有盲目重试。所有案例有独立DSH_HOME、
会话、工作区；未用生产Bot Token发送测试或另开getUpdates。

真实依赖任务通过随机返回token要求逐步等待工具结果，终值独立重算。它验证
连续模型/工具执行，不是数小时稳定性统计、检索质量测试或Hermes速度比较。
480s是此探针的独立安全窗口，实际未触达；不是线上任务新增时限。

复查入口：

```sh
.venv/bin/python -B -m pytest -q tests/unit
.venv/bin/ruff check src tests scripts/probe_model_step_recovery.py scripts/probe_model_continuity.py
.venv/bin/mypy src tests scripts/probe_model_step_recovery.py scripts/probe_model_continuity.py
xdsh-mac/.venv/bin/python -B xdsh-mac/checks/replay_poll_guard_20260928.py
xdsh-mac/.venv/bin/python -B xdsh-mac/run.py smoke --root <新的检查目录> --task-timeout 150
# 在本实例CLI/网关环境中运行；不要加载生产Telegram环境或输出凭据：
xdsh-mac/.venv/bin/python -B scripts/probe_model_continuity.py --root <新的检查目录>
```

初次全量回归有1个旧策略断言失败（仍断言只允许RATE_LIMIT），调整到已验证的
新契约后完整重跑通过；未删安全测试。初次构建因默认uv缓存位置受限而停止，
改用仓库内现有`.uv-cache`离线构建，无全局依赖安装。

第一阶段wheel`49264bbf2862`另通过1996单元/810导出子集、7个官方RC2故障案例，
真实smoke为1.622/3.568/2.487/1.623秒，12步为32.495秒。这些是早一轮验收，
不混入最终构建的样本或重复加总。最终测试目录分别为
`xdsh-mac/checks/model-step-recovery-20260928-r2-smoke/`、
`xdsh-mac/checks/model-step-recovery-20260928-r2-continuity/`及
`xdsh-mac/checks/model-step-final-r2-*/`。

## Mac部署、状态与回滚

- 最终wheel SHA256：`c217ad9fd0ef9b349043a5c791893fdfc2a3283780dc50d74f75e222fe3cab41`。
  路径：`xdsh-mac/artifacts/model-step-recovery-20260928-r2-dist/`。
- 最终sdist SHA256：`8c6152380cc26b554f0b573a48cec042ca7634bb7c33e96dd51c87ddb47d52aa`。
  XDSH0.1.1rc2、官方DSH0.1.1-rc.2、SDK0.1.1rc1未升级，148个安装文件逐字节吻合。
- 初次正常停止进程时命中旧切换脚本的退出窗口身份检查，安装尚未开始；再次
  切换请求也被安全审核要求先补齐状态核验。之后只读确认旧PID92232/92228均
  不存在、4001无监听、用户running/queued/recent-delivery全0、旧148文件吻合，
  再按原保护获准完成安装。没有绕过身份检查、强杀、自动重跑用户任务或开双poller。
- 第一阶段10:32:03+08:00核验TelegramPID99996/gatewayPID99992在线。最终补丁
  相对第一阶段仅改变包内`core/run_guard.py`，逐文件验证后，只正常重载Bot，
  网关代码/配置不变，因此保留网关进程，不额外中断服务。
- 2026-09-28 **10:50:21+08:00** 最终核验：TelegramPID2138、gatewayPID99992，
  身份正确；认证loopback health200；heartbeat1.422s、实际poll-heartbeat8.264s；
  用户running=0、queued=0。这是该时刻观测，不是永久在线保证。
  148个安装文件匹配最终wheel及源码（其中1个发布元数据来自导出目录）。
- 模型、推理偏好、独立凭据、个人Skills、会话、队列和工作区未迁移。三个env
  文件及备份均0600；逐键比较只有上述静默超时设置变化。没有增加登录/崩溃
  自动监督服务；现有keep-awake及Mac重启限制仍在。

即时回滚点是第一阶段`model-step-recovery-20260928-final-dist/`wheel，SHA256
`49264bbf28622a29e4fde0136a083a49435ae8a02a8073fde3c2df67094d4632`。
只撤销轮询补丁时env及网关不变；仍须确认空闲/进程身份，正常重载单个Bot。

完整回滚点：保留`research-quality-20260928-r2/`旧wheel，SHA256
`93f92146e79d227805a9e3382431b7b921aab93a54aee3acdebbbd3c01a14fc5`，以及三个
`config/{cli,gateway,telegram}.env.before-model-step-20260928`备份。重新确认空闲/
进程身份，正常停止新poller和网关，离线安装旧wheel、恢复对应env后启动并验收；
禁止同时运行两个同Token进程。本次切换脚本的安装后异常回滚同时恢复env。

## 明确边界与下一优先项

修复了**已复现的瞬时模型故障直接杀任务及后台轮询误停**，不承诺上游无限期不可用时任务仍
能完成，也不取消安全停止或伪造成功。服务商计费、网络故障和自定义执行器的
副作用不能靠通用重试保证exactly-once。

后台1800秒宽限仍是输出/事件层判断，不是主机CPU活性探针。某些正常计算可能
半小时以上没有输出，也没有其他工具进展；这类任务应明确设置更长的活动工具
观察时间或让作业提供真实心跳。不能把“静默很久”描述成已证明进程死亡。

历史科研方法/结果质量及框架过度检查等问题仍由之前的质量记录跟踪，本次不
因smoke通过而宣布全部解决。下一优先项是观察修复后自然用户长任务的恢复频次/
终止率与实际交付；不能用这次小样本虚构未来成功率。旧失败任务不会自动重放，
用户可以在原会话明确发送“继续”，先核对已保存结果再续作。
