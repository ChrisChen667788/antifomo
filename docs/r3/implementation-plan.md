# R3-M1 implementation contract: 2.12–2.14

> 2026-11-18 · 当前设计及后续任务见 [R5 商业工作台](../r5/README.md)。

> 2026-11-02：后续设计与迭代分配已由 [R4 商业团队方案](../r4/architecture-and-iteration-plan.md) 更新，新增旧版六卡、新人辅导、投标、交付和服务能力的保留/迁移合同。本文保留为 R3 历史实施合同；其验收回执和任务状态不因 R4 原型或方案更新而追认完成。当时的工作差额见 [R4 进度](../r4/development-progress.json)。

Date: 2026-10-30. Scope: AI-industry / enterprise digital-transformation commercialization. Stable R2 task IDs refer to the revised R3-M1 plan. Code baseline: `fd212a302b0a43afeadea67623449bc030c665e5`.

This is the implementation contract, not acceptance evidence. See [Memory ADR](memory-integration-adr.md) and [progress](development-progress.json). Team mode reuses KnowledgeSpace ACL. The 2.12 implementation decision preserves legacy demo ResearchWorkflowEngine and denies unmigrated legacy entrypoints in team mode; new commercial research uses a separate durable LangGraph runtime under the same TaskEnvelope authority. Legacy ResearchJob is not retroactively certified durable. MemOS/Memmy are optional projections; Anti-FOMO retains authorization and evidence truth.

## R2-212-01 · 组织、主题配置与私有范围

- Work: 建立可版本化OrganizationProfile/DomainProfile、ICP、行业/地域/项目类型、AI/数字化主题及正负例、能力目录范围、角色和材料用途；首批选2–3个主题，不写死任何厂商产品或复制每行业系统；演示配置使用合成内容。 增加MemOS/Memmy及团队经验提升开关，默认关闭，凭据不进组织画像。
- Deliverable: OrganizationProfile/DomainProfile迁移、主题模板与revision、Pydantic schema、配置API和seed样例；私有配置不进公共仓库。
- Acceptance: 更新产生revision；同key重放幂等；私有画像不出现在公开样例/日志；无公司配置明确待配置；组织/伙伴能力只按已批准目录生效，不默认公司能交付所有AI/数字化领域。
- Dependencies: baseline

## R2-212-02 · 可信身份与全链ACL

- Work: 替换header冒充actor，完成会话/token校验和空间角色；把查询、缓存key、检索预过滤、产物和导出绑定同一scope。 所有派生报告、cache和可选跨会话经验继承输入权限，撤权沿血缘失效。
- Deliverable: Identity dependency、ProjectMembership/ACL服务、跨空间负例、前端登录和权限态。
- Acceptance: 伪造header/越权ID/撤权缓存/跨空间导出在冻结负例全部拒绝；本机demo与团队模式显式分开。
- Dependencies: R2-212-01

## R2-212-03 · 统一任务与批准入口

- Work: 把团队研究与受控刷新接到TaskEnvelope与policy；计划digest、预算、批准和callback意图复用同一账本。旧task/webhook/Focus入口按安全迁移边界分开：已审查adapter复用账本，未迁移的单用户入口在team mode默认拒绝；原demo兼容保留。
- Deliverable: 可信TaskEnvelope adapter、工具effect分类、approval/receipt状态机、旧API团队模式阻断与迁移说明。
- Acceptance: 缺secret/权限、过期或撤销批准、digest变化及重复callback均不执行；旧端点不能旁路；未知外部结果进入reconcile。
- Dependencies: R2-212-02

## R2-212-04 · LangGraph持久阶段

- Work: 保留旧ResearchWorkflowEngine的演示兼容接口；新增团队commercial研究运行时，以LangGraph编排可序列化阶段，补DB原子claim、lease/fencing、checkpoint和明确重试。2.13来源流水线接入该运行时，不给旧ResearchJob追认恢复保证。
- Deliverable: CommercialRun/StageCheckpoint、SQL LangGraph持久适配、TaskEnvelope同账本状态转换事务、kill/restart夹具及旧队列迁移边界。
- Acceptance: 中断后复用已提交输出；旧worker被拒绝提交；取消后不得新开工具调用；不存Session对象/凭据进checkpoint。
- Dependencies: R2-212-03

## R2-212-05 · 最小人审与运行工作台

- Work: 实现单条接受/退回/拒绝、证据预览、审批范围和操作人；展示stage/成本/失败/降级；模型建议保持草稿。
- Deliverable: /api/reviews、最小Review UI、运行详情、权限拒绝和冲突提示。
- Acceptance: revision变化返回409或要求重审；审批旧草稿不批准新内容；approved用途内用/对客分开；读者无决策权。
- Dependencies: R2-212-03;R2-212-04

