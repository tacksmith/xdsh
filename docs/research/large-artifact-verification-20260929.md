# S4b：大型科研文件校验

状态：2026-09-29，本地实现与最终回归通过；**未部署**。
只改共享源码、隔离测试、打包声明和文档；不读取或改写既有科研结果。

## 顺序与验收

1. 已完成：显式 opt-in 大文件流式指纹；保留小 JSON/回执/代码的 2 MiB 上限。
2. 已完成：NPY 流式结构/数值校验；HDF5/AnnData 指定 dense/CSR/CSC 与有序 ID 校验。
3. 已完成：阶段回执、宿主基线恢复、CLI 同口径；不自动重跑实验来补证据。
4. 已完成：路径、文件替换、压缩/内存/时间边界测试、全量回归及公开导出。

测试沿用已约定的 capture_acceptance / verified_call / xdsh-verify 公共入口，
仅使用隔离的合成文件。结构校验只对显式声明的对象负责；文件一致性不等于科学正确性。

## 实现与边界

`large_files` 是合同中显式的路径 → profile 映射，默认不会扫描整个工作区。

| Profile | 实际检查 | 不应声称 |
| --- | --- | --- |
| raw | 全文件流式 SHA-256、字节数与稳定性 | 验证了内部格式、压缩数据或科学内容 |
| npy | 同一条流内解析 primitive NPY header、精确 payload 长度、shape、声明的有限值/非退化/范围 | 支持 pickle、object dtype 或 NPZ；证明科研方法正确 |
| hdf5 | 全文件指纹；指定 dense 或 CSR/CSC 的实际 shape、稀疏指针/索引合法性、指定轴的唯一 ID 数量与顺序 | 扫描了全矩阵数值、所有 AnnData 字段或全部分析流程 |

HDF5 解析不在 Bot 进程内导入 native parser：独立可信 worker 只继承一个只读 FD，
不继承 provider 凭据、工作区 Python 路径和 HDF plugin 配置。禁用动态插件；拒绝
soft/external link、外部存储、VDS、未知过滤器和过大解压块。只进入明确声明的对象路径。
使用 h5py 3.16.0 可选 `science` extra；缺依赖明确未验证，不自动安装或退化为 raw。
本轮依赖仅安装在仓库 `.venv-science` 隔离环境；`.venv` 和 Bot 运行依赖未变。
`uv.lock` 只新增 h5py 及对应 Python 版本的 NumPy 解析项，没有改 DSH/SDK 固定版本。

原先 2 MiB JSON/code/receipt 限制保留。大文件最多 8 个，每个最多 64 GiB，1 MiB 读取块，
每文件 hash/NPY 循环 180 秒；这不是 task/token/runtime 配额，也不是自动终止科研计算。
超过校验预算只令检查不通过、保留产物，不重跑实验。OS 内核中已阻塞的文件读取不能靠
循环 deadline 强行中断。阶段 helper 会在真实调用前后哈希输入、之后哈希输出，因此大文件
确有额外顺序 IO 成本；没有使用仅比较 mtime 的缓存来冒充内容校验。

HDF worker 最多 30 秒 wall / 20 秒 CPU；单解压块 8 MiB、稀疏索引/ID 累计扫描 256 MiB；
最多 8 对象/文件、8 轴/对象、200,000 IDs/轴、256 字符/ID，逻辑 dataset 大小最多 256 GiB。
ID 对照仍在有界 JSON 源中，2 MiB JSON 上限可能先到；不是任意规模 ID 检索器。
Linux 设置 1 GiB AS/512 MiB data 上限；本机 macOS 无法下调这些 rlimit，改为父进程每
50 ms 检查子进程 RSS，超过 512 MiB 或无法监控则 kill/reap。**Mac 监测不是硬内存上限，
采样间可超额；这是进程/资源隔离，不是 OS 安全沙箱。** Linux 分支仍需真实部署环境验收。

同一文件的 hash 与 HDF metadata 共用被固定的 FD；检查读前/读后文件 metadata、最终文件名、
目录链和 workspace 身份。大文件拒绝 hardlink；替换或检测到并发写入不能产生通过结论。
这不是跨文件原子快照、签名证明、输入消费证明或掉电事务。

合同 `calls.artifacts.large_files` 与 helper `ArtifactBinding(..., large_files=(...))`
必须声明相同大文件路径，并与顶层 profiles 一致。大文件回执记录完整 hash/size，结构由
profile 独立检查；宿主基线持久化后保留原 profiles，重载不重新采集当前文件作原始基线。
损坏的空值/list/boolean profiles 不会被静默丢弃。旧 compact 合同和原有科学预期分类不放宽。

