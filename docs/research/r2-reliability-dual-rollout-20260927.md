# R2可靠性修复：Mac与Ubuntu1080双Bot切换

用户本轮明确批准两个Bot更新到最新修复构建。先Mac、后Ubuntu1080。
仅更新XDSH及本次限流策略；不升级DSH、不操作Hermes、不修改原研究产物。
两端保持独立凭据、模型、个人Skill、记忆、会话、工作区、队列。

## 执行清单

1. [完成] 两端均空闲；Mac全部投递空闲，1080保留1条历史pending、无近期投递。
2. [完成] 1907单元测试、Ruff/mypy、官方RC2九组退避场景通过；两端无旧重试覆盖。
3. [完成] Mac正常停止/重启，144文件匹配；真实轮询、四项smoke及xhigh校验通过。
4. [完成] Ubuntu1080离线候选构建/预检、双空闲门禁切换及真实模型验收通过。
5. [完成] 核对两端策略、轮询、写入范围与回滚点，更新两个部署记录和项目交接。

候选为已完成1907项单元测试的 `0.1.1rc2`，wheel SHA-256
`426a454cd5429e6ce26869b738fcebdd01cdd09531aeae5010be6545678ba1d0`。
当前源码、候选与两个安装的144个包文件均已核对一致。新限流策略是5次有界重试、5秒起始退避、
120秒单次上限，不重放整个任务；新校验器只证明声明检查，不保证科学正确。

## 操作边界

- 切换前重复检查running/queued/job/recent delivery，活跃任务不强制中断。
- 1080仅直连`ubuntu-1080`，禁用ProxyCommand/ProxyJump；有限连接超时。
- 远端部署文件只在`~/.xdsh`，容器/镜像使用已授权Docker存储；隔离探针使用
  容器临时目录及独立DSH_HOME，禁止用生产Bot Token或真实会话作测试。
- 数值配置可核对并按本次批准更新；任何凭据只在既有加载器内部引用，不打印。
- 包身份、心跳、实际Telegram轮询及模型/工具通过分别核验，不相互替代。

## Mac结果

新wheel安装至专用venv，Gateway PID80218、Telegram PID80231。
候选与已安装144文件一致。有效策略
`2inflight/250ms/5retries/5-120s-backoff/cap120s/120s-queue`；
bundle2026.09.27.2，16项哈希通过，三份旧宿主拥有的Skill投影正常更新，
无冲突、未改个人库。未改模型/凭据/资源偏好。

切换前Bot与网关已正常退出；一次退出窗口中的PID身份检查临时失配使首轮安装
中止，尚未替换包。再次ps核实两个PID均已退出后继续成功，无强杀。切换脚本
增加显式Z状态识别；不能据事后ps空结果认定当时一定是僵尸状态。正常进程仍需
路径身份匹配才能发信号。旧wheel保留，不用旧PID直接执行回滚。

隔离实际模型smoke（deepseek-v4-flash）四项通过：单任务2.211秒、多轮5.320秒、
工具4.086秒、取消3.157秒。另一个xhigh校验命令探针12.274秒、1次真实工具调用，
落盘回执与输入字节哈希/最大差异/方法参数一致。测试根
`xdsh-mac/checks/r2-reliability-20260927/`；无生产Telegram测试消息。

回滚wheel：`xdsh-mac/artifacts/same-paper-20260927/xdsh-0.1.1rc2-py3-none-any.whl`，
SHA-256 `5c2c8e3fafc7003de19c70025eb6612e40ae3a49758ffdb1dcb509a20148f57d`。
回滚必须重新空闲核对及验证当前PID，再正常停止、离线重装、启动与验证。
保留的数据/会话无需迁移或回退。Mac仍为现有后台启动形态，不新增登录服务。

## 工程验证

本轮重跑 `.venv/bin/python -m pytest -q tests/unit`：1907通过、54.86秒，
8条既有LiteLLM异步清理警告；Ruff和mypy src/tests（229文件）通过。
切换/launcher/数值校验78项回归通过；增强安装验收脚本，要求模型实际调用
`xdsh-verify --details`并核对结果，不能凭READY文本判通过。
官方RC2原生退避执行器九组虚拟时钟场景通过；无真实429制造、无上游洪泛。

## Ubuntu1080结果

新镜像 `xdsh-test:0.1.1-rc.2-r2-reliability-20260927`，ID
`sha256:f21d42d0d4be82940bc9feff36e3bbfc8a7e5eeaa397a59bb035fd74a9177a61`，
运行容器仍为 `xdsh-tg-rc2-test`。镜像离线构建（network=none、pull=false），
隔离无网络候选容器验证包144文件、16项Skill哈希以及数值低报的失败结果后，
双空闲门禁、正常停止、切换成功。原生临时目录/子进程检查通过。

旧容器 `xdsh-tg-rc2-test-before-r2-reliability-20260927` 停止保留，旧镜像
`xdsh-test:0.1.1-rc.2-same-paper-20260927`；与Mac旧wheel为同一构建。
新旧环境变量映射33项完全一致（序列顺序不同，不是配置值改变）；挂载、网络、
只读根、安全选项、CPU/内存/PID限额及unless-stopped均一致，重启次数0。
容器安全资源边界不是用户任务的Token/步骤预算；本轮均未修改。

