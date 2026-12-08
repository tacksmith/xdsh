# XDSH ≥ Hermes 能力追平路線圖（Wave 6，2026-09-02）

## 目標與比較邊界

目標不是複製 Hermes 的內部結構或工具數量，而是在相同任務結果、控制面、
恢復能力與安全約束下，讓 XDSH 每個分項至少不弱於 Hermes，並保留 XDSH 已有的
容器隔離、結構化進度與 runner-neutral 優勢。

基準分成兩層：3090 現行 Hermes `0.20.4` 的實機事實，以及 Hermes
`0.20.6` 的官方能力契約。只有通過 XDSH unit/integration、隔離 live probe 和
對等 corpus 的能力才可標記完成；registry 裡存在一個工具不等於能力完成。

硬約束保持不變：不修改 Hermes 或保留的 legacy runtime；不共享可寫 state 或
憑據；不開發自訂 DSH plugin；所有外部服務必須 loopback/authenticated；DSH
preview 缺口由 runner-neutral 相容能力補足，但 UI 不得冒充 native DSH。

## 最新差距總表

| 分項 | XDSH 現況 | Hermes 基準 | 差距 | 完成門檻 |
|---|---|---|---|---|
| Coding／檔案工具 | typed Bash、editor、Todo、filesystem search、jobs、foreground depth-one subagent、native Skill | terminal/file/process/browser/Web/media/MCP/plugin toolsets | 缺受限 Web/browser/MCP 與內容解析 | 對等 coding/research corpus 成功率不低於 Hermes；失敗仍受 guard 約束 |
| Telegram 任務 UX | 單卡進度、工具聚合、Todo、Rich Markdown、model/session/reasoning、附件、durable queue/replace/drop/outbox、background/jobs/Cron、bounded Kanban board/stats、clarify/steer request ledger | busy steer/queue/interrupt、background、clarify、group/thread、durable delivery | queue/delivery/background/Cron 與 busy-message 的 interrupt/checkpoint-resume、follow-up、FIFO、replace/drop 選擇已部署；仍缺官方 in-place clarify/steer 與 forum thread 隔離 | thread scope 不串會話；background/clarify 使用同一 durable ledger；無原生 pause/steer 時不得偽裝成即時注入 |
| 會話／context | named sessions、cold hydration、compact、fallback、usage/context、FTS、branch、hash checkpoint/rollback | resume/search/branch/rollback、fallback chain | 外層 branch/rollback 已追平；缺 native resume 與多跳 fallback | branch/rollback 可驗證；route chain 有界且 cancel 不 retry |
| 長任務可靠性 | step/tool/retry/token/stall/time guard、partial checkpoint、cold retry、metrics、durable task/outbox/crash reconciliation、durable job graph/background/Cron | background、durable ledger、Kanban/Cron | 核心 task/reply/job/Cron crash 語義已追平；缺長期趨勢與更豐富的工作控制面 | kill/restart 不靜默遺失；未知副作用不重跑；job lease/dependency 全部可審計 |
| Memory | approval-first USER/MEMORY ledger、session FTS、reviewer | MEMORY/USER 分層、session FTS、reviewer | 核心追平；仍缺 curator 長期整理 | 分層預算、FTS5、來源與停用/回復均可審計；不增加每回合固定大 context |
| Skill 演化 | discover/select、no-tools create/patch proposal、support files、diff/hash/snapshot/audit/approve/reject/rollback | create/patch/support files、pending diff、snapshot/rollback | 核心能力已追平；仍受 rc.2 native loader/Host API 邊界限制 | 候選永不自動套用；stale/secret/injection/symlink fail closed；批准後可回滾；支援檔案有數量/大小上限 |
| Curator／成效 | Skill 選中 run/success 觀察指標、唯讀 review/archive 建議、可回復 archive | stale/archive、snapshot、可選 consolidation | 缺自動 consolidation（刻意不自動化） | 只 archive 不 purge；product/bundled/hub Skills 永不自動修改；每次移動均需明確批准 |
| 子代理 | foreground、depth-one、start/finish event；外層 background 最多 3 個並行 job | 最多 3 並行、list/steer/stop/transcript | 並行上限與取消/結果已具備；仍缺子代理專用 list/steer/transcript 控制面 | runner-neutral list/cancel/result；最多 3；共享 workspace 明示；子任務同 guard |
| 持久工作／Kanban | DSH process-local jobs + XDSH SQLite durable job graph、dependency、lease、unknown/manual-review、partial、outbox、owner-scoped bounded projection | dependency queue、review、heartbeat、retry/manual intervention | 核心 durable task graph 與 metadata-only board/stats 已部署；缺長期 analytics 與 richer request controls | SQLite queue 支援 dependency、lease、unknown/manual-review；副作用不盲目重跑；看板不載入正文 |
| Cron／排程 | `/cron at|every|cron`；IANA timezone、≥60s、coalescing、audit、durable delivery | one-shot/interval/cron + delivery ledger | 核心排程已追平；reconciler snapshot/trend 已有，缺 deployed operational unit | loopback worker、明確 timezone、最小 60 秒、allowlist owner、可停用/審計 |
| Background agent | `/background` 建立隔離 DSH job；`/jobs` board/stats/show/requests/clarify/steer/ack/reject/取消/retry/resolve；polling outage 仍調度 | `/background` | 核心聊天不中斷與重啟保守恢復已部署；rc.2 缺官方 in-place steer/clarify apply seam | 前景可繼續互動；background 狀態/result 可查；重啟變 unknown 或安全恢復；未獲官方 seam 前請求不得注入 |
| Web／browser | authenticated、allowlist-bound Web fetch 與一次性 browser snapshot 已實作；生產 provider 仍未配置 | Web search/fetch/browser | 缺一手研究 provider 與持久互動瀏覽 | domain/URL policy、private-IP 阻擋、引用 provenance、大小/時間/下載限制；provider 啟用須另過 live gate |
| MCP／整合 | 官方 DSH MCP client、closed-schema/tool allowlist、authenticated loopback gateway 已驗證；生產 server 仍未配置 | MCP 與廣泛 integrations | 缺具體 production authenticated server | allowlist server/tool、schema validation、per-tool timeout、secret 隔離、health probe；provider 啟用須另過 live gate |
| 多模態 | photo/voice/document native-safe ingress、MIME sniff、預覽與 bounded archive inspection 已實作；不宣稱內容理解 | vision、transcription、文件解析、TTS | 缺內容理解與輸出 | 檔案型別 sniff、解壓/頁數/字元 budget、prompt provenance；不依賴不存在的 rc.2 upload method |
| CLI／其他通道 | smoke CLI、Telegram | normal CLI/API、25+ adapters | 缺 API、多通道與 forum/thread adapter | runner-neutral `AgentRunner`、session registry、product-control、guard 與 presentation seam 已由 Telegram/CLI 共用；後續只增加 adapter，不複製產品邏輯 |
| Dashboard／ops | healthcheck、`/doctor` 24h metrics、job/schedule counts、rollback image | Dashboard、logs、delivery/cron view | snapshot、7/30 趨勢、transition alerts、bounded route probes 已完成；缺 deployed unit/外部告警投遞 | 7/30 天趨勢、stale heartbeat/model route 告警、pending reply/job reconciliation；不讀任務內容 |
| 安全隔離 | 非 root、RO rootfs、drop ALL、NNP、limits、AppArmor、loopback；外部邊界另有 SSRF/schema/MIME/archive negative corpus | 3090 Hermes 現網較寬鬆 | XDSH 已較強；host network 仍是部署層待收窄項 | 每一 wave 均維持現有容器門檻；新增 network/tool 必須有 negative security corpus |

