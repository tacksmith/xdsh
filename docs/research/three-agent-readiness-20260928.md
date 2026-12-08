# 三实例复测准备（2026-09-28）

用户明确要求：1080 XDSH 与 Hermes 需要的修正也要落实，随后由用户向 Mac
XDSH、1080 XDSH、1080 Hermes 发送同一任务。不得把部署短测当作科研能力排名。

## 执行清单

1. [完成] 核对 Ubuntu1080 的实际容器、版本、任务空闲状态与模型条件。
2. [完成] 两个 XDSH 同步研究校验与冻结源只读指引，保留各自回滚点。
3. [完成] Hermes 原生研究规则、指定模型推理覆盖及隔离模型验收。
4. [完成] 最终健康与研究短测已复核；服务可用，但科研效率验收有失败项。

## 范围与原则

- 本轮远端只有 `ubuntu-1080`，禁用旧主机 ProxyCommand/ProxyJump；不触碰
  3090/4090。XDSH 部署文件在 `~/.xdsh`，镜像使用已授权 Docker 存储。
- 切换前重复确认空闲；保留旧容器，不自动取消任务，不覆盖队列或研究产物。
- 不复制任意两个 Bot 的凭据、会话、工作区、个人 Skill 或记忆。
- Hermes 保持独立实现，不直接注入 XDSH 校验器或整套策略。若必要的行为
  配置有调整，必须记录为“本地配置后的 Hermes”，不宣称原版基线。
- 用户将另发同题，当前仅做隔离、短小的部署验证，不代跑下一轮整篇复现。

## 目标构建

- XDSH `0.1.1rc2`，DSH 保持 `0.1.1-rc.2`。
- wheel SHA-256：
  `93f92146e79d227805a9e3382431b7b921aab93a54aee3acdebbbd3c01a14fc5`。
- sdist SHA-256：
  `58ff2e58be75413e1878ae8fd0d6053e26bd2898f1aca8aa3ca2ae2fcf90a79c`。
- 基础研究校验构建 `1f92bba70a8e…` 见
  `r3-quality-remediation-20260928.md`。跟进版 148 个包文件中仅
  `core/research_acceptance.py` 的执行指引改变；防篡改规则未放宽。
- 本轮 1989 单元测试通过（54.76s，8 个既有 LiteLLM 异步清理警告），
  803 个公共发布子集测试通过（10.41s）；Ruff、mypy 237 文件通过。
  离线构建与 256 文件公共导出严格校验通过，无密钥/主机状态进入发布包。
- 首轮沙箱内全测为 1970 通过、8 跳过、11 因禁止 loopback bind 而失败；
  开放本机回环测试后重跑上述 1989 全通过，未为过测改变业务行为。

## 初始观察

2026-09-28 08:28（Asia/Shanghai）直连成功。XDSH 容器
`xdsh-tg-rc2-test` 仍为 `r2-reliability-20260927`（运行约 10 小时），
Hermes 容器 `agent-stack-hermes-1` 的镜像标签为 `0.21.3`（运行约 39 小时）。
容器 Up 不等于 Bot 空闲或模型可用，后续分别核验。

## XDSH 更新及本轮发现

1080 初始 running/queued/jobs 都为 0，保留 1 条历史 pending、无近期投递。
先切换 `research-quality-20260928`，4 项隔离实测通过：单任务 3.148s、
续话 4.732s、工具 4.638s、取消 6.159s；xhigh 实际 CLI 验收 15.339s。
环境变量映射、挂载、网络、安全与资源契约和旧容器完全相同，重启数 0。

非中心化小计算在 65.670s 完成，参数/数值/一次调用/输入不变全部通过。
中心化小计算 203.270s 被 `ACCEPTANCE_FAILED` 拒绝，但独立数值检查通过。
精确回放证实：第 12 步创建 `method-plan.json` 后，分析脚本又将同一 JSON
重新格式化。内容语义相同，但 hash 从 `bee29de4686cad60…` 改为 `35d0eaaf17b5…`。
宿主返回 `source_changed:method-plan.json`；现读 CLI 检查为空问题列表。
前者包含历史基线，后者不包含，不是数值算法错误，也不能删掉宿主保护。

跟进版明确要求冻结清单/源文件只能读取，不能重写、格式化、重新序列化；
提示现读 CLI 不代替宿主旧 hash。新增真实模式回归，保留失败时部分输出。
也验证了“先写清单、再写源计划”的顺序本来就正常，未实施无根据的代码修补。
初次回放命令因错误传入多行首行契约失败，改成单行序列化后上述差异复现。
这项是执行指引强化，不保证 LLM 永远遵守；拒绝不合规交付仍是正确行为。

