# XDSH RC2 发布收尾任务与验收记录

日期：2026-10-09。目标：固定 XDSH 0.1.1rc2 / DSH 0.1.1-rc.2 的可核验公开候选。
本任务准备发布，不执行 GitHub/PyPI 上传、Bot 切换、远端部署或专利工作。

## 待办（按顺序）

1. [x] 校正公开安装入口和三语文档：实际 console scripts、Mac/Linux/WSL 区别、
   新用户模型选择、QQ 边界、现有测试与发布状态，保留旧版不可变归档。
2. [x] 从干净导出建立全新 Python 环境，完整安装依赖，校验 wheel/sdist、版本、
   setup/doctor/CLI/插件清单与权限；缓存无依赖检查不能替代完整依赖安装。
3. [x] 在允许的本机环境执行隔离 DSH RC2 真实四项 smoke，以及可用的平台/Python
   矩阵、科学额外依赖、静态分析、公共测试和维护者回归。
4. [x] 对明确允许的公开文件做独立于导出器的敏感信息/路径/许可证/包内容检查；
   冻结源码、wheel、sdist、逐文件清单及 SHA256SUMS，绑定实际验收证据。
5. [x] 复核唯一候选没有源码漂移，更新 HANDOFF 与交付入口；将技术通过、尚未验证、
   真实渠道验收和发布授权分别记录，不能把占位配置或 CI 文件当作已运行证明。

## 范围与测试接口

沿用用户批准的发布收尾范围，验证已有公开接口：`xdsh-release export/audit/verify`、
公开安装归档、`xdsh-setup`、`xdsh-doctor`、各 CLI 帮助入口和 `xdsh-smoke`。
不扩大到新的任务策略、DSH 版本、Agent 功能或线上状态迁移。发现确定缺陷时增加
上述接口的回归检查；不借修改判定标准把失败变成通过。

所有运行时验收使用新的 DSH_HOME、工作区、会话和检查目录。模型凭据仅可在明确
授权的本机模型链路中以环境引用使用，不复制到公开归档，不读取 Telegram Bot Token。
默认不联系任何远端主机；1080 的旧验证记录不是本轮验证，3090/4090 禁止使用。

## 起始状态（本轮前置检查）

- 维护者单元测试：2427 passed / 1 optional-science skip；在允许临时 loopback 监听
  后无失败。受限沙箱中的端口权限错误另行排除，没有改变测试或产品代码。
- 科学文件检查：独立 science 环境 52 passed；不与前一项相加为唯一测试数。
- Ruff、strict mypy（275 文件）、锁文件校验通过。
- 临时干净导出 276 文件、模式扫描和清单验证通过；公共测试 995 passed / 1 science
  skip。临时 wheel/sdist 的离线 no-deps 安装通过，但借用了现有依赖，不是完整首装。
- `releases/` 下按修改时间最新的归档是 20260923-r1；相对当前源码，37 个 Python
  模块不同，28 个缺失。旧归档保留，不作为本轮待发布输入。
- 本机 Docker context 指向本地 OrbStack，socket 不存在；已非阻塞询问是否允许启动
  引擎（可能恢复其既有容器）。没有启动或接触旧远端主机。

## 执行记录

本轮技术收尾完成；下列保留中间失败与修复记录，最终归档以末尾冻结结果为准。

- 已获启动本机 OrbStack 的明确许可，所有容器操作指定本地 socket，不使用 SSH。
  只创建本轮 `xdsh-release-20261009-*` 一次性容器；没有修改既有容器。
- 新装官方 DSH `0.1.1-rc.2` 四个 npm 包，使用隔离前缀；stage1 的已安装 sdist
  通过真实单任务 2.685s、多轮 3.180s、工具 3.363s、取消 2.030s 四项。
  stage1 尚不是最终冻结包，后续需重验。
- Mac Python 3.10/3.11/3.12/3.13 的 stage1 wheel/sdist 八个**完整依赖首装**均通过。
  不再依赖先前 `--no-deps` 的有限结果；没有把安装器的版本 stub 当作真 DSH 测试。
- Python 3.10 验收暴露 `asyncio.TimeoutError` / `concurrent.futures.TimeoutError`
  与内置类型不同：网关超时原来错误归为 502，Telegram 取消确认也会抛错。
  先确认 5 个失败用例，再修正类型边界，相关 13 项全部通过。
