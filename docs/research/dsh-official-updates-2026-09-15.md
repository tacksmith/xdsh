# DSH 官方更新查核：0.1.1-rc.2 之后

查核日期：2026-09-15，Asia/Shanghai。仅核对官方 GitHub、npm 和固定 tag 文档；本报告不证明任何远端的实际安装版本，也未执行升级。

## 当前工程配套与主机核查边界

本地 `src/xdsh/version.py` 固定 XDSH 显示版本和 DSH runtime 均为
`0.1.1-rc.2`（XDSH 的 Python 包版本写作 `0.1.1rc2`）；独立发布的
Python SDK 固定为 `0.1.1rc1`，不能将其误读为 runtime 版本。
见[版本定义](../../src/xdsh/version.py)与[兼容性契约](../public/COMPATIBILITY.md)。

用户于本次核查中明确撤销所有 3090/4090 主机及其隧道、跳板的使用权限，
远端唯一允许 Ubuntu 1080。该限制已写入[仓库操作规则](../../AGENTS.md)，
覆盖旧部署记录中的访问顺序。`ubuntu-1080` 独立 SSH 只读连接成功；其默认
PATH 未找到 `xdsh`、`xdsh-telegram`、`dsh`，默认 Python 的包元数据未找到
`xdsh` 或 `deepseek-harness-sdk`。此检查未枚举所有虚拟环境或部署目录，
不能断言整台机器未安装，也不能把仓库锁定版本称为该机已运行版本。
本轮未安装、升级、迁移或重启远端服务。

## 1. 版本结论

