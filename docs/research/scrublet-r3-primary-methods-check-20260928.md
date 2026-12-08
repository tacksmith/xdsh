# Scrublet R3：独立官方方法核验

日期：2026-09-28。仅核验方法基准，未读取三个 Agent 的本轮结果，未访问远端，未运行科研分析。

## 核验范围和证据等级

本次通过网络实际读取作者 GitHub 的当前 `scrublet.py`、`helper_functions.py` 与官方入门 notebook。`master` 为可变引用，本次未取得提交 SHA，故这些证据不证明某个安装版本与 2019 年实现相同。论文 DOI 为 [10.1016/j.cels.2018.11.005](https://doi.org/10.1016/j.cels.2018.11.005)。PMC 本次出现验证码，`report=xml` 和 Europe PMC 全文接口未能取得内容，Cell 返回 403；不能声称重新独立读到了论文。

论文专属参数与 Table 2 下列结论继承自 [R2 原文核验记录](scrublet-r2-primary-methods-check-20260927.md)，该记录记载 2026-09-27 直接读取原文；应与本次实际读取的代码证据分开使用。

## 论文 PBMC 核心基准（旧档原文证据）

| 项目 | 论文要求 | 原文定位 |
|---|---|---|
| 输入与过滤 | 10x 2.1.0 filtered counts；基因 ≥3 counts 且 ≥3 cells，V-score 前 15%；4k/8k 保留基因 1,129/1,307。不能添加未说明的细胞 QC。 | [PBMC methods，S48](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#S48) |
| 变换与降维 | 按观测细胞统计量缩放，不减均值，Truncated SVD，30 维；模拟细胞复用观测数据的基因选择与变换。 | [Default preprocessing，S19](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#S19)、S48 |
| 分类 | k=50，模拟比率 r=5，4k/8k 预期率 .03/.06；联合图邻居数约 300。 | [KNN，S21](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#S21)、S48 |
| 阈值 | 本实验目测模拟得分双峰谷地；相关段落未给精确数值。不能用自动算法输出或教程示例充当论文已公开阈值。 | [Threshold，S22](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#S22)、S48 |
| 汇总 | 4k/8k：细胞数 4,352/8,391；检测率 1.8%/4.1%，可检测比例 53%/61%，总率估计 3.5%/6.8%，预期 3%/6%。均为报告精度，不能要求舍入值相除精确匹配。 | [Table 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#T2) |

旧档亦明确：未确认论文原始随机种子、精确软件提交、参考基因组目录或数值阈值。R3 指定 GRCh38，不能把该任务约定反推为原作者已证实使用的版本。Figure 5D 跨数据集映射另有方法，不属于仅独立检测两个数据集就能证明复现的内容。

## 当前作者代码：本次直接核验

来源：[scrublet.py](https://raw.githubusercontent.com/swolock/scrublet/master/src/scrublet/scrublet.py)。

- 构造默认 r=2、预期率 .1、k=round(.5√N)、seed=0；`scrub_doublets` 默认 mean_center=True。PBMC 论文要求需显式传参。
- `mean_center=False, normalize_variance=True` 走 TruncatedSVD；30 维，观测拟合、模拟投影。
- 邻居实际数量 round(k×(1+n_sim/n_obs))，所以 k=50、r=5 与 300 邻居兼容。
- 自动 `call_doublets()` 用模拟分数的 `threshold_minimum`；失败可能返回 None。显式 `call_doublets(threshold=...)` 才重算阈值和分类，得分严格大于阈值；仅改 `threshold_` 会留下旧分类。
- detected_rate 为观测通过比例，detectable_fraction 为模拟通过比例；estimated_total=前者/后者，非已知真实率。报告须从保存数组计算，不能混用覆盖阈值前后的变量。

来源：[helper_functions.py](https://raw.githubusercontent.com/swolock/scrublet/master/src/scrublet/helper_functions.py)，结合上面的调用顺序。

- `normalize_variance` 除以观测标准差（sqrt variance），不除以 variance；模拟使用同一标准差，不减均值。
- 最初归一到观测全基因总量平均值，再选基因；模拟后统一归一到 1e6。保存的全基因总量仍是分母，不能筛完基因后重新按子集总量归一。
- V-score 在最初归一后的观测矩阵求值；表达过滤同样检查该矩阵的 ≥min_counts，至少 min_cells；不能简化成全数据总 counts≥3。
- 第 85 百分位保留高 V-score，不是保留 85%。稀疏 variance 使用总体二阶矩差，不能无声明替换为样本方差或另一 HVG 方法。

## 官方教程并非论文实验参数

[作者 scrublet_basics.ipynb](https://raw.githubusercontent.com/swolock/scrublet/master/examples/scrublet_basics.ipynb) 直接使用 GRCh38，保存输出为 8,381×33,694；示例 `min_counts=2`、默认中心化 PCA，r/k 使用构造默认，预期率 .06，自动阈值示例约 .22。教程另外展示 .25 作为手动重判示例。这些不是论文实验阈值的独立证据。教程形状与 Table 2 的 8,391 不同，只能证明存在输入/处理差异，不能独断为 GRCh38 或软件版本造成。

## 审查落点

应分别验证有效调用参数、实际选基因与输入维度、保存得分和最终判定阈值、汇总单位及舍入。参数匹配、结构校验与图形相似均不能单独证明科学复现正确；事后调阈值命中论文数值属于目标拟合，应单列敏感性分析，不计为主结果。原文无法本次重新获取的部分保留证据边界，不补猜。
