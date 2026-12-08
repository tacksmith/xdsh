# 同题优化构建：双 Bot 分阶段上线

授权：用户确认先升级 Mac、验证后升级 Ubuntu1080，再做同题评测。
只更新 XDSH 配套包；保留各自模型配置、凭据、会话、工作区和队列。
不升级 DSH，不操作 Hermes，不中断活跃任务，不通过旧主机中继。

## 清单

1. [完成] Mac 空闲检查、独立回滚、安装及隔离真实模型验证。
2. [完成] Mac 真实轮询与新构建身份确认。
3. [完成] Ubuntu1080 空闲检查、候选镜像、切换及隔离验收。
4. [完成] 写回版本/证据，明确正式对照测试的准备状态。

候选 wheel SHA-256：
`5c2c8e3fafc7003de19c70025eb6612e40ae3a49758ffdb1dcb509a20148f57d`。
144 个包文件与当前源码一致（公开发布 profile 单独计入）。
本地工程验证见 [优化清单](reproduction-reliability-plan-20260927.md)。

## 初始检查

Mac：Telegram PID3862，gateway PID2930；running/queued/pending/sending均0，
真实轮询与心跳约6秒。之前的网络阻塞记录已经过时，当前可见正常轮询。
运行版本为r2；旧wheel SHA-256为
`70737fafd99f7e227c7af72ec739f131041ca177ad470cd9cdea001db0f9b341`。
doctor协议/RC2版本检查通过；静态env检查有1个placeholder告警，需用实际环境合并
和模型调用验证，不向配置重复写入密钥来隐藏告警。

所有模型检查使用新建的隔离DSH_HOME、工作区和会话，不使用生产Telegram Token
发送合成用户任务。Bot就绪以正常轮询心跳为依据，不能只看进程是否存在。

## Mac 切换结果

两次空闲确认后，旧Telegram3862/gateway2930均SIGTERM正常退出，无强杀。
使用离线wheel替换专用venv包，重启gateway29138/Telegram29139；未改配置/会话。
安装144个包文件逐字节一致，bundle2026.09.27；心跳0.12秒、实际轮询11.75秒。
合并私有gateway.env后的CLI/Telegram必需配置均有效，静态doctor提示不代表密钥失效。

真实隔离smoke（独立DSH_HOME/工作区/会话；模型deepseek-v4-flash）：
one_task 1.709秒、multi_turn_continuation两轮共4.098秒、tool_call 3.559秒、
cancel 2.738秒，均通过。只是上线功能验证，不是新的科研能力排名。

## 安装命令入口补验

发现两个部署侧缺口，均先以回归测试复现后修复：

- Mac绝对路径启动venv程序不等于激活venv；子进程PATH未包含本安装的bin目录。
  `xdsh-mac/run.py`现在显式前置自己的venv/bin；再次确认空闲后，仅重载Telegram，
  当前PID29948，gateway29138不变。三个入口路径测试通过。
- 1080离线overlay只解压wheel，不执行pip，因此不自动生成新console script。
  镜像加入`/usr/local/bin/xdsh-verify`薄入口，调用安装包中的实现，不复制业务代码。
  无网络、无生产挂载的只读候选容器中`xdsh-verify --example`通过。

最初一条Mac附加探针虽回复READY，却没有任何工具调用事件，**不计通过**。
改用`deploy/docker/probe-artifact-cli.py`：独立目录、事前固定输入hash/JSON规则、
真实工具事件以及结果文件全部核对；不凭模型声称成功来验收。正式两端均通过：

| 目标 | 保留的模型配置 | 推理设置 | 时间 | 实际工具调用/返回 | 产物验收 |
|---|---|---|---:|---:|---|
| Mac | deepseek-v4-flash | xhigh | 19.748秒 | 3/3 | 通过 |
| Ubuntu1080 | deepseek-v4-flash-ga | xhigh | 12.520秒 | 4/4 | 通过 |

