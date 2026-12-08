# 计算／科研工作流验收：窄主题公开一手补查

核验日期：2026-10-06。研究启动时间为 11:35:08（Asia/Shanghai），预算上限 12 分钟。本记录只讨论通用公开技术；不读取或评价本项目私有方案，不作专利授权概率判断。采用 background research 工作流，仅新建本文件。

取得的证据支持三个已有构件：产物完整性验收与有限重试；告警与阻断的不同处理；参考数值阈值与独立 sanity 检查。此次未取得“派生量发现错误→自动修正→限制后续执行范围”的完整直接披露。这是阅读范围内的证据缺口，不能解释为没有公开先例，也不能据此认定创造性。

## 检索与阅读边界

总计使用四个通用搜索查询，未搜索项目私有代码或精确候选条目：

1. `site.snakemake.readthedocs.io "ensure" "retries" "non_empty" "sha256"`
2. `site.in-toto.io "inspections" "return value" "MATCH"`
3. `site.reframe-hpc.readthedocs.io "performance" "sanity" "strict" "retries"`
4. `site.reframe-hpc.readthedocs.io "derived" "performance" "sanity"`

代表来源限制为以下三组官方来源，版本分别固定为 Snakemake 8.5.1、in-toto specification v1.0（文内版本 1.0.0）、ReFrame 3.0（文档标记 ec92346e）。检索摘要用于定位，不当作已读原文。网页工具返回的正文行号只作本次阅读定位；最终链接以版本和章节定位。没有安装或运行任何框架、模型或工作流。

## 一手来源 1：Snakemake 8.5.1

