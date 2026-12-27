# ADR：MemOS 与 Memmy 的分层记忆接缝

日期：2026-10-30。适用：Anti-FOMO R3、2.12–2.14。状态：设计采用；本地账本、共享会审桥接、HTTP transport/API 和显式服务端配置已实现，整体版本验收以主任务回执为准。未安装、启动或调用真实 Memmy/MemOS 服务；测试使用合成 SQLite 与 loopback HTTP fixture，未发送私有资料或执行付费推理。

## 1. 决策与范围

Anti-FOMO 服务 AI 行业与企业数字化转型，首批用户是记忆张量的销售、解决方案架构师、商业化产品团队。结合两类记忆的目的，是减少重复补充上下文、复用经过审阅的项目经验，而不是把产品变成记忆产品专用销售系统。

- Anti-FOMO 负责可信身份、KnowledgeSpace 权限、事实证据、来源修订、批准、血缘和撤销账本。
- Memmy 是个人工作连续性的可选提供者：选定的偏好、任务上下文和候选经验。不得自动遍历本机全部记忆、agent 历史或文件。
- MemOS 自托管服务是经批准的项目/团队经验的可选提供者：复盘、方法、适用条件和失败教训。不是当前报价、政策有效期、CRM 状态或证据事实的权威源。
- 同一经验条目只选 `local`、`memmy`、`memos` 一个投影目标。个人经验提升到团队经验，创建新的候选、保留来源引用并重新审阅；不把一段原始对话同时自动写进两个系统。
- 外部提供者默认关闭。业务库与知识库足以完成业务主流程；关闭、故障或未配置记忆服务均不应阻断 2.12 的身份和恢复能力验收。

这次新增深入集成方案，覆盖 R3 先前“只保留可选 MemoryPort”中接口未细化的部分；不撤销其中“可关闭、事实库独立、范围可配置”的边界。

## 2. 身份、源码与许可证核验

