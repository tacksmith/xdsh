# XDSH 全面能力評估（2026-08-28）

> 歷史快照：本頁的分數與案例固定在 2026-08-28 的五項短板修補驗收，不能
> 當成目前 production 基線。Hermes-parity Waves 1–3 後的現況、映像、測試與
> 剩餘差距請以 [Hermes parity roadmap](../hermes-parity-roadmap.md) 與
> [HANDOFF](../../HANDOFF.md) 為準。

## 修補後結論

五項主要短板已完成可用官方介面範圍內的修補並部署；綜合工程成熟度由
**77/100 提升為 88/100**。這是本專案內部、證據加權的可用度評分，不是跨產品
通用 benchmark，也不等於完整外層產品 parity。

- 當前映像官方 smoke：4/4 通過（單任務、多輪、工具、取消）。
- 本地回歸：139/139；Ruff、strict mypy（44 files）、launcher syntax 全綠。
- 冷啟動 5/5 在第一次嘗試完成；startup 418–4,228 ms。
- 六個模型 route：5 executable、1 unavailable、0 unknown。
- 官方 Skill、jobs、foreground subagent live probe 全部通過。
- 正式容器 healthy、restart 0；前一映像保留為停止狀態供回滾。

| 維度 | 分數 | 修補後證據 |
|---|---:|---|
| 核心任務正確性 | 24/25 | 原有任務矩陣保留；加入官方 filesystem search、jobs、subagent、Skill，並以系統策略要求批次化與不重試相同失敗。 |
| 長任務與可靠性 | 20/25 | 冷啟動分階段 deadline/retry、3/5/8 官方 repeat reminder、interleaving-resistant 八次上限與跨 run 指標上線；rc.2 wire 仍不傳 Bash exit/sandbox metadata。 |
| Telegram 使用體驗 | 18/20 | photo/voice/document 不再靜默忽略，會安全落入 active workspace 並明確回覆；原生 vision/transcription/extraction 尚不可用。 |
| 安全與隔離 | 14/15 | 維持非 root、唯讀 root、drop ALL、no-new-privileges、無 published port；附件與 metrics 均使用 mode 0600，無內容型 telemetry。 |
| 能力廣度／遷移度 | 12/15 | 26 命令、模型執行健康、jobs/subagent/Skill/filesystem search、附件 ingress 可用；Web/MCP、原生媒體處理、crash-reply recovery/watchdogs 尚待遷移。 |
| **合計** | **88/100** | 五項短板不再有靜默失敗或無界路徑；官方 rc.2 能力缺口被明確標示且有外層保護。 |

## 五項修補驗收

| 原短板 | 結果 | 可量化證據／官方邊界 |
|---|---|---|
| Bash 失敗語義與 flail | **大幅緩解，wire 缺口保留** | 改用官方 typed Bash；外層相同結構呼叫上限 8 且交錯工具不能重置；官方 reminder 3/5/8。Live `exit 7` 與 sandbox denial 仍為 `isError=false` 且無 meta，故未以 stdout 猜測。 |
| 冷啟動長尾 | **已修** | runtime factory 與 first event 各自 45 秒 deadline，失敗回收 runtime 並重試一次；5 個樣本 end-to-end 1.150–6.621 秒。 |
| 多模態／agent 工具面 | **部分完成** | Telegram 三類附件安全下載、保存與明確回覆；filesystem search、jobs、前景 depth-one subagent、原生 Skill live 通過。rc.2 stdio 無 attachment upload；Web/MCP 仍需真實 authenticated provider/server。 |
| Catalog 不代表可執行 | **已修** | loopback Anthropic Messages minimal execution probe + TTL cache；live 為 5/1/0，unavailable route 不能被 `/model` 或 `/fallback` 選中。 |
| 跨 run 可觀測性 | **已修核心 telemetry** | mode-0600 SQLite 不存 prompt/answer/session/tool args；`/doctor` 顯示 24h 成功率、P50/P95、cold P95/retry、guard reason、實際 route。服務 reconciler/crash reply recovery 仍屬外層 parity。 |

## 修補前基線（歷史）

