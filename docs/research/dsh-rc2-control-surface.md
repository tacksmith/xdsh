# DeepSeek Harness 0.1.1-rc.2 控制面查核

## 結論

DeepSeek Harness（DSH）`0.1.1-rc.2` 的官方 Python SDK／stdio
JSON-RPC 控制面，只正式提供 `initialize`、`session/prompt`、`shutdown`
三個 request，以及四種結構化 notification。`/compact`、`/feedback`、
`/goal`、`/plan`、`/permission`、`/export` **六個都沒有 SDK JSON-RPC
method**。任意使用 Python SDK 的通用 `request()` 傳送這些名字，server
仍會因 dispatch switch 不認識 method 而拒絕；它不是隱藏的擴充接口。

六個命令在完整 Web 產品組裝中確實存在，且 `commands/list`／
`commands/execute` 是正式的 Host Remote contract；`/goal` 另有 goal mutation
Remote，`/export` 另有 Host-only HTTP GET。但這一套屬於 Web Host 控制面，
不是 SDK stdio。官方又明確說 Web `/api` 的 fence 是可達性政策而非認證，
且 Host protocol 沒有版本／能力協商，因此不應把它接成目前 XDSH 的外部
控制通道。

對 XDSH 的可行方向是：維持官方 SDK／JSON-RPC 的 `DshRunner` 邊界；六項
先做 runner-neutral 的 XDSH 相容能力，UI 必須標示為 `XDSH` 實作，不宣稱
是 DSH native。若未來 DSH 正式把其中某項加入經認證、可協商的 SDK method，
再逐項切換到 native adapter。

## 查核範圍與版本