Mac证据目录为`xdsh-mac/checks/same-paper-20260927/verified-cli`；1080为新容器
`/tmp/same-paper-20260927-verified-cli`（临时目录，容器重启可能清空）。CLI输出明确
`scientific_validity=not_assessed`。此表是一次小型功能验收，不能作为跨平台速度排名。

## Ubuntu1080 切换结果

两次空闲门禁通过，未中断用户任务；旧容器正常停止并保留：
`xdsh-tg-rc2-test-before-same-paper-20260927`。
新容器沿用`xdsh-tg-rc2-test`，镜像`xdsh-test:0.1.1-rc.2-same-paper-20260927`，
镜像ID `sha256:bb8611255a03aefe17f4ec242d2f04abdc41e5110f148294f4b19637a478e6ec`。
Docker环境、挂载、网络逐项与旧容器比较一致；只读root及`unless-stopped`保留，
restart count=0。原有1条陈旧pending投递不删除、不手工重发。

同一wheel的144个包文件全部匹配；16个内置Skill的清单哈希全部匹配，bundle2026.09.27。
DSH仍为0.1.1-rc.2，Python SDK仍为已验证的rc1接口包，未升级运行内核或任何依赖。

隔离真实smoke：one_task 2.845秒；multi_turn_continuation两轮共4.637秒；
tool_call 4.570秒；cancel 3.086秒，4项全部通过。
测试根`/tmp/same-paper-20260927-smoke`，新DSH_HOME/会话/工作区，
通过现有凭据的进程内加载器建立临时loopback网关；未读取/使用生产Telegram Token。

远端新增写入：`~/.xdsh/cutover-same-paper-20260927`、Docker镜像/容器存储、
容器内隔离临时目录，以及临时模型网关的`/state/gateway-*`注册目录
（对应原有`~/.xdsh`挂载）。未修改Hermes或其他主机。

## 最终验收与回滚

2026-09-27约17:11（Asia/Shanghai），两端都观察到持续实际轮询，而非仅进程存活。
Mac心跳/轮询年龄6.14/6.15秒；1080两次轮询年龄2.43秒、11.54秒。
这些是当次健康观察，不等于重启自启验证或多小时稳定性证明。

- `.venv/bin/python -m pytest -q tests/unit`：1829通过，52.13秒；8条既有
  LiteLLM异步清理警告。新增部署入口回归4项。
- `.venv/bin/ruff check src tests deploy/docker/probe-artifact-cli.py
  deploy/docker/xdsh-verify-entry.py xdsh-mac/run.py`：通过。
- `.venv/bin/mypy src tests`：229文件通过。
- 本轮仅新增部署入口/验收脚本及测试、文档；包源码未改，wheel哈希不变。
  前一轮641项公开导出测试的证据保留，未将其冒称为此次重跑。

Mac回滚wheel保留在仓库`artifacts/reproduction-reliability-20260927-r2-dist/`，
SHA-256 `70737fafd99f7e227c7af72ec739f131041ca177ad470cd9cdea001db0f9b341`。
只在再次空闲确认、正常停止对应进程后离线重装并重启；PATH补丁向后兼容。
1080回滚使用上述停止的旧容器，须先停止新poller再恢复旧poller，禁止并行抢同一Token。
不需要恢复/迁移任何会话或跨实例复制凭据。

## 下一阶段：受控同题复测，尚未开始

升级及上线功能验收已经完成，**科学复现质量/耗时是否改善仍待新任务验证**。
用新会话和全新输出目录，保留旧结果作基线，不复用旧脚本、答案或计算产物。
三方收到完全相同的原则性题面和交付范围；额外评分规则必须在开始前确定，
不能将未发给Agent的六次运行等详细要求事后追溯施加。
先记录实际模型路由/推理设置、fallback、软件与缓存状态；两个别名不能自行视为同一模型。
1080上的XDSH与Hermes错峰运行，Mac单列跨平台结果；旧长期Skill/记忆影响如实记录。
观察者仅监测、记录工具/产物/实际耗时与Todo同步，不中途代做科研或更新Bot。