`0.1.1-rc.2` 之后已有 **三个 RC**：`0.1.2-rc.1`、`0.1.5-rc.1`、`0.1.5-rc.2`。查核时最新 RC 为 `0.1.5-rc.2`；所有版本中最新的是当天发布的 **`0.1.6-alpha.1`**。官方 npm 包目前没有不带预发布后缀的稳定版，npm 的 `latest` 标签也仍指向 RC。[官方 npm registry](https://registry.npmjs.org/@deepseek-ai%2fdsh)、[官方 GitHub releases API](https://api.github.com/repos/deepseek-ai/deepseek-harness/releases?per_page=100)。

下表时间均为北京时间；GitHub `published_at` 与 npm `time[version]` 是不同时间，不能互相替代。

| 版本 | GitHub 发布时间 | npm 发布时间 | 当前 npm dist-tag |
|---|---|---|---|
| [0.1.2-rc.1](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.2-rc.1) | 2026-09-03 14:06:07 | 2026-09-03 14:21:52.107 | — |
| [0.1.5-rc.1](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.5-rc.1) | 2026-09-10 11:09:00 | 2026-09-10 11:12:53.293 | `latest` |
| [0.1.5-rc.2](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.5-rc.2) | 2026-09-10 23:09:34 | 2026-09-10 22:57:10.790 | `next` |
| [0.1.6-alpha.1](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.1.6-alpha.1) | 查核时没有 Release 条目 | 2026-09-15 11:23:13.750 | `alpha` |

时间与标签来源为上列 GitHub API 和 [npm registry](https://registry.npmjs.org/@deepseek-ai%2fdsh)。`0.1.6-alpha.1` 对应源代码 tag 已存在，解析到 `0a15e36e7f82b6ed45af6fa9759f29b40dcd965d`；最新 RC tag 指向 `fb2c4b9e698e30edb738bca4cf0618587db7d203`。[官方 tags API](https://api.github.com/repos/deepseek-ai/deepseek-harness/tags?per_page=100)。

中间还有 `0.1.2-alpha.1` 至 `.5`、`0.1.3-alpha.1` 与 `.2`、`0.1.5-alpha.1` 与 `.2` 的 GitHub 发布记录。查核时 `@deepseek-ai/dsh` 的 npm 版本清单不含 `0.1.2-alpha.1` 和 `0.1.3-alpha.1`；GitHub tag、GitHub Release 和 npm 包发布必须分别核对。[GitHub releases API](https://api.github.com/repos/deepseek-ai/deepseek-harness/releases?per_page=100)、[npm registry](https://registry.npmjs.org/@deepseek-ai%2fdsh)。

以上 npm 数值仅属于 **`@deepseek-ai/dsh`**，不能据此断定 `@deepseek-ai/dsh-sdk-jsonrpc-server`、其他 npm 包或 Python SDK 的版本。SDK protocol、SDK server 和 Python client 是不同组件。[官方 SDK protocol 说明](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.5-rc.2/packages/sdk/protocol/README.md)。

## 2. 已发布 RC 的主要变化

`0.1.2-rc.1` 的官方说明明确汇总自 `0.1.1-rc.2` 的变化：长会话与流式渲染减少开销；压缩计入图片；修复 Linux 持久 Bash 管道读取过早返回空输出；Python SDK、Headless、ACP 统一 Profile 启动并默认提供 `web_fetch`；ACP 增加会话与取消能力；`Session.events` 改成按需读取接口。ACP 的增强不能直接当作 SDK JSON-RPC 的增强。[0.1.2-rc.1 发布说明](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.2-rc.1)。

`0.1.5-rc.1` 汇总自 `0.1.2-rc.1` 的变化，XDSH 值得关注：

1. **流式工具调用修复**：续传分片中的空值不再覆盖 DeepSeek tool-call 的 ID 或名称，避免空名称失败及无法重新打开的记录。
2. **会话性能与生命周期**：改善长会话打开、恢复及续聊的卡顿和内存使用；持久化改由 `SessionHandle` 管理，`agentLoop.create()` 变为异步，同一 session 增加跨进程互斥锁。
3. **默认工具与 SDK runtime**：SDK/Headless/ACP 默认使用 `read`、`write`、`edit`；Web `minimal` 与 Python `sdk-minimal` 默认仅持久 shell。修复 Python 单文件 runtime 错误重写以 `node` 开头的 Bash 命令。
4. **上下文与模型**：支持模型显式声明的动态 system prompt 更新以保留 KV Cache；新增官方 `DeepSeek-V41-Flash`（`deepseek-flash`）支持。
5. **用户可见能力**：通用文件上传、文件预览 Sidebar、可继续子代理的排队/Steer/停止，及独立反馈提交。

来源：[0.1.5-rc.1 官方发布说明](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.5-rc.1)。这些是官方声明，尚未在 XDSH 的模型路由与真实工作负载中复测；该说明也没有提供可迁移到 XDSH 的性能提升百分比。官方模型支持这一条不构成对 Volc 路由 `deepseek-v4-flash` 的兼容性或性能证明。

`0.1.5-rc.2` 自身的说明只有反馈提交确认/失败保留，以及交付文件卡片、间距和图标优化；大部分 SDK、上下文和会话变化来自之前的版本。[0.1.5-rc.2 发布说明](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.5-rc.2)。

## 3. SDK JSON-RPC 与迁移边界

在最新 RC `0.1.5-rc.2` 的正式 protocol 文档中，请求仍只有 `initialize`、`session/prompt`、`shutdown`，通知仍是 `session.event`、`session.status`、`subagent.started`、`subagent.finished`。仍无取消、单 session 关闭或协议版本协商；`session/prompt` 返回的是入队凭据，不能当作该 prompt 的完成结果。因此不能宣称升级后获得原生 SDK `/compact`、`/goal` 或 `/plan` 控制面。[固定 tag 的协议表与限制](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.5-rc.2/packages/sdk/protocol/README.md)。

当前 RC 的初始化边界更明确：成功响应前等待插件树就绪，并由适配器校验 provider/model/reasoning effort；初始化尚未成功时拒绝 prompt。退出会释放根 runtime 并等待持久化等服务静止。具体工具、persona 和会话存储仍来自运行时组装，而非 JSON-RPC 服务自行提供。[固定 tag 的 SDK server 文档](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.5-rc.2/packages/sdk/server/README.md)。

会话格式已升至 **V3**：受支持的旧日志迁移时保留原文件并生成新版日志，新版不能由旧版降级读取。[0.1.5-rc.1 发布说明](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.5-rc.1)。迁移会把 system prompt 提升到消息历史，增加部分事件并重映射序号；`tool/code-dispatch*` 改为 `tool/ptc-dispatch*`，部分 surface 字段也发生变化。未知或未审计的旧内容可能被拒绝迁移；原始文件保持不变。[V2→V3 正式迁移规范](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.5-rc.2/packages/session/session-format-v2-to-v3/README.md)。

对 XDSH 的判断：值得做隔离升级验证，重点覆盖 `DshRunner` 事件转换、旧 session 恢复、初始化顺序、工具名、压缩与退出。现有官方说明不足以证明历史的上下文延迟问题已解决；也不足以跳过 SDK/runtime 成套锁定与回滚验证。此段为基于上述接口和格式变更的工程判断。

## 4. Alpha 与证据限制

`0.1.6-alpha.1` 的发布存在性已由 npm 和官方源码 tag 双重确认；查核时其 [GitHub Release 地址](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.6-alpha.1) 返回 404，发布列表没有该条目。已有 [RC.2→alpha.1 的官方 compare](https://github.com/deepseek-ai/deepseek-harness/compare/dsh-v0.1.5-rc.2...dsh-v0.1.6-alpha.1)，但本报告未完整审计其全部代码变化，不能把零散提交标题包装成正式发布说明。以上 SDK 行为结论限定于 `0.1.5-rc.2`。

发布变更范围可复核：[0.1.1-rc.2→0.1.2-rc.1](https://github.com/deepseek-ai/deepseek-harness/compare/dsh-v0.1.1-rc.2...dsh-v0.1.2-rc.1)、[0.1.2-rc.1→0.1.5-rc.1](https://github.com/deepseek-ai/deepseek-harness/compare/dsh-v0.1.2-rc.1...dsh-v0.1.5-rc.1)、[0.1.5-rc.1→0.1.5-rc.2](https://github.com/deepseek-ai/deepseek-harness/compare/dsh-v0.1.5-rc.1...dsh-v0.1.5-rc.2)。