跟进镜像 `xdsh-test:0.1.1-rc.2-research-quality-20260928-r2`，ID
`sha256:5d8cc202d2885c1e0bfe8a3f8631f8dfbf1b2dff6adedb7303de8a56a30bbc1b`。
离线容器 148 文件/16 Skills、数值拒绝/有效参数/未验证完成态预检通过，
双空闲门禁切换。回滚容器
`xdsh-tg-rc2-test-before-research-quality-20260928-r2` 停止保留。

Mac 同步此 wheel，148 文件匹配。Telegram PID92232、gateway PID92228
是本次启动身份（不得在后续不核验就复用 PID）。第一次安装前在进程退出
窗口被 PID 身份门禁拦下；独立 ps 确认两个旧进程均消失后重试成功，未强杀。
回滚 wheel 为 `artifacts/research-quality-20260928-ready/` 中的 `1f92bba…`。

## Hermes：原生配置修正，不更换实现

运行镜像仍为 `agent-stack-hermes:0.21.3`，不修改源码、Skills 或旧科研产物。
原生配置解析器确认原全局推理为关闭（`none`）；此次仅对
`deepseek-v4-flash-ga` 添加 `high` 覆盖，其他模型仍按原设置。XDSH xhigh
经过当前 Messages→Chat Completions 桥接实际映射为 high，因此这里对齐
的是上线参数，不是仅把 UI 名称写成相同。已有会话级显式覆盖仍优先。

通过原生 `agent.system_prompt` 加入研究条件规则：禁止违反题面做目标拟合；
区分真实原方法与探索替代；实际变换输出必须用于对应图；核对有效参数、
行身份、数值和失败退出码；完成声明必须有对应产物。不植入本题答案、
特定论文数值或 XDSH CLI。策略只约束相关研究任务，普通任务不受其流程影响。
原先无自定义人格/system prompt，无环境覆盖，故不存在覆盖用户人格的问题。

经空闲租约/近期消息/投递/active_agents 多重检查及配置 hash 门禁后，
由 Hermes 原生原子 YAML 写入接口应用，并再次确认空闲后正常重启。
唯一持久改动为 Hermes 自己的 `/var/lib/hermes/config.yaml`，以及同目录
`config.yaml.before-research-quality-20260928` 的 0600 原始备份；实际宿主路径
为 `/home/william/agent-stack/data/hermes/`。这是用户本轮明确指定 Hermes
后的单独操作，非将 XDSH 的状态迁移到 Hermes。原配置 hash
`fbabb89f4f22b785f5a829b7c079a65cf3d2705d89bc0c93cc768f3c8b77cedb`，新配置 hash
`d226ef295b9e5a32f6c7a65a10385dc89503768c8fcdc0dc8bcb7645f51ef4a8`。
只需空闲时由原生接口恢复备份并重启即可回滚，需先确认之后没有用户新配置。

Hermes 自身 AIAgent、Coding Plan/high、全新临时 HOME/工作区，43.651s
通过小计算：真实二维变换坐标、固定阈值、一次调用、输入 hash 均独立核验。
未使用 Telegram Token 发任务，未用 XDSH 校验器；这是配置验收不是科研评分。
08:50 启动后原生 Telegram 状态为 connected，needs_attention=false，
polling 启动已记录；静默期日志不逐条记录成功 getUpdates，不能虚报轮询时延。

首次 docker cp 规则至 /tmp 因只读 rootfs 被 Docker 拒绝；改成公开规则经
内存传给原生配置工具，未解除只读挂载。早期诊断请求曾因原文导出潜在敏感
model_config 被安全审查拒绝，随后只取固定枚举/计数，无凭据导出。

## 写入与验证边界

远端 XDSH 新文件在 `~/.xdsh/cutover-research-quality-20260928{,-r2}/`，
Hermes 操作脚本/公开规则在 `~/.xdsh/hermes-research-readiness-20260928/`。
Docker 镜像/容器存储及本实例既有日志/心跳照常更新；科研小测试仅写容器
临时目录与 XDSH 专用临时 gateway 注册目录。不删除、补写或重做原论文产物。
Mac 仅本实例包、artifacts/checks、日志/心跳与管理文档；未复制两个实例状态。

Hermes 现在应标注为“原生 Hermes + 本地科研规则/推理配置”，不能当未改版
基线。三端模型别名仍有 Mac `deepseek-v4-flash` 与 1080 两者
`deepseek-v4-flash-ga` 的差异；没有证据证明它们指向同一固定权重版本。
硬件/网络/依赖、历史 Skill/记忆和上游额度也未统一。这轮只能准备同题回归，
不能宣称严格受控 A/B、科学正确性百分百或因果提速。

## 最终构建验收与未解决项

