# DSH 0.1.1-rc.2 跨进程事件闸门核查

日期：2026-09-22  
初始核查范围：本地 XDSH 仓库、锁定的 DSH/Python SDK 资料，以及 DeepSeek Harness 官方公开仓库的 `dsh-v0.1.1-rc.2` 标签。初始核查未访问远端主机，未读取凭据，未修改生产代码。下述补强是后续本地实现；部署状态以 HANDOFF.md 为准。

## 结论摘要

| 问题 | 结论 | 可安全依赖的边界 |
| --- | --- | --- |
| `session.event` 是否带会话身份 | **已证实** | 每个通知带 `sessionId`；XDSH 应先按精确 DSH 会话 ID 过滤。 |
| 事件是否有单调序号 | **已证实（会话日志内）** | `event.seq` 是该 Session append-only 日志中的连续位置，`event.time` 是事件时间；可用于同一逻辑 Session/日志内的去重与乱序防护。 |
| 是否带跨进程 generation/connection identity | **未证实；在 RC2 wire 中没有定义** | 不能仅凭 `sessionId` 或 `seq` 判断通知来自当前 runtime 进程；宿主必须自行加入 process/turn generation。 |
| 是否有跨连接事件游标/补发协议 | **未证实；RC2 SDK wire 未提供** | 普通 `session.event` 是实时通知，不是可重连的可靠订阅；断线后的缺口不能靠 SDK 自动补齐。 |
| 是否有 per-session/per-prompt cancel | **已证实不存在** | RC2 只有 `initialize`、`session/prompt`、`shutdown` 请求；取消一个 turn 的官方 SDK 语义是关闭 runtime 进程，影响同进程其他 Session。 |
| 是否有 SDK 层跨进程 resume | **未证实；RC2 SDK wire 未提供** | DSH core 有持久化/restore/fork 概念，但 SDK server 没有 resume 请求或 resume token；XDSH 重启后只能使用自身受界限的恢复上下文，不能声称原生 DSH Session 已续接。 |

因此，当前 XDSH 的安全策略应是：`(runtime_generation, dsh_session_id, seq)` 作为宿主侧事件地址；同一 generation 内拒绝低于最新序号的事件；generation 变化后旧进程的晚到事件全部丢弃，不能把新进程的序号与旧进程直接比较。

## 一、来源与核验范围

### 1. 仓库内锁定事实

- [src/xdsh/ops/dsh_runtime_package.json](../../src/xdsh/ops/dsh_runtime_package.json)：XDSH RC2 锁定 DSH runtime closure 为 `0.1.1-rc.2`，包括 `@deepseek-ai/dsh-sdk-jsonrpc-server`、`@deepseek-ai/dsh-session` 和 JSONL persistence 等包。
- [docs/public/COMPATIBILITY.md](../public/COMPATIBILITY.md)：RC2 适配器契约为 `dsh-sdk-jsonrpc-session-events-v1`；明确说明 RC2 不承诺 native cross-process resume，取消为 process-scoped。
- [.venv/.../deepseek_harness/api.py](../../.venv/lib/python3.12/site-packages/deepseek_harness/api.py)：本地安装的 `deepseek-harness-sdk==0.1.1rc1` 的 `Session.run()` 以 prompt 的 durable inbox receipt 为开始边界，以后续 `session.status=idle` 为结束边界；它收集原始 `session.event`，不定义 generation 或跨进程 cursor。
- [.venv/.../deepseek_harness/client.py](../../.venv/lib/python3.12/site-packages/deepseek_harness/client.py)：Python SDK 只按 `sessionId`/subagent lineage 过滤通知；重启 runtime 会清空进程内关系表，没有序号闸门或跨进程恢复协议。
- [src/xdsh/runners/dsh_events.py](../../src/xdsh/runners/dsh_events.py)：XDSH 当前按会话 ID过滤，并在单个 normalizer 生命周期内拒绝低于最新 `seq` 的事件。
- [src/xdsh/runners/dsh.py](../../src/xdsh/runners/dsh.py)：取消后丢弃 runtime close 之后排入队列的通知，并用 DSH_HOME 级 OS 锁拒绝两个存活 runner 同时占用同一隔离状态根；这是宿主侧生命周期/资源隔离，不是 DSH wire 的跨进程事件语义。

### 2. 官方 RC2 标签