原文：[Snakefiles and Rules，固定 8.5.1](https://snakemake.readthedocs.io/en/v8.5.1/snakefiles/rules.html#ensuring-output-file-properties-like-non-emptyness-or-checksum-compliance)。

实际阅读：正文 “Ensuring output file properties…”（返回行 1066–1102）、“Defining retries for fallible rules”（1117–1131）；另外读取 “Code Tracking”（1169–1174）、“Rule dependencies”（1187–1213）及其邻近返回正文。没有通读全页或实际验证实现。

原文要点：进程正常生成文件后，`ensure` 在作业被判成功前检查非空或 SHA-256；空文件会使作业失败。`retries` 给每个作业设有限次数，示例为 3；文档明确建议把它与 `ensure` 组合。[校验章节](https://snakemake.readthedocs.io/en/v8.5.1/snakefiles/rules.html#ensuring-output-file-properties-like-non-emptyness-or-checksum-compliance)、[重试章节](https://snakemake.readthedocs.io/en/v8.5.1/snakefiles/rules.html#defining-retries-for-fallible-rules)。

位置性质：官方技术文档，不是专利；独立权利要求、从属权利要求均不适用。它直接给出“校验失败→有限重做”的组合动机。代码追踪说明实现改变可触发重跑，但没有在已读部分给出派生公式错误的识别、自动改写或修正权限。[Code Tracking](https://snakemake.readthedocs.io/en/v8.5.1/snakefiles/rules.html#code-tracking)。

时间限制：固定版本正文已取得；精确发布日未核验。官方 release 页与 PyPI 8.5.1 页的补取失败，不能用搜索抓取日期、页脚版权年份替代公开日；不存在本次已核验的专利优先权日。

## 一手来源 2：in-toto specification 1.0.0

原文：[官方 specification v1.0](https://github.com/in-toto/specification/blob/v1.0/in-toto-spec.md)。

实际阅读：标题日期与版本（返回行 190–196）；§1.5.1、§1.5.2（289–309）；§4.3.1 至 §4.3.3.3（527–680）；并取得 §4.4 的部分字段（681–711）。先定位 master 后改用固定 v1.0，并重新读取对应正文；没有把后来 master 的新增内容回填到 v1.0。

原文要点：§4.3.1 的 `expected_command` 差异仅告警、不使验证失败；§4.3.2.1 的 inspection 非零返回值应停止验证。§4.3.3.2 的 MATCH 比较名称与哈希；MATCH 未匹配本身只是未消费产物，严格拒绝还需后续 DISALLOW；REQUIRE 处理必需产物缺失。规则尾部默认 ALLOW，不能把 MATCH 单独写成必然阻断。[固定原文 §4.3](https://github.com/in-toto/specification/blob/v1.0/in-toto-spec.md#43-file-formats-layout)。

位置性质：规范，不是专利；独立／从属权利要求不适用。§1.5.1 提出与构建／测试框架集成的目标；§1.5.2 则限定为逐比特完整性，并把特定局部验证部署留在范围外。不能把命令一致性等同于科学方法有效性，也不能把通用 inspection 扩展点当作已经披露自动科研修正。[§1.5](https://github.com/in-toto/specification/blob/v1.0/in-toto-spec.md#15-goals)。

时间限制：固定文本标注 2023-06-02，版本 1.0.0；[官方文件历史](https://github.com/in-toto/specification/commits/master/in-toto-spec.md)同日有 “Mark specification v1.0”。这是文档及版本历史的日期证据，尚无独立公开存证。§1.3 的 2016／2017 历史不能证明本文每一项内容当时已存在；无专利优先权日。

## 一手来源 3：ReFrame 3.0 / ec92346e

原文组：[Programming APIs](https://reframe-hpc.readthedocs.io/en/v3.0/regression_test_api.html)、[Sanity Functions](https://reframe-hpc.readthedocs.io/en/v3.0/sanity_functions_reference.html)、[Command Line](https://reframe-hpc.readthedocs.io/en/v3.0/manpage.html)。

实际阅读：API 的 `check_performance`／`check_sanity`（返回行 100–120）、`perf_patterns`（622–638）、`reference`（784–815）、`sanity_patterns`（828–848）、`strict_check`（954–969）；Sanity Functions 的 `assert_reference`、`assert_true`、`avg`、`count`（255–305）；命令行的执行控制（179–211）。仅这些章节及返回邻近段落；实现 source 链接没有取得。

原文要点：`reference` 按系统／分区设参考数值、上下阈值及单位；`strict_check=False` 使 performance 阶段成功，`--strict` 可强制严格。sanity 是独立阶段，未配置表达式也会失败。这支持性能差异与 sanity 失败的分层，但不保证配置了数据／方法完整性检查，更不能推定任意科学数值偏差都适用非严格处理。[API reference](https://reframe-hpc.readthedocs.io/en/v3.0/regression_test_api.html#reframe.core.pipeline.RegressionTest.reference)、[strict_check](https://reframe-hpc.readthedocs.io/en/v3.0/regression_test_api.html#reframe.core.pipeline.RegressionTest.strict_check)、[sanity_patterns](https://reframe-hpc.readthedocs.io/en/v3.0/regression_test_api.html#reframe.core.pipeline.RegressionTest.sanity_patterns)。

派生量边界：`avg` 计算平均值，`assert_reference` 用相对上下阈值校验；这是一组派生计算／验收原语，未直接披露错误发现后自动修正派生值或公式。[Sanity Functions](https://reframe-hpc.readthedocs.io/en/v3.0/sanity_functions_reference.html#reframe.utility.sanity.assert_reference)。有限控制：`--max-retries` 规定失败测试的重试上限，重试目录附序号；它证明有限重试，不证明修正后按特定依赖范围继续。[Command Line](https://reframe-hpc.readthedocs.io/en/v3.0/manpage.html#options-controlling-reframe-execution)。

位置性质：官方框架文档；独立／从属权利要求不适用。性能调节、sanity 与有限重试在同一固定版本文档中并存；并存与提供接口均不等于特定纠错闭环已经披露。

时间限制：[官方 v3.0 release 页](https://github.com/reframe-hpc/reframe/releases/tag/v3.0)已读到 release 标签及 ec92346，工具正文显示 “04 Jun 09:00” 但未提供年份，故本次不报完整公开日。不能使用搜索引擎相对年份补全年份。版本页面的精确公开时点和专利优先权关系仍待核验。

## 三个给定公开编号：各一次有界获取，均未核验

| 编号与尝试的原文链接 | 实际取得／阅读范围 | 独立／从属／说明书位置 | 公开日、优先权及结论边界 |
| --- | --- | --- | --- |
| [CN122733680A](https://patents.google.com/patent/CN122733680A/en) | 网页工具仅返回不可访问错误；正文零字 | 均未取得 | 均未核验；不确认题名、主题、权利要求或组合披露 |
| [CN122089343A](https://patents.google.com/patent/CN122089343A/en) | 网页工具仅返回不可访问错误；正文零字 | 均未取得 | 均未核验；不确认题名、主题、权利要求或组合披露 |
| [US12671589B1](https://patents.google.com/patent/US12671589B1/en) | 网页工具仅返回不可访问错误；正文零字 | 均未取得 | 均未核验；编号形式不能代替有效公开记录 |

三次均为单次 Google Patents 原文入口获取，失败后未重试、未另搜摘要、未用生成式摘要补充权利要求。Google Patents 是原文访问入口，不是专利机关；即使取得文本仍需核对正式公报。此次没有可用于独立权利要求对照的已核验专利文本，不能将这些编号列成已确认最近现有技术。

## 组合动机与未取得部分

Snakemake 文档直接建议组合验收条件与重试，是已读的明确动机。in-toto 声明可与构建、测试框架集成；ReFrame 已把数值参考、独立 sanity 与有限重试放在同一测试框架内。因此，“数值规则负责计算结果、完整性规则负责产物／流程证据、有限重试应对暂时失败”的工程组合具有可说明的接口动机。跨三来源的这句话是研究推论，并非任何单一来源披露了完整联合实现。[Snakemake 组合建议](https://snakemake.readthedocs.io/en/v8.5.1/snakefiles/rules.html#defining-retries-for-fallible-rules)、[in-toto 集成目标](https://github.com/in-toto/specification/blob/v1.0/in-toto-spec.md#151-goals-for-implementation)、[ReFrame 执行控制](https://reframe-hpc.readthedocs.io/en/v3.0/manpage.html#options-controlling-reframe-execution)。

仍未取得的直接证据包括：将科学参考差异与方法无效／数据缺失严格对应到特定处理等级；自动定位并修正派生量的公式、单位或输入；修正后仅恢复获准的有限任务范围；及上述要素在同一公开文献中的确定执行关系。这里的“未取得”只限四个查询、三个代表来源及已列阅读章节，不能推广为全球不存在先例。

使用这些材料作查新支持时，应先固定待比较技术的相关日期，再按具体关系核对单篇公开；跨篇组合另行论证动机及技术效果。范围收窄本身不证明创造性；本记录不提供授权率、法律结论或私有方案评价。

## 获取失败和存档状态

ReFrame 3.11.0 的搜索片段提及 session 恢复，但完整网页获取失败，未纳入已核验披露。固定 ReFrame 原始源码、in-toto API 固定页、Snakemake 精确 release 日期的部分补取也失败；均不通过摘要补填。公共 HTTPS 的命令行补取受到本地代理／DNS 限制；未改网络、未读取凭据、未操作远程机器或生产状态，已继续用网页工具读取上述官方固定文本。

本文件为唯一写入物；仅保存公开链接、真实阅读范围及失败结果。下一步（两分钟内）：打开本文件的三个“时间限制”段落，标记正式日期核验仍待补证的位置。
