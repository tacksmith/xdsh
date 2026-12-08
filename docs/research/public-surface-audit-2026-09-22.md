# 公開发布面审计（2026-09-22）

## 结论

最终 RC2 构建通过公开发布面审计，没有发现需要修改源码或重新切换运行实例的问题。

## 可复核结果

- 使用 `xdsh-release export` 从当前仓库生成干净公开树：225 个文件，4,119,607 字节。
- 使用 `audit_public_tree(strict=True)`：`passed=true`、`errors=[]`、`warnings=[]`。
- 公开树中的用户可见文案未发现 3090、4090、个人路径或真实凭据字面量。
- 未发现 Telegram Bot token、OpenAI/兼容网关密钥或其它可直接使用的凭据。
- 公开文档中的 Cloudflare/代理内容是通用的 loopback 安全配置说明，不包含账户、隧道或主机标识。
- 发布契约静态检查通过：`mypy src tests scripts/verify_public_artifacts.py scripts/public_install_matrix.py` 与对应 Ruff 检查均通过。
- 全量 `mypy src tests scripts` 已通过（223 个源文件）；本轮只修复了 6 个非公开维护探针脚本的类型标注与格式，不改变公开导出或运行时路径。

## 有意保留的安全保护

源码中仍会出现 `.xclaude` 字样，但它们只用于拒绝访问保留的旧运行时路径（例如根目录校验、工作区隔离和安装器保护）。这些不是产品品牌文案，也不是历史运行时数据；删除它们会削弱隔离边界，因此不应为了文字清理而移除。

## 与最终构建的关系

本审计只读取公开导出树，没有修改运行中的 1080 Bot，也没有读取或写入任何凭据。最终构建、校验和 Bot 切换证据分别见：

- `releases/publication-xdsh-0.1.1-rc.2-final/`
- `HANDOFF.md`
- `docs/public/RELEASE-MATRIX.md`

外部 GitHub/PyPI 发布仍需要发布者自己的账号授权；本地发布包已具备可上传状态。