最终 1080 镜像再次与前一容器比较：全部环境键值/挂载及安全、资源契约一致，
旧容器停止，restart count=0。实际心跳/轮询年龄 9.47/9.48s。
Mac148文件匹配，心跳/轮询8.28/14.51s，running/queued均0，鉴权后的本地
gateway health返回200（首次不带鉴权返回401是预期保护，不是网关故障）。
Mac最终安装四项smoke通过1.779/3.176/4.021/2.374s。
1080最终安装重跑四项smoke通过4.179/4.081/5.151/5.069s。
Hermes原生Telegram状态connected且无attention，此外只读getMe握手200、ok=true；
没有第二个getUpdates消费者，没有向用户发送验收题。

**不能写成科研短测全部通过。** 1080跟进版中心化案例在240.041s的专用测试
窗口到期，24次工具调用/返回、20次usage，输入71301/输出18866，未正常完成。
最后原生日志显示它长篇读取XDSH实现以研究接口，随后在明确要求标准库的
任务里导入未安装的numpy（ModuleNotFoundError），仍在改分析脚本时超时。
未见429通知，也不是正式任务的总时长保护；不修改其失败产物或扩大窗口冒充提速。
模型仍会忽略“用现成接口、不要无关审计/依赖”的指令，因此本轮不能宣称
已经解决所有研究效率问题。对应真问题是工具接口使用的收敛与任务约束遵守，
不是需要放宽容器权限或向Hermes安装XDSH。

Mac最终同类中心化短测也在240.093s专用窗口到期：27次工具调用/返回，
20次usage，输入81323/输出19567/cache341248；独立参数/数组/一次调用/
输入不变核验通过，但没有正常结束。日志显示它完成分析后仍阅读Python
标准库ast实现；前面也长篇阅读XDSH验收源码，并创建了额外临时schema试验
目录。不能因为产物正确就把finish=missing改成通过。完整结果均保留于
两实例各自的隔离测试根，未写入原科研会话。

排除一个重要混淆：1080第4步`--research-example`/`--method-example`正常，
第6步helper import/签名正常；此前没有接口失败。随后第7步开始读源码，
因此不是安装缺失导致必须读源码。工具日志文本里出现源码中的Error类名
不等于工具失败；实质运行错误是第19步的ModuleNotFoundError。

| 部署验收 | Mac XDSH | 1080 XDSH | 1080 Hermes |
| --- | --- | --- | --- |
| 当前构建/配置 | 93f92146e79d，148文件 | 同wheel，148文件 | 0.21.3+本地原生规则 |
| 模型声明 | deepseek-v4-flash | deepseek-v4-flash-ga | deepseek-v4-flash-ga |
| 推理条件 | xhigh映射上游high | xhigh映射上游high | 此模型原生覆盖high |
| 基础模型/工具验收 | 4/4 | 4/4 | 原生合成小计算通过 |
| 最后科研小计算 | 文件正确，240s未收尾 | 偏航/缺numpy，240s未收尾 | 不同合成题43.651s通过 |
| 线上传输 | 实际poll更新 | 实际poll更新 | native connected+getMe200 |

最后一行不是“永不掉线”；Hermes合成题不同，不能用43.651s除240s得框架倍率。
部署目标已完成，科研效率优化尚未完成。下一轮用户对三者用全新会话、不同于
旧实验的新目录、相同题面复测；若要严格效能比较，还需先统一真实上游模型
版本和覆盖设置，并控制已学Skills/记忆与资源竞争。

### 可复查命令

```text
.venv/bin/python -m pytest -q tests/unit
.venv/bin/ruff check src tests deploy/hermes deploy/docker/preflight-research-quality.py scripts/probe_research_acceptance.py
.venv/bin/mypy src tests
xdsh-mac/.venv/bin/python -B xdsh-mac/run.py smoke --root <新的Mac专用checks目录> --task-timeout 150
```

Linux在已授权目标通过自身入口加载环境：

```text
docker exec xdsh-tg-rc2-test python3 /app/entrypoint.py xdsh python3 /opt/xdsh/rc2-test-entry.py python3 -m xdsh.ops.smoke --root <新的/tmp隔离目录> --task-timeout 150
docker exec -i xdsh-tg-rc2-test python3 /app/entrypoint.py xdsh python3 /opt/xdsh/rc2-test-entry.py python3 - --root <新的/tmp隔离目录> --timeout 240 --case centered < scripts/probe_research_acceptance.py
docker exec -i agent-stack-hermes-1 python /app/entrypoint.py hermes python - < deploy/hermes/probe-research-policy.py
```

所有科研短测的240s/180s等窗口只属于测试脚本，不是Bot长程任务的新限制。

收尾再次采样：Mac心跳/实际轮询5.53/15.98s，1080心跳/实际轮询
14.55/14.56s；1080两容器均running、restart count=0、unless-stopped。
这是两次相隔数分钟的活性核验，不以单次启动成功代替持续轮询。

唯一下一优化优先级：以冻结的新题集量化科研接口摸索/无关工具调用，试验更短的
直接调用契约或按需帮助，先验证质量不退，再评估时延与Token；不要依据一次
高低时耗替换策略，也不要为了过测安装题面禁止的依赖。
