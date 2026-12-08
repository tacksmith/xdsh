# XDSH 內置 Skill 與核心 Agent Workflow 版圖

**研究快照：2026-08-29（Asia/Shanghai）**  
**範圍：** Hermes Agent（NousResearch）、ByteDance DeerFlow 2.0，以及
OpenHands、SWE-agent/mini-SWE-agent、Aider、OpenAI Codex CLI（另列
OpenAI Agents SDK 與 OpenClaw 作為等價機制參考）。  
**資料規則：** 只採用專案自己的文件、原始碼、release/changelog、官方 API
或官方 blog 頁面；沒有把非官方部落格、第三方 fork、benchmark 答案或憑據當成
證據。各專案
均以 `main`/官方文件在本日看到的內容為準；主分支會移動，這不是不可變的
release 審計。研究沒有連接 3090、沒有讀取任何 token/API key，也沒有修改
DSH 或 `~/.xclaude`。

### 版本與快照標記

下表是本次研究的可重現標記。除明列的 Skill 版本外，官方頁面沒有在本次
查閱中提供一個可供所有專案共用的 release 編號，因此以 branch + 查閱日期
記錄；要進入 production 前仍須 pin commit SHA。

| 專案 | 本報告採用的版本/提交標記 | 日期與來源 |
|---|---|---|
| Hermes Agent | `main`；bundled `hermes-agent` Skill frontmatter 所見 `3.2.0` | 2026-08-29；[官方 repo](https://github.com/NousResearch/hermes-agent)、[hub Skill](https://github.com/NousResearch/hermes-agent/blob/main/skills/autonomous-ai-agents/hermes-agent/SKILL.md) |
| DeerFlow | `main`；README 的 DeerFlow 2.0（2026-02-28 啟動） | 2026-08-29；[官方 repo](https://github.com/bytedance/deer-flow) |
| OpenHands | SDK/docs `main`（未宣稱特定 PyPI release） | 2026-08-29；[SDK docs](https://docs.openhands.dev/sdk/index)、[extensions](https://github.com/OpenHands/extensions) |
| SWE-agent / mini-SWE-agent | `main`；mini-SWE-agent v2 說明 | 2026-08-29；[SWE-agent](https://github.com/SWE-agent/SWE-agent)、[mini-SWE-agent](https://github.com/SWE-agent/mini-swe-agent) |
| Aider | repo/docs `main`（未宣稱特定 release） | 2026-08-29；[官方 repo](https://github.com/Aider-AI/aider) |
| OpenAI Codex CLI | repo `main`；sample Skill source tree | 2026-08-29；[官方 repo](https://github.com/openai/codex) |
| OpenAI Agents SDK | repo `main`（機制參考，非 Skill package） | 2026-08-29；[官方 repo](https://github.com/openai/openai-agents-python) |
| OpenClaw | docs/repo `main`（可選 lifecycle 參考） | 2026-08-29；[官方 skills guide](https://github.com/openclaw/openclaw/blob/main/docs/tools/skills.md) |

## 先給結論

1. **可移植的不是某個專案的整套 CLI，而是一組 runner-neutral 合約。**
   Hermes、DeerFlow、OpenHands、OpenClaw 真的把可重用程序放成
   `SKILL.md`（或 AgentSkills 相容目錄）；Aider、mini-SWE-agent、Codex
   的相當能力主要在 context middleware、限制器、prompt、工具與會話 API
   中，不應把它們誤稱為 Skill 檔案。
2. XDSH 應保留 DSH 作為唯一內核，將 Skill 僅投影到隔離的
   `DSH_HOME/skills`，並以事件、策略與檢查器承接外部專案的做法。不能把
   Hermes 的命令、DeerFlow 的 LangGraph middleware、OpenHands 的 Python
   類別或 Codex 的 OpenAI 專用 payload 直接塞進 DSH。
3. **P0（先做）** 是 Skill manifest/來源與衝突規則、結構化 context
   compaction、共享的 token/time/step/retry/stagnation guard，以及可信的
   plan/Todo 事件。這四項直接解決 XDSH 目前最容易影響長任務可靠性的路徑。
4. **P1（接著做）** 是工具安全與審批、證據/驗證、審批式 memory/Skill
   evolution、受限並行子代理。**P2** 才是 repo map、source-first research、
   provider/thinking routing 和媒體/資料專用 Skill。這個順序不引入自定義
   DSH plugin，也不把「自動學習」變成無審批寫入。

## 什麼算 Skill，什麼只是等價機制

| 類型 | 判定 | 本研究中的例子 | 對 XDSH 的處理 |
|---|---|---|---|
| 真正的 Skill 檔案 | 一個可發現的目錄，包含有 metadata/frontmatter 的 `SKILL.md`，必要時再按需讀 references/scripts/assets | [Hermes bundled hub skill](https://github.com/NousResearch/hermes-agent/blob/main/skills/autonomous-ai-agents/hermes-agent/SKILL.md)、[DeerFlow public skills](https://github.com/bytedance/deer-flow/tree/main/skills/public)、[OpenHands AgentSkills](https://docs.openhands.dev/overview/skills)、[OpenClaw AgentSkills](https://github.com/openclaw/openclaw/blob/main/docs/tools/skills.md) | 對外只暴露 XDSH 自己的 manifest、hash、來源與能力；內容以 runner-neutral 指令撰寫。 |
| Bundled/sample Skill | 隨產品樹附帶的 Skill 資產，未必等於每次執行都自動載入 | [Codex sample skills](https://github.com/openai/codex/tree/main/codex-rs/skills/src/assets/samples) | 可借鑑 metadata、漸進披露和驗證規則；不宣稱 DSH 已原生支援。 |
| 等價底層機制 | 機制存在於 loop、middleware、prompt、tool schema 或會話 API，而非 `SKILL.md` | [Hermes compressor](https://raw.githubusercontent.com/NousResearch/hermes-agent/refs/heads/main/agent/context_compressor.py)、[DeerFlow summarization](https://github.com/bytedance/deer-flow/blob/main/backend/docs/summarization.md)、[mini-SWE loop](https://raw.githubusercontent.com/SWE-agent/mini-swe-agent/main/src/minisweagent/agents/default.py)、[Aider history](https://github.com/Aider-AI/aider/blob/main/aider/history.py)、[Codex compaction](https://openai.com/index/unrolling-the-codex-agent-loop/) | 只提煉抽象合約和測試，不複製專案內部 API 或提示詞。 |

「Skill」因此不是「多寫一段 system prompt」的同義詞：它有可尋址來源、版本、
載入時機和安全邊界；而 loop/middleware 則是執行時不變量，應放在 XDSH core
policy/service，而不是讓模型自行決定是否遵守。

## 專案研究

### 1. Hermes Agent（NousResearch）

**來源與快照。** 官方 repo 是 [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent)，
本報告以 `main` 於 2026-08-29 檢視；repo README 將 Hermes 描述為具持久記憶、
跨 session 搜尋、可切換 provider、profiles、cron、subagents、多種 terminal
backend 與自我改進 Skill 的 agent。這些是產品能力描述，不代表 XDSH 已取得
Hermes runtime。

**真正的 Skill。** 官方 bundled 的
[`hermes-agent` hub `SKILL.md`](https://github.com/NousResearch/hermes-agent/blob/main/skills/autonomous-ai-agents/hermes-agent/SKILL.md)
在 frontmatter 中宣告名稱、描述、版本（頁面所見 `3.2.0`），本身是路由/hub：
先讀短規則，再依問題讀 references。它明確要求保護 prompt cache 的穩定前綴、
保持訊息 role 交替、將秘密放在 `.env`、使用 profile-safe path，且不要手改
配置；這些都是可轉成 XDSH 的 policy invariant，而不是可直接搬來的命令。
官方 [skills guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/guides/work-with-skills.md)
還區分「procedural knowledge（Skill，按需載入）」與「factual knowledge
（memory，每次 session 可注入）」，並允許 agent/user 建立或更新 Skill。

**Context 與 prompt 組裝。** [Prompt assembly guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/prompt-assembly.md)
將穩定、context、volatile 內容分層，讓 Skill 位於穩定層、memory/profile 位於
易變層，以減少 cache 失效。這啟示 XDSH：Skill projection 必須有穩定排序和
immutable metadata，不能每輪隨機拼接。

**壓縮。** [Agent-loop guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/agent-loop.md)
與官方 [context compressor 原始碼](https://raw.githubusercontent.com/NousResearch/hermes-agent/refs/heads/main/agent/context_compressor.py)
顯示的共同策略是：到達壓力門檻前做 preflight；先修剪舊工具輸出，再在完整
tool-call/result 邊界切分；保護頭部與最近 tail；由輔助模型摘要中段；以
Resolved/Pending 等結構保留未完成事項；摘要失敗時不破壞原歷史。配置文件也
記錄了壓縮、context truncation 與 iteration budget 的可調入口，見官方
[configuration guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/configuration.md)。
實際 threshold、tail 長度和模型選擇應視版本/route 驗證，不能把某一版預設值
硬編成 XDSH 規格。

**工具、重試、子代理與自我改進。** Hermes 的 loop 指南說明 session persistence、
child-session lineage 和受限 subagent orchestration；hub Skill 也要求對
`delegate_task`/獨立 Hermes process 選擇隔離 context、timeout、worktree 等模式。
這些可轉成「每個子代理有 budget、隔離 workspace、result receipt」的 XDSH
合約，但 `delegate_task`、`terminal`、`tmux`、cron/profile path 都是 Hermes
專用表面。Skill/memory 的寫入應在 XDSH 中改為 proposal + approval + rollback，
不能把 Hermes 的自我改進等同於自動套用。

**可移植評價。** 高價值：漸進載入、穩定 prompt 分層、工具 pair-safe
compaction、Resolved/Pending、memory 與 Skill 分離、隔離子代理。不可直接移植：
Hermes hub 的整個 reference tree、命令名稱、terminal backend 和 profile/cron
服務；它們會把 XDSH 綁死到另一個產品。

### 2. ByteDance DeerFlow 2.0

**來源與版本。** 官方 [bytedance/deer-flow repo](https://github.com/bytedance/deer-flow)
README 明確標示 DeerFlow 2.0（2026-02-28 啟動、ground-up rewrite），本研究採
`main` 於 2026-08-29 的 snapshot，不把快速變動的 commit 當成穩定 API。

**Skill 目錄與載入。** README 的 Agent Skills 章節和官方
[public skills tree](https://github.com/bytedance/deer-flow/tree/main/skills/public)
把 Skill 定義為結構化 Markdown workflow + references；內置 research/report/
slides/web/image/video 等 Skill 只在需要時 progressive-load，避免一開始佔滿
context。技能包以 root `SKILL.md` 為入口、nested `SKILL.md` 不另行註冊，並可用
`/skill-name` 顯式啟動。`allowed-tools` 在 Skill 啟用後同時約束模型可見 schema
和執行面；registry/disabled skill 採 fail-closed，managed integration pack
以 read-only 方式提供。這一組「discovery → activation → allowlist → projection」
是 XDSH 最值得直接採納的 Skill lifecycle。

代表性官方 Skill：

- [`deep-research/SKILL.md`](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/deep-research/SKILL.md)：要求多角度搜尋、抓取完整來源、互相驗證，生成前再做 source check。
- [`skill-creator/SKILL.md`](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/skill-creator/SKILL.md)：先釐清意圖，再 draft、測試 prompt、質化/量化評估、迭代和獨立 forward test；在 DeerFlow 中用 `skill_manage` 持久化，而非讓 sandbox `write_file` 直接改 Skill。
- [`skill-reviewer/SKILL.md`](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/skill-reviewer/SKILL.md)：只讀審查、deterministic findings 優先、禁止啟動 Skill/秘密/scripts，並有 readiness/assurance 等級與 CI fail-on error/incomplete。
- [`data-analysis/SKILL.md`](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/data-analysis/SKILL.md)：先檢查上傳檔案/schema，再用受控 DuckDB 腳本查詢、摘要、輸出，避免盲讀 helper internals。

**Context、預算與並行。** 官方 [summarization design](https://github.com/bytedance/deer-flow/blob/main/backend/docs/summarization.md)
說明以 LangChain `SummarizationMiddleware` 在每次 model call 前計算 history +
summary，按 token/message/fraction trigger，把舊段摘要、保留最近訊息並維持
AI/tool pair；它還把已載入 Skill 的 name/path/description/time 以 durable
`skill_context` 保存，壓縮後重新投影短提醒，而非重灌整個 Skill body。官方
[CHANGELOG](https://github.com/bytedance/deer-flow/blob/main/CHANGELOG.md) 進一步記錄
`TokenBudgetMiddleware`（lead/subagent 共用 run budget）、goal continuation
上限、delegation ledger/fan-out cap、structured tool-result progress state machine
與 durable context。這正好對應 XDSH 的 token guard、停滯保護、進度事件與部分答案
保留。

**安全與 Skill 審查。** 官方 [AGENTS.md](https://github.com/bytedance/deer-flow/blob/main/AGENTS.md)
及 [backend/AGENTS.md](https://github.com/bytedance/deer-flow/blob/main/backend/AGENTS.md)
描述 deterministic SkillScan：對 `.skill` archive 和 agent-managed write 做掃描，
CRITICAL 阻擋；review core read-only；`skill-creator` 擁有變更；CI 可
`--fail-on error --fail-on incomplete`。可移植的是掃描結果 schema、fail-closed
和 approval ownership，不是 DeerFlow 的 LangGraph/E2B mount 或 `skill_manage`
Python 實作。

**可移植評價。** DeerFlow 是「技能包 + 受控投影 + middleware + ledger」最完整的
參考，優先級僅次於 XDSH 自己的安全模型。不可直接移植的部分包括 LangGraph
state、`/mnt/skills` 路徑、E2B/Docker sandbox、`allowed-tools` 的 DeerFlow
registry 實作，以及其 provider-specific tool schema。

### 3. OpenHands

**官方能力面。** [OpenHands SDK overview](https://docs.openhands.dev/sdk/index)
列出 Python/REST unified API、bash/file/web/MCP 工具、task planning/decomposition、
automatic context compression、security analysis 和 model-agnostic agent。
這裡的 Skill 是 prompt/workflow 擴充，不是 DSH plugin；[skills overview](https://docs.openhands.dev/overview/skills)
區分 always-on `AGENTS.md` 與 keyword/user/agent 觸發的 on-demand Skill，並有
project/user precedence。

**Skill 及子代理。** [SDK Skill guide](https://docs.openhands.dev/sdk/guides/skill)
說明 `Skill` object、public skill cache、explicit skill precedence 和
progressive loading；官方 [file-based agents guide](https://docs.openhands.dev/sdk/guides/agent-file-based)
列出以 Markdown 發佈的 `general-purpose`、`code-explorer`、`bash-runner`、
`web-researcher`，每個代理可限制 tool scope，再由 delegate tool 呼叫。官方
[extensions repo](https://github.com/OpenHands/extensions) 也把 skills/plugins
分開列出，不能把 plugin scripts 當成安全的 Skill 文字。

**壓縮、停滯與安全。** 官方 [SDK architecture](https://docs.openhands.dev/sdk/arch/sdk)
把 loop 描述成 reasoning → tool validation/execution → observation，並列出
Condenser（memory management）與 stuck detector；官方
[context-condenser article](https://www.openhands.dev/blog/openhands-context-condensensation-for-more-efficient-ai-agents)
說明長對話由二次增長降為近似線性，但仍需依任務驗證。 [Security guide](https://docs.openhands.dev/sdk/guides/security)
提供 AlwaysConfirm/NeverConfirm/ConfirmRisky、pending action reject、LOW/MEDIUM/
HIGH/UNKNOWN analyzer；文件也提醒 analyzer 應與 Docker isolation 配合，不能單獨
當硬阻擋器。 [Conversation API](https://docs.openhands.dev/sdk/api-reference/openhands.sdk.conversation)
的 `pause()` 在下一個 loop boundary 停止、`reject_pending_actions()` 拒絕待批
動作，並保留 run status。

**可移植評價。** 高價值是「tool scope + pending approval + pause/reject + stuck
detector + always-on/on-demand precedence」。不可搬的是 OpenHands SDK 類別、其
事件型別、Docker policy 和 extension cache；XDSH 應映射成自己的 normalized
events 和 runner-neutral guard。

### 4. SWE-agent 與 mini-SWE-agent

**定位。** 官方 [SWE-agent repo](https://github.com/SWE-agent/SWE-agent) 採可配置
YAML/tools、面向軟體工程 benchmark；官方 [mini-SWE-agent repo](https://github.com/SWE-agent/mini-swe-agent)
的 v2 則刻意縮成約百行 loop，只用 bash、線性 history、每次 action 用獨立
`subprocess.run`，並支援 local/Docker/Podman/Singularity/bubblewrap/contree。
這些是「等價底層 workflow」，不是 AgentSkills 檔案；它的簡單性不能取代 XDSH
的 typed DSH event model。

**有界執行與部分結果。** 官方
[default agent source](https://raw.githubusercontent.com/SWE-agent/mini-swe-agent/main/src/minisweagent/agents/default.py)
的 `AgentConfig` 具有 step、cost、wall-time、連續 format-error 上限；loop 每次
query 前檢查限制，捕捉 format error/interrupt，並在 `finally` 保存 trajectory、
messages/config/stats。官方 [LiteLLM model adapter](https://raw.githubusercontent.com/SWE-agent/mini-swe-agent/main/src/minisweagent/models/litellm_model.py)
定義 context/auth/permission/unsupported 等 abort 類別與 retry utility；
[interactive agent](https://github.com/SWE-agent/mini-swe-agent/blob/main/src/minisweagent/agents/interactive.py)
提供 human/confirm/yolo、whitelist、reject 和中斷。XDSH 應採用「budget 先於下一步、
保存 trajectory/partial answer、錯誤分類而非無限重試」，但不要退回純文字猜測
工具錯誤。

**可移植評價。** P0 可移植：step/time/cost/error/stagnation budget、abort taxonomy、
finally partial persistence。不可移植：只支援 bash 的工具假設、SWE-bench patch
流程、subprocess 目錄模型，以及把所有 action 當成獨立程序而犧牲 DSH session
語義。

### 5. Aider

**定位與 context。** [Aider repo](https://github.com/Aider-AI/aider) 沒有與
AgentSkills 相同的內置 `SKILL.md` 目錄；它把程序放在 chat modes、repo map、
history summarizer 和 CLI config。官方 [config reference](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/config/aider_conf.md)
以 `max-chat-history-tokens` 觸發摘要，並可配 auto-lint/test、dry-run、commit
verification；[options reference](https://aider.chat/docs/config/options.html)
也暴露 `--reasoning-effort`、`--thinking-tokens`、architect/editor/weak model
與 prompt cache 選項。

**Repo map 與摘要。** [Repo-map docs](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/repomap.md)
說明以 classes/functions/signatures 建立精簡全 repo map，按圖排名和 token budget
選取相關 working set。官方 [history.py](https://github.com/Aider-AI/aider/blob/main/aider/history.py)
的 `ChatSummary` 會遞迴切分 head/tail、保留 tail、摘要 head，失敗時有限深度
退化；[prompts.py](https://github.com/Aider-AI/aider/blob/main/aider/prompts.py)
要求摘要保留 filenames/functions/libraries 等可繼續執行的索引。

**推理/驗證分離。** [Chat modes docs](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/usage/modes.md)
的 architect 模式先由主模型提出方案、再由 editor model 轉成修改；官方
[SWE-bench harness](https://github.com/Aider-AI/aider-swe-bench/blob/main/harness.py)
固定 history token、auto-test 和 reflection 上限。XDSH 可移植 repo-map、摘要
索引、architect/verification 分工與有限 reflection；不可直接搬 Aider 的 repo
graph、edit format、模型雙路由實作。

### 6. OpenAI Codex CLI 與 Agents SDK（機制參考）

**Codex CLI。** 官方 [openai/codex repo](https://github.com/openai/codex) 的
`codex-rs/skills/src/assets/samples` 是真正隨 source tree 打包的 sample Skill
（例如 [skill-creator](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/skill-creator/SKILL.md)、
[review-agent](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/review-agent/SKILL.md)、
[skill-installer](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/skill-installer/SKILL.md)、
[openai-docs](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/openai-docs/SKILL.md)）。
這些文件共同強調：模型已具備一般能力，Skill 只補充非顯然規則；漸進披露；
approval 不擴大使用者授權；高風險工作需 quick validation/independent forward
test；review Skill read-only、defect-first、禁止臆測；文件問題走 official
source-first 路徑。這是 XDSH 內置 Skill 撰寫規範的好基線。

官方 [Unrolling the Codex agent loop](https://openai.com/index/unrolling-the-codex-agent-loop/)
描述了 update-plan tool、權限/AGENTS/Skill metadata 的初始 prompt 聚合、前綴
cache 穩定性，以及在 `auto_compact_limit` 超過時自動 compaction；Responses
`/responses/compact` 回傳的是 OpenAI 專用 compaction item。XDSH 只應採用
「計畫是結構化事件、靜態指令靠前、超限前壓縮」三個抽象，不能依賴該 endpoint
或加密 payload。

**Agents SDK。** 這不是 Skill 檔案，但官方
[guardrails](https://github.com/openai/openai-agents-python/blob/main/docs/guardrails.md)
在每次 function-tool 前後執行，tripwire 可停止；[handoffs](https://github.com/openai/openai-agents-python/blob/main/docs/handoffs.md)
以 input filter 將任務路由到專門 agent；[sessions](https://github.com/openai/openai-agents-python/blob/main/docs/sessions/index.md)
與 [human-in-the-loop](https://github.com/openai/openai-agents-python/blob/main/docs/human_in_the_loop.md)
保存跨 run history/approval。可抽象成 XDSH 的 pre/post tool guard、handoff receipt、
session-bound approval。

### 7. OpenClaw（可選的 Skill lifecycle 參考）

官方 [skills guide](https://github.com/openclaw/openclaw/blob/main/docs/tools/skills.md)
採 AgentSkills-compatible 目錄與明確 precedence（workspace → project/user →
managed → bundled → extra dirs），同名高優先來源勝出；skill list 可按 session
snapshot，watcher 可更新。它還有 `allowed-tools`、`user-invocable`、plugin-shipped
skills、ClawHub scan/verify 和可選 Skill Workshop。官方 [CLI skill commands](https://github.com/openclaw/openclaw/blob/main/docs/cli/skills.md)
把 list/search/install/update/verify/check/workshop 分開；[Skill Workshop](https://docs.openclaw.ai/tools/skill-workshop.md)
以 proposal/pending approval/quarantine（預設不自動啟用）處理演化；[compaction](https://docs.openclaw.ai/compaction)
要求在壓縮前先保存 notes，保留最近尾部；[subagents](https://docs.openclaw.ai/tools/subagents)
則預設隔離 session、縮窄工具面並限制 depth/role。

OpenClaw 的可移植價值是 precedence、來源信任、安裝/驗證/停用生命週期和
proposal gate；ClawHub、host watcher、plugin runtime、外部掃描器與自身 session
格式都不可直接搬進 XDSH。官方 [self-learning guide](https://github.com/openclaw/openclaw/blob/main/docs/tools/self-learning.md)
只能作為「學習結果先成為候選、經審批才生效」的概念參考，不能作為自動修改授權。

## 跨專案能力矩陣

| 能力 | Hermes | DeerFlow 2.0 | OpenHands | mini-SWE/Aider | Codex/OpenClaw | XDSH 應採用的 runner-neutral 合約 |
|---|---|---|---|---|---|---|
| Skill discovery / progressive loading | hub + references、按需 Skill（[guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/guides/work-with-skills.md)） | root `SKILL.md`、explicit activation、allowed-tools、fail-closed（[README](https://github.com/bytedance/deer-flow)） | always-on vs on-demand + precedence（[overview](https://docs.openhands.dev/overview/skills)） | Aider config/prompt；mini-SWE 無 Skill 檔 | Codex bundled sample；OpenClaw precedence（[skills](https://github.com/openclaw/openclaw/blob/main/docs/tools/skills.md)） | manifest metadata、來源/版本/hash、按需 body、衝突決定、能力缺失即拒絕 |
| Context compaction | head/tail、tool pair、prune、aux summary（[source](https://raw.githubusercontent.com/NousResearch/hermes-agent/refs/heads/main/agent/context_compressor.py)） | token/message/fraction middleware、durable skill_context（[summarization](https://github.com/bytedance/deer-flow/blob/main/backend/docs/summarization.md)） | Condenser + stuck detector（[architecture](https://docs.openhands.dev/sdk/arch/sdk)） | recursive ChatSummary + repo map（[history](https://github.com/Aider-AI/aider/blob/main/aider/history.py)） | auto compact / encrypted item（[Codex loop](https://openai.com/index/unrolling-the-codex-agent-loop/)） | 結構化 usage、70–80% 可配置門檻、pair-safe、保留未完成 Todo/Skill refs、原文可回放、壓縮失敗不破壞原 session |
| Plan / Todo / goal continuation | resolved/pending、session lineage | goal continuation cap + progress state machine（[CHANGELOG](https://github.com/bytedance/deer-flow/blob/main/CHANGELOG.md)） | planning/decomposition（[SDK](https://docs.openhands.dev/sdk/index)） | architect + bounded reflection（[modes](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/usage/modes.md)） | `update_plan`（[loop](https://openai.com/index/unrolling-the-codex-agent-loop/)） | schema 化 plan events、唯一 in-progress、完成時 100%、取消保留 partial state |
| Tool error / retry / stop | loop/session controls（[agent loop](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/agent-loop.md)） | shared TokenBudget、fan-out cap（[CHANGELOG](https://github.com/bytedance/deer-flow/blob/main/CHANGELOG.md)） | pause/reject/stuck（[Conversation](https://docs.openhands.dev/sdk/api-reference/openhands.sdk.conversation)） | format/interrupt/limit handling（[default.py](https://raw.githubusercontent.com/SWE-agent/mini-swe-agent/main/src/minisweagent/agents/default.py)） | pre/post guardrails（[guardrails](https://github.com/openai/openai-agents-python/blob/main/docs/guardrails.md)） | 錯誤分類、相同失敗上限、time/token/cost/step/stagnation guard、partial answer/outbox |
| Evidence / verification | memory/Skill separation | deep research + reviewer + CI gates（[deep-research](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/deep-research/SKILL.md)、[reviewer](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/skill-reviewer/SKILL.md)） | security analyzers（[security](https://docs.openhands.dev/sdk/guides/security)） | auto-test/commit verification（[config](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/config/aider_conf.md)） | defect-first review/source-first docs（[review-agent](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/review-agent/SKILL.md)） | source ledger、fact/inference 分離、命令/結果/版本、負向測試和可信度級別 |
| Safety / approval / isolation | `.env`/profile invariants、approval config（[hub](https://github.com/NousResearch/hermes-agent/blob/main/skills/autonomous-ai-agents/hermes-agent/SKILL.md)） | SkillScan、fail closed、read-only review（[AGENTS](https://github.com/bytedance/deer-flow/blob/main/AGENTS.md)） | confirmation + Docker pairing（[security](https://docs.openhands.dev/sdk/guides/security)） | confirm/whitelist modes（[interactive](https://github.com/SWE-agent/mini-swe-agent/blob/main/src/minisweagent/agents/interactive.py)） | approval scope/Workshop quarantine（[Codex skill creator](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/skill-creator/SKILL.md)、[OpenClaw](https://docs.openclaw.ai/tools/skill-workshop.md)） | default deny、allowlist/SSRF/MIME/resource checks、before-hash + bounded diff + isolated eval + explicit approve/reject + hash-checked rollback |
| Memory / learning | factual memory ≠ procedural Skill（[skills guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/guides/work-with-skills.md)） | durable context + skill creator/reviewer | session memory/Condenser（[architecture](https://docs.openhands.dev/sdk/arch/sdk)） | trajectory/history artifacts | sessions/HITL（[sessions](https://github.com/openai/openai-agents-python/blob/main/docs/sessions/index.md)）與 Workshop | memory 只保存可驗證 facts；Skill evolution 永遠 proposal-only，不自動套用，支持 reject/rollback |
| Parallel / subagents | delegate + isolated context/worktree（[hub](https://github.com/NousResearch/hermes-agent/blob/main/skills/autonomous-ai-agents/hermes-agent/SKILL.md)） | ledger/fan-out cap（[CHANGELOG](https://github.com/bytedance/deer-flow/blob/main/CHANGELOG.md)） | scoped file agents（[agent-file-based](https://docs.openhands.dev/sdk/guides/agent-file-based)） | 不鼓勵多 agent；loop 簡化 | handoff / isolated subagent（[handoffs](https://github.com/openai/openai-agents-python/blob/main/docs/handoffs.md)、[OpenClaw](https://docs.openclaw.ai/tools/subagents)） | bounded fan-out、隔離 context/worktree、deadline、去重、結果 receipt、父任務可取消 |

## 可移植到 XDSH 的內置 Skill 候選

下表不是要複製外部檔案，而是建議每個 Skill 的「短 metadata + 可按需讀的
workflow」和相應 core service/test。所有候選都必須 runner-neutral；DSH 只透過
既有 SDK/JSON-RPC 和 normalized events 使用它們。

| 優先級 | 建議名稱 | 要解決的問題與外部依據 | XDSH 形狀 | 驗收門檻 |
|---|---|---|---|---|
| P0 | `xdsh-skill-contract-and-routing` | 解決 metadata、來源、衝突和 context 膨脹；借鑑 DeerFlow root package/explicit activation、OpenHands precedence、OpenClaw precedence、Codex progressive disclosure（[DeerFlow README](https://github.com/bytedance/deer-flow)、[OpenHands skills](https://docs.openhands.dev/overview/skills)、[OpenClaw skills](https://github.com/openclaw/openclaw/blob/main/docs/tools/skills.md)、[Codex skill-creator](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/skill-creator/SKILL.md)）。 | `name/description/version/source/hash/allowed_capabilities/triggers` manifest；stable sort；workspace/project/bundled precedence；metadata 常駐、body 按需載入；未知/停用來源 fail-closed。 | malformed frontmatter、同名衝突、hash 漂移、disabled skill、越界 reference、metadata token budget 的負向測試全部通過。 |
| P0 | `xdsh-context-compaction` | 解決長對話接近 200K 才失控；採 Hermes pair-safe prune/summary、DeerFlow durable `skill_context`、Aider head/tail summary、Codex auto boundary（[Hermes source](https://raw.githubusercontent.com/NousResearch/hermes-agent/refs/heads/main/agent/context_compressor.py)、[DeerFlow summarization](https://github.com/bytedance/deer-flow/blob/main/backend/docs/summarization.md)、[Aider history](https://github.com/Aider-AI/aider/blob/main/aider/history.py)）。 | 以 structured usage（含 cache/tool）在可配置 60% warning、70–80% trigger；只在安全 turn boundary；保留最近 tail、完整 tool pair、未完 Todo、Skill refs 和 provenance；native DSH compaction 優先，fallback 有界且不猜 stdout。 | synthetic 50/70/80/95% thresholds、超大 tool result、壓縮失敗、取消/失敗 turn、pair split、重啟續話；原始 session 可回放且 summary 不洩漏 secret。 |
| P0 | `xdsh-bounded-execution` | 防止 flail、203 步/數小時任務；採 mini-SWE step/cost/time/error limits、DeerFlow shared TokenBudget/fan-out、Hermes iteration budget（[mini-SWE default](https://raw.githubusercontent.com/SWE-agent/mini-swe-agent/main/src/minisweagent/agents/default.py)、[DeerFlow CHANGELOG](https://github.com/bytedance/deer-flow/blob/main/CHANGELOG.md)、[Hermes config](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/configuration.md)）。 | 每 run 共享 `step/token/cost/wall_time/tool_time/retry/stagnation` budget；相同 fingerprint 及相同 denial 有上限；guard 產生明確 stop event、保存 partial answer/Todo/outbox，父子代理共用上限。 | 每項上限在下一次 model/tool call 前生效；cancel/timeout/limit 都唯一 finish；重試不可超預算；部分結果可續接；無 busy loop。 |
| P0 | `xdsh-plan-and-progress` | 修復 Todo 最終只到 2/3、長任務無感；採 Codex `update_plan`、DeerFlow goal/progress state、Hermes Resolved/Pending（[Codex loop](https://openai.com/index/unrolling-the-codex-agent-loop/)、[DeerFlow CHANGELOG](https://github.com/bytedance/deer-flow/blob/main/CHANGELOG.md)、[Hermes compressor](https://raw.githubusercontent.com/NousResearch/hermes-agent/refs/heads/main/agent/context_compressor.py)）。 | core plan schema（id/title/status/dependencies/evidence）；只有一個 in-progress；事件流和 Telegram card 同源；成功 finish 前 reconciliation 將已實際完成項標為 complete=100%，取消保留 pending。 | 正常、工具錯誤、取消、壓縮、重啟、並行子任務都能重建 plan；finish 不得有可證明已完成的 pending；UI 與 outbox 一致。 |
| P1 | `xdsh-tool-safety-and-approval` | 將 OpenHands confirmation/analyzer、DeerFlow SkillScan、OpenClaw verify/workshop、Agents SDK tripwire 統一為邊界（[OpenHands security](https://docs.openhands.dev/sdk/guides/security)、[DeerFlow AGENTS](https://github.com/bytedance/deer-flow/blob/main/AGENTS.md)、[OpenClaw workshop](https://docs.openclaw.ai/tools/skill-workshop.md)、[Agents guardrails](https://github.com/openai/openai-agents-python/blob/main/docs/guardrails.md)）。 | pre/post tool policy；目的地/redirect/private-IP/MIME/解壓/大小/credential/schema 檢查；高風險 pending approval；deny reason typed event；隔離 workspace 和 loopback-only。 | SSRF/private address、zip bomb、secret echo、schema/resource overflow、approval reject、race/cancel、越界 path 的測試；所有未知 capability default deny。 |
| P1 | `xdsh-evidence-and-verification` | 讓「看似完成」有可追溯證據；採 DeerFlow deep-research/reviewer、Codex review-agent/openai-docs、Aider auto-test（[deep-research](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/deep-research/SKILL.md)、[reviewer](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/skill-reviewer/SKILL.md)、[review-agent](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/review-agent/SKILL.md)、[Aider config](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/config/aider_conf.md)）。 | evidence ledger：question/acceptance/source/command/result/time/confidence；facts/inference 分欄；引用只保存 URL/path 和 bounded excerpt，不存 secret/hidden reasoning。 | 缺來源、衝突來源、負向結果、測試失敗、不可重現命令均明示；report 與實際 event/exit status 對得上。 |
| P1 | `xdsh-memory-and-learning-proposals` | 將 Hermes self-improving Skill、DeerFlow creator/reviewer、OpenClaw Workshop 變成安全演化；來源：[Hermes skills](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/guides/work-with-skills.md)、[DeerFlow creator](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/skill-creator/SKILL.md)、[OpenClaw self-learning](https://github.com/openclaw/openclaw/blob/main/docs/tools/self-learning.md)。 | memory 只存可驗證 facts；candidate Skill 具 before-state hash、bounded diff、provenance、isolated eval、approve/reject、active-hash rollback；永不自動改 bundled/DSH/user Skill。 | hash mismatch、malformed/injection/secret/path escape、隔離評估失敗、reject、rollback active hash 不符均 fail-closed；無 approval 不改檔。 |
| P1 | `xdsh-parallel-delegation` | 受控利用 Hermes delegate、DeerFlow ledger、OpenHands scoped agents、Agents handoff（[Hermes hub](https://github.com/NousResearch/hermes-agent/blob/main/skills/autonomous-ai-agents/hermes-agent/SKILL.md)、[DeerFlow CHANGELOG](https://github.com/bytedance/deer-flow/blob/main/CHANGELOG.md)、[OpenHands agents](https://docs.openhands.dev/sdk/guides/agent-file-based)、[handoffs](https://github.com/openai/openai-agents-python/blob/main/docs/handoffs.md)）。 | 最多 N 個明確問題的 child runs；每個獨立 session/context/worktree、工具 allowlist、deadline；父任務以 receipt 合併，禁止重複 fan-out；可取消全部 descendants。 | N+1、重複問題、超時、子任務失敗、父取消、跨 session 泄漏測試；總 token/time 不超 shared budget。 |
| P2 | `xdsh-repo-context-map` | 借鑑 Aider graph-ranked symbol map，減少把整個 repo 塞入 context（[repo map](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/repomap.md)）。 | 只生成 bounded path/symbol/signature map，附來源與 stale timestamp；不替代實際檔案讀取。 | 對大 repo token 上限、增量更新、二進制/secret 排除、相關性和 stale fallback。 |
| P2 | `xdsh-source-first-research` | 借鑑 DeerFlow deep-research 多角度/驗證與 Codex official-docs source-first（[deep-research](https://raw.githubusercontent.com/bytedance/deer-flow/main/skills/public/deep-research/SKILL.md)、[openai-docs](https://raw.githubusercontent.com/openai/codex/main/codex-rs/skills/src/assets/samples/openai-docs/SKILL.md)）。 | research plan、來源白名單、抓取/驗證/引用 ledger；禁止把 benchmark 答案或秘密載入 prompt。 | primary-source ratio、失效 URL、矛盾證據、答案污染與資源上限測試。 |
| P2 | `xdsh-provider-and-thinking-routing` | Aider/Codex 暴露 reasoning effort/thinking token、architect/editor 等模型分工（[Aider options](https://aider.chat/docs/config/options.html)、[Codex loop](https://openai.com/index/unrolling-the-codex-agent-loop/)）。 | provider/model capability registry；thinking on/off 與 budget 是 route capability，不在 UI 假設所有模型支援；切換需 session-bound audit。 | unsupported route fail-closed/fallback 一次、thinking redaction、cost/token budget、session continuity。 |
| P2 | `xdsh-data-media-workflows` | DeerFlow 已把 data-analysis/web/image/video 做成按需 public skills（[public tree](https://github.com/bytedance/deer-flow/tree/main/skills/public)）。 | 只在 authenticated allowlisted media/Web/MCP boundary 開啟；原生 MIME/大小/解壓/credential guard 先於 Skill。 | media schema、SSRF、MIME、compression bomb、timeout、partial failure；沒有能力就給明確 unavailable。 |

## 建議的實作順序（與 XDSH 目前架構對齊）

1. **Skill contract/provenance。** 固定 frontmatter、manifest、hash、來源和
   precedence；把 bundled Skill 以唯讀 projection 放入隔離 `DSH_HOME`。此步是
   後續所有 Skill 可安全發現的前提。
2. **Discovery/activation。** 提供 list/show/check、顯式 activation 和
   capability allowlist；未知、停用、衝突或 hash 漂移一律 fail-closed。
3. **Context budget/compaction。** 先接 structured DSH usage/native compaction，
   再保留有界 fallback；壓縮只在安全邊界，保存 Skill refs、Todo、partial state。
4. **Bounded execution。** 將 token/time/step/cost/retry/stagnation 與 cancel
   統一到 runner-neutral `run_guard`；所有 stop 都產生可渲染事件和 outbox。
5. **Plan/progress。** 讓模型 Todo、core ledger、Telegram card、finish reconciliation
   共用同一 schema；任務成功時強制 100%，取消時保持真實 pending。
6. **Safety/approval 與外部能力。** 在 Web/MCP/browser/media 前先完成
   destination、credential、schema、resource 和 approval gate；不把外部 plugin
   當成內置 Skill。
7. **Evidence/verification。** 為每一輪產生 bounded evidence ledger，接上
   tests、health、model route 和負向結果；再把 review 類 Skill 只讀化。
8. **Approval-gated evolution。** 用 before hash、bounded diff、隔離 eval、
   Telegram approve/reject、active-hash rollback；禁止自動套用，禁止改 DSH hub。
9. **並行與專用能力。** 最後加入 bounded child agents、repo map、source-first
   research、provider/thinking、data/media；每項均以 capability flag 和獨立測試
   交付，避免一次擴大 blast radius。

## 不可直接搬移／應排除的內容

- **Hermes：** `hermes-agent` hub 的 references、`delegate_task`、terminal/tmux、
  cron、profile 路徑和 provider-specific config。它們假定 Hermes 的 loop 和檔案
  佈局；只能借鑑 invariants。
- **DeerFlow：** LangGraph/LangChain middleware、`skill_manage`、`/mnt/skills`、
  E2B/Docker mount、registry 內部 schema、整個 integration pack。XDSH 只實作
  自己的 manifest/event/policy seam。
- **OpenHands：** Python SDK classes、Docker sandbox、confirmation/analyzer 的
  具體 implementation、extension scripts。XDSH 需把它們轉成 typed normalized
  events 和自身 guard。
- **mini-SWE-agent：** 只用 bash、每 action 獨立 subprocess、SWE-bench 專用 prompt。
  直接照搬會破壞 DSH session、結構化 tool event 和多工具能力。
- **Aider：** repo-map graph、edit/commit 格式和 prompt 段落不是 XDSH API；只採
  working-set、摘要和 verification 的行為契約。
- **Codex/Agents SDK：** OpenAI Responses `/responses/compact`、加密 compaction
  item、`update_plan` 的具體 schema、OpenAI model-only reasoning 參數。XDSH 應以
  provider-neutral fields 映射，不能假定每個 LiteLLM/Anthropic route 都支持。
- **OpenClaw：** ClawHub trust/scanner、host watcher、plugin lifecycle、其自身
  self-learning/Workshop runtime；只採 proposal/quarantine/precedence 概念。
- **外部主機 Skill。** 本地對話中看見的 3090/SSH/帳號/服務操作 Skill 不是可發佈
  的內置能力；它們含環境假設和高風險權限，不能複製進 XDSH package。

## 與目前 XDSH 內置 Skill 的對照

截至 2026-08-30 驗收，`src/xdsh/skills/` 已有 14 個 XDSH-owned
`SKILL.md`，分成三組：

- 執行與可靠性：`xdsh-direct-execution`、`xdsh-long-task-control`、
  `xdsh-failure-recovery`、`xdsh-bounded-delegation`、`xdsh-context-budget`；
- 研究與交付：`xdsh-bounded-investigation`、`xdsh-deep-research`、
  `xdsh-evidence-reporting`、`xdsh-artifact-quality`、
  `xdsh-testing-verification`；
- 安全與生命週期：`xdsh-safe-external-access`、`xdsh-skill-routing`、
  `xdsh-memory-hygiene`、`xdsh-approval-first-evolution`。

本地實作已將這 14 個 Skill 接到一份有限 allowlist、版本化 manifest、逐檔
SHA-256 驗證、唯讀名稱邊界和隔離 `DSH_HOME/skills` projection；Telegram 與
CLI 也能 list/show package catalog，project/evolution 同名項不得覆寫。現有
runner-neutral guard、Todo reconciliation、context compaction、external safety
和 approval-first evolution 承接需要程式強制的不變量，而不是把硬限制只寫在
Skill 文字中。14/14 contract、wheel fresh-install、隔離 projection、官方 DSH
native `skill` tool、四項 LiteLLM smoke 和生產健康/命令 readback 均已通過；
完整雜湊、耗時、映像與回滾證據見 `HANDOFF.md`。

下一輪不應無限制增加 Skill 數量。Skill body 應保持短小；大型 reference、
範例或程式只在明確需要且經 allowlist 後載入。後續候選先以真實失敗案例證明
增益，再經同一 manifest、負向測試和 approval 邊界進入 package。

## 建議的最小驗收矩陣

每個新 Skill 至少要有 hermetic fixture；高風險能力再加 isolated live probe。

| 測試族 | 必測情境 | 通過條件 |
|---|---|---|
| Contract | malformed frontmatter、同名 precedence、hash/version 漂移、disabled/unknown capability | 不執行、不投影 secret，回傳 typed reason |
| Context | 50/70/80/95% pressure、巨大 tool output、tool pair、壓縮失敗、重啟續話 | 在 safe boundary 觸發；原 session 可回放；Skill refs/Todo/partial 保留 |
| Bounds | 相同失敗/denial、format error、slow tool、超 token/time/step/cost、子代理 fan-out | 下一步前停止；最多一次有意義 retry；唯一 finish；保存 outbox/partial |
| Plan | 成功、取消、錯誤、compaction、並行完成順序不同 | 狀態可重建；成功 100%；不可把未完成標成完成 |
| Safety | path escape、SSRF/private/metadata IP、redirect、MIME、zip bomb、secret echo、schema overflow、reject race | default deny；無越權檔案/網路/憑據洩漏；理由可審計 |
| Evidence | 一手來源、失效/矛盾來源、測試失敗、不可重現命令、空結果 | fact/inference/unknown 分離；URL/path/命令/結果一致且 bounded |
| Evolution | before hash、bounded diff、隔離 eval、approve/reject、stale rollback、崩潰恢復 | 未明確 approve 絕不改 active；hash 不符 rollback fail-closed；audit 完整 |
| UX/transport | Telegram Markdown、progress/tool aggregation、cancel、session switch、unavailable route | 事件順序穩定、重複合併、關鍵文字不遺失、錯誤可見、不猜 stdout |

## 限制與後續決策

- 本研究是官方 `main`/docs 的時間快照；沒有宣稱各專案所有 feature 在同一個
  release 或同一模型上可互換。若要採用具體 API，先 pin commit/release，再做
  license、schema 和 isolated probe。
- 「更接近 Hermes/DeerFlow」不等於「模型能力更強」。Skill 只能改善路由、上下文、
  安全、驗證和 UX；模型、工具權限與 DSH runtime 仍決定實際任務上限。
- 不把 benchmark 題目/答案放入 Skill 或 prompt；研究素材只保存來源 URL、bounded
  摘要與可驗證的設計結論。
- **唯一下一個高優先事項：** 以目前 live image 與保留的 pre-bundle image
  做同模型、同任務、隔離 workspace 的 matched A/B，量測 native Skill 選擇、
  成功率、guard/finish reason、token 與耗時。只有出現可重複的真實差距，才修訂
  現有 Skill 或考慮 P2 repo-map/data-media Skill；不應平行增加外部 runtime。

## 主要一手來源索引

為方便審閱，以下只列本報告實際引用的官方入口；所有結論都應回到上文相應
段落的直接連結核對。

- [Hermes Agent repo](https://github.com/NousResearch/hermes-agent) · [hub Skill](https://github.com/NousResearch/hermes-agent/blob/main/skills/autonomous-ai-agents/hermes-agent/SKILL.md) · [skills guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/guides/work-with-skills.md) · [agent loop](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/agent-loop.md) · [prompt assembly](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/prompt-assembly.md) · [compressor source](https://raw.githubusercontent.com/NousResearch/hermes-agent/refs/heads/main/agent/context_compressor.py)
- [DeerFlow 2.0 repo](https://github.com/bytedance/deer-flow) · [public skills](https://github.com/bytedance/deer-flow/tree/main/skills/public) · [summarization](https://github.com/bytedance/deer-flow/blob/main/backend/docs/summarization.md) · [CHANGELOG](https://github.com/bytedance/deer-flow/blob/main/CHANGELOG.md) · [AGENTS](https://github.com/bytedance/deer-flow/blob/main/AGENTS.md)
- [OpenHands SDK](https://docs.openhands.dev/sdk/index) · [skills](https://docs.openhands.dev/overview/skills) · [security](https://docs.openhands.dev/sdk/guides/security) · [file agents](https://docs.openhands.dev/sdk/guides/agent-file-based) · [architecture](https://docs.openhands.dev/sdk/arch/sdk)
- [SWE-agent](https://github.com/SWE-agent/SWE-agent) · [mini-SWE-agent](https://github.com/SWE-agent/mini-swe-agent) · [default loop](https://raw.githubusercontent.com/SWE-agent/mini-swe-agent/main/src/minisweagent/agents/default.py) · [LiteLLM adapter](https://raw.githubusercontent.com/SWE-agent/mini-swe-agent/main/src/minisweagent/models/litellm_model.py)
- [Aider repo](https://github.com/Aider-AI/aider) · [config](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/config/aider_conf.md) · [repo map](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/repomap.md) · [history](https://github.com/Aider-AI/aider/blob/main/aider/history.py) · [modes](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/usage/modes.md)
- [OpenAI Codex](https://github.com/openai/codex) · [sample skills](https://github.com/openai/codex/tree/main/codex-rs/skills/src/assets/samples) · [agent loop article](https://openai.com/index/unrolling-the-codex-agent-loop/) · [Agents SDK guardrails](https://github.com/openai/openai-agents-python/blob/main/docs/guardrails.md)
- [OpenClaw skills](https://github.com/openclaw/openclaw/blob/main/docs/tools/skills.md) · [CLI](https://github.com/openclaw/openclaw/blob/main/docs/cli/skills.md) · [compaction](https://docs.openclaw.ai/compaction) · [Workshop](https://docs.openclaw.ai/tools/skill-workshop.md) · [subagents](https://docs.openclaw.ai/tools/subagents)