## 實施順序

順序按「後續能力依賴、不可逆風險、使用者價值」排列。前一 wave 的持久化、
審批、恢復與 metrics 是後一 wave 的安全基礎。

| Wave | 優先能力 | 為何先做 | Release gate |
|---:|---|---|---|
| 1 | Skill create/patch/diff/snapshot/audit/rollback | 補最大學習差距，且為 curator 提供所有權、hash、回滾基礎 | 自動候選不改行為；approve/reject/stale/rollback/security tests 全綠 |
| 2 | FTS session search + MEMORY/USER 分層 + Skill 使用成效 | 先建立可檢索知識與客觀命中資料，避免 curator 靠猜測 | 搜尋不洩漏跨 chat/session；固定 context 不膨脹；命中/成功 metrics 可查 |
| 3 | Durable outbox + crash reply recovery + busy queue/replace/cancel + session branch/rollback | 所有 background/Cron/Kanban 都依賴可靠狀態與送達 | kill-at-each-transition fault tests；不丟結果；副作用狀態不重複執行 |
| 4 | Durable jobs/Kanban + bounded background/subagent control + Cron | 在可靠 ledger 上加入自主工作，不讓 process-local job 冒充 durable | lease/heartbeat/dependency/manual-review、owner allowlist、3-agent/guard/resource ceiling |
| 5 | Authenticated Web/MCP/browser + native-safe media pipeline | 外部輸入風險最高，最後接入既有 guard、audit、job substrate | SSRF/zip bomb/MIME spoof/schema/timeout/credential negative corpus 全綠 |
| 6 | Activate one independently approved authenticated provider；normal CLI（已完成）、多 thread/channel adapter、dashboard/reconciler、共同 corpus | 先把已驗證 boundary 連到一個真 provider，再擴產品入口與證明，不重複核心產品邏輯 | normal CLI、read-only reconciler snapshot、7/30 trend/alert history 已完成；provider health/negative corpus gate；Telegram/CLI 共用相同 core；7-day soak；每分項分數 ≥ Hermes 基準 |

