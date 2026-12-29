# 设计依据与可验证假设

本轮按公开说明、社区个案和本地失败样本区分证据。未取得付费租户，不能据此断言产品优劣或统计行业发生率。

- [Dynamics 365 销售工作列表](https://learn.microsoft.com/en-us/dynamics365/sales/prioritize-sales-pipeline-through-work-list)把优先级、到期事项与处理动作放在一起。[TED 检索接口](https://docs.ted.europa.eu/api/2.0/search.html)与 [SAM.gov 公共机会接口](https://open.gsa.gov/api/get-opportunities-public-api/)有各自的公告字段和范围。落地时先核准来源，区分更正、转发、分包和撤回，再检查归属与下一步。导入能力和在线采集分别验收。
- [Responsive 合规矩阵](https://www.responsive.io/blog/proposal-compliance-matrix)与 [Loopio 内容库](https://loopio.com/blog/loopio-content-library/)提供了逐条应答和复用依据的参照。关键检验是补遗能否只重开受影响的内容，及旧证明到期后还能否被借用。
- [Dynamics 365 工单生命周期](https://learn.microsoft.com/mt-mt/dynamics365/field-service/work-order-status-booking-status)和 [Jira Service Management 的 SLA 暂停排查](https://support.atlassian.com/jira/kb/understanding-why-an-sla-is-paused-in-a-jira-service-management-ticket/)提示区分履约阶段、暂停等待及客户复验。应分别测试跨班、节假日、超时和重开。
- [Dify 检索说明](https://docs.dify.ai/en/self-host/use-dify/nodes/knowledge-retrieval)与[召回少于上限的社区个案](https://github.com/langgenius/dify/issues/32421)、[Open WebUI 引用映射个案](https://github.com/open-webui/open-webui/issues/29569)提示回答数与依据可追溯性要单独核对。采用权限过滤在先、强制保留原句、证据不足不作答，并对照字面检索。
- [Ollama 的上下文与并发说明](https://docs.ollama.com/faq)、[队列限制反馈](https://github.com/ollama/ollama/issues/7758)和[加载超时反馈](https://github.com/ollama/ollama/issues/16739)揭示运行环境差异。上轮本机短格式漏判、长输入超时。先在本地演练有限队列、超时熔断、结果复核；不把格式正确视为业务正确。保持原生本地路径，MemOS 及模型仍为可选项。
