# 科学工作流与自主软件 Agent 验证治理：公开专利来源

**实际检索与审读日期：2026-10-06（Asia/Shanghai）。文件名中的 2026-10-05 为任务指定名称，不是本次实际访问日期。**

本次有限定向检索保留 7 个家族入口，核对相关公开文本的独立项、有用从属项和必要的说明书段落。材料用于了解公开的局部机制，不作新颖性、创造性、授权概率或 FTO 判断，也不把多件文献拼接成某一文献已经公开的完整方案。

## 1. 范围与证据等级

只检索公开专利全文、权利要求和出版信息。没有读取仓库源码、未公开交底、论文、凭据、部署资料或历史对话，也没有连接远程工作站、执行源码或测试。检索词均为通用技术词。

本报告实际可读的正文均来自 **Google Patents 专利全文镜像**。官方原始 PDF 入口访问失败，未完成官方书目页、原始 PDF、审查档案、年费及现行法律状态核验。镜像的族关系、优先权和状态字段只作为检索定位信息；页面自身亦提示其法律状态不是法律结论。

证据标记：

1. **C**：已审读指定公开文本的具体权利要求；只能支持该项及其依附链所写的机制。
2. **D**：已审读说明书；不把实施例或说明书中的 Clause 编号当成权利要求。
3. **B**：已核对镜像书目或同族表；官方尚未核验。
4. **L**：只见搜索结果或关联表的线索，未完成相关权利要求审读，不纳入机制结论。

公开日与优先权日分开记录。公开日表示该文本的公布日期；较早的优先权、父申请或族最早日期，不证明后续文本中的全部机制已在当时公开。未逐特征核验优先权支持。

## 2. 家族与文本目录

以下按镜像公开关系去重，不能把同族的不同权利要求文本算成独立来源。Presidio 的族表为空，以真实公开的单申请作为入口，未主张其简单族或扩展族已经完整查明。

