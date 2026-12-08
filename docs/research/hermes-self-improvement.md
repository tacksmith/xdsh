# Hermes Agent「自我提升」機制與 XDSH 最小安全閉環

## 結論

Hermes 的「自我提升」不是自動訓練或更新 LLM 權重，而是持久化的
context-engineering 閉環：從成功對話中提取「事實／偏好」與「可重用流程」，
分別寫入 memory 與 skill，後續會話再注入提示或按需載入；另有 curator
定期整理自動產生的 skills。官方稱之為 closed learning loop，實作由記憶檔、
`SKILL.md`、受限背景 reviewer、pending approval store 與 curator 構成。
來源：[官方產品說明](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/index.mdx)、
[背景 reviewer 原始碼](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/agent/background_review.py)。

對 XDSH，建議的首個可運行切片是：

> 成功回合後自動產生候選，但絕不自動套用；候選經 Telegram 顯示、diff
> 與使用者核准後，才原子寫入 XDSH 自己的 memory/skills，並在下一個新
> DSH session 載入。

Reviewer 可位於 runner-neutral 產品層，直接走現有 loopback
LiteLLM/Anthropic Messages 且不提供 tools；不需要、也不應為
DSH 0.1.1-rc.2 開發自訂 plugin。

## 查核範圍

- 查核日期：2026-08-28。
- 官方原始碼快照：
  [`99c3cad8570732202907cf71f971fea9ec57df26`](https://github.com/NousResearch/hermes-agent/commit/99c3cad8570732202907cf71f971fea9ec57df26)。
- 只使用 NousResearch 官方 GitHub 原始碼與文件；沒有讀取或操作任何
  本機／遠端 Hermes 運行狀態。
- 下文「XDSH 建議」是基於官方實作的明確推論，不是 Hermes 官方規範。

## 1. Hermes 實際有哪些學習機制

### 1.1 內建持久記憶

Hermes 的內建記憶是兩個受字元預算限制的 Markdown store：

| Store | 內容 | 預設限制 | 載入時機 |
|---|---|---:|---|
| `MEMORY.md` | 環境事實、專案慣例、工具陷阱、已學到的經驗 | 2,200 字元 | 會話啟動時凍結注入 system prompt |
| `USER.md` | 使用者偏好、溝通方式、背景與期望 | 1,375 字元 | 同上 |

兩者位於 `<HERMES_HOME>/memories/`，條目以 `§` 分隔。`memory` tool
支援 `add`、`replace`、`remove`。容量不足時不自動壓縮，而是拒絕寫入，
要求 agent 在同一回合合併或移除舊條目後重試。寫入立即落盤，但當前會話
仍使用啟動時快照。來源：[官方記憶文件](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/user-guide/features/memory.md)、
[memory tool 原始碼](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/tools/memory_tool.py)。

記憶寫入前會掃描 prompt injection、credential exfiltration 與不可見
Unicode；載入時也會再掃描。檔案更新使用鎖與 temp-file + `os.replace`。
它拒絕精確重複條目，但不是語意去重。

### 1.2 Session search

CLI 與 messaging sessions 進入 `state.db`，以 SQLite FTS5 搜尋實際過往
訊息。它不常駐 prompt，而是需要時透過 `session_search` 取回，因此容量
較大但不在每回合支付 token 成本。來源：[memory 與 session search 對比](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/user-guide/features/memory.md)。

### 1.3 Skills：程序性記憶

Skill 是 YAML frontmatter + Markdown 的 `SKILL.md`，可附帶
`references/`、`templates/`、`scripts/`、`assets/`。Hermes 先只把
name/description/category 索引放入 prompt，選中後再以 `skill_view`
載入全文或單一支援檔，屬於 progressive disclosure。
[官方 Skills 系統](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/user-guide/features/skills.md)。

`skill_manage` 可 `create`、`patch`/`edit`、`write_file`/`remove_file`
及 `delete`。Agent 在完成值得重複的多步流程、繞過錯誤找到成功路徑、
或被使用者糾正後，可建立或修補 skill。`/learn` 則由使用者明確觸發，
從目錄、網頁、本輪對話或參考材料整理成 skill；最終仍經
`skill_manage` 寫入。來源：[agent-managed skills 與 `/learn`](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/user-guide/features/skills.md)。

### 1.4 受限背景 reviewer

目前官方配置預設每 10 個 user turns 觸發 memory review，每 15 個
tool-calling iterations 觸發 skill review。只有回合有 final response、
未被中斷且未被排除時，才會在回覆交付後啟動 daemon reviewer。
自動 reviewer 可用 `auxiliary.background_review.enabled: false` 關閉；
手動 `/refine [focus]` 仍可用。
來源：[預設 cadence](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/cli-config.yaml.example)、
[成功回合觸發條件](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/agent/turn_finalizer.py)、
[`/refine` 與 off-switch](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/run_agent.py)。

Reviewer 是獨立 agent fork：

- 同模型時重放完整對話以利用 prompt cache；改用其他便宜模型時傳最近
  訊息加舊內容 digest。
- 執行階段只允許 memory/skill 工具；terminal、web、delegate 等在
  runtime whitelist 被拒，dangerous-command approval 一律 auto-deny。
- Fork 不寫主會話 DB 或 session JSON，並關閉自身 nudge，防止遞迴審查。
- 單次最多 16 iterations，aggregate input 預設上限 600,000 tokens。
- 新前景回合到達時會嘗試取消 reviewer，最多等 2 秒便繼續前景工作。

來源：[reviewer 隔離、白名單、預算與取消](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/agent/background_review.py)。

一個重要實作細節：觸發類型與可寫 store 並未完全解耦。當內建 memory
開啟時，reviewer 白名單同時包含 memory 與 skills 工具。因此 XDSH
不應把「觸發何種審查」等同於「允許修改何種資料」。這是根據官方
runtime whitelist 原始碼作出的推論。

### 1.5 Curator

Curator 是較長週期的 skill 維護路徑。預設啟用，在距上次執行 7 天且
agent 空閒至少 2 小時時開始：

1. 無 LLM 的確定性轉換：30 天未使用變 `stale`，90 天未使用移入
   `.archive/`。
2. LLM 合併／修補：預設關閉，需 `curator.consolidate: true` 明確啟用。

Curator 不自動永久刪除。每次真實執行前預設快照 skills tree，保留最近
5 份；另有 append-only JSONL ledger，記錄 actor/action/evidence 與
before/after SHA-256 manifest，支援整體或單次 rollback。但 ledger
是 telemetry，寫入失敗不會阻止 mutation，並不是授權閘門。
[官方 Curator 文件](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/user-guide/features/curator.md)。

`curator.prune_builtins` 預設為 `true`，所以未使用的 bundled skills
也可能被確定性路徑 archive；hub-installed skills 永遠排除，少數承載核心
UX 的 built-ins 亦硬編碼保護。若 XDSH 日後做 curator，首版應將
bundled/product-owned skills 全部排除，不能沿用這個預設。

自主修改既有 skill 時，只允許明確標記為 agent-created /
curator-managed 的本地資產。使用者手寫、前景回合按使用者要求建立、
hub-installed、bundled、external-dir 與 pinned skills 對背景審查
均受保護；修改前還必須在同一 review 先 `skill_view` 目標。
[所有權與 read-before-write 實作](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/tools/skill_manager_tool.py)。

### 1.6 可選外部 memory provider

Hermes 可同時使用內建 memory 與一個外部 provider。啟用後會自動注入
provider context、每回合 prefetch、回覆後 sync conversation、視 provider
在 session end 提取記憶，並鏡像內建 memory 寫入。Honcho 是其中之一，
建立 session summary、user representation、peer card 與 dialectic
reasoning；預設 `saveMessages: true`，資料在 Honcho Cloud 或使用者
自託管實例。來源：[官方 Memory Providers 文件](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/user-guide/features/memory-providers.md)。

這是選配的個人化 backend，不是基本閉環的必要條件，也不適合 XDSH
首個切片：它會額外引入服務、憑據、資料傳輸與刪除語義。

## 2. 自動行為與核准邊界

| 行為 | Hermes 預設 | 使用者控制 |
|---|---|---|
| 每 10 user turns 審查 memory | 自動開啟 | `memory.nudge_interval: 0` 或關閉 background review |
| 每 15 tool iterations 審查 skills | 自動開啟 | `skills.creation_nudge_interval: 0` |
| 手動整理經驗 | 不自動 | `/refine [focus]` 或 `/learn ...` |
| Memory 寫入 | **直接生效** | `memory.write_approval: true` 後，CLI 前景 inline 核准；gateway/background 進 pending |
| Skill 寫入 | **直接生效** | `skills.write_approval: true` 後，所有來源均先 pending |
| Curator 無 LLM 汰舊 | 自動開啟 | 可停用；只 archive，不自動 purge |
| Curator LLM consolidation | **關閉** | 需明確開啟 |
| 使用者所有 skill 納入 curator | 不自動 | `hermes curator adopt ...` 手動轉移所有權 |
| Honcho 類 provider | 未選擇時不運行 | 使用者安裝、選擇與授權後 per-turn sync 自動 |

兩個 `write_approval` 的真實預設都是 `false`，即 gate 關閉、寫入自由
流過。開啟後，pending 記錄存於
`<HERMES_HOME>/pending/{memory,skills}/<id>.json`，使用 temp file +
`os.replace` 落盤並跨重啟保留。
[write approval 原始碼](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/tools/write_approval.py)。

```json
{
  "id": "8-char-id",
  "subsystem": "memory | skills",
  "action": "add | replace | remove | create | patch | ...",
  "summary": "one-line review gist",
  "origin": "foreground | background_review",
  "created_at": 0.0,
  "payload": {}
}
```

Memory 用 `/memory pending|approve|reject|approval`；skills 用
`/skills pending|diff|approve|reject|approval`。Skill 的 chat 通知只顯示
gist/metadata，完整 diff 另行查看。
[memory approval UX](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/user-guide/features/memory.md)、
[skill approval UX](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/website/docs/user-guide/features/skills.md)。

## 3. 安全邊界與限制

Hermes 已實作的低 blast-radius 邊界：

1. **Reviewer 能力**：背景 fork 只允許 memory/skill tools；新前景回合
   可取消它。
2. **持久狀態**：memory 有容量、內容掃描、鎖與原子替換；skill 有名稱、
   frontmatter、大小、相對路徑 allowlist、traversal、symlink 與
   delete-root 防護。
3. **所有權**：背景 actor 只能修改 curator-managed 資產，且必須
   read-before-write。
4. **復原**：curator 只自動 archive；真實 curation 前建 snapshot，
   另有 mutation ledger 與 before-state blobs。
5. **隔離**：官方明確警告不要讓兩個 agent processes 共用同一個可寫
   Hermes home，否則自動寫入會混合來源。

不能誤讀為強安全保證的部分：

- `memory.write_approval`、`skills.write_approval` 預設均關閉。
- Agent-created skill scanner `skills.guard_agent_created` 預設關閉。
  XDSH 的 no-tools reviewer 沒有「反正 agent 可從 terminal 寫入」這個
  前提，因此應預設掃描。
  [官方 guard 實作](https://github.com/NousResearch/hermes-agent/blob/99c3cad8570732202907cf71f971fea9ec57df26/tools/skill_manager_tool.py)。
- Background review 讀取 config 失敗時對 `enabled` 是 fail-open；XDSH
  這類會產生成本與持久候選的機制應 fail-closed。
- Curator ledger 失敗不阻止變更。XDSH 應先成功寫入可復原 before-state
  與 audit record，才允許正式套用。
- 外部 provider 可能自動傳送完整訊息；即使自託管也要明訂 retention
  與 deletion policy。

## 4. XDSH 最小可運行安全閉環

### 4.1 唯一首版範圍

只做「從經驗建立待核准候選，核准後供新會話使用」。不做外部向量庫、
Honcho、自動合併／刪除、長週期 curator，也不訓練模型權重。

```text
successful RunnerEvent turn
          |
          v
runner-neutral LearningService ----> no-tools LiteLLM reviewer
          |                                  |
          |                           strict JSON proposal
          v                                  v
  <XDSH_HOME>/learning/pending/<id>.json
          |
          v
Telegram pending -> diff -> approve / reject
          |
          v
snapshot + stale-hash check + atomic apply + audit
          |
          v
new DSH session receives approved memory / selected skill in system_prompt
```

### 4.2 介面與責任

1. `LearningService` 位於 runner-neutral `core` 層，只接收使用者訊息、
   最終回覆、工具名稱／結果狀態、`FinishEvent` 與 opaque identities；
   不接觸 DSH 原始 JSON-RPC payload。
2. `LearningReviewer` 是產品層 protocol。首版透過現有 loopback LiteLLM
   發送一個**不帶 tools**的 Anthropic Messages 請求，只接受固定 JSON
   schema；憑據仍只由環境變數引用。
3. `DshRunner` 不變。只在建立新 DSH session 時，由外層把已核准、受
   預算限制的 memory 與選中 skill 組入 `system_prompt`。舊 session
   不熱換 prompt。
4. 狀態只寫 `<XDSH_HOME>/learning/`，3090 上即 `~/.xdsh/learning/`；
   不寫 DSH home、workspace、保留的 legacy runtime 或 Hermes home。
5. 自動化只到「pending candidate + 通知」。首版所有 create/patch/remove
   都要明確核准，且不提供永久性的 `approve all`。

### 4.3 Candidate schema

```json
{
  "schema_version": 1,
  "id": "random-id",
  "kind": "memory | skill",
  "action": "add | replace | create | patch",
  "scope": {"profile": "...", "project_id": "..."},
  "target": "USER.md | MEMORY.md | skills/<name>/SKILL.md",
  "summary": "one-line human gist",
  "proposed_content": "...",
  "base_sha256": "current target hash or null for create",
  "evidence": {
    "session_id": "opaque XDSH id",
    "turn_id": "opaque id",
    "event_kinds": ["tool_start", "tool_result", "finish"]
  },
  "reviewer": {"provider": "...", "model": "..."},
  "safety": {"redacted": true, "scan": "passed"},
  "status": "pending",
  "created_at": "RFC3339 timestamp"
}
```

不要把完整 transcript、tool arguments/results、token、API key 或使用者
長篇原文複製到 candidate。Reviewer 在記憶體中看最小必要證據；落盤只
保留提案內容、opaque provenance 與 hashes。

### 4.4 Telegram 操作面

- `/memory pending|diff <id>|approve <id>|reject <id>`
- `/skills pending|diff <id>|approve <id>|reject <id>`
- `/refine [focus]`：手動對最近成功回合產生候選，不直接寫入。
- `/learning status|on|off`：控制成功回合後是否自動產生 pending。

候選卡片至少顯示類型、動作、目標、gist、來源回合、reviewer 與
「尚未生效」；skill 必須可看 unified diff 後再 approve。

### 4.5 套用必須 fail-closed

- 核准時先比對 `base_sha256`；目標已變就標記 `stale`，重新產生 diff，
  不做模糊套用。
- 先寫 before-state snapshot 與 prepare audit record，再 temp-file +
  fsync + `os.replace`；快照、路徑、symlink、secret/injection scan 或
  容量檢查任一步失敗，都不套用。
- Memory 使用固定字元預算；skill 只允許 `SKILL.md` 及指定支援目錄，
  禁止絕對路徑、`..` 與 reviewer 執行任意 shell/script。
- 每 profile 使用獨立 learning root 或單寫者鎖。
- Review 在 final reply 送達後執行，每 session 最多一個，有明確
  wall-clock/token 上限；新使用者任務到達即取消，避免爭搶主模型。

### 4.6 完成標準

1. 一個成功且有工具調用的隔離任務自動產生 pending skill，當前行為不變。
2. Telegram 可看 gist/diff；reject 不寫入，approve 只寫
   `~/.xdsh/learning/` 且有 audit/snapshot。
3. Stale hash、path traversal、symlink、prompt injection、secret 與
   容量超標案例全部可重現地拒絕。
4. 新會話能用核准記憶／skill 完成同類任務；取消或失敗回合不觸發 reviewer。
5. 在隔離 `XDSH_HOME` / `DSH_HOME` 完成 unit、integration、live smoke；
   LiteLLM 只綁 loopback，測試不用 production Telegram token，也不寫
   保留的 legacy runtime 或 Hermes state。

## 建議決策

XDSH 可以實現類似 Hermes 的「自我提升」，但首版應定義為：

> **自動發現、人工核准、原子套用、可審計回滾。**

在有真實命中率、誤報率、核准率、套用成功率與 token/延遲資料前，不啟用
無人核准的自動修改，也不上外部 memory provider。這符合 XDSH
runner-neutral 架構、DSH developer-preview 限制與 3090 安全邊界。

## 本輪實作註記

2026-08-28 的 XDSH 首個切片採用了上述邊界中更小、可立即驗證的
memory-only 版本：no-tools reviewer、持久 cadence、pending/approve/reject、
可撤銷 approved memory、secret/injection 掃描與原子 mode-0600 ledger 已
完成；核准內容以 user-authority context 加入後續任務。實際容器路徑為
`/state/telegram/learning`，由 3090 的 XDSH-only state mount 承載。

這一版沒有建立獨立 `MEMORY.md`/`USER.md` 目標，因此「核准」只是 ledger
狀態轉換，不存在外部 target 的 stale hash 或 unified diff。Skill
create/patch、before snapshot、diff、curator 與新 DSH generation 的 system
prompt hydration 仍未實作，不能把 memory-only 切片宣稱為本文件完整的
memory + skill 閉環。