## 目前 Wave 狀態

- **Wave 1 完成並部署：** no-tools reviewer 只能產生 pending 候選；before-state
  hash、完整 bounded diff、五項無工具隔離 evaluation、Telegram
  approve/reject、mode-0600 snapshot/audit、stale-safe apply 與可驗證 rollback
  已通過 151 個本地測試及 3090 live preflight。任何 evaluation 失敗或後續手動
  修改都會阻止批准／回滾，不存在自動套用路徑。
- **Wave 2 完成並部署：** chat/session-scoped FTS 僅索引 bounded/redacted
  successful turns；USER/MEMORY 共用固定 context budget；`/skills stats` 僅報
  實際選中 Skill 的 30-day observed outcomes，並明示非因果。161 個本地測試、
  no-network container preflight、4/4 DSH smoke、舊映像讀取新 ledger 均通過。
- **Wave 3 完成並部署：** 180 個本地測試；pending/sending/running fault
  injection；zero blind replay；首個短 text checkpoint；busy queue/replace/drop；
  一次性 restart queue；immutable hash checkpoint、branch、pre-rollback safety
  point 與 DSH generation reset。No-network production-equivalent preflight、舊映像
  state compatibility、4/4 final DSH smoke 全部通過；production image
  `sha256:856fb0c5c72f8e985fff49adea4fc0bd91605b6e2cbce6a0643f9b186e9ca18b`
  healthy/restart 0。

