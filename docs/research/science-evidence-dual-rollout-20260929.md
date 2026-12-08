# 科研证据校验构建：Mac / Ubuntu 1080 双 Bot 上线

2026-09-29，用户明确授权“切换两个bot”。本次仅部署 Mac XDSH 与
`ubuntu-1080` 的 XDSH；未操作 Hermes 或其他主机，也未重跑历史科研任务。

## 构建与变化

两端安装同一公开导出构建，XDSH `0.1.1rc2`、DSH `0.1.1-rc.2`、官方 Python
SDK `0.1.1rc1` 保持不变。wheel：
`xdsh-mac/artifacts/science-evidence-20260929-release/xdsh-0.1.1rc2-py3-none-any.whl`。

SHA-256：`f3ee377ed6af13cd8fb73ab96846e1f11c3276586fcedbd21308b14d0e1c03d3`。
两端均核对158个包文件与wheel逐字节一致。公开导出272文件、审计无错误/警告，
manifest SHA-256 `a6e70c23916e9242c5d5e53e09006e74da6377b050e0555104603ebe6bbb34d6`。

相对r4，本次上线宿主冻结基线、原生迟到结果处理、科研验收分类、分阶段执行
证据、大型科研文件校验（S1/S2a/S3/S4a/S4b）。大型文件须显式声明profile，
不意味着每个文件或旧任务已被自动校验；哈希、格式/索引检查不证明科学正确性。
S2b官方后台任务接口限制及S5后续优化不因本次部署而自动完成。

新增科学可选依赖h5py3.16.0：Mac Python3.12配NumPy2.5.3，Linux Python3.11
配NumPy2.4.6，与锁文件兼容分支一致。其他运行依赖未升级。两实例模型、凭据、
个人Skill、聊天偏好、会话、任务账本、工作区保持独立。相同XDSH包不意味着
操作系统、Python、NumPy或网络条件完全相同。

## 验收证据

| 验收 | Mac | Ubuntu1080 |
| --- | --- | --- |
| 六模块专项（大文件/HDF/宿主基线/阶段证据/科研验收/修复） | 候选184项；实际安装184通过/2.44s | 无网络无凭据候选183通过/6.03s，1项Darwin专属内存监测跳过 |
| 官方DSH workspace-write沙箱 | 基线可读、写入被拒、CLI冻结验收通过；安装后复核通过 | 同样通过，真实Linux沙箱，非模拟 |
| 已安装包一致性 | 158/158 | 158/158 |
| 单任务 | 3.070s通过 | 3.147s通过 |
| 多轮续话 | 5.510s通过 | 7.269s通过 |
| 工具调用 | 5.377s通过 | 6.384s通过 |
| 取消案例总耗时 | 3.016s通过 | 11.693s通过 |

取消耗时包含模型启动/工具准备，不是收到取消信号后的纯取消延迟。短测不构成
多小时科研任务成功率或两个平台速度优劣的统计证据。Mac候选四项模型测试亦
通过（2.697/5.456/4.313/3.483s）。Linux原生HDF worker实际测试通过，补齐
之前仅有Mac实测的部署门禁；Linux专项跳过的是Darwin RSS监测分支，不是HDF。

此前源代码全量2296通过、1可选HDF模块跳过、8条既有第三方清理警告，另独立
science环境52项通过；本次部署专项使用实际科学依赖，不以模块跳过代替验收。

模型测试均为独立DSH_HOME、工作区、session。没有向生产Telegram投放测试任务，
没有启动第二个生产poller。1080通过本实例原有入口加载自己的模型凭据与临时
loopback网关，未打印、复制或共享密钥。离线候选镜像没有用户挂载或凭据。

## 切换和最终状态

两端切换前、停止前均核对运行任务、队列、近期投递、后台jobs，全部通过空闲
门禁。旧状态保留，历史pending不删除、不重发。

Mac首次操作在旧进程退出窗口触发PID身份保护，安装尚未开始。独立确认旧
PID32165/32161均已退出、4001无监听、旧149文件不变且任务空闲后重试；没有
强杀或绕过门禁。新Telegram PID5971、网关PID5967。未更改配置或新增登录监督。
启动初期轮询尚未建立时健康探测未通过，后续实际轮询恢复并核验，未将进程
存活直接宣称在线。

1080新镜像 `xdsh-test:0.1.1-rc.2-science-evidence-20260929`，镜像ID
`sha256:b6dd2c1cd7a24b6d184397077da6d1a3ce8435ecd6b28fc303d6846f47deb7f6`。
线上容器仍为 `xdsh-tg-rc2-test`。新旧环境值、挂载、启动命令、用户、工作目录、
只读根、capabilities/security、CPU/内存/PID限制、网络、tmpfs、日志与重启策略
逐项一致；`unless-stopped`保留，restart count=0，旧容器停止保留。

约10:53（Asia/Shanghai）最终检查：

- Mac心跳6.07s、实际轮询9.45s，空闲门禁通过。
- 1080心跳0.47s、实际轮询8.20s；包/科学依赖/容器契约全部通过。

以上是当次健康观测，不是永久在线或任意长任务零故障承诺。一次1080健康命令
误传`/state/telegram`而非`/state`，修正后通过；那次路径错误不算Bot故障。

## 回滚、范围与复核入口

Mac旧wheel：`xdsh-mac/artifacts/research-resilience-20260928-r4-dist/`，SHA-256
`4c2bb278036043c5b7cfbb324974b669a53b21fb2fc4d8340e5a4ac013679859`。
正常停止新进程、离线安装旧包、恢复单poller并复核健康；须再次确认空闲。
配置无变化，不回滚用户状态。新增h5py/NumPy可保留，不影响旧包；若要恢复
完全旧依赖环境，需单独核验无后续使用者后再卸载，不自动删除。

1080回滚容器：`xdsh-tg-rc2-test-before-science-evidence-20260929`，停止保留。
确认空闲后停止新poller、保留诊断副本，再将旧容器恢复canonical名称并启动。
旧镜像保留旧依赖；不能同时启动新旧poller，也不能回写历史账本覆盖新状态。

Mac写入仅本仓库实例安装/构建/独立checks/logs及管理文档；远端新增
`~/.xdsh/cutover-science-evidence-20260929/`、授权Docker存储、容器隔离临时测试
目录及本实例临时网关注册目录。未改动宿主网络、GPU、模型或Hermes服务。
测试临时基线目录随探针清理，可重建；未删除任何用户产物或回滚点。

可复核入口：

```text
xdsh-mac/checks/cutover_science_evidence_20260929.py
xdsh-mac/checks/science_baseline_sandbox_20260929.cjs
xdsh-mac/checks/verify_science_rollout_1080_20260929.py
xdsh-mac/artifacts/science-evidence-20260929-release/Dockerfile
```

Mac实际安装专项：使用Mac解释器，追加隔离science环境的pytest路径后执行上述
六模块，XDSH仍从Mac安装位置导入；没有把pytest安装进Bot环境。Linux测试依赖
仅放validation镜像，线上runtime镜像只增加h5py/NumPy。