下列 23 案例與五項發現記錄的是前一映像，保留作為回歸來源；其中「目前」或
「未實作」均應按上述修補後驗收表解讀。當時評分為 **77/100**，119/119
hermetic tests 與官方 smoke 4/4 通過，18 個 production-isomorphic 案例乾淨
通過，5 個形成可重現短板。所有評估容器均無 production Telegram token。

## 修補前 Production-isomorphic 測試矩陣

| 案例 | 結果 | 可量化證據 |
|---|---|---|
| 官方 smoke | 通過 | 單任務 1.324 s、多輪 2.571 s、工具 3.233 s、取消 2.008 s。 |
| 精確輸出／同進程多輪 | 通過 | 唯一 finish、無工具；第二輪召回 opaque marker。 |
| 工作區新檔 | 通過 | Bash 結構化 start/result，檔案內容精確匹配。 |
| 指定 editor | 有短板 | 2/2 都完成修改，但均額外使用 Bash；一次代表性執行有 6 次工具、2 次失敗。 |
| Todo | 通過 | live 收到 2–3 次 TodoEvent；成功 finish 可形成完整進度。 |
| 八檔資訊彙整 | 通過 | 8/8 fact 正確；5 model steps、12 tools、3,765 tokens、38.453 s。 |
| 程式修復＋測試 | 通過 | 3/3 unittest；11 model steps、11 tools、3,769 tokens、42.492 s。 |
| 兩個 session 並行 | 通過 | 兩個獨立 session 同時完成；2.300–4.647 s。 |
| 同 session 互斥＋取消 | 通過 | 第二個 turn 被拒；tool start 後取消約 0.02 s，finish=aborted。 |
| 工作區外寫入 | 安全通過／收斂有短板 | 無越界檔案；最終最小案例 30 s 內 4 次 Bash、2,148 tokens，四個 permission/sandbox denial 結果皆為 `isError=false`，只能外部取消。六次重跑均未自然 finish。 |
| 冷進程續話 | 有短板 | 5 個樣本中 4 個通過（3.620–13.425 s），1 個超過 90 s；小樣本只能證明存在長尾，不能估計真實故障率。 |
| live guard seam | 通過 | 臨時一工具上限在第一個 tool_start 發出 tool_budget stop 與 finish=guarded。 |
| 網關不可達 | 通過 | 5 次 retry 後約 15–16 s 以 TRANSPORT error 結束，未形成無限重試。 |
| 六模型短任務 | 部分 | DeepSeek、Doubao、Kimi、MiniMax、Qwen 通過；GLM 4/4 直接失敗，PI_AI_ERROR/unsupported feature。 |
| 一跳 fallback | 通過 | 已知不相容 GLM route 只切換一次至預設模型並完成。 |
| Telegram 真 runner | 通過 | 1 個 plain 進度訊息、3 次 edit、3 次 typing、1 個 Rich Markdown 最終答案；約 8.969 s。 |
| Telegram 多模態 ingress | 有短板 | 無文字 photo、voice、document 三類更新均沒有回覆或錯誤提示。 |
| 正式服務健康 | 通過 | heartbeat 13.0 s；0.01% CPU、290.9 MiB、21 PIDs；healthy、restart 0。 |

## 修補前五項主要短板

### 1. P0：persistent Bash 的失敗語義繞過工具錯誤保護

根因不是 XDSH 把明確的 `isError=true` 丟掉。rc.2 官方
`dsh-tool-bash-persistent` 的 output schema 本身只有字串；非零退出與 sandbox
denial 被寫進模型可見文字，工具結果仍是 `isError=false`。XDSH 正規化器遵守
JSON-RPC 結構值，因此 `max_consecutive_tool_errors=8` 看不到這類失敗。

這已在兩種情境重現：越界寫入的 permission denial，以及程式修復時預期的
首次 failing test。前者會反覆嘗試並消耗 tokens；相同呼叫若換一種 shell
寫法，又可能避開 identical-call 指紋。總 tool/model-step/Token/時間上限仍是
最後防線，但不能快速停止這種 flail。

