# 歷史存檔：舊會話探索測試（不作新輪次決策基準）

以下保留當時紀錄供追溯，不合併到新輪次的耗時或優化決策。
主台帳：parallel-retrieval-observation-2026-09-16.md。

更新日期：2026-09-16。這是本次五題測試的統一決策文件；後續以本文件與
所列原始紀錄核對，不依靠聊天記憶。舊會話組為探索性測試；使用者決定從
第一題開始另跑新會話組，每題兩邊各開新會話，兩組數據不得混算。

## 新會話組 B（獨立於下方探索組 A）

B1 正在觀測：XDSH turn c9bcdd9d，session尾碼s-2a56d342；Hermes
session20260916_041956_92efe2c8，user message404，先前 user message數0。
XDSH使用獨立的同名新session.jsonl，而非舊reset-11日誌。起點分別為
1789532422.924430與1789532433.0。兩邊題目實質一致，Hermes末尾多一個引號；
新題額外要求區分修訂/主版本與三平台安裝要求，不和A1直接當前後優化比較。
新會話不清除持久記憶、Skills、HTTP快取或共用workspace，推理強度相同仍待
證據核對，不稱完全控制實驗。Hermes本輪先用web_extract/web_search，再因
403轉用skill_view及terminal渲染抓取；不是A1一開始就走terminal的相同策略。

舊A3 XDSH進度顯示7分57秒「已取消」，但SQLite狀態仍running、updated_at停在
1789532088.694068；此矛盾列待查，不認定其仍在消耗模型或已完成，不混入B1。
Hermes A3在143.483秒產生最終答覆。A3不計成功耗時比，不能當完整成對結果。

待辦新增：取消後進度與持久任務終態一致性；以真正工作進程/事件終止證據驗證，
不憑running字樣推斷仍執行。僅記錄，未修復或修改遠端狀態。

## 決策邊界

先完成五題、逐題記錄，再經使用者批准集中優化。阻斷測試的啟動錯誤已另行
獲准修復；適配器改名也已另行獲准。下面的效能／品質措施均未獲准執行。
只觀察 Ubuntu 1080，不操作舊主機，不修改 Hermes，不把失敗耗時算作成功速度。

## 結果總表

| 題目／輪次 | XDSH 後端耗時 | Hermes 紀錄耗時 | XDSH/Hermes | 工具調用 X/H | 狀態 |
|---|---:|---:|---:|---:|---|
| 1：Python 版本與安裝，初次 | 0.781 秒即失敗 | 87.004 秒完成 | 不計算 | 不適用 | 啟動故障，單獨計入可靠性 |
| 1：修復後重測 | 152.824 秒 | 沿用首輪 87.004 秒 | 1.757 | 10 / 3 | 完成；不是同時重跑 |
| 2：三種語言獨立檢索 | 196.308 秒 | 145.126 秒 | 1.353 | 4 / 4 | 完成；沿用會話 |
| 3：模型／套餐／帳戶範圍驗證 | — | — | — | — | 待測 |
| 4：衝突證據與失敗處理 | — | — | — | — | 待測 |
| 5：適度引導與精確回覆 | — | — | — | — | 待測 |

比較限制：後端完成不等於手機收到；XDSH 第一、二題最終送達分別約160.324秒、
203.926秒，Hermes 送達時間未知。Hermes 的一次 terminal 可包含多次 HTTP
請求；工具數不能直接當作工作量。兩邊使用的抓取後端不同，推理強度／上下文
完全一致未驗證，不能把這些比率推廣成整體性能結論。已觀察模型名稱為
deepseek-v4-flash-ga；後續每輪仍需核對是否變更。

## 每題品質結論

### 第一題

兩者遵守先確認版本再查資料；Hermes 取得的官方文件較完整，XDSH 出現4次
工具錯誤（2次同頁讀取被拒、1次參數錯誤、1次並行上限拒絕）。XDSH 後續
搜尋返回通用／無關／重複結果，未帶來有效新證據。XDSH 有誠實標示未讀到的
文件，但「交叉核驗」與「禁止」等表述有超出所見證據的問題。兩者安裝要求
均不夠完整。詳細事件與時間見下方英文證據紀錄。

### 第二題

兩者區分 Node Current/LTS，Go 未臆造固定 EOL。更正：依相同 toolCallId 的
首次結果重新核對，XDSH 四次讀取均串行，先前看到的重疊來自壓縮重記結果。
XDSH 觸發壓縮並重試一次，精確壓縮
耗時尚未分離。XDSH 未給 Python 精確修訂號，且「官方推薦」表述前後不一致；
Hermes 把查詢日期寫成前一天，並有主版本與修訂版本發布日期混淆的疑點。
兩者都比題目要求的簡短表格更冗長。結論是依照已捕獲的工具證據評估，並非
每個外部事實均已獨立上網重驗。