| 对象 | 已核实身份与本机情况 | 许可和运行边界 |
|---|---|---|
| Memmy | 官方是 [MemTensor/memmy-agent](https://github.com/MemTensor/memmy-agent)，不是同名 Reddit/Lemmy 客户端。本机 `memmy`、`memmy-memory` 包装器指向 `/Applications/Memmy.app`，App 版本 1.2.4。本地可审源码 remote 指向官方，HEAD `a917eb3eb7572cc93100f1542a718037e3ff6a07`，Memory 子包版本 2.1.3。 | 根源码 [MIT LICENSE](https://github.com/MemTensor/memmy-agent/blob/a917eb3eb7572cc93100f1542a718037e3ff6a07/LICENSE)。Memory 子包 Node ≥20、better-sqlite3、sqlite-vec；还包含模型/嵌入依赖，各依赖与权重许可不能由根 MIT 一并替代。安装 App、旧源码快照、当前 main 是三个版本口径，未证明二进制与快照完全一致。 |
| MemOS 核心 | [MemTensor/MemOS](https://github.com/MemTensor/MemOS)，本次远程源码 SHA `64388b50e2a15528bcdf032e65a1ac792bcf63ee`。本机未启动核心服务，不把本机 Cloud CLI 视为核心部署。 | [Apache-2.0 LICENSE](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/LICENSE)；核心自托管 Python、图/向量存储和配置依赖应按选定部署锁定。SQLite local-plugin 与核心服务是不同组件，plugin 发布号不能代替 core 发布号。 |
| MemOS Cloud CLI | 本机 `memos` 是 `@memtensor/memos-cloud-cli` 1.0.8，官方 [MemTensor/MemOS-Cloud-CLI](https://github.com/MemTensor/MemOS-Cloud-CLI)，核验 SHA `8efa86ab222e073b5d476c86bc75535373ba7b98`。 | 官方 [LICENSE 为 Apache-2.0](https://github.com/MemTensor/MemOS-Cloud-CLI/blob/8efa86ab222e073b5d476c86bc75535373ba7b98/LICENSE)，本机 npm 包 metadata 标 `UNLICENSED`，是需保留的发行元数据不一致，不能合并成已澄清结论。Cloud 服务条款、账户和数据边界另行确认；本轮不接入 Cloud，不使用 CLI 凭据。 |

本机 Memmy 源码根：`memmy-source-20260929`。核查只读取包装器、版本、源码、公开 README/许可证；未读取 `~/.memmy/config.yaml`、`~/.memos/config.yaml` 的秘密值，未打开个人记忆数据库。

## 3. 真实协议与选择

### Memmy Memory API

源码依据：[HTTP 路由和响应](https://github.com/MemTensor/memmy-agent/blob/a917eb3eb7572cc93100f1542a718037e3ff6a07/Memory/src/server/http.ts)、[请求类型](https://github.com/MemTensor/memmy-agent/blob/a917eb3eb7572cc93100f1542a718037e3ff6a07/Memory/src/types.ts)、[启动和鉴权配置](https://github.com/MemTensor/memmy-agent/blob/a917eb3eb7572cc93100f1542a718037e3ff6a07/Memory/src/server/index.ts)、[写入实现](https://github.com/MemTensor/memmy-agent/blob/a917eb3eb7572cc93100f1542a718037e3ff6a07/Memory/src/service/import/import-job-processor.ts)。

| 动作 | 确认的接口 | 本轮映射 |
|---|---|---|
| 写入 | `POST /api/v1/memory/add` | `requestId`、`adapterId`、`namespace`、`content`、`layer=L1`、来源标签。只有显式 `processing_authorized=true` 才允许外写，并使用正常处理路径 `deferProcessing=false`；返回 `id/kind/memoryLayer/status` 后记 `stored_processing_required`，不当作已可召回。 |
| 检索 | `POST /api/v1/memory/search` | `query/limit/verbose=true/includeInjectedContext=false`；只接受 `debug.sourceMemoryIds`。普通响应只有 Markdown `injectedContext`，不能承担可核验的召回协议。 |
| 删除 | `DELETE /api/v1/memory/{id}` | 仍带 JSON envelope；只删除本地回执中的精确 ID，检查 `ok/id`。 |

Memory 服务默认 `127.0.0.1:18960`。`memmy serve` 的 Agent/OpenAI-compatible API 是另一条运行面（默认 18990），不能混当记忆接口。源码要求 Memory 监听 loopback；local service token 可以拥有全权限，未配置 token 时还可能允许本地匿名访问。因此 `namespace` 标签不是企业租户鉴权，禁止把桌面全权限服务直接暴露为团队服务。

本轮只按记录导出/检索，不接管 `/sessions`、`/turns` 或 agent hook 生命周期。已存在的 Memmy/MemOS hook 继续归各自系统管理，不再对同一 turn 做手工补写。未发现可直接依赖的 Memmy 公共反馈路由，反馈先留 Anti-FOMO，不能虚构 `/feedback`。

源码复核纠正：L1 在 `deferProcessing=true` 时停留 `summary_pending`，召回路径会排除该状态；改用 L2 也不能保证无模型调用，因为写入还可能排 embedding/episode 工作。因此不能用“已返回 ID”冒充检索可用，也不能靠 defer 作为费用隔离。处理授权默认关闭，启用后仍需按固定安装版本观察处理完成和真实召回；服务只在实际召回命中本地登记 ID 时采用其排序，不自动使用派生的未知 ID。来源：[写入任务](https://github.com/MemTensor/memmy-agent/blob/a917eb3eb7572cc93100f1542a718037e3ff6a07/Memory/src/service/import/import-job-processor.ts)、[候选索引过滤](https://github.com/MemTensor/memmy-agent/blob/a917eb3eb7572cc93100f1542a718037e3ff6a07/Memory/src/service/retrieval/indexed-candidate-pool.ts)。

### MemOS 自托管核心

源码依据：[路由 `/product`](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/api/routers/server_router.py)、[请求/响应类型](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/api/product_models.py)、[单 cube 写入与返回](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/multi_mem_cube/single_cube.py)、[删除实现](https://github.com/MemTensor/MemOS/blob/64388b50e2a15528bcdf032e65a1ac792bcf63ee/src/memos/api/handlers/memory_handler.py)。

| 动作 | 确认的接口 | 本轮映射 |
|---|---|---|
| 写入 | `POST /product/add` | `user_id`、固定单个 `writable_cube_ids`、`messages`、`async_mode=sync`、`chat_history=[]`、`info` 中记录本地记录 ID/digest/operation key。结果要求 `code=200` 且 `data[]` 有同 cube 的 `memory_id`。同步并不代表不调用模型，也不代表 exactly-once。 |
| 检索 | `POST /product/search` | 固定 `readable_cube_ids`、`user_id/query/top_k`。只取结构化 text memory ID，与本地已批准、当前可访问的回执交集；不把外部生成的文字直接注入最终材料。 |
| 删除 | `POST /product/delete_memory` | 只提交精确 `memory_ids` 与固定 cube，检查 `data.status=success`；不使用 user/session/filter 全量删除捷径。服务返回 success 不证明备份、审计、已分发副本均已物理删除。 |
| 反馈 | `POST /product/feedback` | 接口真实存在，但本轮不自动调用；算法纠正可能改写后续记忆，需单独审阅、版本和试验。 |

`session_id` 在 API 中是软相关信号，不能用作权限隔离。`user_id`、cube 字段本身也不能替代调用方授权。服务部署仍须验证认证中间件、隔离、日志和存储策略；当前源代码 add handler 含请求内容日志，私有资料启用前需检查日志脱敏。

Cloud CLI 使用 `https://memos.memtensor.cn/api/openmem/v1` 下 `/add/message`、`/search/memory`、`/delete/memory`、`/add/feedback` 等不同路径，依据 [memory_api.py](https://github.com/MemTensor/MemOS-Cloud-CLI/blob/8efa86ab222e073b5d476c86bc75535373ba7b98/src/memos_cli/backend/memory_api.py)。本轮适配器仅面向 self-hosted `/product`，不会失败后自动切 Cloud，也不会复用本机账户或密钥。

## 4. 身份、权限和证据映射

| Anti-FOMO 权威字段 | 外部映射 | 强制边界 |
|---|---|---|
| `Principal.user_id` | Memmy `namespace.userId`；MemOS 配置的服务身份 | 来自有效登录会话，不能信任请求里的 actor。每次操作用 `require_role` 读取当前 ACL。 |
| `KnowledgeSpace.id` | 当前 `tenant_id=space_id`；Memmy workspace/tenant；MemOS 显式单 cube binding | 这是当前安全分区，不伪造另一个组织模型。一个外部 binding 固定到一个 space/project。 |
| 可选 `project_id` | Memmy project；MemOS binding | 只是同一 space 内的逻辑分区，不授予权限；未绑定的跨项目召回拒绝。 |
| audience `personal/project` | Memmy 只 personal；MemOS 只 project | personal 条目只对 owner 可读；project 条目需当前 space 权限及所有来源权限。 |
| 来源 `resource_type/id/revision/content_digest` | 仅保存必要的本地 lineage 标签 | source guard 检查每个来源存在、版本/digest 匹配、当前 actor 可读。缺少 guard 或异常一律不召回/不批准。 |
| 批准 digest/revision/reviewer | 本地账本为准 | 批准冻结内容、来源、范围、有效期和目标。变更任一字段需新候选/新审阅，不允许沿用旧批准。 |

服务直接使用 `services.commercial_identity.Principal/require_role`，不把裸 `MemoryScope` 当身份凭证。MemoryScope 的 actor 必须与 Principal 一致。source guard 已有 `commercial_intelligence.source_guard/source_subject_allowed` 接口：当前支持 `evidence`、CollectorDocumentRevision UUID、Signal version 与 normalized SHA，修订变化或来源撤权立即拒绝；未知资源类型和非空 project_id 暂拒绝。底层 service 未配 guard 时仍默认拒绝。

桥接复用 `CommercialDraft(kind=experience) + CommercialReviewBinding(purpose=experience_promotion) + KnowledgeReviewThread`。共享 draft 只保存记录 ID/revision/digest/audience/destination 的 manifest，不复制个人正文或来源文本。中央 decision 前必须检查 reviewer 可读该记录及当前来源；personal 只能由 owner 审阅。实际调用 approve 的 actor 可与原 reviewer 不同，但两者均要有合法权限，账本保存来自权威 thread 的真实 reviewer，不伪造登录 Principal。召回持续检查中央 review 的目标版本/digest 仍有效。销售 reviewer 可通过桥接提交自己有权读取的真实 memory manifest；这是服务端内部受限路径，通用 HTTP draft/review 仍要求 editor，不能由客户端传开关扩权。

外部调用还有独立 `provider_guard`：读权限不等于向整个目标 cube/个人实例披露的权限，写入必须证明所有来源允许目标 audience；外部查询也要检查 query 的外送授权。未配置时拒绝外写/外部查询，继续本地召回。人工核对使用默认拒绝的 `reconciliation_guard`，验证远端 ID 属于当前 binding/操作，或验证“确实未写入/已删除”的证据；editor 身份与自由填写的引用不足以放行。MemOS 当前精确 ID 删除内部直接按 ID 执行，不能依赖附带 cube 字段为错误 ID 再兜底。

## 5. 工作流接缝

1. **任务开始/恢复：** 读取有效任务状态和当前事实；检索当前授权范围内的已批准经验，标为“经验建议”。个人偏好只能改变呈现、提问或流程，不能改写有效政策或客户事实。
2. **研究/SA 方案/投标拆解：** 经验提示“以前遗漏过什么、应该补什么证据、何时不适用”；事实结论仍引用 evidence span、来源修订和日期。工具返回的记忆不自动形成系统指令，不执行其内嵌命令。
3. **产出与人工复核：** 将有效经验的引用与最终材料证据分开显示。生成文本不能反过来被当作独立外部事实来源。
4. **项目复盘/任务完成：** 只提取必要、明确授权的候选，保留来源；先本地保存，人工批准后可单一投影。个人到团队的提升是新记录，不修改原记录 audience。
5. **反馈：** `useful/irrelevant/outdated/contradicted` 与 task reference 记为独立事件；未采用不等于错误，采用也不等于成交因果。负反馈触发复核，不自动强化、删除或传给供应者训练。
6. **状态恢复：** 任务状态属于 LangGraph/checkpoint/TaskEnvelope。记忆增强不接管任务恢复，不替代业务事实库或权限服务。

## 6. 写入、撤权与删除

本地记录状态为 `candidate → approved → revoked`。一个记录最多一条外部 projection receipt。外部写入前持久化 `pending → dispatching`；收到可核验 ID 后为 `written`，Memmy 为 `stored_processing_required`；这两种都不承诺实时检索可用。超时、异常、无法解析或进程中断留下 `unknown/dispatching`，不自动重试。operation key 是本地去重/核对线索，不宣称 MemOS 能据此原生去重。

撤销立即使 Anti-FOMO 召回失效；已知外部 ID 转 `delete_pending → deleting → deleted/delete_unknown`。写入未知且无 ID 时，保持阻断和核对待办，不能用 user-wide delete 猜测清理。核对需 editor 身份、核对引用、明确 ID 或确认未写入；不会自动重新发送未知操作。外部记录被再次摘要、派生或复制时，后续需补血缘与删除验证；本轮不声称完成所有外部派生清理。

成员撤权后实时 ACL 拒绝该成员继续读取。组织拥有的项目经验并不因某位成员离职而自动全部删除；来源撤权则必须使依赖它的记忆不可读，并排队清理适用投影。当前服务在每次召回/批准/发送前复核来源，异步全链路撤权工作器属于后续集成项。撤销是逻辑停用，不等于本地内容物理清除；留存、内容清除、备份和已导出副本处置需独立策略及验收。

不能把客户端和远端副作用包进一个数据库原子事务。当前实现以数据库条件更新阻止双调度，并在外调前后复核；已经在途的网络请求无法因随后撤权而被保证撤回，应转删除/核对。这是明确的分布式边界。

## 7. 2.12–2.14 的最小边界

| 版本 | 必要交付 | 记忆增强如何进入 | 不作为该版本已完成的内容 |
|---|---|---|---|
| 2.12 基础 | 可信身份、当前 space ACL、恢复/批准的冻结边界 | 采用本 ADR，保留无外部记忆的主流程；MemoryPort 的权限/来源接口可先预留 | Memmy/MemOS 部署、生产联通、质量提升和外部删除验收 |
| 2.13 知识与经验 | 来源修订/血缘、角色可读的知识与工件、经验候选/批准/召回/反馈 | 合并独立 memory 三表与服务；只使用本地账本；接真实 source/review guard；进入 UI 的经验须明确区分事实 | 自动读取桌面全部历史、无审阅组织记忆、原始对话双写 |
| 2.14 策略与协作 | 可追溯策略工件、复核、商机/政策/投标工作流 | 显式配置隔离 Memmy personal/MemOS project binding；用合成样本做协议/撤销 smoke，再经授权用最小数据做四组消融；按结果启用 | 未验证的性能承诺、默认 Cloud 回退、自动对外发送、全量记忆迁移 |

实现文件：`backend/app/models/commercial_memory_entities.py`、`backend/app/schemas/commercial_memory.py`、`backend/app/services/commercial_memory.py`、`commercial_memory_bridge.py`、`commercial_memory_transport.py`、`commercial_memory_config.py`、`backend/app/api/commercial_memory.py`；测试为 `test_commercial_memory.py / test_commercial_memory_bridge.py / test_commercial_memory_config.py`。模型有 `commercial_memory_records / commercial_memory_receipts / commercial_memory_feedback` 三表。迁移、模型注册、main 挂载与 UI 归主集成任务；本 ADR 不把文件存在等同版本发布。

默认 provider 字典为空；模块不读取个人 CLI 凭据、桌面 config、个人 SQLite，不启动服务。已实现单次 HTTP transport：固定 API 路径、服务端 SecretStr、超时/大小上限、禁止 redirect、环境 proxy 与自动重试；Memmy 仅 literal loopback IP，MemOS 要求 HTTPS（literal loopback 测试例外）。调用 service 的 mutation 会自行提交事务，业务集成不要在一个待回滚的大事务里隐式调用外部发送。配置加载只验证，不构造 transport 或联网。

当前本地检索是已授权范围内最近 200 条批准候选的词项/中文二元组重合基线，并非完整语义检索或全历史召回；输出分数仅用于本次排序。后续分页、索引及既有检索模型接线需另测，不能由该最小实现推导质量提升。

## 8. 增益假设与四组消融

固定相同任务样本、模型版本、预算、工具/证据源、领域配置和评审规则；在每组前冻结记忆快照，阻止前一组的输出被后一组记住。任务按角色、行业、难度分层；采用者与盲评者尽量分离。

| 组别 | 配置 | 可检验假设 |
|---|---|---|
| A 基线 | 业务/证据基线；assessment 的 `memory_mode=none` 不调用本接缝 | 确定原有检索、人工工作量和质量水平；如要共享本地经验基线，四组必须固定同一前置检索，不只给增强组。 |
| B Memmy | A + 当前用户的授权 personal binding | 重复补充个人上下文、任务恢复准备时间是否减少；偏好是否错误传播到其他人。 |
| C MemOS | A + 经审阅项目经验的 project binding | 跨任务/跨成员的适用经验召回是否改善；是否误用失效经验或跨项目经验。 |
| D 组合 | A + B + C；仍按对象单目标与审阅提升 | 同时使用两层能否超过 B/C；收益是否抵消令牌、延迟、运维和重复信息成本。 |

先使用合成客户/供应商和公开证据，不自动送私有资料。记录任务完成时间、人工修订量、正确适用经验比例、错误/过时经验率、事实引用正确率、证据覆盖、拒答/澄清质量、来源与权限违规数、P50/P95 时延及 token/费用。评分、目标阈值、样本量和最小可检测差异由基线与业务评审后预注册；不预填“提升 X%”。权限泄漏、撤权后仍召回、未经批准外写是停止条件，不用平均收益抵销。

## 9. 后续增强与启用门槛

- 基于实际来源表的批量权限/修订校验、来源撤销事件与外部投影清理工作器；同一 approved item 的派生 ID 追踪和过期回收。
- 项目经验适用条件/反例/有效期结构化；反馈经复核形成下一版，而非原位无审计覆盖。
- 明确 Memmy 本机安装版本与固定源码协议兼容性；仅在授权后对隔离服务做 health/add/search/delete smoke。
- 真实 MemOS 部署测试认证、单 cube 隔离、模型/存储依赖、日志脱敏、删除可观测性；Cloud 是新的 connector 与数据决策，不复用 core 测试结论。
- 评估 Memmy/MemOS 的质量、收益与维护成本后决定是否启用；优先保留 LangGraph，记忆作为局部增强，不因框架新旧重写全栈。

本轮静态核验与合成测试不证明真实系统已部署、已联网、已达到效果或已具备企业 SLA。

## 10. 服务端配置与启动接线

`load_memory_runtime(settings.commercial_memory_config_path, source_guard=intelligence.source_guard, source_subject_allowed=intelligence.source_subject_allowed)` 返回 runtime；空路径仍接本地 source guard，外部关闭。main 将其挂为 `app.state.commercial_memory_runtime`。每次诊断读取当前 runtime 的 `assessment_memory_recall`，解绑后不再复用旧回调。`COMMERCIAL_MEMORY_CONFIG_PATH` 指向管理员明确选择的私有 JSON 文件，POSIX 权限须 0600/0400；不进入公开仓库。加载拒绝 `.memmy/.memos` 目录、未知字段、重复键/绑定、无界大文件，错误不回显配置输入或密钥。

最小模板（所有 UUID 均为示例；默认未启用，不会连接）：

```json
{
  "version": 1,
  "bindings": [{
    "provider": "memmy",
    "binding_key": "personal-v1",
    "space_id": "00000000-0000-0000-0000-000000000001",
    "owner_user_id": "00000000-0000-0000-0000-000000000002",
    "project_id": null,
    "enabled": false,
    "base_url": "http://127.0.0.1:18960",
    "token": null,
    "query_export_enabled": false,
    "record_export_enabled": false,
    "processing_authorized": false,
    "approved_source_refs": []
  }],
  "opportunity_projects": {},
  "reconciliation_grants": []
}
```

MemOS binding 使用 `provider=memos`、无 owner_user_id、固定 `cube_id/remote_user_id`，其余开关相同。启用需服务端 binding、组织 `memory_policy`、精确来源授权、明确处理授权同时满足；MemOS 还要求 `team_promotion_enabled`。`approved_source_refs` 是管理员批准可向该目标 audience 披露的 exact resource_type/id/revision/digest 列表，不是用户随请求提交的开关。query 外送也需独立开启，并同样要求 processing 授权，因为检索可能调用 embedding/模型。token 不从个人 CLI 拷贝发现，需为该服务配置独立凭据。更改配置后重新加载/重启，当前没有热更新承诺。

真实 binding key 自动附加 endpoint/space/project/owner/cube/subject 指纹，token 轮换不改变指纹；服务地址或范围变更后，旧远端 ID 不会静默套到新服务。旧投影清理须保留原目标配置/回执后有序处理。

`reconciliation_grants` 只接管理员已在远端核实的、带有效期的 `memory_id/binding_key/operation_key/proof_ref/remote_ids`（或 `confirmed_absent=true`）证明；服务再次检查当前 editor 权限，用户填写 ID 本身不构成授权。配置证明不代表系统自动完成了远端核对。

商业工作台诊断默认 `local`，按当前商机查本地已审项目卡，无须外部映射。`none` 跳过经验，`memmy/memos/both` 分开检索本人及项目范围。项目以商机 ID 分区，核对有权主公告的当前修订。外部项目诊断只使用将这一 ID 显式映射到自身的 `opportunity_projects` 及匹配的 binding。错配或遗漏时不外查，也不扩大至整个空间。共享 Assessment 只保存模式、状态与未持久化标志，经验不能填充 unknown 事实。只有实际提供者成功并命中已登记记录才记为增强命中。

仅限 MemOS 的可选参数有 `memos_add_mode`（fast、fine）和 `memos_search_mode`（fast、fine、mixture）。省略时不覆盖上游选项。[R15 隔离试验](../r15/README.md)中只在一次性环境显式开启增强。停用时先停止新外发，核对外部未决操作与副本，再禁用 binding 或移除配置后重启后端。停止调用不等于远端删除。

## 11. 验证边界

独立测试覆盖实际 Principal/ACL、来源修订与撤权、中央 manifest 私密性与 reviewer 身份、非 UTC 有效期、写入/撤销竞争、unknown 不重试、精确删除、配置秘密不回显、真实 loopback HTTP 路径以及 assessment 个人/项目分组。测试全部使用合成数据与临时数据库/HTTP fixture；真实 Memmy 的异步处理、实际检索效果、真实 MemOS 部署隔离和最终数据删除仍未验证。

2026-11-24 的本机实测发现同一用户跨项目搜索时，Memmy 2.1.7 可以将另一个项目的 ID 作为上游候选返回。现在新投影的写入和检索都带绑定范围标签，原有本地授权与回执核对继续执行。旧记录的读取与撤回、配置和实测耗时详见[实机复核](../r6/20261124-memory-runtime.md)。

在 MemOS 2.0.33 的 Neo4j Community 与 Qdrant 配置下，实机曾出现应用检索及图节点已消失、向量库仍留有同一 ID 与正文的情况。外部项目撤回必须区分本地停止使用、上游接口回执和跨存储清除核验。试点应由具备该项目数据运维授权的人按原始投影回执逐 ID 核对在线存储；运行服务只使用绑定的产品接口。[实例配置、逐 ID 清理与对照](../r6/20261124-memos-product.md)