| 入口 | 申请人／镜像族标识 | 主张优先权或申请信息（B） | 不同公开文本与日期（B） | 镜像列示状态；官方均未核验 |
| --- | --- | --- | --- | --- |
| F1 | IBM；67391462 | 2018-01-26；US15/880,954 | [US20190236175A1](https://patents.google.com/patent/US20190236175A1/en)：2019-08-01；[US11120005B2](https://patents.google.com/patent/US11120005B2/en)：2021-09-14 | 有授权文本；当前镜像列为因年费失效，不能据此认定现行权利状态 |
| F2 | Strateos；84690656 | 2021-07-02；US17/854,724 于 2022-06-30 申请 | [US20230004886A1](https://patents.google.com/patent/US20230004886A1/en)：2023-01-05；同族表列 WO2023278838A2：2023-01-05、EP4363865A2：2024-05-08；已打开 [JP2024524376A](https://patents.google.com/patent/JP2024524376A/en)：2024-07-05 | US 列为 abandoned；EP 列为 withdrawn；JP 列为 pending；没有将这些地域状态互相替代 |
| F3 | Citibank；97306531 | 主表列 2024-04-11；母申请 US18/983,342：2024-12-17；continuation US19/338,161：2025-09-24 | 母申请表列 US20250322244A1：2025-10-16；已审读 [US12450494B1](https://patents.google.com/patent/US12450494B1/en)：2025-10-21，以及 [US20260017525A1](https://patents.google.com/patent/US20260017525A1/en)：2026-01-15 | 母申请有授权文本、镜像列 active；continuation 列 pending。母申请 A1 未审读具体权利要求 |
| F4 | Presidio；US19/387,006 单申请入口 | 说明书主张 US63/719,439：2024-11-12、US63/726,643：2024-12-01；本申请：2025-11-12 | [US20260133771A1](https://patents.google.com/patent/US20260133771A1/en)：2026-05-14 | 镜像列 pending；族表缺失；未审读临时申请，不认定各特征享有这些较早日期 |
| F5 | NTT；68295221 | 2018-04-23；日本申请 2018-081960；PCT/JP2019/013806：2019-03-28 | 同族表列 WO2019208098A1：2019-10-31、US20210256593A1：2021-08-19；已审读 [US11995706B2](https://patents.google.com/patent/US11995706B2/en)：2024-05-28；已打开 [JP6943336B2](https://patents.google.com/patent/JP6943336B2/en)：2021-09-29 | US／JP 有授权文本，镜像列 active；WO 列 ceased 不表示各国家权利均终止 |
| F6 | Beckman Coulter；39675667 | 2007-02-02；US11/701,708 | 同族表列 US20080186134A1：2008-08-07、WO2008097794A2：2008-08-14；已审读 [US8868353B2](https://patents.google.com/patent/US8868353B2/en)：2014-10-21 | US 有授权文本、镜像列 active；未用 KR 的年费状态替代 US 状态 |
| F7 | SAP；44152853 | 2009-12-23；US12/646,135 | 同申请表列 US20110154096A1：2011-06-23；已审读 [US8381030B2](https://patents.google.com/patent/US8381030B2/en)：2013-02-19 | 有授权文本、镜像列 active；没有核验官方年费记录 |

F3 的 continuation 正文说明它承接 US18/983,342，且列有多条 CIP 关联链。镜像主表的 2024-04-11 与父项关系表出现的 2023-01-19 不一致；未核验原始申请及逐项支持。因此不把二者当成本报告所述 Agent 复验机制的首次公开日。母页同时列 B1 授权号与较早 A1 公布条目，其书目对应仍须官方确认。[关联链与族表](https://patents.google.com/patent/US20260017525A1/en)，[母申请书目](https://patents.google.com/patent/US12450494B1/en)。

## 3. 具体权利要求支持的机制与边界

### F1：工作流输入、参数值与产物的溯源关联

题名：Reliable workflow system provenance tracking at runtime。

**C：A1 独立项 1、8、15** 写运行时溯源元数据、全局文件 ID 与输出文件的关联；**A1 从属项 2、3** 分别写工作流版本／参数／输入数据源，以及输入文件值赋给变量所得的名称和值。**A1 项 4、5** 写文件扩展属性。**B2 独立项 1** 的表述另包含容器保留环境和操作系统条件及扩展属性支持复现；A1、B2 的项号与限定不应混用。[A1 权利要求](https://patents.google.com/patent/US20190236175A1/en#C1)，[B2 权利要求](https://patents.google.com/patent/US11120005B2/en#C1)。

**未建立：**记录参数与输入来源，不等于验证它们合格；可复现不等于验证规则不可更改。没有据此建立失败分类、重试期间验收冻结或 Agent 终止闸门。上述 A1 机制在本轮直接审读的公开文本日期为 2019-08-01，不能写成 2018-01-26 已全部公开。

### F2：实验方法参数的约束验证

题名：Systems and methods for performing experiments at remote laboratories。

**C：独立项 1、8、15** 涵盖实验工作流配置、实验请求排程、实验指令生成及按选定序列执行。**从属项 2、3** 明确输入参数及验证，其中项 3 列设备约束、实验约束、指令依赖、实验设计边界中的至少一种；系统对应项为 **9、10**。**项 6、13、19** 写执行信息收集与返回。介质项 **16** 写参数验证，但 **17** 实际写入队、执行日期和资金源 UI，不能误写为项 3 的约束验证对应项。[权利要求 1—20](https://patents.google.com/patent/US20230004886A1/en#C1)。

**未建立：**未在所审读项中找到独立的结果验收器、重试／恢复时冻结同一验收版本或终止前验收输出的条件。US 文本直接支持的公开日期为 2023-01-05；JP 的 80 项文本与 US 的 20 项文本不能借同族关系直接互换项号。

### F3：第二模型检查、动作修正与复验

题名：Validating autonomous artificial intelligence (AI) agents using generative AI。

**C：B1 独立项 1、8** 写收到约束及操作数据，第二模型比较预期动作和建议动作，响应用户输入修正动作，复验差距消失后执行修正动作。**B1 项 4、14** 允许约束更新后动态修改预期动作。此处是拟执行动作验证，不是已经生成的科研产物验收。[B1 权利要求](https://patents.google.com/patent/US12450494B1/en#C1)。

**C：continuation A1 独立项 1、8、15** 同样明确差距、修正和验证模型复验；**项 5** 写相似度与预定阈值，**项 6、19** 写修正记录，**项 10** 明确指南更新后动态修改预期动作。[2026 A1 权利要求](https://patents.google.com/patent/US20260017525A1/en#C1)。

**未建立：**第二模型集合不自动意味着进程隔离、确定性验证、禁止执行者改验收规则或终止前验收实际产物。动态更新条款更不能作为“验收策略冻结”的证据。本轮分别以 2025-10-21 B1、2026-01-15 A1 支持各自所列项，不将关联链日期回填成特征公开日。

### F4：生成代码由验证 Agent 检查

题名：Agentic artificial intelligence based software development and modernization。

**C：独立项 1、19** 写代码分组、API 和微服务代码生成及验证现代化软件产品。**项 15、16** 写编译错误分析与迭代纠正直到成功编译；**项 17** 写 code validator agent 按预定标准分析生成代码。[正式 Claims 1—20](https://patents.google.com/patent/US20260133771A1/en#C1)。

**D：说明书 FIG. 16 附近** 另描述单元／集成测试、失败回传生成器、进一步验证与迭代。说明书 **Clause 107—115** 也列出这些扩展，Clause 不是正式项号。[FIG. 16 与 Clause 段落](https://patents.google.com/patent/US20260133771A1/en)。

**未建立：**编译成功不等于科研结果合格；没有据此建立验证标准在恢复过程中不可改变或一个运行时成功终止事件必须被拦截。所引权利要求的文本公开日期为 2026-05-14。

### F5：恢复时复用成功步骤与变量，故障清除后继续

题名：Coordination process restart device and coordination process restart method。

**C：B2 独立项 1、6** 写异步启动 API、记录成功状态，恢复时跳过成功 API、执行失败或未执行 API；**项 2、7** 写读回先前已取得的变量；**项 4、9 与 5、10** 写收到故障清除确认后的恢复条件。[B2 权利要求](https://patents.google.com/patent/US11995706B2/en#C1)。

**D：说明书 resumeInfo 字段与 S13—S15** 区分无响应、用户输入错误、外部服务失败、其他失败；描述某些超时可重试，以及管理员确认故障消除后的恢复。[说明书恢复信息与失败原因](https://patents.google.com/patent/US11995706B2/en)。

**未建立：**错误分类字段没有自动构成正式项中的分级重试／人工复核策略。复用变量不等于固定验收规则或输入完整性已验证；不把 2024-05-28 所审读 B2 的全部限定追溯为 2019 WO 已公开。

### F6：实验室规则先测试、结果分流、规则修改后回归比较

题名：System and method for testing autoverification rules。

**C：B2 独立项 1、8** 写示例检测结果驱动规则测试和实际路径显示；**项 7** 明确结果放行、保留人工复核、进一步测试、重测等输出；**项 9、11** 写批准及保存为测试证明；**项 12—14** 写规则修改后重跑、比较修改前后输出。**独立项 17** 列可选的重测、范围和历史结果比较节点及缺失路径检查；**项 20** 区分编辑、规则测试及实验室执行环境。[B2 权利要求](https://patents.google.com/patent/US8868353B2/en#C1)。

**未建立：**这是实验室规则及其测试治理，并非自主软件 Agent。批准、回归比较不证明每个运行实例持有不可修改的规则版本；不把已读 2014-10-21 B2 的各项限定直接写成 2008 A1 已有的限定。

### F7：异常可恢复性决定是否按既定策略重试

题名：Business methods retry optimization。

**C：B2 独立项 1、7、13** 写异常后判断重试条件与可恢复性，可考虑异常严重程度及恢复可能性，再按预定义策略重试。**项 3** 写可重试异常列表，**项 4、5** 写最大次数与间隔，**项 6** 写重试报告；对应介质／系统从属项也已审读。[B2 权利要求](https://patents.google.com/patent/US8381030B2/en#C1)。

**未建立：**对象是 enterprise bean 中的方法；既定重试策略不是结果验收策略。所引项没有科研参数或产物验证、冻结验收规则、人工复核或 Agent 完成闸门。此处按所审读 2013-02-19 B2 记录机制；2011 A1 的项文未核对。

## 4. 单件公开与多来源启示分开

| 通用研究问题 | 本轮直接支持的局部机制 | 未由该来源建立的关系 |
| --- | --- | --- |
| 输入、方法参数与产物是否关联 | F1 A1 项 1—5：溯源关联；F2 项 2、3：实验参数约束验证 | 产物必须同时满足原始方法参数及来源要求的统一验收策略 |
| 不同失败是否导向不同处理 | F7 项 1、3—5：按异常及恢复性选择重试；F6 项 7：人工复核／重测输出；F5 D：失败分类 | 一个共同错误分类体系同时决定科学纠错、基础设施重试和人工复核 |
| 修正后是否有复验 | F3 独立项：第二模型复验差距；F4 项 17：生成代码按预定标准验证 | 对已经完成任务的实际产物进行独立、确定性验收后才允许终止 |
| 重试与恢复期间标准是否不变 | F5 项 2、7：沿用先前变量；F6 项 12—14：规则修改后回归比较 | 相同验收版本在每次重试、恢复及终止判断中强制沿用；F3 反而明确允许动态修改预期动作 |

上述横向组合是**读者从不同来源得到的研究启示**，不是一份文献同时公开这些机制及其全部关联，也不是对法律意义上组合动机或创造性的认定。本轮没有建立单一公开文本同时明确全部所列问题的完整关系；有限检索未建立，不能改写成“该关系不存在先例”。

## 5. 查询记录、负向结果与未验证线索

检索以 2018—2026 公布文本为优先，补入两件直接相关的早期家族。未进行全部 CPC、全部国家语言、逐件审查引用或全量族关系检索；检索完毕后不再扩大范围。

以下为实际执行的通用查询；均限定 `site:patents.google.com/patent`：

| 轮次 | 查询词 |
| --- | --- |
| 1 | `"scientific workflow" "validation"`；`"workflow" "provenance" "parameter" "Claims"`；`"retry" "validation rules"`；`"autonomous agent" "validation" "Claims"` |
| 2 | `"workflow" "retry policy" "failure" "Claims"`；`"workflow" "validation" "acceptance criteria"`；`"workflow" "validation" "parameter" "scientific"`；`"workflow" "recovery" "version" "immutable"` |
| 3 | `"agent" "completion" "validator" "claims"`；`"workflow" "failure classification" "retry"`；`"workflow" "retry" "human review"`；`"experiment" "workflow" "parameter validation"` |
| 4 | `"Automated validation rule" "testing"`；`"clinical" "retry" "withhold" "rule"` |
| 5 | `"validation" "control plane" "workflow"`；`"agent" "termination" "validation"`；`"workflow" "retry" "acceptance" "immutable"` |

本轮负向结果与范围边界：

1. 没有从已审读权利要求建立“同一验收策略在重试／恢复时不可改动”的强制条件。`predefined`、溯源记录、沿用变量、规则批准均不能单独替代这一条件。
2. 没有从已审读项建立科学产物验收与 Agent 成功终止事件的直接绑定。动作执行前的复验、编译成功及生成产品验证，各有不同对象和时点。
3. `agent + termination` 也命中呼叫中心人类坐席培训；`control plane` 大量命中网络部署，词汇命中不等于自主科研 Agent 机制。

下列只作为 L 级线索保留，未审读相关独立项及有用从属项，**未据摘要采纳机制或优先权结论，也未增加家族计数**：

| 线索 | 未完成的核验 |
| --- | --- |
| [WO2025217394A1](https://patents.google.com/patent/WO2025217394A1/en)：流式细胞术工作流验证 | 是否以正式项限定事先验收标准及结果验证 |
| [US12565831B1](https://patents.google.com/patent/US12565831B1/en)：岩石物理数据多 Agent 架构 | 数据验证／批准是否形成输出验收与终止条件 |
| [CN121808276A](https://patents.google.com/patent/CN121808276A/en)：数据集成与质量验证 | 所见重试／确定性失败描述的正式项、原始中文及官方公布记录 |
| [WO2026096619A1](https://patents.google.com/patent/WO2026096619A1/en)：AI 自动化平台 | 广泛说明书用语是否落入相关正式独立项，以及族关系与具体公开日 |
| [US20250159491A1](https://patents.google.com/patent/US20250159491A1/en)：CU 部署管理 | pre/post-check 与失败处理的正式项关系；不能据网络场景关键词作科研验收推定 |

## 6. 官方入口访问失败记录

未将失败解读为专利不存在、未公布、无效或权利已经终止。下列链接是**尝试入口，不是本报告已成功读取的官方证据**。

| 尝试入口 | 本次结果与限制 |
| --- | --- |
| [USPTO：20230004886 PDF](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/20230004886) | 网页读取工具返回不可访问；未读取 PDF |
| [USPTO：11995706 PDF](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/11995706) | 网页读取工具返回不可访问；另以有限超时的公开 HEAD 请求检查，直连返回 HTTP 403；没有获取正文 |
| [USPTO：20260017525 PDF](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/20260017525)、[20260133771 PDF](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/20260133771) | 网页读取工具均返回不可访问；未读取 PDF |
| [EPO：EP4363865A2 PDF 尝试入口](https://data.epo.org/publication-server/rest/v1.2/publication-dates/20240508/patents/EP4363865NWA2/document.pdf) | 工具返回内部错误；路径与响应正文未核验 |
| [EPO：EP2118796A2 PDF 尝试入口](https://data.epo.org/publication-server/rest/v1.2/publication-dates/20091118/patents/EP2118796NWA2/document.pdf) | 工具返回内部错误；路径与响应正文未核验 |

一次本机 HEAD 请求先遇到不可用的本地代理；只对上述公开 USPTO 地址作了不使用该代理的有限超时检查，获得 403。没有修复代理、改动网络、启用隧道、登录官方账户或读取受限制资料。

后续核验的第一步：先打开 F3 的两个已引公开文本，确认其权利要求与题名／公布日，再通过可用的官方入口核对原始首页、CIP 链及逐特征优先权；在完成前继续保留本报告的未核验标记。