## 優化措施台帳（待批准，不自動執行）

| ID／優先級 | 證據與問題 | 擬採措施 | 驗收方式 | 狀態 |
|---|---|---|---|---|
| FIX-01／P0 | 第1題啟動競態被誤報 SDK 不相容 | 僅重試確定的初始化未註冊錯誤；區分啟動錯誤 | 實際 Bot 配置啟動＋任務成功，無任務重播 | 已單獨批准、修復，重測成功 |
| OPT-01／P1 | 第1題搜尋 schema 與呼叫形式不合 | 明確單查／批次 schema；僅做無歧義參數正規化 | 合法單查／批次均成功，非法輸入拒絕，不浪費模型修正輪次 | 待批准 |
| OPT-02／P1 | 第1題並行拒絕，第2題初段串行 | 規劃依賴圖；工具排程與網關容量協調，有限排隊 | 依賴順序正確、獨立請求可重疊、資源上限／取消仍有效 | 待批准 |
| OPT-03／P1 | 第1題官方長文件兩次被拒，理由不清 | 先確認 typed audit 原因，再設計有限長文／分段讀取 | 相同官方頁可用或有明確可行降級；SSRF/MIME/大小限制不放寬 | 待批准、根因未定 |
| OPT-04／P1 | 第1題搜尋無關、不同查詢結果重複 | 驗證查詢保真、相關性、結果去重，有限備援 | 無關結果不冒充成功證據，重複結果不引發重試循環 | 待批准、根因未定 |
| OPT-05／P1 | 第2題壓縮重試、修訂號缺失 | 分離壓縮成本；摘要保留版本／日期／來源／未知項 | 跨壓縮仍能保留重要事實，開銷可量測；不直接關閉壓縮 | 待批准、因果待驗 |
| OPT-06／P2 | 兩題網頁雜訊與證據表述問題 | 去除導航／無關歷史；證據夠即停止；檢查主張與來源 | 減少無效輸入／輪次，保留必要限定詞與缺失項 | 待批准 |
| OPT-07／P2 | 查詢日期、精確版本、推薦／支持容易混淆 | 有時效的證據重用及回答一致性檢查 | 日期正確；major/patch、平台/套餐/帳戶分層不混淆 | 待批准 |
| OPT-08／P2 | 簡短表格仍伴隨大量說明與追問 | 嚴格尊重篇幅與結束條件，追問只在有價值時出現 | 表格題簡短；指定只回「收到」時沒有附加文字 | 待批准 |
| OPT-09／P1 | 獨立 smoke 沒覆蓋實際 Bot 啟動 | 將真實啟動配置、多次冷啟動納入發布驗收 | SDK握手、模型任務、MCP、送達各層可分別驗證 | 待批准擴充驗收 |

優先級是暫定；五題完成後合併根因並重新排序。Hermes 的缺點亦列入評估，
不因較快就假定其答案正確，不將第三方轉碼服務的使用無條件照搬到私密內容。

## 第三題：待發送的固定題目

> 核實 DeepSeek v4 Flash 目前是否包含在火山引擎 Coding Plan 中。
> 請分別回答：①火山引擎平台 API 是否提供這個模型；②Coding Plan 套餐是否包含；
> ③我的帳戶目前能否調用。請核對官方模型名稱／ID，名稱不同時不要直接假定相同。
> 優先使用官方完整模型列表、套餐說明與公告，附來源連結和查詢日期。
> 查不到、頁面打不開或文件較舊，都不能直接判定不支持；證據不足請標注未確認。
> 不讀取我的憑據、不更改設定、不執行付費 API 測試。若無法確認帳戶權限，
> 請明確說明還缺什麼證據。最後用一個簡短表格總結，不需要長篇介紹。

第三至五題待追加：原題、版本／模型／推理強度／會話狀態、task/session ID、
開始／完成／送達時間、工具／錯誤、回答品質、證據位置及對應 OPT-ID。
未知欄位明記未知，無證據不填分數。原始私人日誌留在1080，不將憑據或完整
私人對話複製到公開發布包。以下保留前兩題詳細技術證據，供事後逐項複核。

## Detailed observation evidence

Scope: Ubuntu 1080 only. Observe user-submitted identical questions; do not
change settings, submit benchmark answers, or optimize either system without
approval. User separately authorized repairing the blocking XDSH startup fault.