## R2-212-06 · 基线迁移与恢复门禁

- Work: 建立隔离SQLite/目标团队数据库迁移基线、权限/幂等/恢复负例和60条业务样本清单骨架；不等到2.20才测试。
- Deliverable: migration smoke、备份恢复演练说明、基础CI、样本ID/授权/脱敏/角色标注模板。
- Acceptance: 升级后旧报告只读可用；恢复前后行数/关键hash一致；P0权限或恢复失败阻止进入团队内测；无真实数据上云。
- Dependencies: R2-212-01;R2-212-02;R2-212-04;R2-212-05

## R2-213-01 · 来源登记与白名单

- Work: 建立source manifest、负责人、可读范围/许可记录、rate limit、采集方式和健康状态；默认只读。 按DomainProfile选择AI行业与企业数字化主题来源，首批少量官方/授权源，保留与组织可承接能力独立的市场相关性。
- Deliverable: SourceRegistration API/UI、源配置schema、权限及source health状态。
- Acceptance: 未批准来源不运行；来源flag启用与真实可用分列；禁用单源不影响其他源，授权信息只存secret ref。
- Dependencies: R2-212-02;R2-212-03

## R2-213-02 · 官方政策采购首批适配

- Work: 复用已有CCGP/GGZY/政府政策适配器，逐站收敛目标页面、分页、附件链接和字段；需要新工具时隔离试验。
- Deliverable: 首批来源adapter、固定页面fixture、成功/失败回执；人工导入fallback。
- Acceptance: 每源验证至少正常/分页/403/空导航/改版样本；原发布主体、URL、发布日期及采集时间可回查；不称已获批量API权限。
- Dependencies: R2-213-01;R2-212-04

## R2-213-03 · 原文规范化与来源修订

- Work: 打通raw→清洗→revision→span，canonical URL/hash精确去重和近似转载聚类；正文附件分别留血缘。
- Deliverable: parser adapter、revision/hash、SourceCluster与解析receipt，失败保留raw。
- Acceptance: 相同内容不新建重复事件；仅附件更新触发修订；正文/附件解析为空或关键字段不确定不得生成已核事实。
- Dependencies: R2-213-02

## R2-213-04 · 主体与事件骨架

- Work: 强标识优先归一组织，别名只做候选；抽取事件类型/发生时间，建立政策/采购最小对象和修订关联。 抽取所属主题、客户业务问题、建设/采购/升级或组织变革触发，不要求存在记忆需求或重复任务。
- Deliverable: Account候选映射、SignalEvent/EventRevision、PolicyDocument、ProcurementCase/Notice基础schema与API。
- Acceptance: 同名不同主体不误合并；采购代理/业主分开；事件日期与抓取日期分字段；每个结构字段可指向span或unknown。
- Dependencies: R2-213-03

## R2-213-05 · 受控刷新与失败运维

- Work: 把watchlist接持久stage、逐源限流/重试上限/熔断、错峰和last-success；只读刷新不产生外写。
- Deliverable: scheduler adapter、源健康面板、run/成本账本、失效源人工补录路径。
- Acceptance: 重启/重复调度同窗口不重复采集提交；失败可见；来源熔断不影响其他源；停订阅后不继续排新job。
- Dependencies: R2-213-01;R2-213-04;R2-212-04

## R2-213-06 · 雷达收件箱与首轮样本

- Work: 交付今日卡片、去重/无关/过期/仅研究/转交动作与订阅摘要；完成实体15、采购8、政策7样本中的首轮入库标签。
- Deliverable: 雷达UI、信号反馈API、字段准确/重复/过期测试报告及用户走查。
- Acceptance: 事实与推断分开；同事件多来源不重复推送；未点击不自动判负；原文缺失或采集失败有醒目标识。
- Dependencies: R2-213-04;R2-213-05;R2-212-05

## R2-214-01 · 稳定账号与迁移映射

- Work: 建立account UUID、主体关系、owner与证据时间线，将旧slug聚合映射为候选来源而非直接创建已确认客户。
- Deliverable: Account/EntityAlias迁移与API、旧slug兼容映射、人工合并/撤销UI。
- Acceptance: 重复导入幂等；同名不误并；集团/子公司分开；旧报告可追溯且不丢人工确认记录。
- Dependencies: R2-213-04;R2-212-02

## R2-214-02 · 商机阶段与跟进动作

