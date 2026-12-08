# Scrublet R2：独立原文方法复核

核验日期：2026-09-27。仅阅读既有独立审计及论文原文；未读取三个 Agent 的运行记录、产物或远程状态，未运行实验。

**结论：既有审计的核心方法判断成立，但 Default Preprocessing 的锚点应由 `#S25` 改为 `#S19`。** 本次独立读取了 PMC 的 `?report=xml` 页面（实际返回 HTML），不是仅复述旧报告。普通 PMC 页面触发验证，Europe PMC 全文 API 返回 HTTP 500；不能据此声称 Europe PMC 已核验。

## 可用于评分的原文基准

| 项目 | 原文明确内容 | 定位 |
|---|---|---|
| 输入及基因筛选 | 使用 10x 2.1.0 链接的 filtered counts；基因 ≥3 counts、≥3 cells，V-score 前15%；保留基因数4k/8k为1,129/1,307。不是新增细胞QC阈值。 | [PBMC methods，S48](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#S48) |
| 归一化及降维 | 每细胞总量归一至观测细胞平均总量；PBMC 多浓度实验特例为按标准差缩放、不减均值，以 truncated SVD 代替中心化 PCA；保留30维。模拟双细胞复用观测数据的基因选择与变换。 | [Default Preprocessing，S19](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#S19)，后续 Doublet Simulation；S48 |
| 分类参数 | k=50，r=5，预期双细胞率4k=.03、8k=.06。k指观测邻居基准；实际联合图邻居数 round(k×(1+r))=300，不应把50与300误判为矛盾。 | [KNN Classifier，S21](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#S21)；S48 |
| 阈值 | 根据模拟双细胞分数直方图双峰间谷地目测选择。论文也提供自动 minimum 方法，但PBMC实验明确采用目测；该段未给精确数字。 | [Threshold，S22](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#S22)；S48 |
| 输入数与汇总 | 论文4k/8k为4,352/8,391 transcriptomes；检测率1.8%/4.1%，可检测比例53%/61%，估计总比例3.5%/6.8%，预期3%/6%。 | [Figure 5及相邻Results](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#F5)，[Table 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/?report=xml#T2) |

## 不确定性与评分边界

- 本文相关方法未明确原始随机种子、精确软件提交、PBMC数值阈值或参考基因组目录；不能把现代默认值或作者教程自动等同于论文实现。本次只查论文，未独立下载当前10x数据，因此不重新认证旧审计中的当前文件维度及归档内容。
- Table 2 是四舍五入汇总。不能要求用这些已舍入比例精确相除重现另一已舍入比例；应查实际计数和运行输出。拟合阈值以命中表中数字属于目标拟合，不是独立验证；数值更接近也不能证明原作者使用了不同于明示方法的中心化PCA。
- 本轮“核心实验”可将S48和Figure5B/C列为必需，把跨数据集映射、标记基因分析与完整图形重建单列扩展，避免暗中扩大题目范围。若声称复现Figure5D，须另核验S50所述4k拟合、8k投影、30簇与最近邻映射，不可只运行两次检测器就算完成。
- 以上为预先确定的方法基准，不是对任一 Agent 的表现结论；文件/数组检查只能证明产物结构或算术一致性，不能替代科学有效性核验。