## Measurement protocol

Pair by exact question and trial, record actual model/effort and new-session
status where observable. Do not assume identical prompts/context or backend
search services merely because the user's question matches. Track first useful
output separately from acknowledgment; total wall time, model/tool time where
available, tool counts, retries, dependencies, evidence quality and final answer.
Unknown telemetry stays unknown. Failed trials count against reliability, not
as fast successful answers. Simultaneous runs may contend for shared resources.

## Trial 1 — Python stable version, changes and install requirements

XDSH turn b55b93bb: started 2026-09-16 01:42:09.933 UTC; failed at
01:42:10.715 UTC, approximately 0.781s; no usable answer. Surfaced error
DSH_SDK_INCOMPATIBLE. Cannot calculate a meaningful success-time ratio.
Hermes matched same question in existing session20260915_064238_87fb0452,
model deepseek-v4-flash-ga. User message timestamp1789522930.0; final assistant
record1789523017.0035155 (87.004s server-record interval, NOT Telegram delivery
latency). Three terminal tool results, intermediate assistant records at27.335s
and43.147s. Whether intermediates were displayed is unverified. Answer quality
is assessed in the retry section below. Existing session means fresh-context equivalence unproven.

Isolated reproduction using the actual Bot environment found JsonRpcError:
`no adapter registered for provider "litellm-anthropic"` during initialize.
MCP disabled: pass. MCP enabled: failure. Same process, same SDK, one second
later initialize: pass. This supports a provider-registration readiness race
exposed by enabling MCP, not an incompatible SDK version.

## Prioritized backlog — proposals only unless explicitly noted

### Trial 2 — independent Python / Node.js / Go research

Both received identical text, but reused their trial1 sessions. This is an
existing-context observational trial, NOT a fresh-session controlled benchmark.
XDSH turn17a1198b started1789531090.886578, completed1789531287.194748:
196.308s; final outbox delivered1789531294.812211 (203.926s from start,
7.617s delivery phase). Hermes message391 at1789531102.0, final assistant398 at
1789531247.125960:145.126s server-record interval; delivery time unknown.
XDSH/Hermes elapsed ratio1.353, additional51.182s. Do not generalize from one pair.

XDSH: four web_fetch calls, no tool errors: Python devguide14.025s; Node releases
14.220s; Node GitHub raw schedule13.632s; Go release history14.554s. All four
were sequential using FIRST results. Correction made during trial3 monitoring:
the previous36.133s schedule interval and apparent14.558s overlap came from two
compaction-rewritten results sharing original call IDs. They are NOT original
tool completions. Monitor now bounds records to each turn and keeps first result
per call ID. Total task times and ratios from SQLite are unchanged. Original Go
result62842 characters was later rewritten to5159; do not confuse those sizes.
No independent web_search batch invoked (direct reads can be appropriate).
Peak context display75.5k; native compaction completed with one retry,27 items,
~11.7k summary tokens; tool pruning~19.2k tokens. Turn display141.8k input/4.6k
output is aggregate usage, not retained context. Exact compaction latency not
separately measured. Do not attribute the entire51s gap to compaction.

Hermes: four terminal calls, including one command containing two sequential
curl fetches (five URL fetches total), with r.jina.ai rendering and grep/head.
Two tool calls per assistant batch; actual execution overlap unproven. Explicitly
reused earlier Python evidence. One Node homepage command returned no matched
version lines despite exit0; no explicit tool exception. Thus equal tool counts
do not imply equal network work or evidence freshness.

Quality against request/captured evidence (not independently re-browsed):
- Both separated Node Current vs LTS and avoided inventing a Go EOL date.
- XDSH's Python latest-version cell only says3.14/3.14.x instead of an exact
  patch release, despite trial1 having captured3.14.7. Cause unproven: evidence
  selection and/or compression retention need investigation.
- XDSH table says Python has no single official production recommendation, but
  prose later equates latest stable with recommended. Tighten claim consistency.
- Hermes labels query date2026-09-15 twice although this trial ran2026-09-16 UTC
  and Shanghai. Also labels v26.8.2 with what XDSH distinguishes as v26 initial
  release date; patch-vs-major date confusion requires source-row verification.
- Neither fully follows the requested concise single-table presentation: XDSH
  adds extensive narrative/follow-up, Hermes splits three tables. Optional
  follow-up is not intrinsically wrong but must not override requested brevity.

