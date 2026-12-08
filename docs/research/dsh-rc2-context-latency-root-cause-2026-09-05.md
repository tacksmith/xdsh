# DeepSeek Harness rc.2 上下文重送、壓縮與 300 秒超時查核

## 結論先行

對 DeepSeek Harness（DSH）`0.1.1-rc.2` 而言，「長上下文反覆重送，首個
stream event 撞上 300 秒 idle timeout，然後再以同一份長上下文重試」這條
根因鏈，在官方實作機制上成立：

1. 每個 agent step 都重新從 session 派生**當前完整的模型可見 surface**，連同
   system prompt 與 tools 送給 provider。這不是只送本輪增量；但也不是重送未經
   處理的整份 JSONL 原始日誌，因為已被 replacement／compaction 遮蔽的節點不再
   模型可見。
2. `llm-pi-ai` 的 `streamIdleTimeoutMs` 預設是 `300_000` ms。它是每次等待下一個
   iterator event 的無進展上限，不是整個任務的總 wall-clock timeout；首個 event
   之前同樣受此上限約束。
3. timeout 會規範化為 `TIMEOUT`。pi-ai SDK 內部重試被設為零，但 DSH 的外層
   `dsh-llm-retry` 預設把 `TIMEOUT` 視為可重試，首次失敗後最多再試五次。每次
   retry 都重新派生並送出當前完整 surface。
4. `compaction-basic` 的預設壓力門檻是 context window 的 80%，近期保留預算是
   context window 的 16%，且只在 `auto=true` 並已正確組裝服務時於 pre-step 自動
   執行。`TIMEOUT` 本身不會走 overflow compaction；overflow recovery 只接受
   `CONTEXT_WINDOW_EXCEEDED`。
5. rc.2 token meter 的 fallback 是固定 `4` 個 JavaScript 字元估 `1` token；官方
   文件明確指出它會嚴重低估 CJK 與 JSON schema。這會令 pre-step compaction 比
   真實模型壓力更晚觸發。rc.2 沒有可調的字元／token 密度設定。

因此，若六次 provider attempt 都在收到首個 event 前各等待滿 300 秒，單一 step
可約 `6 × 300 = 1,800` 秒（30 分鐘）沒有模型輸出，另加退避時間。這一數字是由
官方預設推導出的上界情境，不是對特定生產實例日誌的觀測。

治本不是單純把 timeout 加大，而是讓互動 session 的模型可見 surface 在發請求
前維持有界；timeout 調大只能避免慢請求被中途切斷，不能把大 prompt 的 TTFT 變成
秒級。

## 查核邊界與版本錨點

