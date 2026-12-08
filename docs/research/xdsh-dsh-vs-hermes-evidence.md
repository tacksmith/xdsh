# XDSH + DSH 與 3090 Hermes：量化比較報告

## 結論邊界

這份文件先固定可供評分的事實，再以公開權重計算能力／控制面分數。比較時
必須分開三個對象：

1. **3090 現行 XDSH**：`XDSH 0.1.0a0 + DSH 0.1.1-rc.2`，已做本地測試與
   隔離 live smoke。
2. **3090 現行 Hermes**：官方映像 `v2026.8.18`，容器內套件 `0.20.4`，
   映像 revision `e624e9fde561e1add9388384012b295fde669ade`。
3. **Hermes 官方目前能力上限**：穩定版
   [`v2026.8.27 / 0.20.6`](https://github.com/NousResearch/hermes-agent/releases/tag/v2026.8.27)，
   commit `5fc308a`。不能把 0.20.6 新增能力自動算到 3090 的 0.20.4。

實機版本的一手能力參照固定在同一 revision：
[tools](https://github.com/NousResearch/hermes-agent/blob/e624e9fde561e1add9388384012b295fde669ade/website/docs/user-guide/features/tools.md)、
[messaging](https://github.com/NousResearch/hermes-agent/blob/e624e9fde561e1add9388384012b295fde669ade/website/docs/user-guide/messaging/index.md)、
[memory](https://github.com/NousResearch/hermes-agent/blob/e624e9fde561e1add9388384012b295fde669ade/website/docs/user-guide/features/memory.md)、
[skills](https://github.com/NousResearch/hermes-agent/blob/e624e9fde561e1add9388384012b295fde669ade/website/docs/user-guide/features/skills.md)。

一句話事實：Hermes 的能力廣度、自主工作、記憶／技能閉環與多通道產品面
顯著更完整；XDSH 的優勢集中在 Telegram 任務體驗、DSH 結構化事件投影、
小而明確的 runner 邊界，以及目前 3090 上更強的容器限制。XDSH 尚不是
Hermes 的完整替代品，Hermes 現行部署也不能被視為最小權限基準。

### 2026-09-02 current-checkout correction

The deployment rows below intentionally retain the dated 3090 observation used
for the market comparison.  The current, not-yet-published XDSH checkout is
the aligned `0.1.1rc2` package / `0.1.1-rc.2` release line; it has not been
cut over to the running service.  Since the earlier comparison, the outer Skill
gap has been closed locally: project Skill proposals can carry bounded text
support files, and curator/archive operations now have explicit approval,
before/proposed/applied tree hashes, isolated evaluation, stale checks, and
hash-verified rollback.  Hidden, symlinked, binary, credential-bearing,
instruction-injection, malformed, duplicate-key, and non-finite state fails
closed.  The local regression gate is **572 passed, one sandbox-scoped skip**;
the final `0.1.1rc2` wheel also passed the isolated RC2 smoke on 3090: one
task, multi-turn continuation, structured tool call, cancellation, and five
additional marker turns.  A single initial marker miss was not replayed and
did not reproduce.  This updates the Skill/control-plane and release evidence
only; it is not a claim that native DSH Host-only commands, external providers,
or Hermes's full ecosystem are now present.  The detailed implementation and
release evidence are in
[`HANDOFF.md`](../../HANDOFF.md) and the [parity roadmap](../hermes-parity-roadmap.md).

### 基線後更正：Hermes-parity Waves 1–4（歷史基線）

本報告下方的 119-test、三工具族、無 jobs/subagent、不能建立 Skill 等數字是
比較當時的固定基線，不能再當作現行 XDSH 事實。現行 XDSH 已啟用官方 typed
Bash、filesystem search、jobs、foreground depth-one subagent 與 native Skill
loader，並部署 runner-neutral guard。2026-08-28 的 Wave 1 進一步完成
approval-gated Skill create/patch：候選先經 before-state hash、完整 bounded
diff、五項無工具隔離 evaluation、snapshot/audit 與 Telegram approve/reject，
批准後仍可 stale-safe rollback；任何候選都不能自動套用。Wave 2 又部署
chat/session-scoped FTS、固定預算 USER/MEMORY 分層和 Skill observed-outcome
metrics。Wave 2 release baseline 為 161/161 tests，live image 為
`sha256:14dce9a0376a4f4a66ef26f743fdecaf3edeb0800fed97ea607ed171645b35e7`。
Wave 3 再加入 runner-neutral durable task/outbox ledger、busy queue 的
replace/drop/cancel、保守 crash reconciliation，以及 session branch、immutable
checkpoint/rollback。ambiguous delivery 與 side-effect turn 均不盲目重送／重跑，
短 partial 會在 restart 後保留。Wave 3 release baseline 為 180/180 tests；production image
為 `sha256:856fb0c5c72f8e985fff49adea4fc0bd91605b6e2cbce6a0643f9b186e9ca18b`，
載入 28 個 Telegram workflows（新增 `/queue`）。
Wave 4 又完成 durable jobs/Kanban、bounded background turns、`/jobs` recovery
control、`/cron` one-shot/interval/five-field scheduling、lease/heartbeat/
unknown/manual-review 語義與獨立 scheduler heartbeat。現行本地基線為 199/199
tests，production image 為
`sha256:01b40f14b44741cbe2e66b86e48506df6582c479d373fcba88cb423929d990e5`，
Telegram catalog 為 31 個 workflow。以下表格中與 jobs/Cron/background 相關的
「未實作」數字因此只保留作歷史比較證據，不可用來描述目前狀態。仍有效的差距
以 [Hermes parity roadmap](../hermes-parity-roadmap.md) 為準；目前唯一優先事項
是 Wave 5 的 authenticated Web/MCP/browser 與 native-safe media pipeline。

### Wave 5 current-state addendum（2026-08-29）

上段及其後標示為 Wave 4 的數字保留作時間點證據；以下才是本次 Wave 5
驗收後的現行狀態。XDSH 已完成 runner-neutral 的 Web fetch、一次性 browser
snapshot、authenticated MCP client、closed-schema/tool allowlist、loopback
DSH-facing gateway，以及 native-safe media ingress。官方 DSH `0.1.1-rc.2`
composition 實機協商 `2025-11-25`；首次 probe 因 gateway 僅接受舊 protocol
version 而失敗，加入明確版本集合後已通過。安全閘門包括 SSRF/private-IP、
MIME/executable、ZIP/TAR/gzip archive bomb、schema、credential、timeout 與
resource-limit negative cases，全部通過。

驗收後又收緊了環境代理繼承、重複/非有限 JSON、loopback Host 端口、重複安全
請求頭與畸形媒體輸入；這些防護已隨新映像重新驗收。

本地驗收為 **229/229 tests**、strict mypy **59 files**、Ruff clean；這是 Wave 5
基線驗收，映像為 `sha256:cd417cdda5c7c13ea2a20fe22d4e00bfb9491cb0d2b30e214d16057269373794`，
非 root、read-only rootfs、drop-all capabilities、no-new-privileges、restart 0、
healthcheck healthy；Telegram menu 為 **35/35**。外部 provider credential 與
allowlist 在生產仍為空，因此 boundary 已部署不等於已宣稱真實 Web research 或
瀏覽器 provider 能力；預設仍 fail-closed。

這個 addendum 不改寫 Wave 4 的歷史分數。若要作當前能力／控制面比較，保守的
Wave 5 暫定分數是：核心任務與工具 **8.0/10**（Hermes 9.0）、Telegram UX
**9.0/10**（9.0）、會話/context **8.7/10**（9.0）、長任務 **9.0/10**（8.5）、
Memory/Skill **7.5/10**（9.5）、自動化/整合 **7.8/10**（9.5）、安全隔離
**9.2/10**（4.5）、運維/驗證 **9.3/10**（7.0）。這些仍是 capability maturity
而非答案智力、共同 corpus 勝率、SLA 或成本；待一個獨立核准 provider 啟用後
才可重新測量 Web/MCP/browser 的 live 分項。

### Provider 對齊與直接執行規則（2026-08-29 follow-up）

對 Hermes 的 provider 配置只採用非敏感契約：`volc-coding` 對應
Volcengine ARK，`local-llama` 對應 3090 本地模型。XDSH 以
`XDSH_MODEL_PROVIDER_ALIASES` 做 bounded、live-catalog intersection，
不新增路由、不攜帶 endpoint 或 credential；所有請求仍走既有 loopback
LiteLLM Anthropic Messages chain。新增的 `🔥 火山引擎 ARK` 與
`🖥️ 3090 本地 LLM` 標籤只改善 selector 可讀性，不能把未出現在
`/model/info` 的 Hermes 模型宣稱為可用。

同一 follow-up 將直接執行規則固定在 core system-prompt boundary：先短暫
確認目標/約束/驗收條件並作精簡計畫，再採最短安全路徑；批次化獨立操作，避免
猜測性探索、無關工作和重複失敗重試，受阻時保留部分結果。它不會覆蓋任何
authorization、container、network 或 run-guard 規則。本地驗收更新為
**245/245 tests**、Ruff clean、strict mypy clean。3090 主機重啟後已完成 live
驗收：候選／生產 image `sha256:c7a774ee02f5d8fcfb988961edb433b88da44ef0d315781f6ea31530ea548434`，
`dsh --version` `0.1.1-rc.2`，2 providers / 6 model IDs，健康探測 5/1/0，
四案例 DSH smoke 4/4 通過；Telegram 35/35 command readback 與 heartbeat
healthy。舊生產容器保留作停止回滾點，完整數值與遠端寫入範圍見
[HANDOFF 驗證記錄](../../HANDOFF.md#3090)。

## 查核方法與證據等級

- XDSH Wave 5 查核日期：2026-08-29；Hermes metadata snapshot：2026-08-28。
- **A（實機）**：經既有 Cloudflare → 4090 → 3090 SSH 路徑，只讀取得
  Docker 選定欄位、套件版本、非敏感配置布林／數值、狀態目錄檔案數及一次
  `docker stats`。未讀 token、API key、訊息／session 內容、日誌或既有進程
  命令列；Wave 5 基線查核未修改或重啟服務。其後的 provider follow-up
  只在 `~/.xdsh` 寫入 wheel、build context、alias declaration 與 XDSH
  container/image；沒有改動或重啟 LiteLLM、mihomo、Hermes 或 legacy service。
- **B（固定原始碼／測試）**：XDSH 本倉庫、DSH `dsh-v0.1.1-rc.2` 官方
  immutable commit、Hermes 官方 tag/commit。
- **C（官方文件）**：能力契約可信，但是否已在 3090 配置啟用仍未知。
- 直接 Tailscale 資料路徑在本次查核不可用；只讀 fallback 路徑可用。這只影響
  查核傳輸，不構成兩套 agent 的能力結論。

## 可直接量化的現況

| 指標 | 3090 XDSH + DSH | 3090 Hermes | 證據／限制 |
|---|---:|---:|---|
| 部署版本 | XDSH `0.1.0a0`; DSH runtime `0.1.1-rc.2`; Python SDK `0.1.1rc1` | Hermes `0.20.4`; image tag `v2026.8.18` | A/B；[XDSH 驗證](../../HANDOFF.md#3090) |
| 距 Hermes 當前穩定版 | 不適用 | 落後 `0.20.6` 兩個 patch／9 個日曆日 | A/C；版本差距不直接等於風險 |
| Telegram slash workflow | **35/35 可執行**；其中 **6** 個明示為 XDSH compatibility | 3090 menu 未讀 token、未 live 驗證；0.20.6 官方預設 menu 最多 60、Telegram 上限 100 | A/B/C；不能拿官方上限冒充現網數量 |
| 實機 slash registry | **35** 個 Telegram workflows | 0.20.4 映像共 **97** 個 command definitions，其中 **62** 個非 CLI-only、可進 Gateway；實際 menu 仍受權限和動態 Skill 過濾 | A；以無網路、read-only、`--rm` 映像探針取得 |
| Runner 事件 vocabulary | **11** 種：text/reasoning/retry/tool start/result/todo/usage/artifact/guard/finish/error | 官方 callback 面含 tool/thinking/reasoning/step/stream/status；沒有單一同構計數 | B/C；[XDSH events](../../src/xdsh/core/events.py) |
| 推理強度 | **7** 級：off/minimal/low/medium/high/xhigh/max | 官方有 reasoning level/show/hide；0.20.4 實機是否等同最新命令未驗 | B/C；[runner contract](../../src/xdsh/core/runner.py) |
| 命名會話 | 每 Telegram chat 預設 **20**，硬上限可配 1–100 | 官方 Gateway sessions 持久化且可 resume/search；未宣稱固定 20 上限 | B/C；[session registry](../../src/xdsh/telegram/sessions.py) |
| 當前 agent 工具組裝 | **3 個 coding 核心工具族**（persistent Bash、str-replace editor、Todo）加官方 filesystem search/jobs、foreground subagent、native Skills；Wave 5 另加受限 Web/MCP/browser projection 與 native-safe media ingress；DSH 內部 background delegation 關閉 | 0.20.6 官方 registry 約 **86** tools；實際可用量受 toolset、平台、憑據、插件 gating | B/C；[Cordis composition](../../src/xdsh/runners/anthropic_litellm.cordis.yml)，[Hermes tools](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/reference/tools-reference.md) |
| 實機 provider 目錄 | LiteLLM live metadata：**2 providers / 6 model IDs** | config 有 **3 provider sections**；未讀模型或憑據 | A；只代表配置目錄，不代表同時健康 |
| Context window | XDSH 預設 **262,144** tokens；模型輸出預設 32,768 | 實機 config `262,144` context、`131,072` max tokens | A/B；route 仍可施加更小限制 |
| 自動 learning cadence | 預設每 **10** 個成功 turn 產生至多 1 個 memory proposal | 官方 memory review 10 user turns、skill review 15 tool iterations；實機 0.20.4 開關未從配置中證明 | B/C |
| Memory 容量 | 最多 **200** entries，每筆 1,000 字；注入至多 20 筆／4,000 字；全部先 pending approval | 內建 `MEMORY.md` 2,200 字 + `USER.md` 1,375 字；預設可直接寫，開啟 write approval 後才 pending | B/C；兩者容量定義不同，不宜直接相加 |
| Skill 注入／演化 | 每 turn 最多選 **2** 個、每個最多 16,000 字；project Skill 可讀取／開關；reviewer 可產生 pending create/patch candidate，但永不自動套用 | 可 progressive disclosure、create/patch/support files；另有 reviewer 與 curator | B/C |
| 實機 Skill inventory | production workspaces 找到 **1** 個 project `SKILL.md` | Hermes data root 找到 **139** 個 `SKILL.md` | A；只計檔案，不代表品質或每回合載入量 |
| Fallback | terminal failure 最多 **1-hop**；cancel 絕不 retry | 官方支援 provider fallback chain；實機 chain 內容未讀 | B/C；[XDSH fallback](../../src/xdsh/core/fallback.py) |
| Multi-agent | foreground depth-one DSH subagent + 外層最多 **3** 個並行 durable background jobs；DSH 內部 background delegation 明確關閉 | 官方 `delegate_task` 預設最多 **3** 個並行子 agent；另有持久 Kanban | B/C；XDSH 尚缺子代理專用 steer/transcript UI |
| Cron／background jobs | `/background`、`/jobs`、`/cron` 已部署；依賴、lease、heartbeat、unknown/manual-review、coalescing、durable outbox 均 live/isolated verified | 官方 Gateway 每 **60 s** 調度 Cron，另有 `/background`；實機有 populated cron/Kanban state，但未執行對等 live case | A/B/C；XDSH 背景 smoke 已跑真實 DSH，Telegram calls=0 |
| XDSH tests | **229/229** unit/integration passed；one/multi/tool/cancel、durable jobs/Cron、restart/lease/manual-review、background path + guard、external security boundary 與 official MCP adapter passed | 未在本輪執行 Hermes test suite或 live agent task | A/B；不能用「未測」推導 Hermes 失敗 |

## Agent 核心與工具能力

### XDSH + DSH 已證明

- `DshRunner` 只宣告四個 rc.2 native capabilities：prompt、structured
  events、process-local multi-turn、shutdown；prompt cancel、session resume 與
  6 個 Host commands 都明示 unsupported。來源：
  [DshRunner capabilities](../../src/xdsh/runners/dsh.py)、
  [DSH rc.2 控制面查核](dsh-rc2-control-surface.md)。**證據 B，高**。
- rc.2 SDK wire 只有 `initialize`、`session/prompt`、`shutdown` 三個 request
  與四種 notification。XDSH 不讀 stdout 猜事件，而是投影成 11 種穩定
  product events。**證據 B，高**。
- 目前 Cordis 組裝 coding 核心與官方能力：workspace-write sandbox、persistent
  Bash、filesystem search、str-replace editor、Todo、jobs、depth-one foreground
  subagent、native Skill loader、JSONL session、checkpoint policy、token meter；
  DSH 內部 subagent background mode 明確關閉，外層 `/background` 由 XDSH durable
  board 管理。**證據 B，高**。
- Wave 5 live acceptance 的 one task / multi-turn / tool call / cancel 分別約為
  2.134 s / 3.180 s / 4.157 s / 5.766 s；官方 MCP adapter smoke 亦通過；durable `/background` smoke 完成
  1 個 job、attempt=1、result acknowledged、Telegram calls=0。這些是隔離 smoke
  延遲，不是吞吐 benchmark；較早 Wave 1–3 數字保留作歷史基線。
  來源：[HANDOFF 驗證記錄](../../HANDOFF.md#3090)。**證據 A，高**。

### Hermes 官方能力上限

- 0.20.6 的 CLI、Gateway、ACP、batch、API Server、Python Library 共用同一
  `AIAgent` 核心，支援 Chat Completions、Codex Responses、Anthropic
  Messages 三種 API mode。來源：
  [architecture](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/developer-guide/architecture.md)。
  **證據 C，高**。
- 官方工具 reference 稱 registry 約 86 tools，覆蓋 browser、Web、terminal、
  file、memory、skills、Todo、Cron、delegation、vision/media、desktop、Kanban、
  MCP、plugin 等。數字是 registry 總量，不是每個 Telegram turn 的 default
  tool count；另一頁仍寫 70+，有文件更新時差。來源：
  [tools reference](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/reference/tools-reference.md)、
  [toolsets](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/reference/toolsets-reference.md)。
  **證據 C，中高**。
- 主 agent 官方預設上限 500 turns、子 agent 50；非互動 tools 可 thread-pool
  並行，結果按原始順序回填。3090 的 0.20.4 config 另把 `agent.max_turns`
  設為 **90**。來源：
  [agent loop](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/developer-guide/agent-loop.md)；
  實機為只讀配置選定值。**證據 A/C，高**。

因此，可量化的核心廣度基線仍是「XDSH 以 3 個 coding 核心工具族為主，另加
官方 jobs/subagent/Skill composition」對「Hermes 0.20.6 registry 約 86 tools」，
但不能據此推導 28.7 倍的任務成功率。後者
有大量條件式工具，前者可透過 Bash 間接完成更多操作，兩者的計數單位也不
完全同構。

## Telegram、會話與長任務體驗

### XDSH + DSH

- 35 個 menu command 全有 workflow；6 個 DSH Web Host-only 名稱以
  `↔️ XDSH 相容` 明示，沒有把 slash text 假送進模型。DSH 在碰撞名稱
  `model`、`compact`、`export` 中優先。來源：
  [command catalog](../../src/xdsh/telegram/commands.py)。**證據 A/B，高**。
- 每個 named session 各自持久 model、fallback、7 級 reasoning、thinking
  visibility 與 workspace；同 process 保留 DSH native context，重啟後用
  至多 16,000 字、redacted、明示 provenance 的 compatibility history。
  這不是 native resume。來源：
  [sessions](../../src/xdsh/telegram/sessions.py)、
  [product control](../../src/xdsh/core/product_control.py)、
  [DshRunner](../../src/xdsh/runners/dsh.py)。**證據 A/B，高**。
- 進度是單一可編輯卡片：4 秒 event throttle、20 秒 quiet heartbeat、14 格
  Todo bar、最多 3 個 recent output excerpt、8 類工具顯示、工具 `×N` 聚合、
  64k 長上下文警告、usage/artifact/retry、cancel partial answer；final 用
  Rich Markdown，單塊上限 30,000 chars。來源：
  [Telegram config](../../src/xdsh/telegram/config.py)、
  [renderer](../../src/xdsh/telegram/render.py)。**證據 A/B，高**。

### Hermes

- 0.20.6 官方 Gateway 支援 25+ messaging adapters；Telegram 支援文字、語音、
  圖片、檔案、群組/thread、typing、工具進度、長任務 heartbeat。中央 registry
  預設向 menu 發布最多 60 項，Telegram hard limit 100，完整清單另見
  `/commands`；installed skills 也可成為 slash command。來源：
  [messaging](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/messaging/index.md)、
  [Telegram](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/messaging/telegram.md)。
  **證據 C，高；3090 現網 menu 未驗**。
- 官方 Gateway session 與 model override 跨重啟持久化；durable delivery ledger
  提供 at-least-once 重送語義；busy input 支援 steer/queue/interrupt，`/stop`
  hard cancel。mid-send crash 可能造成有標記的重複，不是 exactly-once。
  **證據 C，高**。
- XDSH 的優勢證據在「coding 任務狀態密度與呈現約束」；Hermes 的優勢證據
  在「通道、多模態、busy-input 與 durable delivery 廣度」。本輪沒有用相同
  prompt 做雙 Bot 盲測，因此不能宣稱哪一套最終答案品質更高。

## 記憶、技能與所謂「自我提升」

### 共同邊界

兩套都沒有自動訓練或更新 LLM 權重。「自我提升」是 context engineering：
保存事實／偏好、提取可重用流程、在後續會話載入。來源：
[Hermes learning 查核](hermes-self-improvement.md)。

### XDSH 現況

- no-tools reviewer 每 10 個成功 turns 最多提出一筆 memory；候選最多 1,000
  字，ledger 最多 200 筆。secret／prompt-injection 掃描後仍必須經 `/learn`
  approve，approved memory 才以 user authority 注入；可 disable/restore。
  reviewer timeout 預設 45 s。來源：
  [learning](../../src/xdsh/core/learning.py)、
  [Telegram config](../../src/xdsh/telegram/config.py)。**證據 A/B，高**。
- project Skills 能安全 discover/show/enable/disable，相關性選前 2 個；每 15
  個成功 tool calls 可由 no-tools reviewer 產生 pending create/patch candidate，
  並經 bounded diff、隔離評估、before-state hash、Telegram approve/reject、
  stale-safe rollback；curator/archive 與 support files 仍未完整提供。**證據 B，高**。

### Hermes 官方能力

- 內建 MEMORY/USER 雙 store + SQLite FTS5 session search；Skills 使用
  progressive disclosure，agent 可 create/patch/write support files/delete。
  `write_approval` 的官方預設是 **false**，亦即預設直接生效；可改成 pending
  approval。來源：[memory](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/features/memory.md)、
  [skills](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/features/skills.md)。
  **證據 C，高**。
- Curator 預設 7 天且 idle 2 小時後運行；30 天未用標 stale、90 天歸檔，
  永不自動永久刪除；LLM consolidation 預設關閉，開啟後一次完整掃描可能
  呼叫模型 50–100 次；預設保留 5 份 snapshot。來源：
  [curator](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/features/curator.md)。
  **證據 C，高**。
- 3090 metadata-only 計數為 memories 4 files（固定名稱含 `MEMORY.md`、
  `USER.md`）、139 個 `SKILL.md`、`state.db` 存在、curator snapshot path 下
  18 個 files、pending JSON 0；Cron 與 Kanban state 亦存在。這只證明對應
  state roots 已被填充，不能推導內容品質、啟用狀態、成功率或其中多少是
  built-in/cache。**證據 A，中**。

安全取向的可量化差異是：XDSH learning 現在 **100% approval-before-use**，
並已支援 memory 與 Skill candidate 的隔離評估／批准／回滾；Hermes 可自主演化
memory + skill，curator/support-file 能力仍完整得多，而官方
預設 write approval 關閉。這是能力／風險 trade-off，不是單向優劣。

## 子代理、持久工作與排程

| 能力 | XDSH 現況 | Hermes 官方契約 | 關鍵限制 |
|---|---|---|---|
| 子代理 | foreground depth-one DSH subagent；外層最多 3 個並行 durable jobs；可 cancel/result | `delegate_task`，獨立 context，預設最多 3 並行，可 list/steer/stop/live transcript | XDSH 尚缺子代理專用 list/steer/live-transcript UI；共享 workspace 邊界明示 |
| 崩潰後工作續行 | durable job lease 過期轉 `unknown`，依賴失敗轉 `manual_review`；partial 保留，明確 retry 才新 generation | 普通 running subagent 崩潰後記 `unknown`；Kanban 才是 durable queue | 兩者都不盲目重跑可能有副作用的工作 |
| Kanban | SQLite tasks/dependencies/lease/heartbeat/attempts/partial/results/review/manual intervention，`/jobs` 可查與控制 | SQLite tasks/dependencies/comments/review/heartbeat/retry/manual intervention | XDSH richer comments/views 與長期 analytics 仍缺 |
| Cron | `/cron at|every|cron`；IANA timezone、≥60s、coalescing、audit、durable outbox；獨立 scheduler loop | Gateway 每 60 s scheduler；one-shot/interval/cron；fresh session；delivery ledger | XDSH operational watchdog/reconciler 仍未完成 |
| Background | `/background` 另啟隔離 durable DSH job，主聊天繼續響應；polling outage 仍調度 | `/background` 另啟 async agent，主聊天繼續響應 | in-place steer/clarify 仍受 rc.2 seam 限制 |

來源：[delegation](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/features/delegation.md)、
[Kanban](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/features/kanban.md)、
[Cron](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/features/cron.md)。
**證據 C，高；3090 啟用程度除 state metadata 外未知**。

## 3090 實際部署安全與運維

以下均是同一次只讀 snapshot；資源 snapshot 不是嚴格 benchmark，也沒有
證明兩邊當時處於完全相同的 idle 狀態。Hermes agent 容器內另有 s6 與其他
常駐子程序，因此只能反映「我們現在部署」的某一時點總體成本。

| 實機指標 | XDSH | Hermes agent + dashboard |
|---|---:|---:|
| running containers | 1 | 2 |
| container user | UID/GID 1002:1002 | root / root |
| root filesystem | read-only | writable |
| capabilities | `cap-drop ALL` | Docker default；無顯式 drop |
| no-new-privileges | true | 未設定 |
| AppArmor | `docker-default` | 兩個皆 `docker-default` |
| resource limits | 8 GiB、8 CPU、512 PIDs | 無顯式 memory/CPU/PID limit |
| Docker healthcheck | 30 s interval、90 s freshness threshold | 兩個皆無 Docker healthcheck |
| network | host | host |
| writable host mounts | XDSH state + workspace | 整個 `hermes-data` → `/opt/data` |
| restart policy / observed restarts | unless-stopped / 0 | unless-stopped / 0 + 0 |
| image size | 266,514,123 B | 949,609,586 B（約 XDSH **3.56×**） |
| one point-in-time snapshot | 20.14 MiB、3 PIDs | 5.786 GiB + 145.6 MiB、62 + 15 PIDs（合計約 **301×** memory、**25.7×** PIDs） |

Hermes 容器另以 read-only bind 覆蓋一個本地 `model_switch.py`，所以「我們的
Hermes」並非完全沒有 operator customization。兩個 Hermes 容器共享同一個
rw data root。沒有掛 Docker socket，也沒有觀察到額外 host filesystem mount；
因此「container root」不能誤寫成「host root」。兩套都使用 host network，
都能看見 host-loopback listeners，這是共同 hardening 缺口。

Hermes 的非敏感實機 policy 選定值：`approvals.mode=manual`、
`cron_mode=deny`、destructive slash confirmation 開啟、terminal backend=`local`、
private URL 禁止；lazy installs 開啟、Tirith 關閉、`verify_on_stop=false`、
`agent.max_turns=90`。這表示其使用者核准 UX 有開，但不能抵消 whole-process
容器的 root/writable/default-capability 邊界。

官方 0.20.6 Docker 文件本身主張 `/opt/hermes` read-only、`/opt/data` writable、
非 root UID 10000；3090 的 0.20.4 實際容器與這個較新官方基線不一致。
來源：[official Docker guide](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/docker.md)。
Hermes 官方也明說真正可依賴的惡意 LLM 邊界是 OS isolation；approval、scanner、
redaction、tool allowlist 都只是 heuristic。來源：
[SECURITY.md](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/SECURITY.md)、
[security guide](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/security.md)。

## 可靠性、可觀測性與已知缺口

### XDSH

- 229 unit/integration tests；strict mypy 59 source files；Ruff；wheel/image clean
  import；live Bot API 35-command readback；官方四案例、durable-jobs preflight、
  真實 `/background` smoke、官方 MCP adapter smoke 與五項 external-security
  preflight。**證據 A/B，高**。
- 明確缺口：生產尚無獨立 authenticated Web/MCP/browser provider、完整多模態理解、normal CLI、
  service watchdog/reconciler；native DSH resume、protocol cancel、6 Host
  commands 仍不存在。外層 durable jobs/Cron/background、Todo、artifact、
  foreground depth-one subagent、Skill loader 已部署。來源：
  [HANDOFF unresolved issues](../../HANDOFF.md#unresolved-issues)。

  **狀態更新（2026-08-29 CLI slice）：** `xdsh`/`xdsh-cli` 已補上 normal
  interactive and one-shot CLI；上述缺口清單中的 CLI 項目不再適用，provider
  activation、service watchdog/reconciler 與 native DSH 協議缺口仍保留。
- 一次真實任務曾跑 203 steps、約 2.5 小時；現已部署 runner-neutral
  step/tool/repeated-call/retry/token/stall/runtime guard。真實 DSH probe 在首個
  tool event 後按臨時上限輸出 `guard → finish(guarded)`；部分答案與進度保留由
  Linux image preflight 驗證。**證據 A/B，高**。

### Hermes

- 官方 callback、local rotating logs 與 Dashboard 能觀察 sessions、tools、
  tokens、cache、cost、Cron、system resources；官方稱產品本身不收集 usage
  telemetry/analytics，但 provider 仍會收到推理內容。來源：
  [agent loop](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/developer-guide/agent-loop.md)、
  [dashboard](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/user-guide/features/web-dashboard.md)、
  [FAQ](https://github.com/NousResearch/hermes-agent/blob/v2026.8.27/website/docs/reference/faq.md)。
  **證據 C，高**。
- 實機兩個容器在 snapshot 時皆 running、restart count 0，但沒有 Docker
  healthcheck；「Up 21 hours」只證明 process 存活，不證明 Telegram、provider
  或 task loop healthy。**證據 A，高**。
- 本輪刻意沒有送 Hermes live task、沒有讀 logs/user sessions，也沒有用其
  Telegram token，所以無法公平給 Hermes live success rate、latency、menu
  數或 Markdown 品質分數。

## 適合最終量化評分的維度

最終比較至少要分開下列維度，避免用一個總分掩蓋產品定位：

| 評分維度 | XDSH 可得實證 | Hermes 可得實證 | 尚缺的公平測試 |
|---|---|---|---|
| Coding 任務核心 | 3 core tool families plus jobs/subagent/Skill composition、受限 Web/MCP/browser projection、4 Wave 5 live cases、11 event kinds | 約 86 registry tools、統一 AIAgent 官方契約 | 同模型、同 workspace、同 10-task corpus |
| Telegram UX | 35/35 live menu、結構化單卡進度、Rich Markdown、durable queue/background/jobs/Cron | 25+ adapters／完整 Telegram 官方契約 | 兩個真 Bot 的盲測與操作步數 |
| 自主能力 | bounded memory + selected/evolving Skills；foreground depth-one subagent；durable jobs/background/Cron | memory+skill+curator+delegate+Kanban+Cron | 同一週長期任務成功率／人工介入數 |
| 安全隔離 | 3090 hardened container 已實機核對 | 官方 trust model強，但現行容器較鬆 | 相同 attack corpus 與 filesystem/network assertions |
| 可運維性 | healthcheck、small image、229 tests、59-file strict mypy、live smokes、independent scheduler heartbeat | Dashboard/logs/durable delivery；現網無 healthcheck | 7-day availability、recovery time、duplicate/lost delivery |
| 成本效率 | usage events；單次 20.14 MiB snapshot | cost/cache dashboard；單次 deployment snapshot 約 5.93 GiB | 相同 workload 的 token、latency、GPU/CPU/RAM cost |

在沒有上表最後一欄資料前，合理的量化只能是「能力／控制面成熟度評分」，
不能被表述成模型答案品質、生產 SLA 或真實任務勝率。

## 加權量化評分

### 方法

每項先以 0–10 分評估：0 = 不存在，2 = 僅規劃，4 = 窄幅實作或只有單元
證據，6 = 可運行但覆蓋有限，8 = live verified 且有明確控制面，10 = 廣泛、
成熟並有強實證。總分公式為：

```text
總分 = Σ(維度分數 × 維度權重) / 10
```

分數只針對 2026-08-29 的兩個**實際部署**；Hermes 0.20.6 的新增能力不計入
0.20.4 分數。小數只為讓公式可重算，不代表測量精度；總分差距低於 3 分視為
同一級。沒有共同 prompt/model/workspace corpus，因此不評「答案智力」、任務
成功率、延遲或 token 成本。

### Wave 4 baseline 分項基準（歷史；保留以便重算）

| 維度 | XDSH + DSH | Hermes 0.20.4 | 判定摘要 |
|---|---:|---:|---|
| 核心任務與工具 | **7.5** | **9.0** | XDSH 的 coding 工具族、jobs、foreground subagent 與 structured events 已 live；Hermes 的 Web/browser/file/process/media 等廣度仍明顯更高 |
| Telegram 與互動 UX | **9.0** | **9.0** | XDSH 的 Todo、`×N` 聚合、Rich Markdown、model/session UI、durable queue/background/jobs/Cron 已 live；Hermes 仍有 clarify、thread、多通道與更大命令面 |
| 會話／模型／context | **8.7** | **9.0** | XDSH named session、FTS、branch/checkpoint/rollback、fallback、reasoning、cold hydration 完整；native resume 與更廣 provider routing 仍缺 |
| 長任務控制 | **9.0** | **8.5** | XDSH 有 structured flail/retry/stall/token/time guard、partial preservation、durable jobs、leases、manual-review、Cron 與 outbox；in-place steer/clarify 仍缺 |
| Memory／Skill／學習 | **7.5** | **9.5** | XDSH 已有 approval-first USER/MEMORY、FTS5、Skill create/patch diff/hash/rollback 與 outcome metrics；Hermes 仍多 curator/support-file 能力 |
| 自動化／子代理／整合 | **6.5** | **9.5** | XDSH 已有 bounded background、最多 3 個並行、Cron、Kanban ledger 與 foreground subagent；Web/MCP/browser、完整多模態與多通道整合仍缺 |
| 現網安全隔離 | **9.0** | **4.5** | XDSH 非 root、RO、drop-all、NNP、resource caps、healthcheck；Hermes 現網為 root/RW/default caps/no limits/local terminal，兩者皆 host network |
| 運維與驗證成熟度 | **9.0** | **7.0** | XDSH 有 healthcheck、199 tests、live guard/jobs/Cron/smoke、獨立 scheduler heartbeat 與 rollback；service reconciler、長期趨勢與共同 live corpus仍缺 |

### Wave 5 current conservative score

Wave 5 將外部 boundary、MCP adapter、media ingress 與新的驗收證據納入；因生產
尚未配置獨立 provider，Web/MCP/browser 的 live research 能力仍不計滿分。

| 維度 | XDSH + DSH | Hermes 0.20.4 | 判定摘要 |
|---|---:|---:|---|
| 核心任務與工具 | **8.0** | **9.0** | coding、jobs、foreground subagent、Skill 與受限外部 projection 已 live；Hermes 工具廣度仍較大 |
| Telegram 與互動 UX | **9.0** | **9.0** | 35/35 menu、Todo/工具聚合/Rich Markdown/queue/background/jobs/Cron 已驗證；Hermes 仍有 clarify/thread/多通道 |
| 會話／模型／context | **8.7** | **9.0** | named session、FTS、branch/checkpoint/rollback、fallback、reasoning 完整；native resume 仍缺 |
| 長任務控制 | **9.0** | **8.5** | guard、partial、durable jobs/lease/manual-review/Cron/outbox 已驗證；in-place steer/clarify 仍缺 |
| Memory／Skill／學習 | **7.5** | **9.5** | approval-first memory、FTS、Skill diff/hash/rollback/outcome metrics；curator/support files 仍弱 |
| 自動化／子代理／整合 | **7.8** | **9.5** | bounded background/3-agent/Cron/Kanban 加 authenticated boundary；provider activation、完整多模態/多通道未完成 |
| 現網安全隔離 | **9.2** | **4.5** | XDSH hardened container 與 external negative corpus；兩者仍使用 host network |
| 運維與驗證成熟度 | **9.3** | **7.0** | 229 tests、59-file mypy、五項 preflight、official MCP/DSH smokes、health/restart 0；長期 soak/reconciler 仍缺 |

### 三種使用場景

| 場景 | 權重重點 | XDSH + DSH | Hermes | 結論 |
|---|---|---:|---:|---|
| 均衡型通用 agent | 工具 18%、Telegram 14%、會話 12%、長任務 12%、學習 16%、自動化 12%、安全 10%、運維 6% | **84.4** | **85.1** | Hermes 領先 **0.7** 分；主要剩餘差距是 provider activation、memory/curator 與多通道 |
| 共享 3090 的 Telegram coding | 核心 20%、Telegram 20%、會話 12%、長任務 15%、學習 6%、自動化 2%、安全 20%、運維 5% | **87.1** | **79.7** | XDSH 領先 **7.4** 分；安全、耐久任務與資訊密度是主要貢獻 |
| 自我提升與自主自動化 | 核心 12%、Telegram 5%、會話 8%、長任務 8%、學習 28%、自動化 27%、安全 7%、運維 5% | **81.4** | **88.2** | Hermes 領先 **6.8** 分；curator、provider integrations 與完整 delegation 是差距 |

## 優劣與決策

### XDSH + DSH 的相對優勢

- 目前 3090 實際部署的 blast radius 最小，適合含不可信 prompt、程式碼和
  shell 工具的工作；host network 仍是待收窄缺口。
- Telegram coding 資訊密度高：同類工具聚合、Todo 真實收斂、模型重試／長
  context 可見、取消保留 partial answer，且不發固定開始／完成噪音。
- runner-neutral 邊界和 11 種穩定事件把 DSH preview 差異隔離在 adapter；
  六個 Host-only 命令沒有用 prompt 文字冒充 native API。
- learning 預設 approval-before-use、no-tools、user-authority、secret/injection
  fail-closed，錯誤記憶不會靜默成為持久政策；Skill 演化同樣具備
  before-state hash、bounded diff、隔離評估與可驗證 rollback。

### XDSH + DSH 的相對弱點

- DSH rc.2 SDK 控制面太窄：無 protocol cancel、native cold resume、Host
  commands；Python SDK rc.1 → Node runtime rc.2 仍是 preview compatibility seam。
- agent composition 已有 coding 工具、foreground depth-one subagent、native
  Skills，以及外層 durable background/jobs/Cron；Web/MCP/browser 的安全 boundary
  已落地，但生產 provider 尚未啟用；完整多模態理解仍未落地。normal CLI
  已由 2026-08-29 的 runner-neutral slice 補上。
- 自我提升已不只 memory proposal：具備 Skill create/patch/diff、session search、
  before-state snapshots、隔離評估、approval 與成效評估；curator/archive 和
  support files 仍較弱。
- 長任務 guard 與 durable lease/partial/manual-review 已補齊，但 rc.2 仍沒有
  protocol cancel、native resume 或 dedicated subagent transcript/steer API；
  這些需等官方結構化 seam，不能用 prompt 文字模擬。

### Hermes 的相對優勢

- 它已是完整 autonomous-agent platform，而非只是一個 coding harness：實機
  0.20.4 有 97 個 command definitions、62 個 Gateway-eligible 基礎命令、
  139 個 Skill，並有 memory/search/reviewer/curator、delegation、Cron/Kanban、
  Web/browser/MCP、voice/media、dashboard 與多通道 Gateway。
- session、busy input、background agent、delivery ledger、provider routing 和
  max-turn controls 比 XDSH 現階段完整，適合長期研究、信息整理與自主流程。
- learning loop 已能把 factual memory 與 procedural Skill 分層，支援 patch、
  progressive disclosure、snapshot 與回滾，是真正可累積的 context engineering。

### Hermes 的相對弱點

- **現網部署**不是最小權限：兩個容器 root、rootfs writable、host network、
  無顯式 cap drop／NNP／CPU／memory／PID 限制，terminal backend 還是 `local`。
  它沒有 Docker socket，所以這不等於 host root，但 blast radius 明顯大於 XDSH。
- 官方 memory/Skill write approval 預設關閉；實機 config 沒有觀察到 override。
  這是基於官方預設的推論，不是對既有記憶內容的審計。
- 139 Skills、62 個 Gateway 基礎命令與廣泛整合增加 prompt 選擇、供應鏈、權限、
  token、運維和故障面；功能多不等於每項都已在這台 3090 live 驗證。
- 實機兩個容器沒有 Docker healthcheck；`running` 和 restart 0 只證明 process
  存活，不能證明 Telegram、provider、Cron 和 agent loop 都健康。

## 建議架構分工

1. **XDSH 作高權限 coding／檔案任務入口**：保留目前 hardened container、
   structured progress、session/model/fallback 與 approval-first learning。
2. **Hermes 作自主研究／排程／知識累積層**：先完成 non-root、RO rootfs、
   cap-drop、NNP、resource limits、healthcheck、narrow network，並把 terminal
   改為官方 Docker/SSH backend，再擴大其權限。
3. **不要合併 runtime 或共享可寫 state**：兩者只透過人類核准、redacted 的
   memory/Skill artifact 交換成果；不共享 token、session DB 或 workspace。
4. **XDSH 下一個唯一優先事項是啟用一個獨立核准的 authenticated Web/MCP provider**；
   Wave 5 的 boundary、durable jobs、guard、outbox、audit 與 negative corpus 已
   驗證，接下來只需由 operator 提供 XDSH-owned credential ref/allowlist，先跑
   provider health probe，再一次啟用一項能力。不得複製同機其他服務 secret，也不
   得繞過 loopback gateway；native-safe media 仍只表示安全 ingress，不表示內容理解。

最終判斷：若目標是「現在就擁有最完整的自主代理」，選 Hermes；若目標是
「在共享 3090 上透過 Telegram 安全地執行高價值 coding 任務」，選 XDSH。
目前最合理的系統形態不是二選一，而是明確分工、狀態隔離、逐項吸收能力。