- 查核日期：2026-08-28。
- 官方原始碼：tag
  [`dsh-v0.1.1-rc.2`](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.1.1-rc.2)，
  解析到 immutable commit
  [`b150a551b8d465e31e418e1b2eaf5e79bbb7d28e`](https://github.com/deepseek-ai/deepseek-harness/commit/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e)。
- 官方 npm CLI 與 JSON-RPC server 的 `package.json` 都標示
  `0.1.1-rc.2`：[`apps/cli/package.json`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/apps/cli/package.json#L1-L15)、
  [`packages/sdk/server/package.json`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/sdk/server/package.json#L1-L19)。
- 公開 Python SDK 的版本是
  [`deepseek-harness-sdk==0.1.1rc1`](https://pypi.org/project/deepseek-harness-sdk/0.1.1rc1/)；
  XDSH 也鎖定這一版，Node runtime 套件鎖定 `0.1.1-rc.2`：
  [`pyproject.toml`](../../pyproject.toml)、
  [`dsh_runtime_package.json`](../../src/xdsh/ops/dsh_runtime_package.json)。
- 以 `npm pack` 取得的官方 tarball SHA-1：
  `@deepseek-ai/dsh` 為 `1a5112369f1c46b13a6e6f21de8af5e6afd45074`；
  `@deepseek-ai/dsh-sdk-jsonrpc-server` 為
  `722b16432f23da93fe09bf1b2cd2971973499b8d`。
- 本次不需要登入 3090：公開 immutable 套件、官方 tag 與 XDSH 的精確
  runtime pin 已足以回答接口問題；未讀取憑據，也未改動任何遠端狀態。

## 1. SDK／JSON-RPC 的正式表面

官方 protocol README 完整列出 wire vocabulary：

| 方向 | Method／notification | 能力 |
|---|---|---|
| client → server | `initialize` | 設定 cwd、provider、model、可選 maxTokens |
| client → server | `session/prompt` | 依 `sessionId` enqueue 一則 user message，回傳 `messageId` |
| client → server | `shutdown` | 關閉 runtime |
| server → client | `session.event` | 完整 session event |
| server → client | `session.status` | agent `running`／`idle` |
| server → client | `subagent.started` | 子 agent 啟動 |
| server → client | `subagent.finished` | process-local 子 agent 完成 |

來源：官方 [`dsh-sdk-protocol` wire table](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/sdk/protocol/README.md#L11-L25)。
Server 實作也只有這三個 request branch，default 直接拋出 unknown-method
error：[`handleRequest()`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/sdk/server/src/server.ts#L183-L200)。

Python `HarnessClient` 的高階方法與之相符：`initialize()`、
`session_prompt()`；`close()` 內部發 `shutdown`。它雖公開通用 `request()`／
`notify()` transport primitive，但 server 的 allowlist 不會因此擴張。
來源：[官方 Python client](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/python/sdk/src/deepseek_harness/client.py#L87-L180)。

### 1.1 請求順序是必要的相容性條件

rc.2 的 stdio dispatcher 可以同時處理尚未完成的 request。客戶端因此必須
等待 `initialize` 的 response，再發送 `session/prompt`；若兩個 request
並發寫入，prompt 可能先看到預設的 `deepseek-official` provider，隨後以
`NO_ADAPTER` 失敗，即使 Cordis 已註冊 `litellm-anthropic`。這是 wire-level
請求排序錯誤，不是 adapter fallback 或模型配置錯誤。官方 Python SDK 的
`start()` 會順序執行 transport start → initialize，XDSH `DshRunner` 也只
透過這條高階路徑提交任務；raw JSON-RPC 整合測試固定先收 initialize 回覆。

另有兩項與控制面直接相關的 rc.2 限制：沒有 prompt cancel、沒有
per-session close，也沒有 per-prompt result；客戶端若要放棄執行，只能關閉
runtime process。來源：[`dsh-sdk-jsonrpc-server` limitations](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/sdk/server/README.md#L43-L48)。

目前 XDSH 的 Cordis runtime 正是這條 SDK server 路徑。它組裝 LiteLLM、
sandbox、terminal、bash/editor/todo、JSONL persistence，以及官方
`token-meter`、automatic `compaction-basic` 和可選的 tool-result pruner；
仍沒有 mount `commands`／manual compaction、goal、plan mode、permission
presets、feedback command 或 Web export adapter：
[`anthropic_litellm.cordis.yml`](../../src/xdsh/runners/anthropic_litellm.cordis.yml)。
相關 npm 套件即使因完整 dependency closure 已存在磁碟，也不等於 service
已被組裝或可從 SDK wire 呼叫；本檔早期查核所稱「沒有 mount compaction」是
變更前狀態，已由上述官方 automatic backend 修正。

## 2. Web Host 的正式表面

完整 Web 組裝的 command catalog 包含 `compact`、`export`、`feedback`、
`goal`、`permission`、`plan`、`model`。官方 Web snapshot 可作為精確目錄
證據：[`command-menu.expected.md`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/apps/web/tests/snapshots/lifecycle-chrome/command-menu.expected.md#L1-L9)。

Host 的 `CommandRuntime` 以 `@Remote` 正式暴露：

- `commands/list(agentId)`：回傳該 agent 目前有效的 command descriptors；
- `commands/execute(agentId, line, images, signal)`：不經模型，直接執行
  已註冊 command，並記錄 `command/run`／`command/done`。

來源：[`CommandRuntime.list/execute`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/interaction/commands/src/index.ts#L279-L396)。
Web Client assembly 明確 mount `commandsRemote` 等 build-time contribution：
[`api-remotes` client assembly](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/api/remotes/src/client/index.ts#L1-L20)。

這證明六個命令在 **Web Host contract** 上可調，但不改變 SDK stdio 的三個
request。`commands/list` 是已知 Host contract 內的每-agent command
discovery，不是 SDK method discovery，也不是 protocol-version negotiation。

## 3. 六項逐項查核與 XDSH 映射

| 命令 | 官方 rc.2 原生語義與 Host 路徑 | SDK JSON-RPC | 建議 XDSH 映射 |
|---|---|---|---|
| `/compact` | Command handler 呼叫 in-process `ctx.compaction.compactNow()`，產生真正的 `compaction/summary` checkpoint；Web 由 `commands/execute` 觸發。Automatic `compaction-basic` 仍可在 agent step boundary 運作。 | **無 command request** | XDSH 的 `/compact` 保持相容 fallback；自動壓縮優先交給已 mount 的官方 backend。只有未 mount 官方服務時，外層才建立摘要 checkpoint／新 generation；UI 不得偽造 `compaction/*` event。 |
| `/feedback` | `recordFeedback(session,text)` append log-only `feedback/record`；Web command 可透過 `commands/execute`，不啟動 model turn。 | **無**；官方明說 JSON-RPC 不提供 command adapter。 | 寫入 XDSH 自己的 feedback ledger；預設不外傳，不宣稱已進入 DSH telemetry 或 `feedback/record`。 |
| `/goal` | Web command 支援 show/create/edit/pause/resume/clear；Goal service 另正式暴露 create/edit/pause/resume/complete/clear Remote，狀態由 session projection 讀取。 | **無** | XDSH goal ledger + 明確的外層 continuation policy；注入 DSH 的內容要標記為 XDSH context。不能宣稱具備 DSH goal revision、activation 或原生自動續跑語義。 |
| `/plan` | In-process `PlanModeController` 寫 `plan/mode`，Web command 進出 mode；active 時改變 system policy，並提供 `exit_plan_mode` tool。 | **無** | XDSH 自己的 plan workflow／審批狀態；不能偽造 `plan/mode` event 或宣稱模型擁有 DSH `exit_plan_mode` tool。 |
| `/permission` | In-process permission preset service 同時切換 sandbox mode 與 approval policy；Web command 由 `commands/execute` 觸發。 | **無** | 只允許 XDSH／容器實際可強制執行的安全 policy；選項不得突破 workspace、AppArmor、容器或 loopback 邊界。不得映射成原生 `danger-full-access`。 |
| `/export` | Web-only Host command 回覆「download requested」，browser 再 GET `/api/session.export?...` 下載 root raw artifact、descendants 與 attachments 的 ZIP。 | **無** | 輸出經 redaction 的 XDSH transcript／metadata export；不能稱為 DSH raw Session-log ZIP，也不要直接讀改 DSH JSONL 來模擬。 |

### 3.1 `/compact`

官方 command 直接呼叫 compaction seam，成功結果還會以
`sourceEventSeq` 指向 summary event；這不是單純把舊對話文字摘要一下。
來源：[`executeCompact()`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/command-compact/src/index.ts#L57-L77)、
[`command-compact` contract](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/command-compact/README.md#L5-L15)。
官方也明說沒有 command adapter 的 automation surface 只能依賴 automatic
compaction，不能呼叫 `/compact`：
[`command-compact` limitations](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/command-compact/README.md#L62-L66)。

### 3.2 `/feedback`

`/feedback` 的 session-level feedback 是 log-only `feedback/record`，不進模型
context；官方 README 明說 headless、ACP、JSON-RPC 都不 expose 它。
來源：[`recordFeedback()`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/feedback/command-feedback/src/index.ts#L55-L107)、
[`command-feedback` composition boundary](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/feedback/command-feedback/README.md#L37-L48)。
不要把另一個 per-message `messageFeedback` Remote 誤當成 `/feedback`；官方
明確定義兩者彼此獨立：
[`message-feedback` boundary](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/feedback/message-feedback/README.md#L1-L5)。

### 3.3 `/goal`

Command 層支援 status、create、edit、pause、resume、clear：
[`executeGoalCommand()`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/goal/command-goal/src/index.ts#L124-L195)。
Goal domain 的 mutation 另有 `@Remote`：
[`edit/pause/resume/complete/clear`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/goal/goal/src/index.ts#L269-L389) 與
[`create`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/goal/goal/src/index.ts#L579-L589)。
這些仍是 Host Remote，不在 SDK server switch 內；read side 是 Web session
projection，不存在 SDK `goal.get`。

### 3.4 `/plan`

`/plan` 由 Plan Mode service 在有 `commands` registry 時才註冊，並會切換
持久 `plan/mode`、改變 system policy、提供 review/exit tool；不是把一句
「請先規劃」當普通 user prompt。來源：
[`plan` command registration](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/plan/plan-mode/src/index.ts#L294-L355)、
[`plan-mode` interaction contract](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/plan/plan-mode/README.md#L13-L21)。

### 3.5 `/permission`

官方 source 註冊的命令名是 `permission`，會透過 service 同時更新 sandbox
與 approval knobs：[`permission command`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/interaction/permission-presets/src/index.ts#L270-L293)、
[`PermissionPresetService.set()`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/interaction/permission-presets/src/index.ts#L385-L407)。
它沒有 `@Remote` method，只能經 Web Host command 或同 process service。
XDSH 的 permission UI 必須描述「實際執行邊界」，不能用文字選項提升超過
container／host 已施加的權限。

### 3.6 `/export`

`/export` Host handler 本身只回成功 acknowledgement；browser observer 才
開始下載。來源：[`Web-only command`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/session-query/session-log-export/src/index.ts#L14-L25)、
[`browser observer`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/session-query/session-log-export/src/client/index.ts#L28-L49)。
真正的 `/api/session.export` 是 Host-only GET，刻意不在 `IApiClient` wire
envelope：[`DownloadsApi`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/host/apiproxy/src/api/downloads.ts#L1-L24)。

## 4. Capability negotiation：可依賴與不可依賴

### 已確認可依賴

1. XDSH build/runtime manifest pin 到 exact npm version `0.1.1-rc.2` 與 Python
   SDK `0.1.1rc1`。
2. SDK `initialize.serverInfo.name` 的 wire-stable 值是
   `deepseek-harness-sdk-runtime`；它可做 runtime identity check。
3. 對 exact rc.2 adapter，可靜態宣告三個 request、四個 notification；
   `compact` 等六個 Host command capability 全部為 `false`。在 XDSH 的
   已知 Cordis composition 中，`automatic_compaction` 與
   `tool_result_pruning` 是由官方服務實際 mount 狀態決定的 native bits。
4. 若使用完整、已知版本的 Web Host contract，`commands/list(agentId)` 可在
   agent 建立後列出該 composition 真正註冊的命令；這只能作 Host command
   catalog refresh，不能升格為 SDK protocol negotiation。

### 不可依賴

- SDK handshake 沒有 capabilities object，也沒有 method discovery。
  `serverInfo.version` 固定回 `0.0.1`，官方稱它未經 client validation、沒有
  compatibility promise。來源：[`SDK protocol limitations`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/sdk/protocol/README.md#L35-L39)、
  [`initialize()` implementation](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/sdk/server/src/server.ts#L106-L125)。
- Web `host.describe.version` 是 Host app version，不是 protocol version，回覆
  也沒有 command/capability list。官方明說要等獨立發布 client 才加入
  protocol-version negotiation：[`HostApi.describe`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/host/apiproxy/src/api/host.ts#L35-L55)、
  [`ApiProxy limitations`](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/host/apiproxy/README.md#L75-L82)。
- Web Remote capability set 是 client build-time 明確 imports；官方說不會在
  runtime discover Host active services／Remote definitions：
  [`api-remotes` limitations](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/api/remotes/README.md#L37-L41)。
- 不應用 stdout 文字、model 自述、unknown-method probing、直接讀寫 DSH
  JSONL，來猜測或模擬 native capability。

### 建議的 XDSH negotiation 規則

`DshRunner` 應回傳自己的結構化 capability snapshot，來源明確標記為
`pinned_adapter`，例如：

```text
protocol = "sdk-jsonrpc-stdio"
runtime_package = "0.1.1-rc.2"
runtime_identity = "deepseek-harness-sdk-runtime"
native = {
  prompt, structured_events, multi_turn, shutdown,
  automatic_compaction, tool_result_pruning  # when the known composition is mounted
}
unsupported_native = {
  prompt_cancel, session_close,
  compact, feedback, goal, plan, permission, export
}
```

規則如下：

1. 啟動時驗證 `serverInfo.name`；版本真相取自部署時 pin／artifact manifest，
   不把 `serverInfo.version == 0.0.1` 當 npm semver。
2. exact-known adapter 且選定 Cordis 實際 mount 對應官方服務才開 native
   bit；未知 runtime/version 或缺少 token-meter/backend 一律 fail closed，
   轉用 XDSH bounded fallback。
3. XDSH 相容實作使用獨立 namespace（例如 `xdsh_compact` capability），不得
   把它填進 `native.compact`。
4. 未來只在「官方 typed method + 官方 capability/version contract + method
   level E2E」三項都成立後，逐項把相容實作替換為 native。

## 5. 安全與架構限制

官方 Web `/api` 的 Host／Origin fence 是 DNS-rebinding／reachability 防線，
**不是 authentication**；`dsh web --host 0.0.0.0` 在有真正認證層之前被
明確列為 unsupported。來源：
[`dsh-client-connection` trust boundary](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/client/connection/README.md#L7-L10)。

因此 rc.2 階段：

- 不為六個命令啟用 Web Host 作 XDSH 的外部控制面；
- 不開發把 in-process service 轉成 JSON-RPC 的自訂 DSH plugin；
- 不繞過 XDSH 現有 loopback、workspace、container、AppArmor 邊界；
- `/export` 不讀 raw DSH artifact、`/permission` 不放寬 host policy；
- 六個外層能力須保留可回滾 state、清楚標記 provenance，等官方 SDK
  surface 成熟後才能安全替換。

## 查證方式

以下命令只讀官方發布物與本地精確 pin，不需要憑據：

```bash
curl -sS https://api.github.com/repos/deepseek-ai/deepseek-harness/git/ref/tags/dsh-v0.1.1-rc.2
npm view @deepseek-ai/dsh@0.1.1-rc.2 version dist.shasum dist.integrity repository --json
npm view @deepseek-ai/dsh-sdk-jsonrpc-server@0.1.1-rc.2 version dist.shasum dist.integrity repository --json
npm pack @deepseek-ai/dsh@0.1.1-rc.2
npm pack @deepseek-ai/dsh-sdk-jsonrpc-server@0.1.1-rc.2
rg -n "case 'initialize'|case 'session/prompt'|case 'shutdown'|@Remote" <official-tag-source>
```

本研究的判定門檻是：只有官方 typed wire／Remote declaration 或官方文件
明確承諾的接口，才算「正式可調」。套件存在、in-process service 存在、
通用 transport 可發任意 method，均不等於 XDSH 可透過 SDK 調用。
