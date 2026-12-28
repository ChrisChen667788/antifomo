# V4 候选 · 交互配额、逐句来源和项目行动重试

## 对照原验收标准

| 序号 | 验收目标 | 已有能力与本次验证边界 |
|---|---|---|
| 82 · 4.31 | 并发重型任务不挤占交互问答 | [离线池](../../scripts/next_wave/inference_pool.py)允许两席并发，至多一席运行批任务。新增持久化排队和两类独立取件，用真实规则基线验证交互请求能在重任务阻塞期间完成。没有承诺真实模型硬件负载下的响应时间。 |
| 86 · 4.35 | 同一请求恢复不得重复创建项目动作 | [工作台](native-runtime.md)原先只回放最近的试验摘要。本次在候选接口用真实商机行动和持久回执承接显式确认，验证响应丢失、应用重建、回执前异常、并发重试。 |
| 87 · 4.36 | 缺少可读出处的句子标为待核实 | [旧核验](inference.md)仅匹配金额。新增当前项目原文逐句核对，缺引用、重复引用、片段、改写和失效版本均标待核实。丧失项目读取权限后整个请求拒绝。 |
| 93 · 4.42 | 反例可推翻旧经验，原建议可追溯 | [原生方法库](../../backend/app/services/commercial_v4_methods.py)已记录 method、version、使用者、目标和复核结果，支持经理停用旧版本。原生建议池累计三笔已复核返工才自动排除，工作台一次临时反例不等于撤回。独立候选的反例处理另行验收。 |
| 97 · 4.46 | 按岗位与入职时长对比独立完成率 | [角色对照](../../scripts/next_wave/role_acceptance.py)已有四岗位、三档资历、每档五名合成参与者、三个方案的分组校验。固定结果用于验证计分逻辑，不可当作真人提效收益。 |

## 资源队列

[实现](../../scripts/next_wave/runtime_check.py)的 `init(path)` 只允许新建试验库。调用 `submit(path, job, lane)` 按规范 UUID 排入 `batch` 或 `interactive`。相同任务号不能更换类别。调用方分别驱动 `serve(path, lane, candidate=None)` 一次取一件，内置规则处理交互任务，批任务可传入一个返回固定八题评测结果的本地函数。默认不调用模型，不安装后台任务，不发送项目材料。

每类按入队顺序执行，交互与批处理各占一席。计算期间释放写锁。结果租约为 150 秒，外层领取租约为 155 秒。进程在内层结果保存后退出，再次取件时可回放结果。测试中直接调整沙箱租约模拟超时，另验证过期工作进程不能覆盖接替者。只在同题集、已核验模型摘要、八题均可用且全部正确、无关键漏项、耗时符合限制时接纳试验配置。其他情况使用原生规则，试验配置按既有机制退回上一个配置或规则。该队列只调度试验任务，不能代表整台机器的 CPU、显存或生产任务隔离。

## 项目来源和人工确认

隔离应用挂载 `runtime_check.router`，将三种请求发往 `POST /api/commercial/opportunities/{oid}/review-lab/runtime-check`。每次请求均需有效登录和项目授权。该接口不会主动运行模型。

1. 用 `action=sources` 读取商机当前信号的可读原文，每页最多十个片段，下一页传入 `offset=next_offset`。记录版本、片段 ID 和每句范围。
2. 用 `action=review` 提交待核查文本 `text` 与 `sources` 数组。每项填写从 1 开始的 `sentence`、信号版本 `revision`、片段 `span`、Unicode 码点区间 `start` 和 `end`，包含起点、不含终点。只有完整原句逐字一致才返回 `matched_excerpt`。如截取“禁止提前付款。”中的“提前付款。”，返回 `needs_verification`。中英文常用句末符号与换行用于分句，缩写、表格和复杂引号仍可能需要人工处理。匹配原句不能证明建议正确。
3. 若要创建跟进行动，在上一步同时提供人工拟定的 `next_action`。核对无误后用 `action=record` 原样附上文本、来源及行动，另传 `confirmed=true`、`expected_revision`、`stamp`、`idempotency_key`。当前负责人或有编辑权限者才能写入。来源未全部匹配时不接受。核验的是引用文本，人工行动内容由操作者负责。该流程不签发或审批。
4. 回执丢失时原样重试。候选服务实际调用原生更新接口，在外层记录事务内使用保存点，行动与回执一起提交。原请求重复返回相同 action_id。新行动产生后，旧回执的 current 变为 false。同键改参数、旧修订换键或来源失效时拒绝写入。

## 隔离复验

[验收脚本](../../scripts/next_wave/runtime_check_acceptance.py)使用临时 SQLite、合成公告、真实登录会话和进程内 ASGI 请求。重型任务由测试替身模拟，交互任务使用原生固定题库。测试不启动监听，不访问真实模型、公众号或第三方平台。仓库根目录运行以下命令。

```sh
env WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false AF_TEST_CLONE_SCHEMA=1 PYTHONDONTWRITEBYTECODE=1 LLM_PROVIDER=mock STRATEGY_LLM_PROVIDER=mock COMMERCIAL_TEAM_MODE=false LANGCHAIN_TRACING_V2=false LANGSMITH_TRACING=false RESEARCH_JOB_WORKER_ENABLED=false PENDING_ITEM_RECOVERY_ENABLED=false DATABASE_URL=sqlite:// PYTHONPATH=backend:backend/tests:scripts:scripts/next_wave backend/.venv311/bin/python -B -m pytest -q -p no:cacheprovider --tb=short scripts/next_wave/runtime_check_acceptance.py
```