- **Busy-task decision slice completed locally (2026-08-31):** a bounded,
  runner-neutral classifier now explains whether a busy-chat message looks like
  a supplement, urgent insertion, replacement, or independent request. It only
  recommends; the user chooses one of five actions: interrupt with a redacted
  checkpoint and automatic continuation, same-session follow-up, ordinary FIFO,
  replacement, or drop. Interrupt is checkpoint-and-replay because the
  official DSH JSON-RPC protocol has no pause/steer request; approved
  credential turns fail closed for replay. B's continuation shares its
  insertion rank and runs immediately after B; same-session follow-ups run
  after explicit priority work and before ordinary FIFO. Queue schema
  migration, monotonic insertion ranks, cancellation/error races, and a full
  B-then-A smoke are covered by regression tests. This does not claim native
  in-place steering.
- **Wave 4 完成並部署：** durable jobs/Kanban、bounded background/subagent
  control、Cron 全部建立在 Wave 3 ledger 與 manual-review 語義上。199 個本地
  測試、no-network durable-jobs preflight、舊映像 delivery-state compatibility、
  4/4 真實 DSH smoke，以及真實 `/background` 端到端 smoke 全部通過；生產 image
  `sha256:01b40f14b44741cbe2e66b86e48506df6582c479d373fcba88cb423929d990e5`
  healthy/restart 0，Telegram menu 為 31 個 workflow。
- **Wave 5 完成並部署：** authenticated Web/MCP/browser boundary 與
  native-safe media ingress 已接入既有 guard、audit、job/outbox substrate。官方
  DSH `0.1.1-rc.2` MCP composition 以 loopback authenticated gateway 驗證（實機
  協商 `2025-11-25`）；首次 smoke 發現的 protocol-version 差異已固定支援
  `2024-11-05`、`2025-03-26`、`2025-06-18`、`2025-11-25`。本地 229/229 測試、
  strict mypy 59 files、Ruff、3090 五項 offline security preflight、官方 MCP
  adapter smoke、4/4 DSH smoke 與 35-command menu readback 全部通過；生產 image
  `sha256:cd417cdda5c7c13ea2a20fe22d4e00bfb9491cb0d2b30e214d16057269373794`
  healthy/restart 0。外部 provider 預設 fail-closed 且目前未配置，故不把安全
  boundary 誤報成已完成 provider 研究能力。
  追加 hardening 已关闭环境代理继承、重复 JSON 键/非有限值、非精确 loopback
  Host 端口、重复安全请求头和畸形媒体异常路径；发布镜像已重新验收并保留回滚点。

- **Wave 6 CLI slice implemented locally (2026-08-29):** the normal `xdsh` /
  `xdsh-cli` terminal adapter now uses the same runner-neutral guard, product
  control, named-session state, cancellation, and structured event presentation
  as Telegram. One-shot and interactive modes keep progress on stderr and
  Markdown answers on stdout; explicit runtime argv, loopback gateway validation,
  credential-by-environment references, path isolation, and session-state
  atomicity are covered by regression tests. No remote service or legacy state
  was changed in this local slice. API, forum/thread adapters, deployed
  reconciler unit, and an independently approved external provider remain
  separate gates rather than being implied by the CLI.

- **Wave 6 operations slice implemented locally (2026-08-29):** the
  runner-neutral `xdsh-reconcile` snapshot now has explicit `--record` trend
  persistence, 7/30-day aggregate windows, bounded transition alerts, and an
  opt-in capped loopback route execution probe. Telegram's scheduler and both
  `/doctor` views use the same aggregate seam. No task content or credential is
  stored, and no recovery/replay is automatic. A deployed service unit and
  external alert delivery remain release gates.

- **Wave 6 Kanban slice implemented locally (2026-08-29):** the durable job
  board now exposes an owner/chat-scoped, read-only projection with bounded
  status/type filters, lease and update age, dependency count, cancel intent,
  and partial/result character counters. Telegram `/jobs` renders at most 12
  metadata-only cards; `/jobs board` and `/jobs stats` never load task/result
  bodies, while `/jobs show <ID>` remains the explicit content path. The local
  gate is 275 tests with Ruff, strict mypy, and compileall clean. Durable
  clarify/steer requests are persisted but remain non-mutating because rc.2 has
  no safe native in-place steering method.