- [SDK protocol README at `dsh-v0.1.1-rc.2`](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.1-rc.2/packages/sdk/protocol/README.md)：列出 RC2 的完整 wire 方法/通知集合，并明确说明无协议版本协商、无 cancel/session-close、server→client request 未启用。
- [SDK protocol types.ts at `dsh-v0.1.1-rc.2`](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.1-rc.2/packages/sdk/protocol/src/types.ts)：`InitializeParams` 只有 `cwd/provider/model/maxTokens`；`SessionPromptParams` 只有 `sessionId/contentBlocks`；结果只有 `messageId`。
- [SDK server README at `dsh-v0.1.1-rc.2`](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.1-rc.2/packages/sdk/server/README.md)：每个 `sessionId` 对应一个 agent，`session/prompt` 立即返回 `{messageId}`，事件和状态另行推送；明确写出无 per-session close/prompt-cancel、无 per-prompt result。
- [SDK server source at `dsh-v0.1.1-rc.2`](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.1-rc.2/packages/sdk/server/src/server.ts)：`session/event` 通知只组装 `{sessionId: String(session.id), event}`；`session.status` 只组装 `{sessionId, status}`，未加入 generation/connection ID。
- [core/session source at `dsh-v0.1.1-rc.2`](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.1-rc.2/packages/core/session/src/index.ts)：Session 是 append-only 日志；append 时生成 `seq = log.length`、`time = Date.now()`；恢复/种子要求从 0 开始连续的 seq，Session header 保存 `version/id/createdAt` 等元数据。

## 二、已证实：身份与序号的精确语义

### 2.1 `sessionId` 是逻辑 Session 身份，不是 runtime 连接身份

RC2 server 的 `session/event` 载荷只包含 `sessionId` 与事件对象。`sessionId` 由 SDK 请求指定；未知 ID 会惰性创建一个 agent+session 对。它能区分同一个 runtime 中的多个逻辑会话，但没有字段表示“哪一个 runtime 进程/哪一次连接/哪一次重启”。

### 2.2 `seq` 是 Session 日志位置，而非全局消息序号

官方 Session 实现 append 时把下一项设为 `log.length`，恢复/seed 也要求每个事件 `seq` 与其日志索引一致。因此在同一个逻辑 Session 日志中，`seq` 可作为连续 watermark：

```text
Session S:  seq 0, 1, 2, 3, ...
```

但它不是全局序号，也没有和 transport connection 绑定。两个不同 Session 可以同时拥有 `seq=0`；runtime 重启后若重新加载同一持久化日志，可能继续产生后续 seq，也可能在新建/替代 Session 时从另一条日志开始。仅凭 `seq` 无法证明事件来自当前进程。

### 2.3 `time` 不能替代 generation

`time` 是事件写入时的 epoch 毫秒，能辅助诊断，却不能安全地判定新旧进程：系统时钟可能回拨，进程重启前后的时间也可能相同或乱序。它不具备 fencing token 语义。

## 三、已证实：取消、完成和恢复边界

### 3.1 RC2 wire 的请求集合

RC2 protocol README/types 只定义：

```text
client → server: initialize, session/prompt, shutdown
server → client: session.event, session.status,
                  subagent.started, subagent.finished
```

`session/prompt` 的 `messageId` 只是“用户消息已进入 inbox”的持久收据；官方文档明确它不指向后续 assistant message、`turn/end` 或 prompt result。Python `Session.run()` 自己定义一个活动区间，并等待本会话的 `session.status=idle`，这属于 SDK helper 的等待策略，不是 DSH 为 prompt 提供的因果完成 ID。

### 3.2 取消是 process-scoped，不是 session-scoped

RC2 没有 `session/cancel` 或 `session/close`。关闭 runtime 进程是官方 SDK 的放弃方式，会终止该进程中的所有 SDK sessions。XDSH 当前的“取消后丢弃晚到通知”可以保护产品状态，但不能把 DSH 进程内取消误报成一个由 DSH 原生确认的 per-session cancel。

### 3.3 core 的 restore/resume 与 SDK wire 不是同一件事

RC2 core/session 内部确有持久化、seed、restore、fork 等机制：恢复时验证 header 与连续日志。但是 SDK server 没有暴露 `resume(sessionId, cursor)`、事件 follow cursor 或 resume token。因而“DSH 能把 Session 持久化”不能推出“外部 SDK 客户端可在新进程安全续接原 Agent turn”。XDSH 只能在新 runtime 中建立新 turn，并显式带上自己保存的 bounded resume context。

## 四、未证实/无法判断的事项

以下项目在 RC2 官方 wire 和本地 Python SDK 中没有足够证据，不能在论文/专利或运行时承诺中写成已支持：

1. 跨进程 `generation`、connection epoch 或 fencing token。
2. 普通 `session.event` 断线后的 replay、cursor follow、gap repair。
3. `messageId` 与某个后续 `turn/end` 的一一因果关系。
4. 新进程通过同一 `sessionId` 自动恢复原 SDK agent 的内存状态。
5. cancel 请求的 per-session 终态确认或官方 cancel receipt。

