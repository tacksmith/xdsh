# 三 Agent 科研试验文件清理（2026-09-29）

用户在双Bot切换完成后明确要求清理此前三Agent试验下载的文件和工具。本次
目标为Mac XDSH、Ubuntu1080 XDSH及Ubuntu1080 Hermes的已结束科研试验目录。
没有停止、重启或重新部署服务，没有操作其他主机或执行全局Docker/cache prune。

## 完成情况

| 目标 | 已删除精确目标数 | 记录的磁盘可用空间增量 |
| --- | ---: | ---: |
| Mac XDSH | 13 | 第二批8.131GiB，另先清理一处Conda缓存，未单独记录其实际回收量 |
| Ubuntu1080 XDSH | 11 | 8.612GiB |
| Ubuntu1080 Hermes | 12 | 15.171GiB |

有连续前后观测的部分合计约31.914GiB；不要把所有目录显示大小相加作为实际
回收空间：Conda/uv硬链接在多个目录重复计数，其他系统写入也会影响df差值。
1080根分区Used从145281212KiB降至120343416KiB，可用空间从765138232KiB
升至790076028KiB。Mac第二批可用空间约增加8.13GiB。

## 删除与保留边界

- 删除：已确认的Scrublet多轮测试独立venv/env、各轮原始PBMC下载副本，
  两份SCANPY百万细胞下载文件及原始下载压缩包，Mac SCANPY临时Conda环境/
  包缓存，1080历史Scanpy环境/缓存，Hermes senesc试验临时环境及原始tar。
- 保留：分析脚本、参数、计划/验收清单、报告、图表、计算结果、冻结证据和
  全部会话/投递记录/个人Skill；不把清理后的缺失输入追认成原评测失败。
- 保留：两XDSH最新安装、科学校验依赖、DSH、Hermes运行安装、通用检索/
  浏览器工具、模型、未明确属于本批测试的早期目录、最近回滚点及镜像。
- 未清除Hermes senesc目录中可能是计算产物的scvi/integrated/combined等h5ad，
  SCANPY已保存分析结果亦保留。这不是按文件体积无差别删除。

删除为永久移除，不是移入废纸篓；没有完整数据备份。下载资料可按原脚本重新
下载，环境需重新安装，保存的依赖版本清单可辅助恢复，但不能保证未来上游
仍提供完全相同的文件。旧实验不再具备无需下载/安装的原地重跑条件。

## 保护与操作记录

清理前检查两XDSH运行/排队任务与后台jobs为空；Hermes消息活动已停止数小时。
同时扫描目标对应的进程/打开文件，拒绝近期修改、符号链接祖先、挂载边界、
特殊文件和清单之外目标；每次删除前重新检查空闲及树身份。
清单仅允许显式目录/文件，不允许删除工作区根、HOME或状态根。

Mac首次删除`.conda-pkgs`后，硬链接共享ctime使旧清单保护停止，没有继续误删。
确认该原因后，保留原清单并重新盘点剩余目标；树指纹保留inode/mode/size/mtime，
不再把删除另一个硬链接导致的ctime改变当作内容变化。新旧清单和版本记录均保留。

1080 XDSH的3个bash僵尸进程最初导致/proc文件描述符检查失败；只读确认均为
Z状态、没有执行体或打开文件后排除，不跳过任何仍在运行但不可检查的进程。
Docker cp向只读容器/tmp写探针失败，未放宽权限或重挂载；改为stdin运行本次
维护脚本，审计清单写入各自持久状态。没有修改科研脚本或绕过DSH任务沙箱。

私有、无凭据清单及恢复辅助记录：

```text
Mac:
xdsh-mac/checks/cleanup-research-20260929-mac.json
xdsh-mac/checks/cleanup-research-20260929-mac-r2.json
xdsh-mac/checks/cleanup-research-20260929-mac-r2.result.json

1080 XDSH容器:
/state/research-trial-cleanup-20260929.json
/state/research-trial-cleanup-20260929.result.json

1080 Hermes容器:
/var/lib/hermes/scratch/research-trial-cleanup-20260929.json
/var/lib/hermes/scratch/research-trial-cleanup-20260929.result.json
```

执行工具为`xdsh-mac/checks/cleanup_research_trials_20260929.py`，远端副本仅在
`~/.xdsh/cutover-science-evidence-20260929/`。它是本次明确授权的维护工具，不是
Bot自动清理策略，不修改公共产品默认行为。

清理后11:06（Asia/Shanghai）Mac158包文件与最新wheel一致、h5py/NumPy可导入、
Telegram心跳3.3秒。1080另复核安装包/容器契约/实际轮询，Hermes检查运行状态和
解释器；没有用新科研任务消耗Token或重新下载刚清理的数据。