- Python 3.10 全量测试还暴露限流准入取消竞态：`asyncio.wait_for` 在信号与
  获取信号量同一循环时吞掉取消，使失去持久租约的后台任务继续执行、收尾卡住。
  最小公共 Gate 回归先失败（取消仍返回 lease），改为显式拥有 acquisition task
  后通过；取消回收同刻取得的名额。原后台任务用例确认有界结束且账本为 cancelled。
  对应上游 [CPython #86296](https://github.com/python/cpython/issues/86296)。
  修复后最小 Python 环境全量：2419 passed / 15 optional-dependency skips，54.05s。
- 全部可选依赖审计发现旧 LiteLLM / cryptography / MCP 等漏洞公告，已升级官方
  兼容补丁及有漏洞的间接依赖，同时把安全下限写入 wheel metadata，避免只修
  uv.lock 而新用户 pip 安装仍复用旧依赖。实证和一手来源见
  [依赖安全研究](release-dependency-security-20261009.md)。完整新依赖回归结果见下表。

## 最终验证（2026-10-09）

| 范围 | 真实结果 | 原始记录（本地私有） |
| --- | --- | --- |
| Mac 全量、全部 extras、Python 3.12.12 | 2452 passed、0 skipped、8 个未隐藏的 LiteLLM 日志协程清理警告；81.78s | `artifacts/release-closeout-20261009/maintainer-all-extras.xml` |
| Mac 公开测试集 | 47 文件、1019 passed；15.21s | 同目录 `public-mac.xml` |
| Linux amd64 仿真 / Python 3.10.19、3.11.14、3.12.15、3.13.12 | 各 1018 passed、1 Darwin RSS 专用测试跳过；21.32/20.59/24.66/21.34s；全部 extras 可安装 | `linux-ci/r3-python-*/pytest.xml` |
| 最终 wheel/sdist 全新完整首装 | Mac 四 Python 版本各两次，共8次；Linux3.12两次；10/10通过 | `final-install-results.json`、`linux-final-install.json` |
| 静态和安全前置 | Ruff、strict mypy（维护者275文件／公开188文件）、compileall、shell语法、lock、429 probe、external security 5组、progress backpressure全部通过 | 本轮命令记录；进度模拟不是 Telegram 网络实测 |
| 独立依赖扫描 | Mac 全 extras/dev114个第三方包及 Linux3.10/3.13实际图，无已知告警；XDSH未发布不在数据库，显式不计为已审计 | `final-all-extras-audit.json`、`linux310-dependency-audit.json`、`linux313-dependency-audit.json` |
| 官方 DSH RC2 + 最终已安装wheel + 候选LiteLLM1.88.6临时网关 | 单任务2.990s、多轮8.930s、工具4.625s、取消8.989s；4/4通过 | `xdsh-mac/checks/release-20261009-final-managed-da0a837e/acceptance.json` |
| 公开内容与可重复构建 | 276文件（含清单），167项wheel、199项sdist；两次归档哈希一致、无损本地链接；运行源码/锁与Linux验收完全一致，仅发布记录文档不同 | `final/source/PUBLIC_RELEASE.json`、`final/{dist,rebuild}` |

### 主要复核命令

```bash
# 维护者环境、源码、纯夹具；不访问生产 Bot。
UV_PROJECT_ENVIRONMENT=artifacts/release-closeout-20261009/verified-env \
  uv sync --locked --all-groups --all-extras --python 3.12
artifacts/release-closeout-20261009/verified-env/bin/python -m pytest -q tests/unit
artifacts/release-closeout-20261009/verified-env/bin/ruff check .
artifacts/release-closeout-20261009/verified-env/bin/mypy --python-version 3.12 \
  src tests scripts/verify_public_artifacts.py scripts/public_install_matrix.py
python scripts/verify_public_artifacts.py artifacts/release-closeout-20261009/final/dist --json
python scripts/public_install_matrix.py artifacts/release-closeout-20261009/final/dist --json
```

本次实际环境统一使用仓库内 `.uv-cache`；Linux脚本为
`artifacts/release-closeout-20261009/linux_acceptance.sh`，通过已授权的本机 OrbStack
明确 socket 创建只读、无 capabilities、无端口映射的 `--rm` 容器，写入仅本轮
`linux-ci` 目录和 Docker 系统镜像/容器存储。原有容器未修改，未访问任何远端主机。
Python矩阵不使用 `--no-deps`、离线缺依赖豁免或旧环境依赖路径。

### 敏感信息复核

独立实现 `detect-secrets 1.5.0 --all-files --no-verify` 的最终报告为
`final-secret-scan.json`：274项全部复核，264项来自发布/Skill的SHA-256清单；
10项是环境变量名称、限定字符表或负向测试中的人工凭据。未发现真实凭据。
不因为命中多就关闭扫描规则，也不把“第二个扫描实现”说成独立人工安全审计。
最终源码排除了host目录、用户会话、密钥、论文、研究记录与原始运维文档。

## 唯一冻结候选与发布边界

交付目录：`releases/publication-xdsh-0.1.1-rc.2-20261009/`。
公开源码用 `source/`；Release附件与验收数据见目录中的 `README.md` / `RELEASE.json`。

| 归档 | SHA-256 |
| --- | --- |
| wheel | `39d0d3659f60d22e7b798bb22776fc4046237cce988ddca7a6cf011806bdc28b` |
| sdist | `db1e69060adf5d7778948a3e617f1a006068f4f07ffa2ef6ea6fa09f2f30588e` |
| GitHub公开源码包 | `b86d8d8c5187393701face4a1c1303b23c27501588331de5c55222943f48d5f3` |

兼容范围内的技术门槛已通过，不等于所有平台、模型或长任务都被认证。新SDK仍有
8个上游清理警告；真实WSL、原生Windows、LinuxARM64、IntelMac全栈未通过本轮
验收（cryptography49起不支持IntelMac）；Linux为amd64仿真，未新增Linux真实
DSH模型smoke。新构建的真实Telegram/QQ往返及主机常驻属于下一次具体部署验收。
四项真实小任务不能替代10小时压力测试或科学正确性评估。

GitHub/PyPI没有上传，任何Bot没有切换；GitHub目标仓库及私密漏洞报告入口仍需在
实际发布时落定。现有线上实例版本不因本轮验证而改变。旧回滚归档全部保留。