- 官方 release：[`dsh-v0.1.1-rc.2`](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.1-rc.2)。
- 該 release 對應 immutable commit：
  [`b150a551b8d465e31e418e1b2eaf5e79bbb7d28e`](https://github.com/deepseek-ai/deepseek-harness/commit/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e)。
- CLI 套件版本為 `0.1.1-rc.2`：
  [`apps/cli/package.json` L1-L15](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/apps/cli/package.json#L1-L15)。
- `llm-pi-ai` 套件亦為 `0.1.1-rc.2`，依賴 `@mariozechner/pi-ai ^0.82.1`：
  [`package.json` L1-L11](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/package.json#L1-L11)、
  [L44-L46](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/package.json#L44-L46)。
- 本文只使用以上 commit 的 DeepSeek 官方 GitHub 原始碼與 README。未登入或讀取
  3090、Telegram、憑據、運行日誌或任何遠端狀態。因此本文能確認**機制與高度
  吻合的根因鏈**，不能單靠公開源碼證明某個運行實例已實際走過這條鏈。

## 1. 每一步是否重送完整上下文

### 官方事實

`Agent.step()` 在 retry loop 的頂部呼叫 `session.deriveMessages()`，再把結果交給
`buildRequest()`：

- [`agent.ts` L313-L322](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/core/agent-loop/src/agent.ts#L313-L322)

`buildRequest()` 把完整 derived messages 設為本次 request 的 `messages`，同時帶上
system prompt 與 tools：

- [`agent.ts` L404-L486](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/core/agent-loop/src/agent.ts#L404-L486)

`deriveMessages()` 遍歷目前所有仍有效的 surface nodes；replacement 發生後會重建
derived surface，已被遮蔽的舊節點不再出現在模型輸入：

- [`session/src/index.ts` L667-L705](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/core/session/src/index.ts#L667-L705)
- [`session README` L67-L79](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/core/session/README.md#L67-L79)

官方 agent-loop README 亦以多步工具呼叫說明：後續 step 會重發累積歷史，而非僅送
新 tool result：

- [`agent-loop README` L82-L104](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/core/agent-loop/README.md#L82-L104)

`llm-pi-ai` 接到 request 後逐條轉換 `options.messages`；adapter 內沒有額外的隱式
上下文裁剪：

- [`llm-pi-ai/src/context.ts` L117-L160](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/context.ts#L117-L160)

### 精確判定

根因假設中的「整段上下文」應精確改寫為：**每個模型 step／retry 會重送當時完整
的模型可見 surface**。它包括當前未被遮蔽的 user、assistant、tool call/result 等
messages，以及 system prompt、tools／schema；它不包括 log-only event，也不包括
已被 compaction replacement 遮蔽的舊 surface。

這個語義足以解釋長 session 的線性放大：同一個使用者任務只要產生多個工具 step，
每一步仍要再次攜帶累積 surface。provider prefix cache 可能降低部分計算或計費，
但不改變 DSH 邏輯 request 仍含完整有效歷史這一事實。

## 2. token-meter 如何估算，以及為何會漏判 CJK／JSON 壓力

### 官方事實

rc.2 estimator 的固定常數是：

- `CHARS_PER_TOKEN = 4`
- 每個 block overhead 為 `4`
- 每個 role overhead 為 `4`

來源：[`estimate.ts` L11-L17](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/src/estimate.ts#L11-L17)。

各類內容的 fallback 計價包括：

- text／reasoning：`ceil(text.length / 4)` 加 block overhead；
- tool call：名稱與序列化 arguments 分別按字元數除以四；
- tool result：遞迴計價；
- 未知 block：`JSON.stringify(block).length / 4`；
- system prompt 與完整 tools schema：同樣採字元數除以四並加 overhead。

來源：[`estimate.ts` L23-L45](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/src/estimate.ts#L23-L45)、
[L52-L79](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/src/estimate.ts#L52-L79)。

token meter 並非永遠只靠字元估算。若能找到最近一次成功請求，而且 canonical request
envelope 相符、provider usage 足以作 anchor，它會採用 provider usage 加 surface delta；
否則整個 envelope 與 surface 回到 heuristic：

- [`token-meter/src/index.ts` L90-L133](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/src/index.ts#L90-L133)
- [`token-meter/src/index.ts` L202-L239](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/src/index.ts#L202-L239)

官方 README 明確列出 CJK text 與 JSON schemas 在「四字元一 token」規則下會嚴重
低估，並說明此 meter 沒有可調設定：

- [`token-meter README` L4-L31](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/README.md#L4-L31)
- [`token-meter README` L48-L52](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/README.md#L48-L52)

### 對本問題的推論

JavaScript `string.length` 計 UTF-16 code units，常見 BMP 漢字通常只增加一個 length，
之後又被除以四。純以 rc.2 heuristic 算，20 萬個這類字元在加入各種 overhead 前只
約估成 5 萬 tokens；這是程式公式的算術結果，不是對 Ark tokenizer 的實測值。

成功且 canonical envelope 相符的 provider usage 可以校正既有 anchor；但若大請求在
terminal usage 到達前 timeout，就沒有這次成功 usage 可拿來校正。因而 CJK／JSON-heavy
的互動 session 可能在模型實際承受很高壓力時，pre-step meter 仍認為尚未到壓縮門檻。

## 3. compaction-basic 的 threshold、retain、auto 與 overflow

### 3.1 預設值與比例語義

rc.2 預設：

| 設定 | 預設值 | 官方語義 |
|---|---:|---|
| `thresholdRatio` | `0.8` | 壓力壓縮門檻，按 context window 換算。 |
| `retainRatio` | `0.16` | 壓縮時近期 verbatim tail 的保留預算，按整個 context window 換算。 |
| `maxTokens` | `8192` | 摘要輸出上限；不是摘要輸入裁剪上限。 |
| `compactionRetries` | `1` | 壓縮後仍未收斂時允許的追加重試數。 |
| `maxOverflowRetries` | `1` | canonical overflow recovery 上限。 |
| `auto` | `true` | 註冊 pre-step pressure 與 request-error recovery listeners。 |

來源：[`compaction-basic README` L25-L41](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/README.md#L25-L41)、
[`config.ts` L18-L22](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/config.ts#L18-L22)、
[L63-L90](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/config.ts#L63-L90)。

比例會分別換算為 `floor(contextWindow × thresholdRatio)` 與
`floor(contextWindow × retainRatio)`；因此 `retainRatio` 的分母是整個 model
context window，不是 threshold，也不是「壓縮後總請求必定只剩 16%」。system prompt、
tools、summary 與不可分割單元仍會占用額外空間：

- [`config.ts` L124-L157](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/config.ts#L124-L157)
- [`region.ts` L83-L123](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/region.ts#L83-L123)

若 custom model 沒有明確容量，`llm-pi-ai` 的 fallback context window 是 `262,144`：

- [`llm-pi-ai/config.ts` L39-L59](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/config.ts#L39-L59)
- [`llm-pi-ai/config.ts` L409-L430](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/config.ts#L409-L430)

於是預設門檻是 `floor(262,144 × 0.8) = 209,715`，retain budget 是
`floor(262,144 × 0.16) = 41,943`。若「20 萬 token」是準確 meter 值，使用預設容量
時它只達 76.3%，本來就還沒觸發 80% pressure compaction；若它還是 CJK／JSON
heuristic 估值，與真實 tokenizer 的落差可能更大。這兩句是由官方參數推導，不是
官方對某個實例的結論。

### 3.2 `auto`、正常壓力與失敗行為

`auto=true` 才會裝上自動 listener。pre-step 先 measure，達門檻後可先執行已組裝的
tool-result pruner，再選最老的完整 surface units 作摘要並保留平衡的近期尾部：

- [`compaction-basic/src/index.ts` L116-L153](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/index.ts#L116-L153)
- [`compaction-basic/src/index.ts` L241-L308](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/index.ts#L241-L308)
- [`compaction-basic README` L8-L24](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/README.md#L8-L24)

壓縮不是免費的本地裁剪。官方 summarizer 會把待壓縮舊前綴的 messages，連同 system、
tools 與 compaction instruction，送進一次獨立 `ctx.llm.stream()`；`maxTokens` 只約束
摘要輸出：

- [`summarizer.ts` L68-L80](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/summarizer.ts#L68-L80)
- [`summarizer.ts` L104-L172](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/summarizer.ts#L104-L172)
- [`compaction-basic README` L91-L140](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/README.md#L91-L140)

pre-step 自動壓縮若在產生任何 replacement 前失敗，listener 只記 warning，原本 turn
繼續使用未縮減歷史。這意味著超大 session 第一次啟用壓縮時，summary call 本身也
可能先承受一次很長的 TTFT；若它 timeout，並不保證主請求已變小：

- [`compaction-basic/src/index.ts` L116-L153](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/index.ts#L116-L153)
- [`compaction-basic README` L126-L140](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/README.md#L126-L140)

`auto=false` 是 manual-only；它不會在 pre-step 自動壓縮。若無法解析 model capacity，
pressure path 會 warning 後繼續送完整歷史，而 canonical overflow recovery 仍可嘗試：

- [`compaction-basic README` L25-L41](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/README.md#L25-L41)

### 3.3 overflow recovery 不處理 TIMEOUT

request-error listener 只在 normalized code 為 `CONTEXT_WINDOW_EXCEEDED` 時進入
overflow recovery。它會繞過正常 threshold／retain，嘗試 pruner，再選最大可壓縮的
平衡 head；只有確實產生新的 durable surface replacement generation，才允許重試
原請求。非 canonical overflow、無變化、超過 recovery cap 或壓縮失敗，都保留原錯誤：

- [`compaction-basic/src/index.ts` L165-L207](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/index.ts#L165-L207)
- [`compaction-basic README` L8-L24](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/README.md#L8-L24)

所以 `streamIdleTimeoutMs` 造成的 `TIMEOUT` 不會自動改走 maximal overflow compaction。
它會由 retry policy 處理；若 surface 沒被其他機制改變，下一次仍是同一份大輸入。

## 4. `streamIdleTimeoutMs` 與 retry 的精確語義

### 4.1 300 秒是 per-read idle watchdog

`llm-pi-ai` 的預設 `streamIdleTimeoutMs` 是 `300_000`；設定必須為有限正數，且不能
超過 Node timer 上限：

- [`llm-pi-ai/config.ts` L40-L41](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/config.ts#L40-L41)
- [`llm-pi-ai/config.ts` L149-L167](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/config.ts#L149-L167)
- [`llm-pi-ai/config.ts` L359-L383](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/config.ts#L359-L383)

watchdog 只在一個 `iterator.next()` 尚未完成時倒數。收到一個 iterator event 後該次
timer 解除；等待下一個 event 時重新計時。consumer 自己處理 event 的時間不算 idle：

- [`timeout/src/index.ts` L105-L160](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/util/timeout/src/index.ts#L105-L160)

adapter 將 watchdog timeout 映射為 `LlmError` code `TIMEOUT`，caller abort 則維持
`ABORTED`：

- [`llm-pi-ai/src/adapter.ts` L301-L387](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/adapter.ts#L301-L387)

因此「300 秒流式超時」的準確說法是：provider iterator 連續 300 秒沒有交付下一個
event 時中止。它可能發生在第一個 event 前，也可能發生在中途兩個 event 間；它不是
「整個回答最多只能跑五分鐘」。iterator event 也不必等於 Telegram 已顯示的文字，
所以 UI 上無文字不等價於 watchdog 一定完全沒有被重置。

### 4.2 SDK 不重試，DSH 外層可以重試

`llm-pi-ai` 明確傳 `maxRetries: 0` 給 pi-ai SDK，讓每次 adapter call 只有一次 provider
attempt：

- [`llm-pi-ai/src/adapter.ts` L105-L122](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/adapter.ts#L105-L122)

DSH 的 provider retry policy 預設 `maxRetries=5`；預設 retryable codes 包含
`EMPTY_RESPONSE`、`RATE_LIMIT`、`SERVER`、`TIMEOUT`、`TRANSPORT`，退避從 500 ms
開始、單次最高 10 秒、jitter 10%：

- [`retry-policy.ts` L12-L22](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm/src/retry-policy.ts#L12-L22)
- [`retry-policy.ts` L127-L177](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm/src/retry-policy.ts#L127-L177)

實際 retry 由另行組裝的 `dsh-llm-retry` 在 failed-step waterfall 執行，不是 adapter
內部暗中執行：

- [`llm-retry/src/index.ts` L144-L194](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-retry/src/index.ts#L144-L194)
- [`llm-retry README` L4-L13](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-retry/README.md#L4-L13)

retry 決定返回後，agent 在同一個 step loop 回到頂部，再呼叫 `deriveMessages()` 與
`buildRequest()`。失敗 partial output 不加入下一次模型可見 durable history；除非下游
recovery 已產生 surface replacement，下一 attempt 基本上會重送同一 canonical
request：

- [`agent.ts` L319-L370](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/core/agent-loop/src/agent.ts#L319-L370)
- [`llm-retry README` L29-L46](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-retry/README.md#L29-L46)

若 `dsh-llm-retry` 已 mount 且未覆寫 policy，一次初始 attempt 加五次 retry，最壞的
純 idle 等待為約 30 分鐘；五段名義退避約為 `0.5+1+2+4+8=15.5` 秒，再受 jitter
影響。這正是「長時間像在執行、沒有模型輸出」的合理機制；但要用實例事件才能證明
當次確實重試了幾次。

官方 retry README 對「新編號 turn」的文字描述與 rc.2 `agent.ts` 實作有一處名詞
不一致；實作是在同一 `step()` 的 `while` 內 `continue`。本文不依賴 turn 編號，僅採
兩者一致的可觀測語義：**每次都是新的 provider attempt，並從 durable surface 重建
完整 request**。

### 4.3 compaction summary 的 retry 邊界

compaction summarizer 直接呼叫 `ctx.llm.stream()`；官方 retry 文件指出這種直接呼叫
本身是一個 adapter attempt，不會自動經 agent failed-step retry plugin。另一方面，
`compactionRetries=1` 允許 compaction backend 在摘要替換後仍未達目標時再做一次
收斂嘗試：

- [`summarizer.ts` L104-L172](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/summarizer.ts#L104-L172)
- [`llm-retry README` L29-L46](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-retry/README.md#L29-L46)
- [`compaction-basic README` L91-L140](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/README.md#L91-L140)

## 5. 根因鏈：已證實部分與仍需實例證據部分

| 判定 | 內容 |
|---|---|
| 官方源碼已證實 | 每個 step／retry 重送當前完整模型可見 surface。 |
| 官方源碼已證實 | `streamIdleTimeoutMs` 預設 300 秒，timeout code 為 `TIMEOUT`。 |
| 官方源碼已證實 | **若已 mount `dsh-llm-retry`**，省略 policy 時可對 `TIMEOUT` 再試五次，每次重建 request。 |
| 官方源碼已證實 | 預設 pressure threshold 80%；`TIMEOUT` 不觸發 overflow compaction。 |
| 官方源碼已證實 | fallback meter 以四字元一 token 估算，且官方承認 CJK／JSON 嚴重低估。 |
| 高可信推論 | 大 surface 令 TTFT 超過 300 秒後，同一大 prompt 最多反覆等待約 30 分鐘。 |
| 尚待實例證據 | Telegram 實例當時的 resolved capacity、實際 meter、compaction mount／events、timeout 次數與 retry policy。 |

要確認特定 XDSH Telegram 實例，不需要碰另一個長程任務實例；只需在互動實例核對
以下四類非敏感證據：

1. 每次 request 的 input／cache token 或 token-meter measurement，以及當前
   `contextWindow`。
2. `compaction/start|prune|summary|end` 是否出現；`auto`、threshold、retain 的 resolved
   設定為何。
3. `TIMEOUT` 與 `llm/retry`／`llm/retry-started` events 的時間戳和次數。
4. 當次 provider request 前後，durable surface replacement generation 是否改變。

### 5.1 生產 `xdsh-telegram` 實例補證（同日）

後續只讀核查已限定在 3090 的互動 Telegram container；獨立科學長任務 container
未被讀取、暫停或修改。核查只輸出時間、字元數、事件種類和聚合值，不輸出 prompt、
answer、tool arguments/results、chat/user/session ID 或任何憑據。

- 近期三個 Ark generation 的模型 request surface 約為 143,057、313,382 與
  603,076 字元，分別包含 20、63 與 153 次模型呼叫；另一次近期 generation 約
  90,856 字元。
- 兩個較大的 generation 分別出現 5 與 7 個結構化 `TIMEOUT`，卻沒有
  `compaction/start|summary|end` 成功生命週期。provider usage 的最大可見
  `inputTokens` 為 76,343；該路徑未提供 cache-read/cache-write 欄位，所以不能從
  usage 單獨還原每次完整 prefix 的精確 tokenizer token 數。
- 最近 39 個有 terminal 狀態的 Telegram turn，執行時間中位數 293.494 秒、P95
  2,997.684 秒、最大 4,676.731 秒；近期 Ark 首個任務事件多次落在約 95–370 秒，
  其中有 300 秒附近樣本。
- 相同時段 DSH runtime 初始化約 205–307 ms，outbox 亦能正常送達。這排除了「容器
  cold start」和「Telegram 發送失敗」作為主要解釋。
- 運行中映像沒有顯式覆寫 compaction/stream-idle 環境值，因此沿用當時程式的
  262,144 window、70% threshold、16% retain 與 300 秒 stream idle defaults。

這些實例證據與官方機制形成閉環：大而持續增長的模型可見 surface、未發生的 native
compaction、300 秒 TIMEOUT 和數十分鐘 wall time 同時出現。沒有攔截或複製
LiteLLM/Ark 的原始 HTTP body，因此「每次 request 的線上傳輸位元組完全相同」仍是由
官方 `deriveMessages → buildRequest` 實作與事件序列得出的強推論；根因判定不依賴讀取
保留的 gateway 設定或內容日誌。

## 6. 對配置與修復的直接含義

以下分為「rc.2 必要條件」與「工程建議」。後者不是 DeepSeek 官方預設值，而是根據
上述官方機制為互動式 Telegram 延遲目標作出的操作推論。

### rc.2 必要條件

- 自訂 Cordis composition 必須實際 mount `dsh-token-meter` 與
  `dsh-compaction-basic`；只有安裝 npm package 不會自動產生壓縮。官方 base bundle
  的組裝可對照 [`cordis.patch.yml` L257-L266](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/bundle/base/cordis.patch.yml#L257-L266)。
- `auto` 必須是 `true`，否則只有 manual compaction。
- 為 Ark custom route 明確配置**真實可用**的 `contextWindow`；不要無意間沿用
  `262,144` fallback。threshold 與 retain 都由這個值換算。
- retry 是獨立的 `dsh-llm-retry` 能力。rc.2 已拒絕舊的 top-level
  `maxRetries`／`maxRetryDelayMs`；應使用 `retryPolicy`：
  [`llm-pi-ai/config.ts` L335-L349](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/config.ts#L335-L349)。
- 官方 base bundle 會另外 mount `dsh-llm-retry`，但自訂 composition 必須自行核對；
  沒 mount 時，pi-ai adapter timeout 後不會由該 plugin 重試：
  [`cordis.patch.yml` L68-L90](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/bundle/base/cordis.patch.yml#L68-L90)。

### 工程建議：先止血，再治本

1. **先讓互動 session 變小。** 已經極大的 session 不適合把第一次摘要也押在同一條
   慢模型路徑上；安全建立新 generation／新 session，僅攜帶短的結構化 handoff，通常
   比等待舊前綴現場摘要更可預測。這是恢復秒級 TTFT 的直接手段。
2. **提前壓縮，但不要只信 rc.2 meter。** 將 `thresholdRatio` 從官方 0.8 降至經實測
   可保證交互延遲的值（例如先試 0.5–0.6），`retainRatio` 可先用 0.10–0.16；同時加入
   外層 raw bytes／characters、消息數或已知 provider usage 的硬上限。由於 rc.2 對
   CJK／JSON 低估，單純把 0.8 改成 0.7 仍不能保證及時觸發。
3. **限制互動 retry。** Telegram 路徑可把正常模式的 `maxRetries` 降為 0–1，或把
   `TIMEOUT` 排除於互動 retryable codes，避免一次慢請求靜默放大成 20–30 分鐘；保留
   `RATE_LIMIT`／`SERVER`／`TRANSPORT` 的少量短重試。這會以較快暴露錯誤換取可預測
   延遲。
4. **timeout 只按 p99 idle 調整。** 若確認正常大 prompt 只是略超 300 秒，可暫時把
   `streamIdleTimeoutMs` 調到 600–900 秒以避免截斷並完成一次壓縮；但這不是效能修復，
   也不應與五次 timeout retry 並用。要回到秒級，仍需降低每次送出的 surface。
5. **長任務與即時聊天分池。** 即時 Telegram session 使用嚴格 context／重試 budget；
   長程 agent 使用較寬 timeout、checkpoint 與獨立 session。這避免為長程吞吐放寬的
   timeout／history policy 污染互動延遲。

沒有任何一個 timeout 數值能把 20 萬 token 請求本身變成秒級。正確的 SLO 控制面是：
在 provider call **之前**對模型可見 surface 設硬上限，提早 summary／prune，對 CJK／
JSON 使用比 rc.2 heuristic 更保守的外層 guard，並限制互動 retry 的總等待預算。

## 一手來源索引

- [DeepSeek Harness rc.2 release](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.1-rc.2)
- [Agent loop：request 與 retry](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/core/agent-loop/src/agent.ts#L313-L370)
- [Session：模型可見 surface 派生](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/core/session/src/index.ts#L667-L705)
- [Token meter README](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/README.md#L4-L52)
- [Token estimator 實作](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/token-meter/src/estimate.ts#L11-L79)
- [Compaction-basic README](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/README.md#L8-L140)
- [Compaction automatic／overflow 實作](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/index.ts#L116-L308)
- [Compaction summarizer 實作](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/compaction/compaction-basic/src/summarizer.ts#L68-L172)
- [llm-pi-ai timeout 設定](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/config.ts#L149-L167)
- [llm-pi-ai idle watchdog](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-pi-ai/src/adapter.ts#L301-L387)
- [DSH retry policy](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm/src/retry-policy.ts#L12-L22)
- [DSH retry plugin contract](https://github.com/deepseek-ai/deepseek-harness/blob/b150a551b8d465e31e418e1b2eaf5e79bbb7d28e/packages/llm/llm-retry/README.md#L4-L46)