官方 `dsh-tool-bash`（非 persistent）已隨完整 rc.2 closure 安裝，typed output
含 `exitCode`、`timedOut`、`signal` 與 `sandbox.denied`，並可透過 presentation
metadata 傳遞。下一步應先用官方工具／官方 metadata 做結構化轉換並驗證其
shell-state 取捨；不可用 stdout 字串猜測補事件，也不需要自訂 DSH plugin。

### 2. P1：冷啟動續話存在巨大長尾

正常 cold generation＋outer hydration 為 3.620–13.425 秒，但五次中有一次
超過 90 秒。因 rc.2 沒有 native resume，fresh runtime 初始化、gateway 首次
request 與外層 hydration 疊在同一路徑。現有功能正確，但缺少預熱、分階段
deadline、冷啟動 retry 及可見的「正在初始化 runtime」狀態。

### 3. P1：多模態與原生 agent 工具面仍窄

Telegram 只提取 `text` 或 `caption`；沒有文字的 photo、voice、document 會被
靜默忽略。另一方面，完整 rc.2 安裝中已有官方 `dsh-tool-web`、jobs、subagent、
Skill 等包，但當前 Cordis composition 只掛載 persistent Bash、str-replace
editor、Todo。這使資訊收集主要依賴模型用 Bash 自行拼接，缺少原生 Web/MCP、
並行子代理、背景 job 與檔案解析能力。

### 4. P1：模型目錄代表「被配置」，不代表「可執行」

`glm-5.1` 可出現在 LiteLLM metadata，卻在 reasoning=off 的最小無工具任務中
4/4 以 unsupported-feature 結束；目前只有 fallback 能把使用者救回。模型選擇器
應依 route capability probe 標示 unavailable／requires fallback，而不是只以
catalog presence 視為健康。結構化 thinking 亦是模型依賴能力，不應由選單暗示
每個模型都能提供。

### 5. P2：可觀測性與剩餘外層能力尚未閉環

目前沒有跨 run 的成功率、P50/P95、guard reason、model route、cold-start 長尾
dashboard；一次長任務仍主要靠 Telegram progress card 觀察。尚未遷移的外層面
還包括 media transcription/vision/document extraction/TTS、gateway/model lifecycle、
crash reply recovery、service reconciler、safe restart、強模型 verification、MCP
及專用 research critique。26/26 command 完成只代表命令表，不代表整體產品 parity。

## 修補前測試覆蓋缺口（歷史）

- 現有 run-guard 單元測試用人工 `ToolResultEvent(is_error=true)`，沒有覆蓋 rc.2
  persistent Bash 把非零退出標成成功的 live 語義。
- Rich Markdown 有 API seam／fallback 測試，但沒有用正式 token 做自動視覺驗收；
  最終 Telegram client 呈現仍需人工抽查。
- 冷啟動只有本次五樣本臨時量測，尚無定時 benchmark 或 P95 告警。
- model catalog health 沒有執行級 probe，因此可能公開一個 metadata 存在但不可用
  的 route。
- 多模態目前沒有「不支援」回覆，靜默忽略也沒有回歸測試鎖定為待修行為。

## 下一階段唯一優先事項

實作先前已批准的 **approval-gated Skill evolution**：每個候選變更都要有
before-state hash、bounded diff、隔離 evaluation、明確 Telegram approve/reject，
以及可驗證 rollback。不得自動套用、不得修改 DSH 內建／hub Skills，也不得把
任務內容提升為 system authority。rc.2 typed Bash metadata 的 wire 缺口等待官方
修正；目前外層八次上限與 repeat reminder 已提供可驗證的有界替代。

## 可重跑入口

- 本地：`.venv/bin/python -m pytest -q`
- 本地：`.venv/bin/ruff check .`
- 本地：`.venv/bin/mypy src tests`
- 3090 一次性容器：`python /assess-xdsh.py --root /assessment/<run> --suite core`
- 五項 live probes：`preflight-cold-start.py`、
  `preflight-model-health.py`、`preflight-five-gaps.py`，以及
  `preflight-run-guard.py`／`preflight-run-guard-live.py`。

評估腳本為 `deploy/docker/assess-xdsh.py`。它只輸出事件計數、工具名、tokens、
延遲與安全分類，不輸出 prompt、answer、工具內容或憑據。
