# XDSH／Hermes 效率核查與修復（2026-09-05）

## 同日追加：生產互動 session 的長上下文根因

前一輪 fresh-session A/B 能排除「XDSH 架構固定慢十倍」，但不能代表累積多日的
Telegram session。後續只讀核查生產 `xdsh-telegram`（未查看或干預獨立科學長任務）
確認另一條更強的歷史相依根因：近期 Ark generation 的模型可見 request surface 約
143K–603K 字元，個別 generation 有 5–7 次 `TIMEOUT`，卻沒有成功的原生壓縮生命週期。
生產 terminal turn 的耗時中位數約 293 秒、P95 約 2,998 秒、最大約 4,677 秒；近期
DSH 初始化僅約 205–307 ms，首個任務事件卻可達 101–303 秒以上。

rc.2 官方源碼確認，每個 step/retry 會重建並重送當前完整模型可見 surface；預設
300 秒 stream idle 會成為 `TIMEOUT`，而 retry 可再次送出相同大 prefix。其 token
meter 的未錨定估算固定為四字元一 token，官方明確指出 CJK/JSON 會嚴重低估。因此
舊有 70% 比例即使已配置，也可能沒有及時觸發。這不是 Telegram 傳送慢，亦不是
runtime cold start。

修復將生產互動策略改為 20% warning、50% 或 64K token（取較低）觸發、8% retain、
20% 外層目標；成功的 structured compaction lifecycle 才算壓縮完成，否則安全換代。
stream idle 提高到 900 秒只負責容忍健康慢流，`TIMEOUT` 本身不再重試，600 秒真停滯
guard 仍會保留部分輸出並停止死任務。這一追加結論取代下文「本輪不調低 70% 門檻」
的當時決策；fresh A/B 數據本身仍有效。

## 結論

這輪實測**不支持「XDSH 在相同條件下固定比 Hermes 慢 10 倍」**。受控的同模型、
同提示、全新工作區測試呈現兩個更具體的事實：

1. 無工具短任務的冷／熱波動可超過 10 倍，而且 XDSH、Hermes 兩邊都會發生；
2. 同一個 10 次檔案工具調用任務中，XDSH 是 26.233 秒，Hermes 是 152.429 秒，
   XDSH 本次快約 5.8 倍，兩邊都正確完成。

不過，使用者觀察到的「某些回合慢 10 倍以上」**完全可能真實發生**。本輪找到兩個
可重現的原因：

- XDSH 把「模型首個事件慢」誤當成「DSH runtime 冷啟動失敗」，到期後關閉健康
  runtime 並重跑整個請求；歷史上已有 6 個約 99–113 秒後以
  `DSH_COLD_START_TIMEOUT` 結束的本地模型回合；
- 同一 chat 有長任務時，新訊息會進入可靠佇列。近 30 天 31 個已開始的排隊項目，
  queue-to-start 中位數約 197.5 秒、P95 約 1,670.3 秒、最大約 2,156.9 秒。這是
  等待時間，不是模型執行時間，但在 Telegram 上會被感知成總延遲。

第一個問題已在 runner 邊界根治；第二個問題保留可靠語義，但後續效能報告必須將
排隊等待和實際執行分開。

## 方法與隔離

- 實際部署：3090 上的 XDSH `0.1.1-rc.2`／DSH `0.1.1-rc.2`，以及官方 Hermes
  `v2026.8.18`；兩者都使用 `ark-code-latest` 的 loopback LiteLLM 路由。
- 受控測試使用獨立 home、session 和工作區，不經生產 Telegram、不讀取或複製
  Telegram token/API key，也不掛載生產 session。
- 歷史核查工具只在記憶體中正規化並 SHA-256 雜湊 prompt；輸出只有 hash、長度、
  時間和聚合計數。它拒絕保留 runtime 路徑，且不輸出 prompt、answer、tool
  argument/result、chat ID 或 session ID。
- 正在運行的本地模型長程科學壓測保持原狀；受控 A/B 使用 ARK，避免搶占 3090 GPU。
- Hermes 的策略核查以已安裝官方映像內的 Python source 為一手資料；沒有修改
  Hermes。

## 測試結果

| 案例 | XDSH | Hermes | 判讀 |
|---|---:|---:|---|
| 無工具，冷樣本 | 87.482 s | 91.972 s（agent） | 同量級；provider 冷／熱狀態主導 |
| 無工具，相同 prompt 熱樣本 | 2.835 s | 6.978 s（agent） | 兩邊均出現 >10× 冷熱差；非 XDSH 固有倍率 |
| 8 檔批量讀、求和、寫入、驗證 | **26.233 s** | **152.429 s** | 兩邊均 4 次模型步驟、10 次工具調用並通過；XDSH 本次約快 5.8× |
| LiteLLM Anthropic Messages，兩次順序樣本 | 50.943 s／0.861 s | 不適用 | 首次與熱樣本差異極大 |
| LiteLLM OpenAI Chat Completions，兩次順序樣本 | 71.091 s／5.524 s | 不適用 | 沒有證據顯示 Anthropic 鏈路固定慢 10× |

