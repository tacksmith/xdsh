# Telegram 進度積壓導致「小任務幾十分鐘」

## 已核實的根因

只檢查 3090 的互動 `xdsh-telegram`，不讀取或更動另一個長程測試實例。
生產當時使用 2026-09-06 response-latency 候選，image
`sha256:605bd5351be91907a2be8c4bf925360333242db80b77b347dd9b535b16dfd909`，
healthy、零重啟，確實已有 120 秒 stream-idle、2 秒 progress 與 4K 冷啟動
hydration 修正。不能再把故障解釋成「舊版未部署」。

2026-09-06 最新完成的互動任務 `0ce2709a`，帳本與官方 session JSONL 對齊：

| 測量 | 實際值 |
|---|---:|
| 外層任務時間 | 3,178.286 秒（52 分 58 秒） |
| 官方 `turn/start → turn/end` | 737.834 秒（12 分 18 秒） |
| 官方完成到外層完成 | 2,435.283 秒（40 分 35 秒） |
| 第一個模型活動 | 25.910 秒 |
| 模型／步數／工具次數 | `deepseek-v4-flash`／35／47 |
| `tool-call-chunks`／`text-chunks`／`assistant/chunk` | 707／104／372 |
| 官方 retry／compaction 事件 | 0／0 |
| 建立最終 outbox 後至主要答案送達 | 1.413 秒 |

以上事件類別可能描述同一個模型串流的不同層，不能相加當成模型 token 數。
工具大多不足一秒，最慢約 5.22 秒；DSH 的十二分鐘仍含 35 輪模型執行，
不能宣稱修正傳送層就會讓此類任務幾秒內完成。

相鄰的 `cb2f004c` 則是 Ark 任務，1,623.920 秒、32 次工具、`TIMEOUT`；
因此不同任務必須按實際路由和階段分析，不應把所有案例都叫作 Ark 長上下文。
另一個短標記任務 `e8995a51` 為 26.676 秒。

第一個只讀復現斷言是 `outer_finish - native_finish < 30 seconds`，
實際 2,435.283 秒，失敗。最終 outbox 直到外層結束才建立，所以四十分鐘
不是最後一次 `sendMessage` 花掉的，也不是背景 review 在阻塞答案。

## 程式層機制

1. `_consume_events()` 對每個 SDK 活動／文字 chunk 同步等待 progress HTTP。
2. 節流時間戳在 HTTP 開始前取樣；網路完成後卻仍保存舊時間戳。
3. 當 HTTP RTT 大於兩秒節流區間，每次回來節流都已失效，下一個 chunk
   又觸發一次 edit。降低 interval 不能治本，反而更容易撞上這個条件。
4. DSH 在背景繼續工作，通知排進 SDK adapter queue；Telegram 消費端逐個
   等待舊畫面，最終完成事件和答案也被排在後面。

這是 XDSH 外層的 backpressure bug，不是 DSH 官方 API 限制。
先前獨立 runner smoke 的秒級 TTFT，未覆蓋慢速 Telegram transport，
不足以證明互動 bot 的使用者端延遲已修好。

## 修正與邊界

- 單一 asynchronous publisher，以一個 dirty signal 合併到目前最新 renderer
  狀態，不建立每個 chunk 對應的網路任務或過時畫面佇列。
- Event consumer 保留每個結構化事件及持久 partial checkpoint；只放棄過時的
  UI 中間畫面，**不丟棄模型文字、工具或完成事件**。
- edit 節流從 HTTP 完成時計算，遵守結構化 `Retry-After`。稀疏 Todo／保護
  狀態仍可立即要求更新；實際發送由同一 publisher 合併。
- 最終答案、錯誤和取消後部分答案進 durable outbox，不等待 progress I/O。
  答案送出後，publisher 最多收尾 15 秒；shutdown 立即取消。
- 加入不含正文的最大事件滯後時間與 progress request 次數 log，便於再次
  分辨模型慢、通知消費慢和 Telegram 送達慢。
- 保留現有壓縮、token／工具／重試／無活動守衛；不調高 timeout 掩蓋此故障，
  不改任何模型選擇，不停止 GPU、網關、Hermes 或長程測試。

## 對照測試

同一個完整 `TelegramService` probe，200 個文字 chunk、模擬每次 HTTP 三秒：

| 鏡像 | Progress edits | 模擬答案時間 | 判定 |
|---|---:|---:|---|
| 原生產 response-latency 鏡像 | 203 | 612 秒 | 復現失敗 |
| backpressure 修正候選 | 1 | 6 秒 | 通過 |

該故障場景的模擬時間減少 102 倍，**不是實際模型推理加速 102 倍**。
若只移除歷史任務的已確認 40 分鐘額外積壓，總時間約可由 53 分鐘回到
12 分多鐘（約 4.3 倍）；這是階段分解的估算，不是重做原任務的 A/B 結果。

新增五個回歸案例：阻塞 progress 時完成／例外／取消仍保存並送出答案、
三秒 RTT 的大量 chunk 合併、429 cooldown 下不重播並準時恢復。
本機最終完整測試 712 通過、2 項 loopback 因沙箱略過；這兩項以允許 loopback
的測試執行補跑，2/2 通過。Ruff 與 `mypy src` 通過。

