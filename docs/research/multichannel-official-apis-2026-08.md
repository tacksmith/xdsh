# XDSH 多通道官方接入核查（2026-08-30）

## 结论先行

XDSH 可以增加 Discord、钉钉和飞书/Lark，而且这三个平台都有适合 WSL
本地部署的**出站长连接**模式：Discord Gateway、钉钉 Stream、飞书/Lark
WebSocket 长连接。它们不要求把 XDSH 的 HTTP 服务暴露到公网，最符合项目
现有的 loopback-only 和容器隔离约束。

WhatsApp Cloud API、微信公众号和企业微信自建应用的官方入站路径是
Webhook/回调。它们要求平台能够访问一个公网 HTTPS（或平台明确允许的公网
地址）端点；单纯绑定 `127.0.0.1` 的 WSL 服务不能直接接收消息，必须增加一
个经批准的、只转发到 loopback 的 HTTPS ingress/tunnel。企业微信**群机器人
Webhook 只能发消息**，不能作为交互式 XDSH 通道。个人微信没有可供本项目
采用的官方通用机器人 API；不应使用逆向协议或 Web 自动化冒充官方接入。

因此，“安装 XDSH 后只申请一个 Telegram Bot 就能连接”只适用于 Telegram
这一通道。每个新增平台都需要各自的应用、权限和凭据；WhatsApp 还需要
Meta Business/WABA/业务号码等资产。凭据只能由部署者通过环境变量或
`~/.xdsh` 下的 mode-0600 文件提供，本文没有读取或保存任何真实凭据。

## 证据范围与方法

- 核查日期：2026-08-30（文档内容可能继续变化，发布前应重新运行各平台的
  版本/权限检查）。
- 只采用平台官方文档、官方 SDK/源码或官方政策。钉钉的开发者百科是钉钉
  官方维护的文档站；WhatsApp 的 Node SDK 仓库虽然已归档，仍只用其记录的
  webhook 协议事实，生产实现应以当前 Meta Cloud API 文档为准。
- 没有调用任何真实平台 API，没有登录控制台，没有读取 token/API key。

## 平台能力对照

| 平台 | 官方入站方式 | 是否可仅出站长连接 | 认证/验签 | 关键限制 | WSL 首选度 |
|---|---|---:|---|---|---:|
| Discord | Gateway `INTERACTION_CREATE`；或 HTTP Interactions | 是（Gateway） | Gateway bot token；HTTP 用 Ed25519 `X-Signature-Ed25519` + timestamp | HTTP 初始响应 3 秒；interaction token 15 分钟；`MESSAGE_CONTENT` 是特权 intent | 高 |
| WhatsApp Cloud API | Meta Webhooks（GET 验证 + POST 事件） | 否 | verify token；POST `X-Hub-Signature-256`/App Secret；Graph Bearer token | WABA 必须订阅；需要公网 HTTPS；24 小时客服窗口外通常只能用已批准模板 | 低（需 ingress） |
| 钉钉应用机器人 | Stream WebSocket（推荐）；HTTP 回调 | 是（Stream） | Client ID/Secret；Stream SDK 负责连接鉴权；自定义 Webhook 另有 HMAC 加签 | 群聊通常只有 `@` 机器人消息；需 ACK/幂等避免重推 | 高 |
| 飞书/Lark 应用 | SDK WebSocket 长连接（企业自建应用）；HTTP 事件 Webhook | 是（长连接） | 长连接内置鉴权/加密；HTTP 用 Verification Token/Encrypt Key | 长连接最多 50 个连接；处理约束 3 秒；HTTP challenge 1 秒 | 高 |
| 微信公众号 | HTTP 回调（GET 验证 + POST XML/事件） | 否 | `token + timestamp + nonce` 排序后 SHA-1；可选消息加密 | 需可访问的回调 URL；不是通用个人微信 Bot API | 低（需 ingress） |
| 企业微信自建应用 | HTTP 回调（加密 XML） | 否（官方回调路径） | Token + `msg_signature`/SHA-1；EncodingAESKey/AES；API access token | 首次/消息响应有严格时限，超时会重试；需公网回调地址 | 低（需 ingress） |
| 企业微信群机器人 | 仅向群 Webhook POST | 不适用 | URL 中的 key；无官方入站对话通道 | 发送通知，不支持接收用户消息 | 不作为 XDSH 通道 |

