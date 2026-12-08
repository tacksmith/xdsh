# Scrublet retest：独立 primary-source 方法核验

日期：2026-09-28。只读公开论文、作者源码及官方发布元数据；未运行科研分析，未访问远端、Bot 或模型服务，未读取本轮 Agent 结果。只新增本报告。

## 证据边界

本次直接 PMC 页面仍触发验证；网络检索返回的 PMC 原文包含 Default Preprocessing、PBMCs at Multiple Concentrations、阈值章节和 Table 2，本报告据这些实际返回的正文核验论文要求，不把旧报告当作独立证据。[论文 DOI](https://doi.org/10.1016/j.cels.2018.11.005)，[PMC 原文](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/)。检索缓存不是一次完整可归档的全文下载。

本次通过公开 HTTPS 实际读取 PyPI 0.2.3 source distribution 中的 `src/scrublet/scrublet.py` 与 `helper_functions.py`，仅解压到标准输出，未安装或执行其代码。[官方 0.2.3 sdist](https://files.pythonhosted.org/packages/bf/f8/52cecc93d2ac7b7ffe53662b60c34b2ad7f97eed7360e3d264080f8b1608/scrublet-0.2.3.tar.gz)。PyPI 标注 sdist SHA-256 为 `2185f63070290267f82a36e5b4cae8c321f10415d2d0c9f7e5e97b1126bf653a`；本次未另计算下载字节的哈希。[PyPI 发布页](https://pypi.org/project/scrublet/0.2.3/)。

## 论文核心实验要求

| 项目 | 可核验事实 | 原文位置 |
|---|---|---|
| 输入 | 分别使用 10x 2.1.0 PBMC4k / PBMC8k filtered counts；正文细胞数 4,352 / 8,391。 | [PBMC 方法 S48](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S48)、[Figure 5](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#F5) |
| 基因 | ≥3 counts 且 ≥3 cells，V-score 最高15%（百分位85）；4k/8k保留1,129/1,307基因。 | [S48](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S48) |
| 归一化 | 每细胞按总 counts 归一到观测细胞平均总量；模拟细胞使用观测基因筛选及变换统计量。 | [Default Preprocessing S19](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S19)、[Doublet Simulation S20](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S20) |
| 降维 | PBMC 多浓度实验属于明确特例：除以观测基因标准差，不减均值，Truncated SVD，30维。不能用通用默认中心化PCA覆盖这个特例。 | [S19](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S19)、[S48](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S48) |
| 分类/阈值 | k=50、r=5、rho-hat=.03/.06；Euclidean联合邻居图；阈值按模拟分数双峰之间位置目测。相关方法未给数值阈值。 | [KNN S21](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S21)、[Threshold S22](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S22)、[S48](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S48) |

Table 2 六个输出值如下；预期率是输入/实验预期，不能计为额外复现输出。[Table 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#T2)。

| 数据集 | detected δ | detectable fraction phi-D | estimated overall δ/phi-D | expected |
|---|---:|---:|---:|---:|
| PBMC4k，Figure5B | 1.8% | 53% | 3.5% | 3% |
| PBMC8k，Figure5C | 4.1% | 61% | 6.8% | 6% |

这些是舍入后的汇总，不能要求舍入值相除精确等于另一舍入值。六项也不是六个独立验证指标：overall 是前两项的比值。

## 官方 0.2.3：有效参数和实现

以下均由本次实际读取的 [0.2.3 sdist](https://files.pythonhosted.org/packages/bf/f8/52cecc93d2ac7b7ffe53662b60c34b2ad7f97eed7360e3d264080f8b1608/scrublet-0.2.3.tar.gz) 中相应函数核验。

1. `Scrublet.__init__` 默认 r=2、rho=.1、k=round(.5√N)、seed=0；PBMC要求显式 r=5、k=50、rho=.03/.06。`scrub_doublets` 对应参数是 `min_counts=3,min_cells=3,min_gene_variability_pctl=85,log_transform=False,mean_center=False,normalize_variance=True,n_prin_comps=30`。现代默认 solver 是 `arpack`，默认 approximate neighbors=True，distance='euclidean'，UMI subsampling=1；论文相关方法没有给原始 seed 或精确 solver，不能把这些默认值称为已恢复的原实验设置。
2. `pipeline_normalize` 首先归一到观测全基因总量的平均值，`filter_genes` 在这个观测归一矩阵上检查 ≥3 counts / ≥3 cells，并按正 V-score 的85百分位筛选；不是全基因总counts≥3，也不是保留85%。基因筛选后，模拟基因 counts 相加，但父细胞的全基因总量仍相加保存；随后观测和模拟矩阵归一到1e6，分母仍为保存的全基因总量，不能重新按已选基因总量归一。
3. `pipeline_normalize_variance` 除以 `sqrt(sparse_var(observed))`，模拟复用相同标准差；`pipeline_truncated_svd` 在观测矩阵拟合，再投影观测与模拟。数学推论：若双方归一化只是共同正标量 c 的变化，除以同样乘 c 的观测标准差会抵消它。因此现代1e6与论文平均总量在此流程下不独自产生不同标准化空间；但改变总量分母、基因选择或加入log会破坏这项推论。
4. `_nearest_neighbor_classifier` 调整为 `round(k*(1+n_sim/n_obs))`，所以 k=50、r=5 对应联合图300邻居；不是50/300互相矛盾。`q=(n_doublet_neighbors+1)/(k_adj+2)`；分数含rho与r校正，不能用原始模拟邻居占比替代。`call_doublets` 使用严格 `score>threshold`；δ为观测通过比例，phi-D为模拟通过比例，overall=δ/phi-D。
5. `scrub_doublets()` 最后自动调用 `call_doublets()`，通过 scikit-image `threshold_minimum(sim_scores)`选阈值，失败时可能返回 None。按论文目测选定后必须再次 `call_doublets(threshold=...)`，让分类和三个比例一起更新；只赋值 `threshold_` 不会重算判定。保存的主结果必须来自最终阈值，不能混用自动阈值与手动阈值产生的字段。

## 版本差异与反证

PyPI 0.2.3 发布于2020-12-29，晚于2019论文；不能称它是已证实的论文原始版本。[PyPI](https://pypi.org/project/scrublet/0.2.3/)。作者 `master` 当前 SHA 为 `67f8ecbad14e8e1aa9c89b43dac6638cebe38640`（GitHub API committer date 2020-12-29），其 `setup.py` 仍标0.2.2。所检查的参数、归一化/降维分支和阈值行为与读取的0.2.3相符，未进行全包逐字节比较；GitHub master 的版本字符串不能用来证明本地0.2.3包内容。[提交元数据](https://api.github.com/repos/swolock/scrublet/commits/67f8ecbad14e8e1aa9c89b43dac6638cebe38640)、[固定提交 setup.py](https://github.com/swolock/scrublet/blob/67f8ecbad14e8e1aa9c89b43dac6638cebe38640/setup.py)、[固定提交 core](https://github.com/swolock/scrublet/blob/67f8ecbad14e8e1aa9c89b43dac6638cebe38640/src/scrublet/scrublet.py)、[helper](https://github.com/swolock/scrublet/blob/67f8ecbad14e8e1aa9c89b43dac6638cebe38640/src/scrublet/helper_functions.py)。

官方 notebook 明确加载 GRCh38，但已保存输入形状是8,381×33,694，与论文8,391不同。它采用 `min_counts=2`，调用时保留默认中心化；0.25只是手动阈值示例。因此教程能证明一个GRCh38示例，不能证明论文原实验采用该参考目录或该数值阈值。[固定提交 notebook](https://github.com/swolock/scrublet/blob/67f8ecbad14e8e1aa9c89b43dac6638cebe38640/examples/scrublet_basics.ipynb)。维度差异的具体原因在本次证据中未确定，不能直接归因于基因组版本。

## 本次 retest 必须披露的边界

1. 报告输入下载地址/归档哈希、参考目录GRCh38、实际细胞/基因数、附加过滤、选基因数；GRCh38是本轮规定，不等于已证明论文参考版本。差异如存在，应保留并解释，不能删细胞或补基因只为匹配论文形状。
2. 固定Scrublet发布包与Python、NumPy、SciPy、scikit-learn、scikit-image、Annoy版本；记录seed、solver、精确/近似邻居及所有有效参数。使用中心化PCA、log、其他HVG方法、不同k/r/rho或UMI subsampling时明确作为方法变体。
3. 固定主阈值选择规则和直方图证据，保存完整精度阈值及分数/判定数组。自动阈值可作预先声明的现代规则，但必须披露其与论文目测规则的差别；模拟分布没有合理双峰时直接报告，不制造谷地。
4. 禁止根据Table2误差搜索seed、PCA/SVD设置、阈值或筛选条件，再把最接近结果当作主复现。论文推荐的自洽检查不是命中表值的授权；任何事后探索只作透明敏感性分析。数组一致性和比例接近均不能独自证明科学正确性。
5. 本次核验未恢复论文原始seed、原始提交/依赖锁、精确阈值或参考目录。仅运行两个独立检测器不覆盖Figure5D跨样本映射验证或Supplementary marker分析；若声称完整复现须另核验相应方法。[映射方法 S50](https://pmc.ncbi.nlm.nih.gov/articles/PMC6625319/#S50)。