- **Wave 6 request-health slice implemented locally (2026-08-29):** global and
  owner/chat-scoped pending-request counts and ages now flow through the
  content-free job health summary, reconciler, and Telegram `/doctor`. An
  explicit age threshold reports `pending_interaction_stale`; observation never
  expires or applies a request. The local gate is 280 tests, and old boards
  without the optional interaction table remain readable.

- **Wave 6 request-audit slice implemented locally (2026-08-29):** `/jobs audit
  [工作ID]` exports a deterministic, whole-record-bounded JSON view of explicit
  clarify/steer requests and their decisions. Job prompts/results/session IDs,
  models, lease tokens, and credentials are omitted; no rc.2 prompt injection or
  automatic replay is implied. The local gate remains 280 tests.

- **Wave 6 audit-integrity slice implemented locally (2026-08-29):** interaction
  events now use a canonical SHA-256 `prev_hash`/`event_hash` chain. Read-only
  verification distinguishes empty, verified, legacy-unverified, and tampered
  history; `/jobs audit` reports it and reconciler marks tampering unknown. No
  repair or automatic request application exists. The local gate is 282 tests.

- **Wave 6 jobs-ops slice implemented locally (2026-08-29):** `xdsh-jobs` reads
  the same owner-scoped board, aggregate stats, and bounded interaction audit as
  Telegram through a query-only SQLite connection. It requires explicit owner
  and chat identity, discloses no task/result bodies, and exits non-zero on a
  tampered interaction chain; cross-owner views are empty. The local gate is
  285 tests. A human-readable format and deployed unit remain separate follow-up
  gates.

- **Wave 6 jobs-CLI text/exit slice implemented locally (2026-08-29):** the same
  consumer now has deterministic bounded text output for board/stats, explicit
  exit-3 missing-state handling, and strict legacy-integrity handling while JSON
  remains the default. It never creates or migrates state and keeps the tamper
  chain fail-closed. The local gate is 287 tests; follow mode and a deployed
  operational unit remain separate gates.

- **Wave 6 jobs-follow slice implemented locally (2026-08-29):** bounded
  JSON-lines observation now emits only meaningful owner-scoped board or audit
  changes by default, with explicit sample/duration/interval/byte limits and
  clean SIGINT semantics. Age-only drift is ignored for change detection, and
  the query-only path preserves the existing tamper and missing-state exit
  rules. The local gate is 289 tests; a shared cross-transport envelope and
  deployed operational unit remain separate gates.

- **Wave 6 shared-snapshot slice implemented locally (2026-08-29):** Telegram,
  `xdsh-reconcile`, and `xdsh-jobs` now share `xdsh.core.snapshots` for stable
  version/size/finite-value and recursive content-free field validation, with
  the reconciler's existing top-level JSON shape preserved. Job-card fields are
  serialized by one helper, and sensitive task/result/session/model/credential
  fields fail closed. The local gate is 300 tests; a parity self-check and
  deployed operational unit remain separate gates.

- **Wave 6 snapshot-parity self-check slice implemented locally (2026-08-29):**
  `xdsh-jobs self-check` compares the CLI and Telegram board/stats envelope
  field contracts and reports audit integrity without DSH/network/state writes.
  It is bounded, content-free, owner-scoped, and tamper-failing; the local gate
  is 302 tests. Stale-state policy visibility and a deployed unit remain
  separate gates.

- **Wave 6 stale-policy slice implemented locally (2026-08-29):** the parity
  self-check now uses an owner/chat-scoped, query-only health summary to expose
  running-job and pending-interaction ages against the reconciler's exact
  warning thresholds. It reports `normal`/`attention` without automatic action;
  the local gate is 304 tests. A single-job metadata inspection and deployed
  operational unit remain separate gates.