这些结论不是说 DSH core 不能实现它们，而是 RC2 SDK JSON-RPC 表面没有定义；依赖实现细节会破坏 XDSH 对未来版本的兼容性。

## 五、对 XDSH 事件闸门的可执行建议

### 当前已做且合理

- 精确校验 `sessionId`，避免把同 runtime 其他 Session 的通知混入当前产品会话。
- 在一个 normalizer 生命周期内维护 `latest_seq`，只接受严格递增的序号；拒绝低于或等于 watermark 的乱序、重放和同序号冲突通知。
- runtime 取消/关闭后丢弃队列中晚到的通知；以 XDSH 自己生成的终态为准。
- 以 DSH_HOME 级 OS 进程锁拒绝两个存活的 XDSH runner 共享同一状态根；进程崩溃时依赖 OS 释放锁，重启可重新取得所有权。
- checkpoint 现在可保存一个随机的 XDSH 宿主进程标记和内部 session generation；旧 checkpoint 在省略该可选字段时仍保持原 hash 兼容。该标记只做来源证明，不冒充 DSH wire 字段。
- 对没有确认的 Telegram delivery 保持 `unknown`，不自动重放有副作用的任务。

### 最小事件闸门状态

1. **本地事件层已补齐，持久账本游标未实现**：规范化事件增加可选 `runtime_generation`；DshRunner 为每次成功启动的 runtime 生成宿主标记、内部 generation 与随机 launch nonce 的组合，在 SDK 回调入口附加来源。normalizer 先检查 generation，再检查 DSH 会话 ID 和 seq；来源缺失/失配不会推进序号水位，且只接受严格递增的 seq，避免重复或同序号冲突事件再次进入产品层。子任务通知与返回结果型 SDK 路径也携带该标记。该字段来自受信任的 XDSH adapter，不从 DSH payload 猜测或提取。
2. 在 checkpoint 中保存最后接受的事件 generation 与 seq；进程重启后默认进入“新 generation/未知恢复”状态，除非 XDSH 自己完成一致性校验。
3. 若需要真正跨进程续接，应等待/推动 DSH 官方提供带 cursor/generation 的 follow/resume/cancel 协议；在 RC2 上不要伪造 `session/cancel`，也不要向用户承诺原生续接。
4. 增加真实跨进程实验时，至少验证：旧进程晚到事件、同 Session 重启、seq 回退、同 seq 不同 payload、断线缺口、cancel 后 status idle；这些目前不是本地 hermetic normalizer 测试能覆盖的。

### 2026-09-22 本地补强验证

新增 runner/normalizer 回归测试，相关集合覆盖拒绝缺失或已退休 generation 的通知、
严格递增的 sequence 水位、重复/同序号冲突事件、旧来源的高 seq 后仍可接受当前来源
的低 seq；generation 不能绕过会话过滤；子任务 started/finished 同样隔离；正常多轮沿用同一来源；
reset、宿主重建，以及尚未写日志的 runtime 配置重载均更换来源。
取消后保留最后启动的来源供 checkpoint 诊断，reset 则清除旧标记。
这是 hermetic adapter 验证，不是跨进程 wire replay/resume 实验，A8 仍为
`not_measured`。严格递增水位只在一个 normalizer 生命周期内生效；不保证断线补发、
持久化 exactly-once，或跨进程恢复后的重复检测。

### 2026-09-22 corrected Ubuntu 1080 deployment evidence

The first deployed candidate was superseded after a read-only check found that its
wheel overlay existed but was not on the active Python import path. It was not
treated as a successful rollout. A corrected image sets
`PYTHONPATH=/opt/xdsh/python-site`; the idle-only cutover then verified the
active module path, `strict_gate=True`, restart count zero, heartbeat age below
five seconds, and no queued/running work. This confirms the host-side fix is
actually loaded in the Bot, but its sequence watermark remains per-normalizer
(one run), not a cross-turn or cross-process replay protocol. The final r5
check matched all 140 wheel files; the only additional file is the separately
mounted host-only skill. It passed the behavioral duplicate/conflict/retired-
generation probe; heartbeat was healthy at 8.4 seconds with restart count
zero and the ledger had no queued/running work.

## 六、与当前专利证据的关系

当前证据可以支持较窄的宿主侧技术主张：XDSH 对官方结构化事件做字段/Session 校验，在同一 runtime generation 中以严格递增 seq 防止旧、重放或同序号冲突事件覆盖，并在取消后的关闭边界拒绝晚到通知。证据不能支持“DSH 官方提供跨进程 generation”或“XDSH 已完成跨进程原生 resume/cancel”。专利交底书应把 generation 明确标为 XDSH 宿主自建 fencing 元数据，并把 RC2 的缺失列入限制条件。
