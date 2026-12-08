# Terminal-Bench-Science 單一長程任務選題

## 結論

使用者所稱的 `tech-benchmark-science`，官方名稱是
**Terminal-Bench-Science（TB-Science）**。本次只以正式版 **v0.1.0** 為準，
唯一推薦任務是：

- 官方 task name：`terminal-bench-science/sparse-network-assimilation`
- 官方 release：`v0.1.0`
- immutable repository commit：
  [`f81afac4f11048e77a15dfc8fb1dbfb897fea0ce`](https://github.com/harbor-framework/terminal-bench-science/tree/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce)
- release DOI：
  [`10.5281/zenodo.22110254`](https://doi.org/10.5281/zenodo.22110254)
- 固定題面：
  [`instruction.md`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/tasks/earth-sciences/atmospheric-sciences/sparse-network-assimilation/instruction.md)
- 固定非答案元資料：
  [`task.toml`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/tasks/earth-sciences/atmospheric-sciences/sparse-network-assimilation/task.toml)

它是**一個完整的科學反演任務**，不是把多個短題串成十小時：從同一份稀疏、
未校準且非同步的 Lorenz-96 觀測記錄，同時恢復逐站 forcing、完整狀態軌跡和感測器
時鐘偏移，最後只交付一個 `/app/result.npz`。官方題面以觀測擬合、動力學一致性、
預報能力、forcing 結構恢復和全狀態準確度五個互相約束的結果面，對同一交付物作
all-or-nothing 評分。

## 必須誠實標示的時限差異

正式 v0.1.0 的 `expert_time_estimate_hours` 是 **18 小時**，符合本輪只考慮
10–24 小時（含邊界）的條件；但官方題面和 `[agent].timeout_sec` 都只給
**28,800 秒（8 小時）**。此外，該 release 的官方
[`check-task-timeout.sh`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/ci_checks/check-task-timeout.sh)
明確把已發布任務上限設為 8 小時。因此：

1. 原封不動遵守官方 protocol，最多只能得到 8 小時的正式 TB-Science run。
2. 要實際驗證 XDSH 單一任務連續運行至少 10 小時，必須建立
   `TB-Science v0.1.0-derived XDSH long-horizon soak`；本輪以官方 18 小時
   專家估時作為選題依據，但不以估時終止吞吐較低的本地模型。
3. 衍生版只可移除 runner 的 wall-clock deadline；題目內容、agent-visible
   環境、輸入、交付物和事後 grader 必須保持固定。
4. 衍生版結果不得投稿或表述為 TB-Science 官方排行榜成績；報告應同時保留
   `source_release=v0.1.0`、source commit 和
   `protocol_delta=no-wall-clock-deadline`。

推薦衍生 run ID：
`xdsh-soak/tbscience-v0.1.0/sparse-network-assimilation/18h`。

這個選擇是「合理預計會消耗至少 10 小時」，不是保證模型一定不會提前成功或提前
失敗。如果被測物在 10 小時前自行到達真實 terminal state，應如實記錄，不能以
空等待或額外題目人為湊足時數。

## 只讀候選比較

候選只保留官方專家估時 10–24 小時的正式 v0.1.0 單題。以下資料來自各題的固定
題面和非答案資源欄位；沒有讀取 solution、tests、oracle、gold、expected outputs、
task README、PR 軌跡或參考答案。

| 官方 task name | 專家估時／官方 agent 上限 | 官方環境 | 單一交付物與完整性 | 3090 本地風險 | 判定 |
|---|---:|---|---|---|---|
| [`sparse-network-assimilation`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/tasks/earth-sciences/atmospheric-sciences/sparse-network-assimilation/instruction.md) | 18h／8h | 2 CPU、4 GiB RAM、10 GiB storage、0 GPU | 一個 Lorenz-96 聯合反演；一個 `result.npz` | Python 3.13、NumPy、SciPy；依賴與資源最少 | **唯一推薦** |
| [`linked-cell-suppression`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/tasks/mathematical-sciences/operations-research/linked-cell-suppression/instruction.md) | 24h／8h | 4 CPU、8 GiB、4 GiB、0 GPU | 一個跨表抑制求解器；單一 Python 檔 | 隱藏案例的 LP/MILP 驗證可單次佔用較長 CPU；verifier 預算達 12,000 秒 | 可行，但較難區分 runner 與求解器耗時 |
| [`rdkit-ic-constraints`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/tasks/physical-sciences/chemistry/rdkit-ic-constraints/instruction.md) | 24h／8h | 4 CPU、4 GiB、5 GiB、0 GPU | 一個 RDKit 約束 conformer generator；一個套件目錄 | RDKit wheel／平台相容性增加供應鏈與建置歸因風險 | 不作第一個 soak |
| [`regularized-game-proof`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/tasks/mathematical-sciences/operations-research/regularized-game-proof/instruction.md) | 24h／8h | 4 CPU、8 GiB、10 GiB、0 GPU | 一個正則化賽局 Lean 主定理；單一 `Basic.lean` | Lean/Mathlib cache、elan 和 30 分鐘建置窗口令網路／快取風險最高 | 不作第一個 soak |

`sparse-network-assimilation` 最適合第一輪，因為科學工作本身可以自然分成多層計畫，
但所有步驟仍服務同一份狀態估計和同一個結果檔；同時它不要求 task-side GPU，能把
RTX 3090 留給本地 LLM 推理，避免被測 agent 與科學計算搶同一塊顯存。

## 固定輸入與可重現性

正式 release 資料由官方
[`release-notes-v0.1.0.md`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/release-notes-v0.1.0.md)
列入 70 題清單。此候選的 agent-visible 內容固定在上述 commit；Git blob object ID
如下：

| 檔案 | bytes | Git blob object ID |
|---|---:|---|
| `instruction.md` | 3,456 | `38f0f8da4770ce36cf1e57a8582a51f4c37da1fa` |
| `task.toml` | 4,343 | `4745813fe456d8aea25d16f4d31542796cedfc16` |
| `environment/Dockerfile` | 240 | `58af3a1159e6101cbb8a059a10c0865e9f2a06d4` |
| `environment/data/check_outputs.py` | 2,409 | `2d77abb4ec05db7d9d51fee7dc2e6259619c2bd9` |
| `environment/data/proxy.npz` | 8,636 | `57535bab6c9f871e0b1bcbda83096911e1a768bd` |
| `environment/data/spec.json` | 5,979 | `e10d0688478e1f210aaac43adbf2c5a8f1a64f2e` |

題面 SHA-256 為
`f75d7f5ee9cbb83a128ae879ebf5bfcd71f0413d1d67d669b99d9e36b3c6f245`。
執行前應從固定 commit 重新計算所有 agent-visible 檔案 SHA-256，並把完整 manifest
放在 grader/monitor 側，不放進 agent prompt。

官方 agent 環境只有
[`python:3.13-slim-bookworm`、`numpy==2.1.3`、`scipy==1.14.1`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/tasks/earth-sciences/atmospheric-sciences/sparse-network-assimilation/environment/Dockerfile)。
輸入已隨映像提供；runtime 不需要憑據或外部資料。映像建置需要取得固定 base image
與 wheels，建好並記錄 image digest 後，正式 run 可封閉 egress；這會比官方 public
network 更嚴格，必須列為第二個 protocol delta。若需要最接近官方環境，則保留
Harbor 的 public network，但仍禁止注入任何私有憑據。

## 執行與評分邊界

官方 repo 說明 TB-Science 透過 Harbor 建立任務環境，並把 agent 和 verifier 分離；
任務產生具體 artifact，agent 結束後才由 verifier 評分。正式執行應遵守
[`README` 的 Harbor 入口與隔離模型](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/README.md)，
但不可使用 README 建議的 oracle 預跑，因為本輪明確要求答案隔離。

監測者只可以：

- 觀察容器、XDSH、DSH、本地 LLM 的健康、GPU/CPU/RAM/disk、結構化事件時間、
  token、重試、停滯、checkpoint 和 terminal state；
- 驗證 agent 只有題面與 agent-visible environment，grader sidecar 對 agent UID
  不可讀；
- 在任務自然結束後啟動一次固定 verifier，保存 pass/fail 與資源摘要；
- 由 XDSH 自動保留部分進度和已產生 artifact，但不可人工修改或提示修復。

監測者不可以執行科學分析、編寫程式、替 agent 執行命令、提供中間答案、調整搜索
方向、提前跑 grader、查看 verifier expected values，或在失敗後人工介入重試。主機
或服務事故只能由預先定義的 XDSH 恢復策略處理，並在報告中獨立標為 infrastructure
interruption；否則這不再是「被測對象完全實操」的有效 run。

## 模型、資源、授權與污染風險

- **模型**：本地 `qwen-3.8-27b-draft-mtp` 在 RTX 3090 上推理；題目計算為 CPU-only，
  因此不應把 GPU 授予 task container。
- **工具**：只需要 DSH/XDSH 的檔案、shell、Python 和長進程管理能力；不需要 Web、
  MCP、browser 或媒體管線。
- **磁碟**：按官方 task budget 預留 10 GiB；agent-visible 初始資料不到 20 KiB，
  仍須保留空間給程式、checkpoint 和數值中間產物。
- **網路與憑據**：題目本身不需要 API key。建置階段取得固定依賴後，優先使用無
  憑據、無 host mount、無生產 workspace 的隔離 container。
- **授權**：官方 repository 標為
  [`Apache-2.0`](https://github.com/harbor-framework/terminal-bench-science/blob/f81afac4f11048e77a15dfc8fb1dbfb897fea0ce/LICENSE)；
  Python base image、NumPy、SciPy 及容器中任何第三方材料仍各自受其上游授權約束。
- **污染**：官方 repository 同時含 reference solution 和 grader。不得把整個 repo
  clone/mount 給 agent，也不得把 Harbor oracle image、task README、tests、相關 PR
  或既有 trajectory 放入 XDSH memory/Skill/RAG。取題器只允許固定題面與
  `environment/` 中的 agent-visible 輸入，所有 solution/verifier material 留在
  agent 不可讀的評測側。

## 本輪執行狀態

衍生 18 小時單任務已於 2026-09-04 12:51:48 CST 以 run ID
`tbscience-sparse-assimilation-18h-20260904-run1` 啟動。它使用上述 immutable
task、單一 XDSH/DSH RC2 會話與單一工作區。這個已啟動的第一個容器仍帶有舊的
64,800 秒硬上限；執行中的 Python/JSON-RPC request 無法安全原地改寫計時器。前 90.064 秒跨過
兩個狀態心跳週期後仍為 `running/healthy`；正式 Telegram 容器同時保持健康且零
重啟。取得明確批准後，該容器於 14:11:06 CST 停止並保留為 migration non-result；
它執行 4,743.315 秒、產生 15,555 個事件與 28 次工具呼叫，沒有 guard stop，但
因人工 SIGTERM 沒有 terminal result，不能納入能力或時長結論。

後續規格已修正：18 小時只表示官方專家估時，`--task-timeout 0` 表示無 wall-clock
deadline；一小時活動停滯及 retry、step、tool、error、Token 失控保護維持。3090
候選鏡像
`xdsh-science-benchmark:sparse-network-assimilation-v0.1.0-unlimited-e428a36d`
已通過啟動檢查。新的唯一正式長程 run
`tbscience-sparse-assimilation-unlimited-20260904-run1` 於 14:11:07 CST 以全新
workspace/session/state 啟動；Docker 命令實測 `--task-timeout 0`，首個 60.039 秒
聚合心跳為 `running/healthy`，且正式 Telegram 仍健康。它沒有撞總時限或 Guard，
但 RC2 provider 的固定 300 秒 stream-idle timer 在 1,777.232 秒內連續產生三次
`TIMEOUT` 後終止；此 run 同樣列為 timing-policy non-result。

XDSH 現把 stream-idle timeout 提升為 runner 邊界的型別化設定：互動預設維持
300 秒，本輪本地模型設為 900 秒，三次 provider retry、一小時 activity-stall
Guard 與無 wall-clock deadline 並存。新的唯一正式 run
`tbscience-sparse-assimilation-idle900-20260905-run1` 於 2026-09-05 12:10:48 CST
從全新 workspace/session/state 啟動；實測參數為 `0/900/3600` 秒（總時限／串流
空閒／活動停滯），首個 30.016 秒心跳為 `running/healthy`。先前各段沒有拼接，
只有這個 run 可用於最終長程評估。

此前兩次啟動被標記為基礎設施非結果：一次在模型執行前因容器 UID/GID 與 0700
輸出目錄不匹配而退出；一次因 Python 3.10 的 `asyncio.TimeoutError` 未被心跳捕捉，
在 30.061 秒被誤終止。啟動器現映射呼叫者 UID/GID，心跳現捕捉 asyncio 專用異常；
實機最小重現、Python 3.10 映像回歸及 14 個聚焦測試均通過。兩個失敗嘗試保留作
審計，不能納入正式結果。運行期間監測者仍只做旁路聚合觀察，任務自然終止後才可
執行一次隔離 verifier。