- **Wave 6 single-job inspect slice implemented locally (2026-08-29):** a direct
  owner-authorized `JobCard` read now powers `xdsh-jobs inspect <ID>` and
  Telegram `/jobs inspect`, joining scoped health and audit status without
  selecting task/result bodies. Cross-owner/absent IDs fail closed; tamper
  remains non-zero. The local gate is 308 tests; metadata diff and deployed
  operational unit remain separate gates.

- **Wave 6 bounded metadata-diff slice implemented locally (2026-08-29):**
  `xdsh-jobs diff <ID> --previous SNAPSHOT` compares a caller-supplied,
  content-free inspect envelope against the current owner-scoped card. File or
  stdin input, owner/chat/ID matching, recursive disclosure checks, byte caps,
  and tamper/legacy integrity policy all fail closed; only stable metadata
  deltas are emitted, with age-only drift ignored. The query-only command adds
  no ledger or runtime coupling. The local gate is 311 tests; Telegram `/jobs
  diff` parity and a deployed operational unit remain separate gates.

- **Wave 6 Telegram metadata-diff parity implemented locally (2026-08-29):**
  a document captioned `/jobs diff <ID>` now uses the same core validator and
  stable metadata delta projector as the CLI. Downloads are capped at 32,000
  bytes; unauthorized, malformed, cross-owner, and tampered snapshots fail
  closed without becoming tasks or being stored. The local gate is 313 tests;
  remote Telegram smoke and deployment remain separate gates.

- **Wave 6 state-free snapshot validation implemented locally (2026-08-29):**
  `xdsh-jobs validate <ID> --snapshot SNAPSHOT` checks a saved inspect envelope
  with no SQLite/state access, network, or runtime coupling. It reuses the core
  owner/ID, nested shape, content-free, byte-bound, and integrity checks; the
  local gate is 315 tests. Telegram document parity and deployment remain
  separate gates.

- **Wave 6 Telegram state-free validation parity implemented locally
  (2026-08-29):** a JSON document captioned `/jobs validate <ID>` uses the same
  bounded core validator without opening SQLite or invoking a runner. It is
  owner-scoped, content-free, tamper-aware, and non-persisting; the local gate
  is 316 tests. Freshness/replay policy and deployment remain separate gates.

- **Wave 6 snapshot freshness/replay guard implemented locally (2026-08-29):**
  inspect producers carry optional observation time, and CLI/Telegram diff or
  validation can enforce an explicit bounded age with future-clock rejection.
  Legacy envelopes remain usable without the option; the local gate is 318
  tests. Fingerprinting and deployment remain separate gates.

- **Wave 6 canonical snapshot fingerprint implemented locally (2026-08-29):**
  inspect envelopes carry an optional recomputable SHA-256 identity; mismatches
  fail closed while legacy envelopes remain readable. Diff exposes both IDs
  without treating them as signatures. The local gate remains 318 tests;
  hand-off bundling and deployment remain separate gates.

- **Wave 6 bounded snapshot hand-off bundle implemented locally (2026-08-29):**
  `xdsh-jobs bundle <ID>` emits a stdout-only content-free bundle with nested
  inspect snapshot, manifest, and recomputable fingerprints; `diff`/`validate`
  verify both layers. Telegram document uploads now use the same validator for
  `/jobs diff|validate`; the local gate is 320 tests. Deployment remains a
  separate gate.

- **Wave 6 complete snapshot contract registry implemented (2026-08-29):**
  the shared registry covers all ten snapshot kinds; CLI and Telegram
  self-checks compare field sets and verify fingerprint plus bundle-manifest
  invariants. The local gate is 321 tests. The next priority is an explicit
  expected-fingerprint `verify` hand-off check.

- **Wave 6 expected-fingerprint hand-off verification implemented
  (2026-08-29):** state-free CLI and Telegram workflows now require a complete
  `jobs_bundle` plus an explicit `sha256:` identity, and the registry covers
  ten snapshot kinds including `jobs_verify`. The local gate is 322 tests.
  The next priority is an opt-in, idempotent outcome record in the existing
  job history; ordinary validation remains state-free.