重跑（每次使用未存在的隔離 root）：

```sh
PYTHONPATH=src .venv/bin/python -m pytest -q tests/unit/test_telegram.py
PYTHONPATH=src .venv/bin/python deploy/docker/preflight-progress-backpressure.py --root /tmp/xdsh-progress-check
```

`--model <gateway-alias>` 另外使用真實官方 DSH／LiteLLM 加三秒延遲的假
Telegram adapter；永不連生產 Bot，不掛載使用者 workspace，不列印模型正文。
部署與實際 online probe 結果見 `HANDOFF.md` 最新條目。

## 擴大到七天歷史後的修正結論

使用者要求不能只依賴一個案例，因此再對齊最近七天的完整互動帳本與官方日誌：
114 筆紀錄中，110 筆為 completed/failed/cancelled，4 筆 unknown 不當成
完整執行時間。110 筆中有 24 筆超過十分鐘，涵蓋本地 Qwen 與 Ark／DeepSeek。
短提示可能是大型工作之後的「繼續」，不能只用提示字數判定工作複雜度。

104 筆可唯一對齊原生完成事件；完成後延遲中位數為 5.15 秒，只有
`0ce2709a` 超過一分鐘。所以進度積壓是最新案例的主要根因，**不是所有
歷史慢任務的唯一原因**。例如：

| 歷史任務 | 外層／原生秒數 | 原生證據 |
|---|---:|---|
| `ccd60e12`（Ark） | 2775.6／2751.2 | 4 次 TIMEOUT retry；單 step 最長 1005.1 秒 |
| `688a2158`（Ark） | 3957.6／3941.2 | 41 steps、43 tools、1 次 TIMEOUT retry；最長 step 624.3 秒 |
| `b488d831`（本地 Qwen） | 2017.4／同一原生慢任務 | 30 tools、1 次 TIMEOUT retry；最長 step 610.5 秒 |
| `cb2f004c`（Ark） | 1623.9／大部分時間在原生執行 | 32 Bash、1 次 TRANSPORT retry，最終 TIMEOUT；最長 step 601.9 秒 |

最新程式已排除 TIMEOUT 重播、互動 stream-idle 120 秒、4K 冷恢復與
64K/50% 原生壓縮門檻。TRANSPORT 仍屬有界可恢復錯誤；不能宣稱一切網路
重試已關閉。任務 step 時間含模型生成與工具時間，不等於純 TTFT；已觀察到
單 step 大量輸出，不能把所有長 step 都稱為無活動停滯。現有資料也不能把
`usage.inputTokens`（可能不含 cache）當成完整可見上下文或精確 prefill 工作量。

另外，隔離 smoke 的舊提示「Remember the opaque marker」讓模型誤走
長期存檔：4 Bash、1 Skill、1 Write，未在 180 秒內完成。現在 runner-neutral
策略明確區分會話內直接回答與需要明確範圍／批准的 durable memory；
smoke 明確禁止工具和持久化，且發現任何工具呼叫即失敗，避免從檔案取回答案
而假稱 session 續話通過。這不是縮短 timeout 或放寬驗收。

最終 candidate `20260907c` 的真實 Ark 四項 smoke：one_task 6.025 秒、
兩轮 context-only continuation 合計 3.450 秒、tool 3.768 秒、cancel 案例
8.644 秒（含等工具啟動，不是單獨取消 RTT），全通過。

同一個完整 TelegramService＋真 DSH＋三秒假 Telegram 傳送 probe：

| 模型 | 首模型事件 | 主要答案送出 | progress 編輯數 |
|---|---:|---:|---:|
| Ark | 4.967 秒 | 8.026 秒 | 2 |
| 本地 Qwen | 0.513 秒 | 3.260 秒 | 1 |

两條路由冷初始化均約 0.29 秒。早期 candidate 的 Ark 同題樣本也曾為
43.805–59.756 秒，DeepSeek 樣本 61.917 秒；樣本數少、上游負載與策略版本
不同，不從中宣稱固定倍數加速。最終結果證明此完整產品測試已不再隨進度
chunk 數線性累積網路耗時，不等於任何長上下文／多步真實任務都保證秒級。
本輪沒有重新執行同題 Hermes benchmark，沒有宣稱已追平 Hermes。

## 部署驗收補充

首次切換保留舊日報進程時，舊 poller 的 lifetime state lock 仍有效；新
容器因共用原狀態根目錄而正確拒絕啟動。已停止失敗候選並恢復原 bot，
沒有刪鎖或以雙 poller 繞過保護。之後建立約 65MB 的獨立靜止狀態檢查點，
以明確 state mount 重試，同一修復 image 通過新心跳、healthy、零重啟三項
驗收。新增鎖／checkpoint 回歸測試；原日報程序與獨立長程實例均保留。
活躍 state 根和專用啟動腳本、回滾的資料合併注意事項記在 HANDOFF。
