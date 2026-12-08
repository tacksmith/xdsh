# S4a：有界产物绑定与阶段检查点

状态：2026-09-29，本地实现与回归通过，**未部署**。本轮是 S4 的有界证据格式部分，
不是大型 HDF/AnnData 验证器，也不是新的科研正确率评测。

## 待办与验收

| 顺序 | 工作 | 验收 | 状态 |
| --- | --- | --- | --- |
| 1 | 方法回执绑定输入、代码、版本、最终输出 | 同形状/同计数文件被替换也不能复用旧回执；不推断任意函数参数是路径 | 本地通过 |
| 2 | 最终摘要、标识顺序与筛选映射一致性 | 旧簇号摘要、gene-mask 错位的隔离案例可检出；不能只比较数量 | 本地通过 |
| 3 | 独立阶段检查点与产品入口 | 后续失败不删除已完成阶段；CLI/host 使用相同校验 | 本地通过 |
| 4 | 回归、文档与边界 | 全量测试、静态检查；明确未部署及非科学正确性认证 | 本地通过 |

公开测试接口延续 `capture_acceptance`、`xdsh-verify`、`GuardedRunner.run` 和方法调用辅助接口。
不执行旧科研脚本、不覆盖原始实验产物、不调用真实模型，不以历史结果调参使其通过。

## 已确认诊断

`tests/unit/test_stage_evidence.py` 最小复现：方法调用写出 count=2 的数值 JSON，检查通过；
随后只替换其 values、保留 count 与调用回执，检查仍通过，末尾否定断言失败。
独立确认两次读取的输出哈希不同、回执哈希相同，排除结果缓存。
运行命令 `.venv/bin/python -m pytest -q tests/unit/test_stage_evidence.py`：1 failed，0.10 秒。

根因：旧 `verified_call` 只证明其记录的参数绑定和同步返回状态，没有输出路径/字节绑定；
有限值或形状断言不能证明最终文件来自该调用。不得声称旧回执追溯性地具备这些信息。

修复采用显式 opt-in 绑定，并保留旧合同语义。辅助函数在调用者原有权限中执行，不是宿主
提权执行器、DSH 插件或自动重试器。所有回执仍是可写文件的一致性证据，不是签名认证或
独立科学真相；调用者还须保证声明文件对应实际使用的数据，不能将自洽声明当作科学证明。

## 实现与使用边界

1. `verified_call` 的第三个参数新增 `ArtifactBinding`，字符串路径保留旧语义。显式声明
   inputs/outputs/code/packages；执行前记录输入/代码指纹和已安装包版本、Python 版本及
   实际 callable 限定名。参数仍先核对再执行一次。同步 `save_result` 可立即保存原地修改
   的对象；保存后再次核对输入/代码，记录输出 SHA-256/字节数/数值 NPY 实际 shape。
2. 合同 `calls.artifacts` 固定路径角色和包版本，可选固定 method 限定名。代码和根输入须在
   unchanged 内，后续阶段可依赖前面声明的输出；禁止覆盖原始输入、其他阶段输出或回执。
   旧参数回执不能冒充 bound receipt；类型敏感校验不接受 `true` 冒充 shape 中的 `1`。
3. `artifact_json` 与当前真实保存表/回执字段比较，发现摘要仍引用旧簇号/排名。`id_selections`
   按严格布尔 mask 或无重复整数 indices 重算有序 ID 映射；可串联过滤与排名映射。
   `arrays.axes` 将真实 shape 与唯一 ID 列表长度核对。引用已有冻结源时，指针在预检阶段
   就必须存在；未来输出不被预检强制要求，避免为预检制造假结果。
4. 每阶段独立的 owner-only 原子回执保留 returned/failed/blocked/pending；失败不删除部分
   产物，也不删除其他阶段。CLI 输出 checked/verified 计数，`--details` 给逐阶段状态。
   host 与 CLI 的同一次检查复用同路径字节；S1 保存/重启后仍使用原合同与源哈希。
5. 新自动科研任务的指导增加阶段声明与两个可运行示例入口；只有实际声明才启用检查，
   不声称模型一定正确选用。`--stage-example` 给 JSON，`--stage-call-example` 给配套 Python。
   不增加模型请求，不改变 DSH/runtime、provider 或资源保护设置。

新增专项还复现了两条需要防止的行为：

- 异步 serializer 未执行，却可能让现存旧文件被标成新成功。现在执行前阻止已知惰性回调，
  且返回 awaitable/generator 的保存流程也不能标为完成。
- provenance 失配后，旧的自动交付修复会再次进入 runner，测试观察为两次而非一次。
  现在有任一 bound stage 不匹配就不自动修复；保留答案/产物并交代失配。不能通过重跑实验
  或修改 hash “修复证明”。绑定完整时的纯派生报告修复仍可沿用原有有界流程。

