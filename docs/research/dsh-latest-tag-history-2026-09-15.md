# DSH npm latest 标签历史：证据与限制

查核日期：2026-09-15。仅使用公开资料；未访问任何远端主机。

## 结论

不能将 `latest` 理解成“固定选择 RC1”。公开的当时实测报告显示，
`@deepseek-ai/dsh` 的 `latest` 曾指向 **`0.1.1-rc.2`**；但本次未取得
官方 npm 标签变更审计日志，不能声称还原了全部历史标签。

## 已核查资料

1. 官方确认 `0.1.1-rc.2` 于 2026-08-21 发布；发布说明只涉及
   DeepSeek Files API 图片上传复用及图片缩放/格式转换。这证明版本存在，
   **本身不证明 npm `latest` 的历史指向**。
   [官方发布说明](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.1.1-rc.2)
2. 2026-08-27 的用户复现记录明确将 `@deepseek-ai/dsh 0.1.1-rc.2`
   标为当时 `latest`，并给出经 `npx` 启动的环境。这是发帖者的一手实测陈述，
   不是维护者的标签发布公告。
   [Discussion #4696](https://github.com/deepseek-ai/deepseek-harness/discussions/4696)
3. 2026-09-02 的另一份现场陈述明确记录 npm `latest` 仍为
   `0.1.1-rc.2`，而 `alpha` 已到 `0.1.2-alpha.5`。同样属于公开实测记录，
   不能把该帖子进一步分析的发布原因当作已获官方确认的事实。
   [Discussion #5417](https://github.com/deepseek-ai/deepseek-harness/discussions/5417)
4. 官方 RC2 发布 workflow 是人工触发的发布流程，并转调独立脚本；
   workflow 源码不包含该次 npm `latest` 修改的执行日志。因此未用源码
   推断“某次发布必然推进了 latest”。
   [固定 RC2 的发布 workflow](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.1-rc.2/.github/workflows/release-publish.yml)

## 对外表述边界

可说：“有 RC2；当时的公开实测记录显示 `latest` 曾为 `0.1.1-rc.2`。”
不要说：“已从官方完整标签历史证明历次 latest 分配”，也不要把
`latest` 或 RC 编号视为稳定性、兼容性保证。当前标签与后续版本请见
[同日官方更新查核](dsh-official-updates-2026-09-15.md)。
