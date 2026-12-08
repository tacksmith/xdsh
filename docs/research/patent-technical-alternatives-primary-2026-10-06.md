# 窄范围候选的制度依据与技术备选一手核验

核验日期为2026-10-06。本记录限公开文本的实际读取范围，不是正式查新报告、历史公开存证或授权意见。三个公开编号的独立补查见[单件访问记录](patent-original-entries-followup-2026-10-06.md)。没有上送项目私有权利要求或代码。

## 创造性评价的规则

[CNIPA 2023版指南修改解读（三）](https://www.cnipa.gov.cn/art/2024/1/18/art_2199_189864.html)，页面明示2024-01-18。实际读取“关于创造性”三部分及互联网公开日说明。合理起点须关联所解决的问题；共同起作用的区别特征整体考虑；客观问题不能暗含区别手段。效果相当可按替代技术方案评价，不自动有或无创造性；称公知启示仍须说明它如何解决该具体问题。

[CNIPA 第84号令](https://www.cnipa.gov.cn/art/2025/11/13/art_74_202560.html)的相关部分已在[先前制度核验](patent-grant-evidence-guidance-2026-10-06.md)读取，本轮重开原页面，不把它描述为新法律或新的完整案卷。申请尚未递交，无已确定申请日可用于最终现有技术资格判断。

## 大型科学文件的公开原语

| 固定文本或明示日期 | 实际读取及公开关系 | 不能据此归属的整体机制 |
| --- | --- | --- |
| [h5py 3.9.0 file](https://docs.h5py.org/en/3.9.0/high/file.html)，File drivers／Python file-like objects | `fileobj`可使用已打开的二进制对象；关闭顺序和复杂文件对象有明确风险提示 | 没有在所读段直接定位本项目完整的固定描述符、摘要、子进程限额和科学轴标识核对链 |
| [h5py 3.9.0 group](https://docs.h5py.org/en/3.9.0/high/group.html)，Soft／External links及Group.get | 外部链接可打开其他文件，`getlink=True`可查询链接类型；拒绝未知链接具有可说明的用途 | 查询链接类型本身不是完整部署隔离；不据此声称 HDF5 解析器可安全读取任意文件 |
| [SciPy v1.10.1源码](https://github.com/scipy/scipy/blob/v1.10.1/scipy/sparse/_compressed.py)，`check_format` | 压缩稀疏矩阵检查指针起点、长度、单调性和索引范围；严格检查为线性扫描 | 不直接披露 HDF5 同一文件描述符的验收过程；固定tag仍不等于本轮核验了最早公开时点 |
| [HDF Group 风险说明](https://www.hdfgroup.org/2026/01/26/safety-security-and-privacy-in-hdf5-a-shared-vocabulary/)，页面明示2026-01-26，Safety／Security部分 | 极端布局或损坏文件可消耗资源、崩溃／挂起；不可信插件可能具有宿主权限 | 风险与缓解动机不是对某一精确控制链的新颖性比对 |
| [HDF Group 审计发布公告](https://forum.hdfgroup.org/t/released-the-hdf5-safety-security-privacy-audit/13877)，帖子明示2026-09-02 | 文件元数据可影响资源、外部访问及插件加载；成功打开、格式一致和部署安全须区分 | 本轮读公告，不声称读了其链接的整份PDF。没有将14项发现数量当发生率或完整安全评分 |

固定 h5py／SciPy 文本已取得，但本轮没有独立核验其每项特征首次公开日；不补填版权年或抓取时间。指定 SciPy 1.10.1 文档入口访问失败后取得的是上表固定源码，不用最新文档代替。

## 审批式软件更新的公开原语

[TUF 规范 v1.0.33](https://theupdateframework.github.io/specification/v1.0.33/)明示Last modified为2023-04-14。实际读取§1.5.2的mix-and-match威胁、§2.1.3的snapshot角色、§4.4／4.5的版本及目标长度／hash，以及§5.5／5.6核验流程。整体版本和目标摘要用于防止拼入没有共同发行的文件；应用仍负责具体安装和错误决定。

这使“给 Skill 加hash、版本、批准和回滚”有明显既有更新安全近邻，但不等于TUF已披露特定 Skill 隔离评估／用户审批流程，或单件完整覆盖本项目。需要另行比较整体关系，不能以改名和增加审批按钮证明创新。

## 直接专利文本及本轮读取位置

| 编号 | 本轮实际位置 | 本轮可使用的日期类型 |
| --- | --- | --- |
| [US12243103B2](https://patents.google.com/patent/US12243103B2/en) | 正式Claims1／2／9的锁定工作流评价及追加输入；不是说明书中“Claims can Include”的设想段 | 页面B2公开日2025-03-04；不将2022优先权标签自动赋给全部后续特征 |
| [US12489756B2](https://patents.google.com/patent/US12489756B2/en) | Claims1／8的外置安全上下文、取消及恢复活动前校验；签名在从属6 | 页面B2公开日2025-12-02；不混用A1、其他同日案或优先权 |
| [CN121979150A](https://patents.google.com/patent/CN121979150A/zh) | 中文Claims1及10、从属2／3／6的版本、摘要、实验／回归和报告依据 | 页面A公开日2026-05-05，申请日2026-02-04；未取得正式公报或案卷 |
| [CN121029782A](https://patents.google.com/patent/CN121029782A/zh) | 中文Claims1的评判修正闭环、依附到10的SQL执行和复验，说明书迭代例 | 页面A公开日2025-11-28、申请日2025-08-12沿用[已核对记录](../launch/patent/scientific-acceptance-prior-art-2026-10-06.md)，不把说明书重试次数升格为主项 |

Google Patents是原文的访问／转录入口，不是法律状态或正式案卷的认证。以上读取不表示通读全部家族、全部引证或全文，也不代替逐特征原始日期核验。

## 获取失败和证据边界

本轮尝试ReFrame v3.0与Snakemake v8.5.1的GitHub发行API、in-toto specification v1.0 tag API，网页工具均不可访问。精确发行时间／完整tag指纹缺口保留；不把尝试过当取得。三编号补查也仍缺正式全文和一手日期。

原始PDF补取：D5／D6的已读中文页没有返回Download PDF链接；误将各页链接0当成PDF时，实际跳到不可访问的英文页，未取得PDF。D4链接1实际是旧USPTO入口，不能认作下载链接。随后两个限定官方／原图域名的公开编号PDF查询均无结果，不能据此排除文献。D2的明确Download PDF链接指向[US12243103.pdf](https://patentimages.storage.googleapis.com/6e/c7/9e/0de4503e8243ed/US12243103.pdf)，网页工具返回Cache miss；有限直连下载为SSL连接超时，未取得可读文件。D5公开HTML中PDF元数据的有限直连读取也超时。未检查任何新PDF扉页／权利要求扫描，不把尝试完成写成原始文献核验完成。

大型文件链和 Skill 更新链与上述原语的结合压力属于技术分析，不是正式机关已认定显而易见。本轮没有运行真实HDF5解析测试，开发环境未安装h5py／NumPy；不将已有可选测试文件的存在说成本轮执行通过。