- **Wave 6 explicit verification outcome recording implemented (2026-08-29):**
  `--record` appends bounded, idempotent accepted/rejected fingerprint-only
  `bundle_verify` events to the existing job history; Telegram has matching
  syntax and malformed/cross-owner input remains no-write. The local gate is
  323 tests. The next priority is tamper-evident hashing for those legacy job
  events.

- **Wave 6 tamper-evident job-event stream implemented (2026-08-29):** every
  new `job_events` row now carries a global SHA-256 chain, and the read-only
  checker reports `verified`, `tampered`, `legacy_unverified`, or `empty`.
  Board/stats/inspect/follow/diff/bundle/self-check and Telegram metadata
  views expose the status; tampering returns exit 2 and strict mode rejects
  legacy rows. Pre-hash SQLite files remain readable without a read-only
  migration. The local gate is 326 tests; the next priority is a bounded,
  owner-authorized job-event history view that redacts fingerprint payloads.

- **Wave 6 job-event audit contract implemented (2026-08-29):** the redacted
  lifecycle export is now the shared `jobs_events` envelope. Its pure
  validator enforces scope, bounded ordered rows, safe labels, finite times,
  truncation counts, freshness, and integrity policy without state access;
  CLI `events` and Telegram `/jobs history|events` use the same contract and
  eleven-kind self-check registry. The local gate is 330 tests. The next
  priority is a state-free operator hand-off validator for saved event-audit
  documents.

- **Wave 6 state-free job-event hand-off validation implemented (2026-08-29):**
  `xdsh-jobs validate-events` and Telegram document captions now validate
  bounded `jobs_events` envelopes without state or runner access, including
  freshness and expected integrity status. New exports carry a recomputable
  envelope SHA-256 fingerprint; legacy unsealed exports remain readable. The
  shared registry/self-check now covers twelve kinds and both adapters; the
  local gate is 331 tests. The next priority is a state-free verifier for saved
  cross-adapter `jobs_contract_check` documents.

- **Wave 6 cross-adapter contract hand-off validation implemented (2026-08-30):**
  `xdsh-jobs validate-contract` and Telegram `/jobs validate-contract` document
  captions now validate bounded `jobs_contract_check` envelopes with no SQLite,
  runner, network, or state writes. The validator checks the current registry,
  every adapter field set, issue/status consistency, aliases, stale-policy shape,
  and legacy/tampered audit status; legitimate drift is returned as a bounded
  `jobs_contract_validate` result instead of being mistaken for a valid hand-off.
  The shared registry/self-check now covers thirteen kinds and both adapters.
  The clean public distribution gate now uses the selected Apache-2.0
  `LICENSE`/`NOTICE`, a strict export, and a fresh pinned Linux/3090 install
  matrix; the immutable RC2 archive remains unchanged.

- **Skill support-file and curation slice implemented locally (2026-09-02):**
  reviewer proposals may carry up to 16 bounded UTF-8 text resources (256 KiB
  total, 64 KiB per file) under safe relative paths.  Paths and bytes are
  included in the before/proposed/applied tree fingerprints, unified diff,
  isolated no-tools evaluation, mode-0600 atomic apply, stale check, and
  verified rollback.  Omitted resources are never interpreted as deletion;
  hidden, symlinked, binary, credential-bearing, or authority-injection files
  fail closed.  The deterministic curator now surfaces stale/low-success
  observations, and an explicit archive candidate can move a complete
  project-owned Skill tree to `.xdsh/skills-archive/<name>-<id>` and restore it
  after a hash check.  Telegram and the normal CLI expose list/diff/evaluate/
  approve/reject/rollback plus curator/archive controls; no path mutates the
  workspace without an explicit approval.  Malformed durable records,
  non-finite/duplicate JSON, and final-audit failures are covered by
  compensation tests.  Local gate: 572 passed, one sandbox-scoped
  loopback-listener skip; Ruff, strict mypy, and compileall are clean.  The
  exact final wheel was then exercised in a disposable RC2 container on 3090:
  the four smoke cases passed on the second run and five additional marker
  turns passed 5/5.  The first marker miss was retained as a strict,
  non-replayed transient provider variance.  This closes the
  outer Skill support/curator gap without claiming native DSH Host commands or
  automatic consolidation.