- Work: 建立lead接受/驳回、稳定Opportunity、append-only StageEvent、owner/next-action/deadline与阶段exit evidence。
- Deliverable: 商业API、阶段状态机、Action、商机详情UI和乐观并发控制。
- Acceptance: 无owner/理由不能确认阶段；重复信号不重复晋升；新研报不覆盖人改字段；读者不可推进；冲突返回409。 各阶段最小退出证据在本版冻结，模型只能建议，owner确认。
- Dependencies: R2-214-01;R2-212-05

## R2-214-03 · 业务需求、数字化成熟度与发现简报

- Work: 识别业务流程/痛点/价值基线、数字化成熟度、数据质量和可用性、系统接口、流程与变革约束、预算/组织承接；比较非AI流程/规则/BI/数据治理、RAG、Agent/自动化、文档视觉、多模态/预测等路线；输出最多三个核心发现问题。 在明确授权范围接入Memmy个人任务约束与MemOS已审阅项目经验，保留来源、时点和反证；失效/不可用回退基线，开展四组消融。
- Deliverable: BusinessNeedAssessment/DigitalMaturityProfile/RouteOption/DiscoveryBrief、证据化诊断schema与UI、20条不同需求与路线样本初始标签。
- Acceptance: 先判断业务问题和价值，再判断路线；非AI流程/BI/数据治理足够时仍可保留合适机会；有痛点无数据/接口时输出补基础条件；公司能力未知不等于客户无需求；每项肯定结论有证据，未批准能力不标可承诺。 一次性高价值业务需求也可成立；重复任务仅在相关场景询问，不作为统一门槛。
- Dependencies: R2-214-01;R2-213-03

## R2-214-04 · 基础招标相关性与截止

- Work: 从现有采购骨架增加项目/包号、公告阶段、预算口径、各类截止原文及解析；按组织ICP和AI/数字化场景判断相关依据、反证、承接或伙伴协作路径与待补附件。
- Deliverable: ProcurementDeadline/BudgetFact、基础招标卡、时间提醒与关联机会。
- Acceptance: 采购固定金标中已给答案的关键字段有效覆盖率目标≥95%，错误确定断言为0；unknown进入待补证；已结束不推荐投标；更正只更新明确关联deadline并撤销旧提醒。
- Dependencies: R2-213-04;R2-214-01

## R2-214-05 · 可解释优先级与今日动作

- Work: 用可配置示例权重：业务痛点/价值25、时机触发20、技术数据与交付可行20、可选能力匹配20、推进路径15，给上下界及证据覆盖；先处理确认失效/截止/资格，提供原因反馈。优先修正候选竞品被写成已核验及规则分伪装赢单概率的措辞。 可行动队列按已证据支持的lower排序，upper仅表示未知空间；另设补证队列与探索配额。可行性评客户环境/实施条件，能力匹配评供给方案，避免同证据双重计分。
- Deliverable: PriorityPolicy revision、score explanation、今日工作台、规则版本及回放接口。
- Acceptance: 未知给区间不当满足；能力匹配未知触发目录核查或伙伴补位，不抹除客户需求；非AI项目不一律排除，单纯硬件按ICP配置；unknown资格待补证，只有确认硬条件不满足才排除可投；分数不叫赢单概率；候选竞品不标已核验。 资料最少者不能因upper高置顶；新账号保留有限探索/补证路径。
- Dependencies: R2-214-02;R2-214-03;R2-214-04

## R2-214-06 · MVP内测与兼容发布门禁

- Work: 用3个经授权或明确合成的代表案例走线索→业务诊断→路线判断→下一步；至少覆盖AI适用、非AI数字化改进、数据/能力待补证，记录销售/SA反馈及任务耗时基线。
- Deliverable: MVP操作手册、案例链路与人审回执、兼容/API回归、已知限制清单。
- Acceptance: 3例均先说明问题/价值/约束，再给路线；非AI方案可保留，能力未知可补证；来源可回查、owner动作可执行、期限未知可见；P0泄漏/日期误判/人工历史覆写阻止内测。
- Dependencies: R2-214-02;R2-214-03;R2-214-04;R2-214-05

## Execution boundary recorded after synthetic internal validation

The task text above remains the approved design baseline. It must not be interpreted as all work being accepted: [acceptance-2.14.md](acceptance-2.14.md) records implemented contracts and explicit plan gaps, including real official-site samples, attachment payload revisions, approximate clustering, human UAT and real-provider evaluation. The [live ledger](development-progress.json) separately tracks engineering and external acceptance. All following versions defer WeChat-related tests per the user's 2026-10-30 instruction; use `npm run check:commercial` and preserve the exclusion receipt.