上述结论和具体实现边界如下详述。

## 1. Discord

### 官方传输和交互模型

Discord 把交互分成 Gateway 和 HTTP 两种互斥接收方式。应用默认通过持久
WebSocket Gateway 接收实时事件；也可以在 Developer Portal 配置
Interactions Endpoint URL，以 HTTP POST 接收 outgoing interactions。
官方总览明确说明这两种方式不能同时用于接收同一应用的 interactions：

- [Interactions & Commands](https://docs.discord.com/developers/platform/interactions)
- [Interactions Overview](https://docs.discord.com/developers/interactions/overview)
- [Gateway](https://docs.discord.com/developers/events/gateway)
- [Receiving and Responding to Interactions](https://docs.discord.com/developers/interactions/receiving-and-responding)

对 XDSH，第一版应选择 Gateway：进程只需要从 WSL 向 Discord 建立出站
TLS WebSocket，不需要开放端口或配置公网 URL。Slash command、按钮、菜单、
autocomplete 都会成为结构化 interaction；命令本身仍必须通过 HTTP API
注册。应用安装时至少需要 `bot` 和 `applications.commands` scope，且只请求
必要的 guild/channel 权限。

### 安全和时限

- HTTP interactions 必须验证原始请求体与
  `X-Signature-Timestamp + body` 的 Ed25519 签名；初始 `PING` 要返回
  `PONG`。签名失败应返回 401。来源：[Interactions Overview](https://docs.discord.com/developers/interactions/overview)。
- 无论 Gateway 还是 HTTP，收到 interaction 后必须在 **3 秒**内发送初始
  response；成功 defer 后，interaction token 可用于 follow-up，官方文档标为
  **15 分钟**有效。来源：[Receiving and Responding](https://docs.discord.com/developers/interactions/receiving-and-responding)。
- Gateway 的大多数事件需要声明 intents；`MESSAGE_CONTENT` 是特权 intent。
  未获批时，guild 消息的 `content`、附件等字段可能为空，但 DM、@机器人的
  消息和应用自己发出的内容有例外。来源：[Gateway Intents](https://docs.discord.com/developers/events/gateway)。
- 消息正文上限为 2,000 字符；创建消息请求上限 25 MiB。HTTP API 当前公布
  的全局 bot 上限为 50 requests/second，但 route 限制会变化，客户端必须
  读取 `X-RateLimit-*`/`Retry-After`，不能把 route 数值写死。来源：[Message Resource](https://docs.discord.com/developers/resources/message)、[Rate Limits](https://docs.discord.com/developers/topics/rate-limits)。
- Bot token 等同密码，不能写日志、镜像、manifest 或提交到仓库。来源：[OAuth2 and Permissions](https://docs.discord.com/developers/platform/oauth2-and-permissions)。

### XDSH 映射建议

`DiscordGatewayAdapter` 只负责连接、心跳/resume、intent、interaction
解析、消息分片和发送；统一 envelope 后交给现有 runner-neutral core。任务
启动时先用 interaction response/defer 占住 3 秒窗口，再由 outbox 更新进度。
使用 `allowed_mentions` 禁止模型输出意外提及；按 2,000 字符切分并保留
Markdown 语义。Slash 命令目录应由同一 XDSH command registry 生成 Discord
application commands，autocomplete 只做本地受限目录查询，不把任意用户输入
送入模型。

## 2. WhatsApp Cloud API（Meta）

### 官方前置条件和方向

WhatsApp Cloud API 是 Meta 托管的 WhatsApp Business Platform，不是个人
WhatsApp 登录接口。官方资料要求 Meta Business Portfolio、WhatsApp Business
Account（WABA）、业务电话号码和 Meta developer app；发送消息使用电话号码
对应的 phone-number ID 与 Graph API Bearer token。

- [Meta Cloud API overview](https://developers.facebook.com/docs/whatsapp/cloud-api/overview)
- [Meta Cloud API get started](https://developers.facebook.com/docs/whatsapp/cloud-api/get-started)
- [Meta 官方 WhatsApp Cloud API Postman workspace](https://www.postman.com/meta/whatsapp-business-platform/overview)
- [官方 Webhook subscriptions collection](https://www.postman.com/meta/whatsapp-business-platform/folder/ypn8q0n/webhook-subscriptions)

要收到某个 WABA 的事件，应用必须显式订阅该 WABA；订阅一次即可覆盖其下
电话号码。官方 Postman 资料同时列出常用权限
`whatsapp_business_management` 和 `whatsapp_business_messaging`。

### Webhook 验证和签名

Webhook 是唯一的官方入站实时路径：

1. Meta 用 GET 查询 `hub.mode=subscribe`、`hub.verify_token`、
   `hub.challenge` 验证端点；verify token 匹配时原样返回 challenge。
2. 后续 POST 是 JSON 事件。必须在**解析/重编码前**用 App Secret 对原始
   body 计算 HMAC-SHA256，并与 `X-Hub-Signature-256`（`sha256=` 前缀）做
   constant-time 比较。官方 Meta SDK 的 webhook 参考明确记录了这两个步骤：
   [WhatsApp.webhooks.start()](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/api-reference/webhooks/start/)。
3. Webhook 端点必须能被 Meta 访问；官方示例/集合要求 HTTPS 和有效证书。
   这与仅绑定 `127.0.0.1` 的 XDSH 进程不同，需要单独的、经过批准的
   public HTTPS ingress。来源：[Webhook payload reference](https://www.postman.com/meta/whatsapp-business-platform/folder/tduohwq/webhook-payload-reference)。

官方 Node SDK 已归档（[仓库状态](https://github.com/WhatsApp/WhatsApp-Nodejs-SDK)），
不能把它当成新的依赖锁定；XDSH 应直接使用当前 Graph API/Meta 文档或维护中
官方工具，并将 SDK 版本独立于 XDSH 发布节奏。

### 合规和产品限制

Meta 的 [WhatsApp Business Messaging Policy](https://business.whatsapp.com/policy/preview)
要求发送前取得明确 opt-in；用户最后一条消息后的 **24 小时**客服窗口内可
直接回复，窗口外发起消息通常必须使用已批准的 Message Template。长任务因此
不能假设数小时后仍可自由推送进度；XDSH 应保存 outbox 状态，窗口关闭后只在
策略允许且有模板时发送，或提示用户重新发起会话。

### XDSH 映射建议

适配器必须先验签、限大小、做 message-id 幂等，再把文本/媒体转换为统一
`InboundMessage`。Webhook 接收器只做快速 ACK，真正的 DSH 任务放入现有
bounded job/outbox；出站调用使用独立的 access token 环境变量。下载媒体时
继续套用 XDSH 的 MIME、SSRF、压缩炸弹和资源上限策略。没有公网 ingress 和
Meta 资产时只能做离线签名测试，不能宣称已接通。

## 3. 钉钉

### 应用机器人优先，群自定义 Webhook 不等价

钉钉官方把聊天机器人分为应用机器人和群自定义机器人，并明确推荐应用
机器人：应用机器人具备收发消息、单聊/群聊、Stream、OpenAPI 和互动卡片
能力；群自定义机器人主要用于向群发送通知。来源：[聊天机器人概述](https://opensource.dingtalk.com/developerpedia/docs/learn/bot/overview/)。

较新的自定义机器人页面也提供可选的 Outgoing 机制，允许群中 `@` 后将
回调 POST 到开发者地址；这仍然是受限的群回调，不等于完整应用机器人，且
需要公网回调地址。发送侧的加签算法是：

```text
string_to_sign = timestamp + "\n" + secret
HMAC-SHA256(secret, string_to_sign) -> Base64 -> URL encode
```

时间戳为毫秒且与服务端误差不能超过一小时。详见官方[自定义机器人接入和安全设置](https://open.dingtalk.com/document/orgapp/custom-robot-access)。

### Stream（WSL 首选）

钉钉 Stream 是反向建立的长连接，官方列出的优点是零公网 IP、零域名、
零证书、零防火墙白名单、零网关和零内网穿透；只要 WSL 进程能够访问公网，
就可用 SDK 建立 WebSocket。应用使用 Client ID（旧称 AppKey）和 Client
Secret（旧称 AppSecret），订阅机器人消息 topic
`/v1.0/im/bot/messages/get`。

- [Stream 模式概述](https://opensource.dingtalk.com/developerpedia/docs/learn/stream/overview/)
- [机器人接收消息（Stream 推荐）](https://opensource.dingtalk.com/developerpedia/docs/learn/bot/appbot/receive/)
- [Stream 协议](https://opensource.dingtalk.com/developerpedia/docs/learn/stream/protocol/)
- [官方 Python 教程入口](https://opensource.dingtalk.com/developerpedia/docs/explore/tutorials/stream/bot/python/intro/)

单聊消息可直接收到；群聊通常必须 `@` 机器人。每条 Stream 推送带
`messageId`，客户端应回复 ACK；不及时 ACK 可能导致平台重复推送。官方 SDK
会自动把成功回调转换为 ACK。长处理任务应先 ACK，再由 outbox 异步发送结果，
并以 messageId 做幂等键。

### XDSH 映射建议

第一版实现 `DingTalkStreamAdapter`，凭据只读取
`XDSH_DINGTALK_CLIENT_ID`/`XDSH_DINGTALK_CLIENT_SECRET`。不把群 Webhook key
当成双向会话凭据；若用户只提供群 Webhook，应明确显示“通知发送模式”，不
显示“交互式 Agent 已连接”。卡片/Markdown 是后续 presentation 能力，核心
事件仍先归一化为文本、任务状态和取消动作。

## 4. 飞书 / Lark

### 两种官方事件订阅方式

飞书事件订阅支持：

1. **使用长连接接收事件**：企业自建应用通过官方 SDK 建立 WebSocket，平台
   通过该连接推送事件。SDK 内置鉴权和加密，应用无需再实现 webhook 解密/验签。
2. **将事件发送至开发者服务器**：传统 HTTP Webhook，需要公网 IPv4 地址，
   并按应用配置的 Verification Token/Encrypt Key 校验和解密。

来源：[官方长连接接收回调文档](https://open.larkenterprise.com/document/event-subscription-guide/callback-subscription/step-1-choose-a-subscription-mode/configure-callback-request-address)。
飞书中国站的入口是[Feishu Open Platform](https://open.feishu.cn/)，Lark 国际站的入口是
[Lark Open Platform](https://open.larksuite.com/)；两站的事件订阅规范以对应页面
的当前版本为准。

### 长连接约束

- 长连接目前只支持企业自建应用，不支持商店应用。
- 每个应用最多建立 50 个连接；同一应用多 client 时是集群模式，事件只会
  随机投递给其中一个 client，不是广播。
- 收到事件后约 3 秒内处理完成；应快速确认并把长任务交给 XDSH job/outbox。
- 应用需要启用机器人能力及相应权限，例如以应用身份发消息、读取单聊消息、
  接收群聊中 `@` 机器人消息；权限名称和版本以控制台当前列表为准。

以上限制和行为见[官方长连接文档](https://open.larkenterprise.com/document/event-subscription-guide/callback-subscription/step-1-choose-a-subscription-mode/configure-callback-request-address)。

### HTTP Webhook 验证/加密

未配置 Encrypt Key 时，URL verification POST 会带
`challenge`、`token`、`type=url_verification`，应用必须在 **1 秒**内原样返回
`challenge`。配置 Encrypt Key 后，先解密 `encrypt` 再返回 challenge。官方
文档说明 Encrypt Key 路径使用 SHA-256 派生 AES-256-CBC key、PKCS7 padding、
随机 16 字节 IV 和 Base64；Verification Token 用于确认推送归属。可参考官方
[Encrypt Key 加密配置与事件接收说明](https://open.feishu.cn/document/ukTMukTMukTM/uYDNxYjL2QTM24iN0EjN/event-subscription-configure-/encrypt-key-encryption-configuration-case)。
生产实现应优先使用官方 `lark-oapi` SDK 的协议实现，而不是复制页面示例；
事件类型、字段和 SDK 版本应从 [Feishu Open Platform](https://open.feishu.cn/)
或 [Lark Open Platform](https://open.larksuite.com/) 的当前文档入口核对。

### XDSH 映射建议

WSL 第一版采用官方 Python `lark-oapi` WebSocket client，凭据为
`XDSH_FEISHU_APP_ID`/`XDSH_FEISHU_APP_SECRET`。HTTP 模式只在已有公网 ingress
且能安全保存 Verification Token/Encrypt Key 时启用。应用事件和卡片回调均
先转统一 envelope；卡片按钮可映射为取消、查看进度、继续会话等受限动作，
不得把卡片字段直接当作 shell 参数。

## 5. 微信公众号和个人微信

### 微信公众号（官方账号）

微信公众号的官方开发者模式是 HTTP 回调：开发者提供服务器 URL，首次验证
时微信 GET 发送 `signature`、`timestamp`、`nonce`、`echostr`；将 Token、
timestamp、nonce 按字典序拼接后 SHA-1，与 signature 比较，成功后原样返回
echostr。后续用户消息/事件通过 POST（默认 XML）到同一 URL，并继续做签名校验；
可在后台启用消息加密（EncodingAESKey）后按官方加解密流程处理。

- [微信公众平台接入指南](https://developers.weixin.qq.com/doc/offiaccount/Basic_Information/Access_Overview.html)
- [接收普通消息](https://developers.weixin.qq.com/doc/offiaccount/Message_Management/Receiving_standard_messages.html)
- [被动回复用户消息](https://developers.weixin.qq.com/doc/offiaccount/Message_Management/Passive_user_reply.html)
- [消息加解密](https://developers.weixin.qq.com/doc/offiaccount/Message_Management/Message_Encryption_and_Decryption.html)

这些官方页面可能因地区/登录状态而对自动抓取有限制，但链接指向微信官方
开发者文档；发布前应在目标公众号后台核对当前消息类型、回调时限与权限。
微信公众号没有 Discord/DingTalk 那种官方出站 WebSocket，因此 loopback-only
WSL 服务仍需要 HTTPS ingress。应用凭据和 access_token 不能写入 XDSH 包。

### 个人微信（明确不纳入）

微信个人账号没有公开、稳定、可审计的通用 Bot API。任何通过逆向 Web 协议、
扫码自动化或非官方客户端实现的“个人微信机器人”都不符合本项目“官方 API、
凭据隔离、可回滚”的边界；本研究不建议接入，也不把第三方兼容层标为官方
支持。

## 6. 企业微信（WeCom）

### 自建应用：可双向，但需要公网回调

企业微信自建应用在后台开启“接收消息”后，开发者提供 URL、Token、
EncodingAESKey。平台用 GET 携带 `msg_signature`、`timestamp`、`nonce`、
`echostr` 验证 URL；服务端校验签名、解密 echostr 后在限定时间内原样返回。
正式消息以加密 XML POST 到 URL，服务端校验 SHA-1、AES 解密，再按需要被动
回复或通过主动消息 API 发送。官方回调配置和接收消息文档：

- [回调配置（企业微信开发者中心）](https://developer.work.weixin.qq.com/document/path/90930)
- [接收消息与事件概述](https://developer.work.weixin.qq.com/document/path/90238)
- [发送应用消息](https://developer.work.weixin.qq.com/document/path/90239)
- [获取 access_token](https://developer.work.weixin.qq.com/document/path/91039)

官方协议要求快速响应；无法在窗口内完成模型任务时应先返回成功/空响应，
再用主动 API 异步回复。超时会触发重试，所以必须以消息 ID（或事件组合键）
做幂等。由于回调 URL 需平台可达，WSL 仍需 HTTPS ingress。

### 企业微信群机器人：只发不收

群机器人通过类似
`https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=<KEY>` 的 URL 接收
开发者 POST，用于文本、Markdown、图片、文件等通知；官方文档没有把它定义
为用户消息接收/会话 API。来源：[群机器人配置说明](https://developer.work.weixin.qq.com/document/path/91770)。
因此它可以作为 XDSH 告警/完成通知 sink，但不能单独满足“在聊天中与 Agent
交互”。若要做交互式通道，必须使用企业微信自建应用回调。

## 7. WSL 与 Docker 官方安装注意事项

### WSL 基线

Microsoft 官方当前建议：Windows 10 2004（build 19041）或更高版本/Windows
11 可用 `wsl --install`，新安装默认 WSL 2；用 `wsl --list --verbose` 检查
发行版和 WSL 版本，并用 `wsl --update` 获取更新。

- [Install WSL](https://learn.microsoft.com/en-us/windows/wsl/install)
- [Basic WSL commands](https://learn.microsoft.com/en-us/windows/wsl/basic-commands)
- [WSL troubleshooting](https://learn.microsoft.com/en-us/windows/wsl/troubleshooting)

对 XDSH 的安装脚本应先读状态而不是盲目覆盖：

```powershell
wsl --status
wsl --list --verbose
wsl --update
```

在发行版内使用独立 Python venv、独立 `DSH_HOME` 和 `~/.xdsh`；不要把
Windows 用户目录或另一套 agent 的 home 当作 DSH 状态目录。若使用本地模型，
另行验证 WSL GPU 驱动；本项目首版的 loopback LiteLLM/远端模型路径不应假定
WSL 有 GPU。

### Docker Desktop + WSL 2

Docker 官方要求至少 WSL 2.1.5，建议使用最新 WSL。启用 Docker Desktop 的
WSL 2 engine 前，应卸载发行版内单独安装的 Docker Engine/CLI，避免两个 daemon
和 socket 冲突；随后在 Settings → Resources → WSL Integration 中只启用需要的
发行版。官方还建议将源码放在 WSL Linux 文件系统而非 `/mnt/c` 以获得更好 I/O。

- [Docker Desktop WSL 2 backend](https://docs.docker.com/desktop/features/wsl/)
- [Develop with Docker Desktop using WSL 2](https://docs.docker.com/desktop/features/wsl/use-wsl/)
- [WSL best practices](https://docs.docker.com/desktop/features/wsl/best-practices/)
- [Docker rootless mode](https://docs.docker.com/engine/security/rootless/)

官方说明 Docker Desktop 的 `docker-desktop` 发行版与其他发行版隔离，但
Windows 进程仍可通过 `\\wsl$` 读取/修改 WSL 文件。若需要更强隔离，可考虑
Hyper-V backend 或 Enhanced Container Isolation；不要把 Docker socket 挂入
DSH 容器。

XDSH 的容器基线（见 [`docs/public/CONTAINER.md`](../public/CONTAINER.md)）仍然
适用：非 root 数字 UID、`--read-only`、`--cap-drop ALL`、
`no-new-privileges`、有限 CPU/内存/PID/临时空间，只挂载 XDSH-owned
`~/.xdsh` 子目录，不发布端口，不挂宿主 home、SSH key 或 Docker socket。
对需要 Webhook 的平台，公网 ingress 应是容器外/边界层的独立组件，内部
XDSH 服务继续只监听 loopback。

### DSH 安装与版本固定

DeepSeek 官方快速开始使用 npm/npx 启动 `@deepseek-ai/dsh`；官方 Python SDK
文档要求 Python 3.10+、Linux x64/arm64 或 macOS arm64，并建议每个任务使用
独立 workspace/session root：

- [DeepSeek Harness Python SDK guide](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/python-sdk.md)
- [DeepSeek Harness Python SDK README](https://github.com/deepseek-ai/deepseek-harness/blob/master/python/README.md)
- [官方 DSH npm 包](https://www.npmjs.com/package/@deepseek-ai/dsh)

XDSH 当前验证的配对是 DSH `0.1.1-rc.2` 与
`deepseek-harness-sdk==0.1.1rc1`。WSL 部署应先执行 `dsh --version`；若缺少
DSH，再安装与 XDSH release matrix 匹配的精确版本（当前为
`@deepseek-ai/dsh@0.1.1-rc.2` 及对应 JSON-RPC closure），而不是在生产脚本中
无条件跟随 `@latest`。运行时必须通过显式
`XDSH_DSH_RUNTIME_COMMAND` 指定，状态放在 `~/.xdsh/dsh-home`，并由
`xdsh-doctor --strict --probe-runtime` 验证。

## 8. XDSH 分阶段接入与测试矩阵

### 阶段 A：不需公网入站的通道（可先在 WSL 实测）

1. Discord Gateway：创建应用、Bot、最小 intents/permissions，验证 slash
   command、autocomplete、一次任务、多轮、取消和长消息分片。
2. 钉钉应用机器人 Stream：创建企业自建应用并开启 Stream，验证单聊、群
   `@`、ACK/重连、一次任务和取消。
3. 飞书/Lark 企业自建应用长连接：启用机器人和 `im.message.receive_v1` 类
   事件，验证单聊、群 `@`、卡片动作和重连。

这三项只需要 WSL 出站访问平台，最符合 loopback-only；每项都必须使用独立
测试账号/应用，不得复用 Telegram 或其他系统凭据。

### 阶段 B：需要公网 ingress 的官方回调

1. WhatsApp Cloud API：Meta 测试号码 + WABA subscription + HTTPS webhook，
   先测 GET challenge/HMAC，再测入站文本、出站回复和 24 小时策略。
2. 微信公众号：测试公众号服务器验证、加密/明文两种模式、文本事件和回复。
3. 企业微信自建应用：回调 URL 验证、加密 XML、快速 ACK + 异步主动回复。

Ingress 必须单独验收 TLS、来源校验、重放/时钟窗口、body 大小和幂等；
不能为了“方便测试”把 XDSH HTTP 服务直接绑定 `0.0.0.0`。

### 明确不作为交互通道的项目

- 企业微信群机器人：可加入 XDSH notification sink 测试，但不计入双向 Agent
  通道完成度。
- 个人微信：因没有官方通用 Bot API，保持不支持；不引入逆向库或扫码自动化。

### 每个适配器的统一验收项

- 结构化入站/出站 envelope、用户/会话隔离、重放幂等和凭据不落日志。
- 一次任务、多轮续话、结构化工具进度、取消、超时/重连和 bounded outbox。
- Markdown/卡片或平台长度限制下的安全分片；附件 MIME/大小/压缩炸弹检查。
- 只读 doctor/health 能报告配置缺失、权限不足、回调验签失败和平台限流，
  不把失败伪装成“任务失败”。

## 9. 对当前开源发布计划的影响

1. **第一优先**：保留 Telegram 作为开箱即用的最小入口；新增 Discord
   Gateway、钉钉 Stream、飞书长连接三个可选 extras。它们不要求改变 DSH
   runner 或公开监听边界。
2. **第二优先**：抽象一个 runner-neutral `ChannelAdapter`/envelope，复用现有
   session、job、outbox、render 和 guard；平台 SDK 只放在 adapter extras，
   不把平台 payload 带入 core。
3. **第三优先**：在取得用户明确提供的公网 ingress 和测试账号后，再接入
   WhatsApp/公众号/企业微信回调；把 24h 模板、消息加密和异步 ACK 写成各自
   policy，而不是共用 Telegram 假设。
4. 所有“已支持”标签必须以对应官方账号的真实 smoke 结果为依据；只有签名
   fixture 的测试只能标为 `contract-tested`，不能标为 `live`。

## 主要官方来源索引

- Discord：[Bots overview](https://docs.discord.com/developers/bots/overview)、[Interactions](https://docs.discord.com/developers/platform/interactions)、[Gateway](https://docs.discord.com/developers/events/gateway)、[Rate limits](https://docs.discord.com/developers/topics/rate-limits)。
- Meta/WhatsApp：[Cloud API overview](https://developers.facebook.com/docs/whatsapp/cloud-api/overview)、[Get started](https://developers.facebook.com/docs/whatsapp/cloud-api/get-started)、[官方 Postman workspace](https://www.postman.com/meta/whatsapp-business-platform/overview)、[WABA subscriptions](https://www.postman.com/meta/whatsapp-business-platform/folder/ypn8q0n/webhook-subscriptions)、[Webhook SDK reference](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/api-reference/webhooks/start/)、[Business policy](https://business.whatsapp.com/policy/preview)。
- 钉钉：[聊天机器人概述](https://opensource.dingtalk.com/developerpedia/docs/learn/bot/overview/)、[机器人接收消息](https://opensource.dingtalk.com/developerpedia/docs/learn/bot/appbot/receive/)、[Stream 概述](https://opensource.dingtalk.com/developerpedia/docs/learn/stream/overview/)、[Stream 协议](https://opensource.dingtalk.com/developerpedia/docs/learn/stream/protocol/)、[自定义机器人安全设置](https://open.dingtalk.com/document/orgapp/custom-robot-access)。
- 飞书/Lark：[Feishu Open Platform](https://open.feishu.cn/)、[Lark Open Platform](https://open.larksuite.com/)、[长连接回调](https://open.larkenterprise.com/document/event-subscription-guide/callback-subscription/step-1-choose-a-subscription-mode/configure-callback-request-address)、[Encrypt Key 加密配置与事件接收](https://open.feishu.cn/document/ukTMukTMukTM/uYDNxYjL2QTM24iN0EjN/event-subscription-configure-/encrypt-key-encryption-configuration-case)。
- 微信/企业微信：[公众号接入指南](https://developers.weixin.qq.com/doc/offiaccount/Basic_Information/Access_Overview.html)、[普通消息](https://developers.weixin.qq.com/doc/offiaccount/Message_Management/Receiving_standard_messages.html)、[企业微信回调配置](https://developer.work.weixin.qq.com/document/path/90930)、[企业微信接收消息](https://developer.work.weixin.qq.com/document/path/90238)、[企业微信群机器人](https://developer.work.weixin.qq.com/document/path/91770)。
- WSL/Docker：[Microsoft Install WSL](https://learn.microsoft.com/en-us/windows/wsl/install)、[WSL commands](https://learn.microsoft.com/en-us/windows/wsl/basic-commands)、[Docker WSL 2 backend](https://docs.docker.com/desktop/features/wsl/)、[Docker WSL development](https://docs.docker.com/desktop/features/wsl/use-wsl/)、[Docker rootless](https://docs.docker.com/engine/security/rootless/)。