运行中Bot环境确认有效重试策略同Mac；原模型 `deepseek-v4-flash-ga` 保留。
内置Skill投影检查ready，16项验证通过、无冲突；个人库未覆盖。
约22:35（Asia/Shanghai）心跳与真实轮询年龄均7.51秒；Mac约22:36复核为
心跳14.94秒、轮询16.35秒，PID身份正常。健康仅代表这些实际观察时点。

隔离真实模型4项通过，随后xhigh命令探针13.543秒、3次工具调用/结果、无错误。
命令实际执行，参数引用、按标签计算最大差异、输入SHA-256回执均通过，
不以模型的READY文本替代验收。未使用生产Telegram测试提示词。

| 已安装构建真实检查 | Mac | Ubuntu1080 |
| --- | ---: | ---: |
| 单任务 | 2.211s，通过 | 3.296s，通过 |
| 仅会话上下文多轮续话 | 5.320s，通过 | 4.689s，通过 |
| 原生工具调用 | 4.086s，通过 | 5.851s，通过 |
| 取消 | 3.157s，通过 | 3.608s，通过 |
| xhigh实际校验命令与落盘证据 | 12.274s，通过 | 13.543s，通过 |

以上为单次部署验收，不是速度排名或长程科研质量评测。两个模型ID仍不同，
平台、上下文、个人Skill、网络及上游瞬时负载也未强行统一。

### 可复查命令

本地工程检查：

```text
.venv/bin/python -m pytest -q tests/unit
.venv/bin/ruff check src tests deploy/docker/probe-artifact-cli.py deploy/docker/switch-test-bot-image.py xdsh-mac/run.py xdsh-mac/start.py
.venv/bin/mypy src tests
.venv/bin/python -m pytest -q tests/unit/test_bot_cutover.py tests/unit/test_mac_launcher.py tests/unit/test_numeric_acceptance.py
```

Mac隔离四案例：

```text
xdsh-mac/.venv/bin/python -B xdsh-mac/run.py smoke --root <新的xdsh-mac/checks专用目录> --task-timeout 150
```

1080在已授权主机、已安装容器内，用既有加载器读取自身凭据；`xdsh`占位参数不可省略：

```text
docker exec xdsh-tg-rc2-test python3 /app/entrypoint.py xdsh python3 /opt/xdsh/rc2-test-entry.py python3 -m xdsh.ops.smoke --root <新的/tmp隔离目录> --task-timeout 150
docker exec -i xdsh-tg-rc2-test python3 /app/entrypoint.py xdsh python3 /opt/xdsh/rc2-test-entry.py python3 - --root <新的/tmp隔离目录> < deploy/docker/probe-artifact-cli.py
```

第二条在本地通过SSH传入脚本标准输入，或在主机部署目录运行；不把秘密写进命令。
首次烟测遗漏入口占位参数，未执行模型；纠正参数后4项通过。另一次摘要探针
把`summary`属性当作方法调用，报告打印失败；纠正后包/策略/Skill检查通过。
这两次是验收命令错误，不是Bot任务故障，未据此放宽沙箱或改生产配置。

### 写入与回滚边界

Mac新构建位于 `xdsh-mac/artifacts/r2-reliability-20260927/`；安装到该实例venv，
更新本实例内置Skill投影、日志、心跳及专用checks目录。未复制1080状态。
远端新增 `~/.xdsh/cutover-r2-reliability-20260927/`，以及已批准Docker镜像/容器
数据；实际模型测试仅用容器 `/tmp/r2-reliability-20260927-*` 和独立
`/state/gateway-*` 注册目录（属于原~/.xdsh挂载），未修改Hermes或宿主服务。

1080回滚先重新核对空闲、正常停止新poller，再把旧停止容器恢复到原名并启动；
不得同时启动两个持有同一Bot Token的容器。历史pending投递不删除、不手动重发。
Mac回滚见上文；两个实例均保留原有会话、模型偏好及个人技能，不要求用户/new。

## 验收结论与剩余边界

两个Bot已安装并运行同一最新修复构建，DSH保持RC2，实际Telegram轮询与隔离
模型/工具执行均通过。修复覆盖结构化429恢复、按失败段重试预算、科学方法
参数一致性和数值证据校验；没有无限重试、自动重放整个任务或保证所有研究结论正确。
真实429恢复以官方RC2九组虚拟时钟测试为证，未向上游制造429洪泛。

下一优先事项是新论文/未见任务的受控复测：统一模型/推理、全新会话与工作区、
记录网络和上游负载、同一评分表盲审。不能从本次短测声称追平Hermes或消除
所有长程任务缺陷。Mac没有新增登录/崩溃自动重启服务，1080保留unless-stopped。

收尾复核22:39（Asia/Shanghai）：Mac心跳/轮询年龄4.07/4.07秒；
Ubuntu1080心跳/轮询年龄0.34/9.47秒，均通过。与前次观察相隔数分钟，
确认实际轮询持续更新，而非切换瞬间的一次成功。