## 2026-08-29 provider 對齊與直接執行規則（目前切片）

Hermes 的非敏感模型契約已核對：`volc-coding` 指向 Volcengine ARK，
`local-llama` 指向 3090 本地路由；XDSH 不讀取 Hermes 憑據，也不把其
OpenAI-compatible endpoint 接到 DSH。XDSH 透過既有 loopback LiteLLM
Anthropic Messages `/model/info` 路由，使用受限的
`XDSH_MODEL_PROVIDER_ALIASES` 只對現存 model ID 做分組，並在選擇前執行
最小健康探測。這保留了首版協議邊界，同時讓 Telegram `/model` 顯示
`🔥 火山引擎 ARK · volc-coding` 與 `🖥️ 3090 本地 LLM · local-llama`。

同一切片把「先短暫規劃、再走最短安全路徑」固化在 core system-prompt
組合層，所有 runner 入口只注入一次；它要求批次化獨立操作、避免猜測性探索與
重複失敗重試，遇阻保留部分結果並回報，且不會繞過 guard、容器、網路或憑據邊界。
本地驗收為 245/245 測試、Ruff、strict mypy。3090 主機重啟後經既有
Cloudflare → 4090 → 3090 路徑完成候選驗收：image
`sha256:c7a774ee02f5d8fcfb988961edb433b88da44ef0d315781f6ea31530ea548434`，
`dsh --version` 為 `0.1.1-rc.2`，live catalog 為 2 providers / 6 model IDs，
健康探測為 5 available / 1 unavailable (`glm-5.1`) / 0 unknown；四案例
DSH smoke（one task 3.113s、multi-turn 36.929s、tool call 4.911s、cancel
5.699s）、五項安全 preflight、35-command selector/menu readback 均通過。
生產容器 healthy、restart 0，舊映像保留為停止的
`xdsh-telegram-pre-model-provider-direct-final3-e53e8943` 回滾點。這只驗證已配置的
LiteLLM Anthropic Messages 路由；未出現在 live catalog 的 Hermes 模型不會被
別名宣稱為可用，直接 OpenAI-compatible 仍留待獨立 gate。

## 量化完成標準

最終使用八個固定維度、每項 0–10 分。XDSH 必須在每一列都達到 Hermes 官方
基準，而不是只靠安全分拉高總分。

| 維度 | Hermes 基準 | XDSH release gate |
|---|---:|---:|
| 核心任務與工具 | 9.0 | ≥ 9.0 |
| Telegram／互動 UX | 9.0 | ≥ 9.0 |
| 會話／模型／context | 9.0 | ≥ 9.0 |
| 長任務控制 | 8.5 | ≥ 9.0 |
| Memory／Skill／學習 | 9.5 | ≥ 9.5 |
| 自動化／子代理／整合 | 9.5 | ≥ 9.5 |
| 安全隔離 | 4.5（3090 現網） | 維持 ≥ 9.0 |
| 運維與驗證 | 7.0 | ≥ 9.0 |

每個分數都必須附帶：固定版本、實際 capability、unit/integration 結果、隔離
live 結果與尚未測量的限制。共同 corpus 至少包含 coding、八檔研究、Web
引用、附件理解、並行子任務、排程、重啟恢復、session 搜尋與 Skill 再利用；
同模型可用時採同模型，否則明示 provider 差異。