代码冻结是显式合同约束，不是允许改冻结代码再更新哈希的工作流。应在预检前完成稳定 driver；
确需修正方法/driver 时，建立明确的新任务/基线并保留旧结论，而非悄悄覆盖旧证据。

## 文件与验证

| 文件 | 改动 |
| --- | --- |
| `src/xdsh/core/stage_evidence.py` | 显式绑定、版本/方法与指纹核对；不执行 JSON 中指定的函数 |
| `src/xdsh/core/evidence_files.py` | helper/verifier 共用有界 no-follow 读取；固定 workspace 身份 |
| `src/xdsh/core/method_evidence.py` | 真实参数调用、同步保存、阶段回执；不提权/不自动重试 |
| `src/xdsh/core/artifact_acceptance.py` | 阶段校验、摘要对照、ID 映射、轴长度与阶段检查结果 |
| `src/xdsh/core/{research_acceptance,research_recovery}.py`、`src/xdsh/ops/verify.py` | 产品指导、拒绝重签失配回执、CLI 示例/状态 |

测试新增 `tests/unit/test_stage_evidence.py`、`tests/unit/test_stage_delivery.py`；仅临时合成数据。
`src/xdsh/ops/release.py` 的公开测试白名单纳入两文件（42 → 44）；
`test_public_install.py` 同时检查它们实际进入临时导出。没有生成正式归档或安装产物。
公开说明更新 [ACCEPTANCE.md](../public/ACCEPTANCE.md)，记录回写 HANDOFF 与功能迁移表。

| 验证 | 实际结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q tests/unit/test_stage_evidence.py tests/unit/test_stage_delivery.py` | **58 passed，0.15 秒** |
| 上述两文件 + artifact/numeric/method/store/research 九文件 | **371 passed，0.77 秒** |
| `.venv/bin/python -m pytest -q tests/unit` 最终重跑 | **2263 passed，56.85 秒**，无失败/跳过 |
| `.venv/bin/ruff check src tests` | 通过 |
| `.venv/bin/mypy src tests` | 通过，253 文件 |
| `.venv/bin/python -m pytest -q tests/unit/test_public_install.py` | **31 passed，4.56 秒** |

完整单元测试仅使用获准的临时 loopback fixtures；8 条既有 LiteLLM logging coroutine 警告仍在，
无新增 serializer 警告。首次完整跑为 2260 passed/56.22 秒，随后补上自动修复不重放及预检
悬空引用案例，再次完整通过。没有删掉失败断言或放宽先前科学标准以获得通过。
公开测试导出随后经历红→绿：先证实遗漏新测试，再更新白名单及对应文件数断言；
随后完整重跑通过，覆盖此收尾变更；不是将白名单更新前的通过冒充最终状态。

测试涵盖同大小/形状替换、旧回执降级、跨阶段链、保存失败、输入/代码变动、错误包版本/方法、
symlink/FIFO/超限/缺文件、重复/非字符串 ID、布尔伪整数/越界或重复位置、host 部分答案保留、
host 基线恢复和 CLI 同口径。示例脚本在临时目录真实执行；没有运行用户科研脚本。

## 没有完成或不能据此声称完成的事项

1. **大型科研原件仍未覆盖。** 读取仍限每文件 2 MiB，不能直接接受大型 HDF5/AnnData；
   本轮 NPY/JSON 合成案例不能冒充对旧 SCANPY 原始 HDF 的修复验证。S4b 需设计流式指纹及
   受限 shape/ID 读取，先通过超大/压缩/路径边界测试，再考虑适用真实大产物；不直接调大上限。
2. **一致性不是科学真实性。** 不能证明声明输入被实际使用、内存对象来源正确、serializer
   未做额外计算、函数内部未改方法、包清单覆盖全部依赖。回执可由模型改写、未签名；不能
   抵御恶意伪造自洽记录。ID 长度/顺序也不能独立证明数值行的生物学身份。
3. **检查点不是通用调度器或事务。** 不自动收养所有原生后台 Job，不重放未确认副作用；
   掉电前未保存的进度仍可能丢失，多文件读取非原子，完成后继续写入需重新检查。
4. **尚未部署或做新科研效果对比。** Mac/1080 最后验证仍为 r4（wheel `4c2bb2780360…`），
   本轮未查询健康、未接触远端，未构建/安装/切换。S1、S2a、S3、S4a 都是本地待部署变更。
   不能宣布比 Hermes 更准确或所有任务不再失败。

下一单一优先项：**S4b 大体积原始产物的安全绑定**，然后 S5 Skill/来源/上下文效率及受控新题。
S2b 完整原生 Job 生命周期仍受已记录的 SDK 能力缺口约束；部署前 S1 真实沙箱基线读/禁写仍须验证。
