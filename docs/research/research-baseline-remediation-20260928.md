# S1 科研验收基线修复

状态：**S1 本地实现与隔离回归完成，未部署**（2026-09-28）。

范围：本地源码、隔离测试、文档；不修改原SCANPY产物，不重跑科研实验，不部署Bot。
承接 [SCANPY审计](scanpy-three-agent-audit-20260928.md) 的S1；S2–S5不以本项完成冒充解决。

## 执行清单

1. [完成] 在已确认的公开边界（`xdsh-verify`与`GuardedRunner.run`）重现草稿过早冻结和基线分歧。
2. [完成] 草稿先验证已有source引用，只有有效草稿才冻结；冻结后仍拒绝改源/改规则。
3. [完成] 持久化宿主权威快照，CLI读取同一基线；缺失/损坏不得静默重取当前文件。
4. [完成] 接通Telegram/CLI入口，隔离验证跨进程/重启/任务隔离和安全边界，不引入DSH插件。
5. [完成] 回归、lint/type检查通过，更新交接；真实Bot/DSH沙箱部署验收另行进行。

## 已有反馈与本轮假设

上一轮隔离诊断稳定复现：fresh CLI pass与original host fail同时成立，未改真实产物。
优先检验：source JSON指针不存在仍可通过preflight；结构有效的草稿在修正前已冻结；
CLI每次重新捕获文件而不是读取宿主基线。原先冻结后拒绝篡改的检查必须保留。

不把事后验收包装成实验前预注册；不接受来自工作区的任意“权威快照”；
不因进程重启或坏文件创建替代基线；不扩大Agent的state写入权限。

## 修复及验证结论

| 项目 | 原问题/红灯 | 当前行为/绿灯 |
| --- | --- | --- |
| 草稿source指针 | `/pipeline/parameters`未带数组下标仍通过preflight | 返回`source_reference_invalid`，未冻结；修正为`/pipeline/0/parameters`后可继续 |
| 权威基线 | CLI每次读当前源，与宿主原始哈希分歧 | `acceptance_store.py`在工作区外保存规则/哈希；`xdsh-verify --baseline`读取同一快照 |
| 跨进程/续作 | 仅有进程内对象，无法读回原始基线 | 独立CLI进程及重新创建的Guard恢复同一`baseline_id`；改方法和结果为相互一致仍检出改源 |
| 草稿/冻结语义 | 结构有效但引用错误的草稿过早冻结 | 引用有效后才冻结；草稿preflight不要求结果文件、不冻结；草稿最终自检拒绝冒充成功 |
| 状态损坏 | 不应把坏文件当成第一次运行 | 独立claim+snapshot，丢失其一/校验不符/不安全文件均拒绝；CLI不写入或注册状态 |
| 同任务修复 | 需要防止修复段重采基线/重做操作 | 两段持有相同ID；只补缺失结果，不重复示例副作用；仍只发一个最终事件 |
| 取消竞态 | 新增最终磁盘读取失败可能覆盖已接受的取消 | 先复现，再修复；读取/冻结时已接受取消的结果保持cancelled并保留报告 |
| Mac并发初始化 | 同时`O_CREAT|O_NOFOLLOW`创建锁文件间歇ENOENT | 独占创建或打开既有锁；30轮并发注册/冻结通过，同一任务只选定一个快照 |
| 清单大小边界 | 合法近8KiB清单恢复时补空字段会超长 | 恢复不添加原先省略的空默认字段；仍完整验证schema，不放宽原清单限制 |

正文/规则保持runner-neutral；Telegram、交互CLI的正式组装入口均传入
`state_root / "acceptance"`。未改变DSH runtime、SDK版本、模型路由、任务配额或科学判定阈值。
没有把历史失败改成通过，也没有把SCANPY特有数字硬编码进框架。

### 安全边界

目录0700、记录0600，大小上限64KiB，拒绝记录软链接、硬链接、FIFO和宽松权限；
记录绑定工作区真实路径及设备/inode、会话ID、指定清单路径。
锁与原子替换保证并发只冻结一次；校验和只用于损坏检测，不是签名。
模型工具必须由现有部署沙箱禁止写入该state目录；同宿主UID的全权限攻击不在保证内。
整个注册目录被删除也会丢失历史，不能声称“任意删除后仍可恢复原基线”。

CLI不带`--baseline`时仍保留有用的独立自检，但明确返回
`standalone_current_files_not_host_acceptance`；不能当作宿主验收通过。
新用户任务/新清单仍是新基线；本轮解决的是同一绑定跨检查/续作/进程恢复的一致性，
没有声称新发一句“继续”自动获得旧任务的历史证明。

## 测试命令与真实结果

以下全为临时工作区、合成数据/凭据和假外部Agent/模型边界；未使用Bot token、真实模型API、
用户科研工作区或远端主机。CLI单独进程为真实Python子进程；Telegram/CLI入口经过真实宿主组装。

```sh
.venv/bin/python -m pytest -q tests/unit
.venv/bin/ruff check src tests
.venv/bin/mypy src tests
```

- 完整单元测试：**2103 passed，55.77秒**，8条LiteLLM异步日志RuntimeWarning，未据此宣称零warning。
- 沙箱首轮：2081 passed / 11 failed / 8 skipped；失败均为绑定127.0.0.1端口被禁止。
  获准在本机临时回环端口执行后，以上完整重跑无失败/跳过；未改测试来掩盖限制。
- 本轮验收相关回归：**246 passed，0.73秒**。文件：`test_acceptance_store`、
  `test_research_baseline`、`test_research_acceptance`、`test_research_preflight`、
  `test_research_recovery`、`test_artifact_acceptance`、`test_numeric_acceptance`、
  `test_method_evidence`，另含Telegram与CLI新产品入口测试各1项。
- Ruff通过；Mypy **243 source files**通过。
- 并发注册/冻结额外重复30轮通过；早期错误仅在临时目录复现，未碰真实state。

测试通过证明本轮代码路径，不证明真实模型必遵循命令，也不证明科研质量、耗时或成功率已提高。

## 修改范围及未完成事项

源码：`core/acceptance_store.py`（新）、`core/artifact_acceptance.py`、`core/run_guard.py`、
`ops/verify.py`、`ops/cli.py`、`telegram/service.py`；测试见上，公共接口文档见
[产物验收](../public/ACCEPTANCE.md)。操作文档/交接及功能迁移表同步标为未部署。

Mac和1080最近已验证部署仍为r4；本轮未重新查询实时健康、未构建/替换包或重启。
后续部署前需在指定目标的实际DSH沙箱验证CLI可读且不可写基线，并按空闲/授权门槛切换。
历史SCANPY任务没有持久化快照，不得从当前文件反推一个“原始基线”后追认通过。

**下一唯一优先项为S2：必需后台任务的终态跟踪，以及迟到结果的去重交付。**
S3科学预期来源/可行性、S4最终产物与方法来源/检查点、S5技能/来源层级/上下文开销仍未完成。
