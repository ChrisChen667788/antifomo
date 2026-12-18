# 先修哪些失误，再打磨哪些优势

2026-12-18 · 产品与工程评审 · [本轮 50 项](../README.md)

设想销售带来一份含软件、服务器和培训的采购文件。团队只有半天决定是否投入。从项目早期到上线，最贵的错误是把含有行业词的公告当成有效商机、把团队经验当成客户证据、把内部确认当成客户签收。产品应让新人看得出哪条证据支持哪一步，也能在证据不足时停下。

## 选题依据与边界

对照 [2.193.2 已有页面和验收](../../r17/README.md)、[公开样本](../../r17/radar/README.md)、[方法查找](../../r17/search/README.md)、[交付与服务](../../r17/delivery/README.md)，逐个检查“输出交给谁、什么情况下会错、错了谁能撤回”。下列资料来自厂商公开手册、产品页与数据标准，未登录付费租户做同题实测。厂商页面的覆盖率、收入和节省比例没有移用到本项目。仅英国与国内公告处理使用实际公开输入，岗位操作和检索题为合成演练。

| 团队要做的决定 | 外部做法与边界 | 在本项目的取舍与判断标准 |
|---|---|---|
| 能否提前介入 | [Deltek GovWin IQ](https://www.deltek.com/products/govwin/)将分析师跟踪与政府采购情报结合。[Stotles](https://www.stotles.com/platform)强调未来合同与竞争、合作关系。两者都把机会判断延伸到正式招标前 | 先证明能识别公告阶段、包内标的和实际交付物。预算意向、归档中标与可响应招标分开。暂不将历史供应商推断为现任竞争者。下轮要以同一采购主体和编号核对意向转采购率 |
| 更新覆盖原招标的哪一段 | [OCDS 修订指引](https://standard.open-contracting.org/latest/en/guidance/map/amendments/)保留修改所在发布与被改版的关联。[英国开放采购说明](https://www.gov.uk/government/publications/open-contracting)区分公开平台和接口 | 对分包、发布标识、时区与更正保留源字段，缺失时回看原文。先做有界文件试读，不能把一百条响应当一百个可投项目。国内样本单独核算，避免跨市场标签不可比 |
| 是否值得投入售前时间 | [Loopio](https://loopio.com/resources/go-no-go-decision-template-rfp-responses/)通过多项决策因素组织投标评估，[Responsive](https://www.responsive.io/legal/package-overview)将需求提取和应答项目管理结合 | 强制项不能被高分抵消。用可支配分钟试算可完成的补件，保留未知分值，比较保守和上界。负责人能从条款回查原件。拒绝把上界当成中标概率 |
| 还有哪些事实会推翻销售判断 | [Dynamics 365](https://learn.microsoft.com/en-us/dynamics365/sales/work-predictive-opportunity-scoring)展示机会分与原因，[Salesforce Pipeline Inspection](https://help.salesforce.com/s/articleView?id=sales.pipeline_inspection_drive_revenue_using_parent.htm&language=en_US&type=5)指出长期未更新的下一步和管线变化 | 内部样本不足以训练成交率预测。先给同题已审依据、有效期、冲突和反问。衡量新人能否指出证据不足、形成客户可核实的问题。未经核实的异议留在项目里 |
| 为什么推荐这条经验 | [Elastic RRF](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)按候选名次融合，[Weaviate](https://docs.weaviate.io/weaviate/concepts/search/hybrid-search)区分排名融合与相对得分融合，[Azure AI Search](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking)区分多个召回列表与后续重排 | 融合无法恢复候选集中不存在的答案，也不能证明候选可用。先验权限、岗位和是否索取原件，再看动作与对象能否互证。保留普通检索对照，未命中和误推分开，拒绝采用单个相似度硬阈值决定是否可引用 |
| 谁对哪版承诺负责 | [Azure DevOps](https://learn.microsoft.com/en-us/azure/devops/pipelines/test/requirements-traceability?view=azure-devops)把需求、测试及运行结果关联。[OpenProject](https://www.openproject.org/docs/user-guide/work-packages/baseline-comparison/)让项目以固定基准查看差异 | 交付页不下载整套历史到前端，指定两版在服务端独立校验可见依据。先看范围/责任/验收标准变化，再看现场方案与回执缺口。导出只含数量，撤权再试不能泄露名称或旧数量 |
| 变更后还能否按期交付 | [飞书多维表格甘特视图](https://www.feishu.cn/hc/zh-CN/articles/558830919244-%E4%BD%BF%E7%94%A8%E5%A4%9A%E7%BB%B4%E8%A1%A8%E6%A0%BC%E7%9A%84%E7%94%98%E7%89%B9%E8%A7%86%E5%9B%BE)适合按日期与分组看进度，文末问答说明该视图不设前后置依赖。[OpenProject 关联任务](https://www.openproject.org/docs/user-guide/work-packages/work-package-relations-hierarchies/)区分前后置关系与手动排期 | 在原变更试算内增加显式前置关系，先核对文字依赖再计算关键路径。无依赖项并行，串联增加工期，循环或缺值阻止出数。没有排班数据时不声称已优化资源利用率 |
| 工单什么时候必须给客户答复 | [Zendesk SLA](https://support.zendesk.com/hc/en-us/articles/5600997516058-About-SLA-policies-and-how-they-work)区分各类响应与解决时限，[PagerDuty](https://support.pagerduty.com/main/docs/escalation-policies)规定应答期限和升级路径 | 合同是否可用于判断、值班是否接管、同事是否协办分别记录。超期进入内部队列，不能以同事回复暂停合同或记外部首响。系统不代发通知。补充条款仍由负责人逐版核对 |
| 复盘是否能改变下一次行动 | [GitLab](https://docs.gitlab.com/operations/incident_management/incident_timeline_events/)有按时间组织的事件记录，[Jira Service Management](https://support.atlassian.com/jira-service-management-cloud/docs/create-and-publish-a-post-incident-review/)将事后评审及发布作为显式步骤 | 先拼接工单事件和协办历史，退回与撤回分别计数。只有匹配原请求的答复计入等待时间，已退回仍算答复。整理后由原有复盘流程决定是否入库，禁止把内部意见直接推荐给别的项目 |
| 是否有依据推动续约 | [Gainsight](https://support.gainsight.com/v1/docs/success-plan-overview)围绕负责人、时间和目标组织成功计划，[HubSpot](https://knowledge.hubspot.com/help-desk/customize-a-health-score-in-the-customer-success-workspace)允许按标准增减健康评分 | 现有成功计划已有指标和干预。新加一个综合健康分会掩盖换分母、换验收口径。保留逐项指标，先做签收差异与工单证据。下一步核实复测后干预是否真正执行 |

## 设计取舍

1. **纠正误荐和漏判优先。** 在错误商机上投入越多，后续生成得越快，返工越多。2.194–2.204 先跑旧题开发集与独立题，再用国内实抓样本寻找边界错误。数据量、重复量、可判定量和未判定量分开报。
2. **把投标经验变成可以反驳的决定。** 2.205–2.210 把核对动作放回项目和应答条款，检查人能看到哪些材料可得分、哪些会否决、为什么追加工时，承诺不一致就逐段处理。避免增加第二套签发路径。
3. **先解决组织接力的失真。** 2.211–2.215 各人使用独立身份，协办绑定工单事件与接班资格。对照项目授权和原版本，丢失原件访问权不得继续展示。反馈数据先服务于本单，避免把私有经历扩大为全员经验。
4. **强化可重算和可追责。** 2.216–2.218 把竞争方案、关键路径和当前签收缺口放回原交付项目。每次内部试算留在当前页面。服务端只对有权读取的事实计算差异。界面沿用蓝白与随系统深色、键盘可操作的原生表单，不另建演示首页。

## 下一轮需要证据再投入的方向

| 优先 | 下轮实验 | 先看什么，何时暂停 |
|---|---|---|
| 1 | 公告意向到正式采购、结果公告的连续追踪 | 以采购单位、编号和标包人工配对，分季度留出。先查把同单位两项目合并的错误，一旦出现错误跨项目明确关联就停用自动关联，保留提示 |
| 2 | 角色经验能否在陌生团队迁移 | 同一语料分别跑默认、任务匹配、本地混检、可选组织记忆。按岗位分层，留出新卡、新说法和恶意索取。记录首推、空答、拒绝、延迟与每次推理成本。出现越权或删除未验证就保持外接关闭 |
| 3 | 人力冲突和关键路径 | 用历史脱敏计划回放排班、节假日与资源争用。对照最长单项与纯依赖，若误差没有缩小就不改合同排程 |
| 4 | 新人独立完成率 | 销售、售前、交付、服务轮换同题，记录是否需要老同事救场、错承诺数、返工分钟和证据遗漏。先做模拟，真实人效与收入须由试点另行验证 |