CLI 新增 `--large-example`、`large_artifact_checks` 和 `--details` 的覆盖范围/固定原因。
HDF 不可用与 raw hash-only 不冒充科学检查。模型收到相同的使用提示；实际启用仍需要
具体有效声明，不能保证模型自动选中正确 profile 或完全覆盖所有科研需求。

## 红 → 绿证据

- 3 MiB 原件在旧版不能声明；新 profile 成功冻结并检出同大小末段字节替换。
- NPY 末尾 NaN、非退化检查用 NaN 冒充变化、截断、pickle 和大 header 均被拒绝。
- 同大小输出替换不能复用调用回执；宿主存储恢复后仍检出，不重新“认证”原件。
- hardlink、读取中原位修改/替换、目录与整个 workspace 被换名，都有先失败后通过的测试。
- 原恢复代码把 falsy large profile 当缺省而丢弃；已加严格校验和 3 个回归。
- 原 delivery repair 会再次进入研究段修补 large_file_invalid；现明确停止该自动重放路径。
- 新测试文件最初未进入公开导出；已纳入白名单（44 → 46 文件）并保留导出断言。

## 测试与发布集成

新增 `tests/unit/test_large_artifacts.py`、`tests/unit/test_hdf_artifacts.py`。
HDF fixtures 用 h5py 写真实格式，但均为临时合成数据，不是用户旧实验。
包含实际 3.2 MB dense、CSR/CSC、正常压缩、ID 顺序替换/重复、外部链接/存储、VDS、
非数值 dtype、未知 filter、过大 chunk/固定字符串、worker timeout/退出/内存监测。
40 GB **逻辑**矩阵 fixture 只创建 metadata，验证不 densify；不能称为读取了真实 40 GB 数据。
32 MiB raw fixture 的 Python tracemalloc 峰值断言 <5 MiB，不等同于 native parser RSS 测量。

公开源码包含两套测试；开发 CI 和公开 CI 同步启用 science extra，避免 HDF 测试长期跳过。
README 英文/简体/繁体同步加入口；完整用法和限制见 [ACCEPTANCE](../public/ACCEPTANCE.md#check-large-originals-explicitly)。
这里只进行了临时导出测试，没有生成正式 wheel/归档、安装发布包、访问远端或切换 Bot。

| 验证命令 | 最终实际结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q tests/unit --tb=short` | **2296 passed / 56.71 秒**；基础环境缺少可选 science，HDF 模块跳过 1 次；8 条既有 LiteLLM logging 警告 |
| `PYTHONPATH=src .venv-science/bin/python -m pytest -q tests/unit/test_large_artifacts.py tests/unit/test_hdf_artifacts.py` | **52 passed / 2.21 秒**，无失败/跳过；其中 33 项基础大文件、19 项真实 HDF 合成格式 |
| `.venv/bin/ruff check src tests` | 通过 |
| `.venv/bin/mypy src tests` | 257 文件通过 |
| `UV_CACHE_DIR=.venv-science/.cache uv lock --check --offline` | 122 packages，锁文件一致 |
| `.venv/bin/python -m pytest -q tests/unit/test_public_install.py` | 31 passed / 4.99 秒；最终全量再次包含该套测试 |

52 专项与全量有重叠，不相加冒充独立测试数量。前一轮 2290 单元通过后，补了 6 项严格
恢复/小解析器不可绕过的回归，最终完整重跑为上表结果。完整测试只使用已获准的临时
loopback fixtures；没有调用真实模型、BotAPI 或 SSH。

## 来源与未完成项

实现查阅了 [h5py datasets](https://docs.h5py.org/en/stable/high/dataset.html)、
[AnnData 文件规范](https://anndata.readthedocs.io/en/stable/fileformat-prose.html)、
[HDF 动态插件关闭方式](https://support.hdfgroup.org/documentation/hdf5/latest/group___h5_p_l.html)、
[Apple proc_taskinfo](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/proc_info.h)。

Mac/1080 最近一轮改动仍未部署，当前在线健康未查询；最后已验证部署仍为 r4。
不得据此给旧 SCANPY 结果补证明、宣布科研正确率提升或追平 Hermes。
下一步是实际运行环境的安装/沙箱基线权限/科学 extra 验收；S5 Skill/来源/上下文效率以及
S2b 官方原生 Job 生命周期缺口仍未完成。