上述是診斷樣本，不是排行榜。樣本量仍不足以估算穩定的 provider P50/P95；它能
排除「固定 10 倍架構劣勢」，並足以重現錯誤 timeout 邊界。

歷史內容安全匹配在 30 天內找到 XDSH 110 個 terminal turns、Hermes 12 個
terminal turns，但精確 prompt hash 配對為 0。因此不能把兩邊不同的既有任務拿來
做因果速度結論。

## 實際設定並非完全相同

核查時，XDSH 當前 Telegram session 明確選擇 `reasoning=medium`；Hermes 的
Telegram session 使用 `volc-coding/ark-code-latest`，沒有顯式 reasoning override，
沿用 provider default。兩邊的 system prompt、工具 schema、記憶內容、壓縮點和
排隊狀態也屬產品狀態，不能由「模型名稱相同」推導為「上下文完全相同」。

這不否定使用者的體感；它說明下一次比較必須固定：route、reasoning、fresh/warm、
prompt hash、輸入 token、工具集、queue wait、執行時間和成功條件。

## 根因與修復

舊的 `DshRunner.run()` 對兩個不同階段共用 `cold_start_timeout_seconds`：

1. 建立 SDK/JSON-RPC runtime process；
2. 已成功建立 runtime 後，等待模型產生第一個 protocol event。

第二階段受模型排隊、長上下文、reasoning、provider 冷熱狀態影響，並不代表 runtime
啟動失敗。舊行為在首個事件超時時會關閉 runtime、重新送出完整請求；這既增加
延遲，也可能把一個健康慢請求變成 terminal error。

修復後：

- cold-start deadline 和 retry **只約束 runtime construction 與 SDK eager
  JSON-RPC initialization**；
- runtime 建立完成便立即發出 typed `RuntimeEvent`，Telegram 可以顯示「執行環境
  已就緒」，不用等模型首包；
- 等待模型事件由既有 provider stream-idle timeout、activity-aware run guard、取消與
  429 budget 保護，不再錯誤重啟整個 turn；
- `first_event_ms` 仍跳過 `RuntimeEvent`，繼續表示首個 task/model event，避免把模型
  延遲藏進漂亮但失真的 runtime 指標；
- 新增回歸案例：慢首包不得重建 runtime；真正 constructor timeout 仍只重試一次。

## Hermes 高效策略與移植決策

| Hermes 一手 source 顯示的策略 | XDSH 決策 |
|---|---|
| 穩定 system prefix + 多個 `cache_control` breakpoint | DSH/Anthropic 鏈路已保留 prompt cache marker 與 session runtime reuse；不為 RC2 改協議 |
| 明確要求模型批量發出獨立工具調用 | 已有 runner-neutral direct-execution policy，預設最多 4 個 concurrency-safe calls |
| 依 path read/write 衝突切成 parallel/sequential segments | DSH scheduler 負責底層執行；XDSH policy 僅允許明確 concurrency-safe 的 read-only batch，副作用保持 serial |
| 壓縮長 context，避免每一步重送無效歷史 | XDSH 已在 60% warning、70% native trigger、16% retain 運作；本輪沒有在缺乏品質 A/B 的情況下直接照搬 Hermes 50% |
| 初始化探測 fail-open，避免非必要 probe 阻塞主流程 | XDSH 的模型 discovery/doctor 與 task runner 已分離；本輪進一步把 runtime-ready 和 model-first-event 解耦 |
| provider API retry 有界 | XDSH 已有 429 pacing/cooldown、3 次 structured retry budget，且不在工具可能產生副作用後重播整個 task |

可直接移植而且不降低安全／可靠性的項目已採用。沒有採用以下捷徑：關閉 durable
queue、放寬容器隔離、移除 audit/guard、把 RC2 改成 OpenAI-compatible，或為了速度
自動重播可能已有副作用的工具回合。

## 驗證與後續門檻

本地修復門檻：

- `700 passed, 2 skipped`；兩個 skip 都是本機 sandbox 禁止 loopback listener；
- Ruff 全綠；
- mypy 對 145 個 source/test files 全綠；
- 效率歷史核查器 3 個隱私／配對單元測試通過；
- runner 慢首包、constructor timeout、SDK eager start 測試通過。

遠端 RC2 候選 cold probe 3/3 通過，初始化 206–380 ms、零重試；官方
one/multi/tool/cancel smoke 全部通過。相同映像已切換至生產，health、heartbeat、
版本與零重啟檢查通過，舊映像保留一個明確 rollback tag。更大的性能聲明應在長程
科學壓測結束、GPU 空閒後，以本地模型各至少 10 個 matched samples 報告 queue
wait、runtime startup、model-first-event、total execution、tokens、steps、tools 和
success 的 P50/P95，而不是使用單次 Telegram 體感。