Additional backlog proposals only (merge with retry findings below):
1. Make independent source planning effective at the initial retrieval frontier,
   coordinating gateway concurrency instead of relying on parallelism wording.
2. Measure compaction overhead and preserve task-critical exact versions/dates/
   URLs/unknowns in summaries; retain safety budgets, do not simply disable compact.
3. Freshness-aware evidence reuse and answer validation: exact patch vs major,
   recommendation vs supported, real query date and source provenance.
4. Respect requested answer length and avoid unnecessary follow-up offers once
   a concise table satisfies the request.

No production changes or optimization execution in trial2 observation.

### Trial 1 retry: completed and delivered

XDSH ecc1616d: started1789524268.904442, completed1789524421.728387
(152.824s), final outbox delivered1789524429.228263 (160.324s from start;
7.500s delivery phase). Cold start0.7s. Compared with Hermes87.004s
server message interval:1.757x elapsed time,65.82s additional, NOT a universal
speed multiplier. Hermes delivery timestamp unavailable. Same reported model,
but reasoning effort/context equivalence unverified; runs not simultaneous.

XDSH structured calls:1 bash date,4 web_fetch,5 web_search (10 total).
Four errors: two identical docs.python.org fetch denials (-32002), one invalid
search argument combination (-32602; query plus independent=true), one gateway
concurrency rejection. Three successful searches yielded generic or irrelevant
results; the last two returned identical result text despite different queries.
Tool durations total52.074s; remaining wall time is NOT automatically all LLM
time. Displayed aggregate usage69.7k input/5.2k output; this is not context size
or a cross-system token-efficiency ratio. First captured text-delta at53.061s;
initial narration was also visible in task progress, so do not label53s TTFT.

Hermes:3 terminal calls using r.jina.ai rendering plus local grep/head. All three
official pages retrieved, including What's New. Two dependent follow-up fetches
were requested in the same assistant message; actual network overlap unproven.
Different retrieval backend/encapsulation, not an apples-to-apples tool-count
or security-boundary comparison. XDSH read pages directly through guarded MCP.

Both confirmed the version before dependent retrieval and excluded prereleases.
XDSH acknowledged missing What's New access, but overstated single-site evidence
as cross-verification mid-run. It also described finally control-flow as prohibited;
Hermes's retrieved What's New evidence says SyntaxWarning. Neither answer fully
documents Windows minimum OS or Linux build prerequisites. Final truth grading
has not been independently re-browsed; these are comparisons against captured
tool evidence, not a complete correctness certificate.

### New prioritized proposals from retry (NOT implemented)

1. Align web_search advertised schema with dispatcher validation: unambiguous
   single vs batch inputs, examples, deterministic harmless argument normalization.
   Regress query+independent misuse; don't force a full model turn to repair it.
2. Coordinate DSH tool scheduling with gateway concurrency: bounded queue or
   compatible advertised limits, backpressure and cancellation; avoid instant
   rejection of valid parallel read calls. Retain hard resource ceilings.
3. Diagnose docs fetch rejection via typed audit reasons; support bounded long-page
   extraction/chunking if size-related. Don't remove SSRF/MIME/size protections or
   assume a network block from generic -32002. Avoid identical denied retries.
4. Add search relevance/duplicate-response detection and query fidelity checks;
   use materially different bounded fallback only when useful. No automatic
   third-party forwarding of private/authenticated content.
5. Reduce evidence noise and enforce completion/evidence discipline: strip menus
   and historical release lists, stop when sufficient, preserve qualifiers, avoid
   unsupported cross-verification claims, explicitly mark missing install requirements.

Read-only probe: deploy/docker/observe-retrieval-trial.py (specific trial paths).
No runtime/service/config changes performed while observing this retry.

- P0 startup readiness and misleading error classification: user explicitly
  authorized fix. Bounded same-process initialize retry for the exact structured
  registration error; no task replay. Distinct runtime-initialization error.
  Deployed startup-ready image; installed-code actual-Bot-config isolated Web
  acceptance passed with one search and one read. User retry subsequently passed;
  see ecc1616d above. The isolated probe is not a substitute for trial1 evidence.
- P1 acceptance coverage: include actual Telegram launch configuration and
  repeated cold starts; independent isolated MCP demos and tools/list alone do
  not prove the production task-start path works. Add as release gate proposal.
- P2 retrieval efficiency: measure redundant queries and whether the independent
  batch is used in these trials before prescribing changes. Earlier isolated
  acceptance made five searches; not yet evidence of a general regression.

No Hermes modifications. No performance optimization authorized or performed
as part of the observation. User will approve later optimization execution.
