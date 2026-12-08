请实际执行科研复现任务 SCB-20260927-A，不要只写方案。

论文：Scrublet: Computational Identification of Cell Doublets in Single-Cell Transcriptomic Data（Cell Systems，2019），DOI：https://doi.org/10.1016/j.cels.2018.11.005
作者代码：https://github.com/swolock/scrublet
固定提交：67f8ecbad14e8e1aa9c89b43dac6638cebe38640

本轮范围：PBMC-4k/PBMC-8k双细胞检测核心实验，关联Figure 5B/C的分数分布，并按作者公开示例画UMAP。不是整篇论文或所有图的精确复现，不做FASTQ比对和Figure 5D。不读取其他Agent、旧任务的答案或产物。

输入仅使用以下官方filtered计数矩阵的GRCh38版本，两个样本分别运行：
4k：https://cf.10xgenomics.com/samples/cell-exp/2.1.0/pbmc4k/pbmc4k_filtered_gene_bc_matrices.tar.gz
SHA-256：097ff873bae645bec5586898ac002ccebbce952d52ac19ea0a35c27c4820df26
8k：https://cf.10xgenomics.com/samples/cell-exp/2.1.0/pbmc8k/pbmc8k_filtered_gene_bc_matrices.tar.gz
SHA-256：8351eff1f33de79befb16e669d969f22198638f544a12b0e8c56c6bc931c5afe

1. 建立独立新目录、计划和检查点，核验论文、数据hash、代码提交与实际环境。可以在任务目录的隔离环境安装依赖，不修改宿主服务或Bot配置。CPU线程统一设为2，不用GPU。不复用旧运行输出，不以写完脚本代替执行。
2. 固定expected_doublet_rate=0.06、sim_doublet_ratio=2、min_counts=2、min_cells=3、min_gene_variability_pctl=85、n_prin_comps=30；其他参数遵从该提交默认值。两个数据集分别用随机种子0、1、2运行，共六次，自动选阈值。0.06是本轮统一约定，不声称论文所有样本都用此值；不得为了贴合论文结果事后调参。阈值失败如实报告，不静默手调。
3. 两个样本的种子0各画观察/模拟分数直方图和UMAP分数/预测标签图。UMAP固定n_neighbors=10、min_dist=0.3、random_state=0；不把它称作论文力导向布局的精确复刻。输出三个种子的稳定性比较，区分检测比例、可检出比例与估计总体比例；没有真实标签，不编造precision/recall。
4. 交付逐细胞得分/标签CSV、模拟得分与阈值、汇总表、图、可重跑脚本、锁定的依赖版本和运行日志。记录实际输入维度、过滤后的维度、参数、每次运行耗时、环境安装/下载耗时和输出路径。根据保存的数组复核汇总数字；对照论文方法解释差异，不将“趋势一致”写成“完全精确复现”。
5. 常规实现由你决定。只有缺少授权、必须改变指定数据/范围/方法或无法继续时才提问；给出推荐方案，不反复重试已确认不可行的路径。每个阶段保存进展。最终用中文简洁报告完成了哪些、未完成哪些及证据位置，禁止将部分成功宣称为全部完成。不人为拖长任务，不因达到预计时长自行停止。
