# 商业团队从选项目到复盘，最容易丢掉什么

2026-12-18 · R19 调研与产品决策。基线为 [R18 验收与遗留项](../../r18/release/README.md)。本轮按「新销售收到一条采购意向，售前需要核对两包材料，交付同时要承担复测，服务需要交代成效」比较产品。公开文档可验证厂商提供哪些机制。下文的缺口判断、选型、工程结果与后续准入条件属于 Anti-FOMO，未用厂商材料推断相对性能、转化率或客户评价。

## 优先级怎么定

| 业务损失 | 旧版能做到哪一步 | R19 选择 | 暂缓的能力 |
| --- | --- | --- | --- |
| P0 索取他项材料、按无权版本回答 | 本地核验已审方法，任务模式遇到复杂问题常留空 | 预先拦截敏感请求，最多一次限定追问，重读授权原文 | 自动代选、默认切换检索、跨项目原件召回 |
| P0 用旧截止、忽略某包终止、附件缺失就放弃 | 有主题订阅、命中和查漏，单篇分类缺少后续公告 | 按主体、编号、标包与修订核对，读过的公告遇更正须重核 | 无编号自动归并、未知自动判负、提交投标 |
| P1 售前准备了整套方案却没人能确认预算 | 有拜访卡、角色和竞品练习，缺乏独立接触与反馈检验 | 用会谈原话识别引荐单点、提出可被反驳的假设、本人接单、复访 | 联系人数量计分、AI 预测赢率、自动外发邀约 |
| P1 两项工作都需要同一位交付骨干 | 能核对先后依赖、比较串并行 | 将同人可用量、假期与最小工期放在一起计算 | 未授权排班、公司级资源承诺、合同日期回写 |
| P1 把最顺利的一单当成普遍收益 | 成功计划有可靠性、干预、观察和续约门槛 | 匿名配对、失败和返工、敏感性、异岗复核、重新验真 | 自动确认 ROI、替代客户签认或续约决策 |

## 对标后做了哪些选择

### 1. 把一次追问用在容易错的判断上

[Google 的检索问答](https://cloud.google.com/generative-ai-app-builder/docs/answer)提供连续问题与检索的参考。[Amazon Bedrock 检索](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-test-retrieve.html)区分候选来源和重排。[Haystack 过滤](https://docs.haystack.deepset.ai/docs/next/metadata-filtering)给出按元数据限定集合的方法。[Glean 引用](https://docs.glean.com/user-guide/assistant/glean-chat/glean-chat-citations/glean-citations)可供读者回查出处。适用于本项目的组合是先校验授权、再找候选、最后允许用户检查具体片段。

- 一名新人问「要交哪份证明」时，检测报告和代理授权可能来自同一包。片面奖励关键词重合会把两者混在一起。前台提供核验方向，第二次请求保留原问题并重新计算可用范围。原文位置不能核实时回到全文。
- [首轮留出与补丁后对照](../search/README.md)说明，换卡库可以改变原检索成绩，增加追问也有交互成本。原卡从 19/28 到最终 26/28，新卡从 26/28 到最终 26/28，后者首轮还少一项。两库都出现过对敏感请求的错误推荐。修复后小样本已无误荐，仍有应标统计口径和分包认领问题。维持本地检索默认，按次验证增强。当前证据不足以要求安装任何组织记忆服务。

### 2. 采购跟进的最小单位是带版本的标包

[中国政府采购网的意向公开通知](https://www.ccgp.gov.cn/zcfg/mof/202003/t20200310_13982872.htm)将初步安排和正式采购需求区分开。[OCDS 的标识](https://standard.open-contracting.org/latest/en/schema/identifiers/)和[变更指引](https://standard.open-contracting.org/latest/en/guidance/map/amendments/)适合建立一个采购过程包含多次公告的模型。[SAP Ariba 的包与行项](https://help.sap.com/docs/ARIBA_SOURCING/36a99e6ce8954882ba1cbe6d42056c3e/event-lots-and-line-items?locale=en-US&state=PRODUCTION&version=2611)可用于审视同一事件内的选择范围。[SAM.gov 机会接口](https://open.gsa.gov/api/get-opportunities-public-api/)和 [Stotles 供应商情报](https://help.stotles.com/supplier-intelligence)提示我们把详情、附件、采购方背景分开显示。

落实到界面，销售先看当前包的状态、谁在核读和何时需要回来，售前核对附件指向的页或表行。仅标题相似时给出候选，保留跳回原文，避免跨主体合并。换版后按新截止和可见证据重核。尚未证明已覆盖所有门户、意向和供应商。混合硬件和软件交付仍要抽查。

### 3. 让第二次拜访能验证第一次的判断

[Salesforce 商机角色](https://help.salesforce.com/s/articleView?id=sales.sales_core_opp_contact_roles.htm&language=en_US&type=5)和 [Dynamics 365 商机协作](https://learn.microsoft.com/en-us/dynamics365/sales/add-stakeholder)表现人员在某个商机中的职责。[Gong 风险提示](https://help.gong.io/docs/understanding-gong-deals)使过度依赖一人更可见。团队试题是「有三位联系人，介绍人出差后还能找到谁」。仅看人数会漏掉所有引荐都经过一个人的情形。

[GitLab 售前介入规则](https://handbook.gitlab.com/handbook/solutions-architects/rules-of-engagement/)、[Vivun 商机策略](https://www.vivun.com/blog/a-sellers-guide-to-deal-strategy-and-account-planning)与 [Klue 一线情报回收](https://klue.com/blog/get-started-with-internal-intel-collection)把注意力放在介入条件、技术适配和现场反馈。R19 把「当前有哪些原句能证明问题」「什么反馈会推翻判断」「售前出场要解决哪一个缺口」放在一份[联访记录](../sales/README.md)。售前可以退回，销售和售前各得一项工作，复访可以根据新证据修正。联系路径表示团队记录的可达性，不推断私人关系或实际决策权。

### 4. 交付的约束来自每天能投入多少时间

[飞书项目人员排期](https://www.feishu.cn/content/13x7g84k)可跨工作项观察负载，[自动排期](https://www.feishu.cn/content/hqzulqdc)区分估分和工期。[Asana 工作负荷](https://help.asana.com/s/article/reporting-with-workload?language=en_US)提醒区分当前组合与整体负载。[ClickUp 容量](https://help.clickup.com/hc/en-us/articles/30799838221335-Measure-availability-or-capacity-in-Workload-view)按实际工作日衡量。[Microsoft Project 资源调配](https://support.microsoft.com/en-us/project/resource-leveling-dialog-box)允许延迟或拆分任务，[Odoo 排班](https://www.odoo.com/documentation/19.0/applications/services/planning.html)将资源、班次与角色联系起来。

此处的用户先要回答客户「还能否按期验收」。本版以人日反映投入，用最小顺延反映日历约束，手填可用量后比较两个顺序。先显示完工日和差异，下钻才看逐日分配。没有读取外部日历，不承诺其他项目的人力。独立[模拟日历](../service/calendars.json)中，1,000 组有 766 组因人员共享比不限制并行更晚。该比例取决于模拟输入，说明容量约束确实会改变排期。

### 5. 把适用范围、实际表现和可兑现的价值分开

[HubSpot 健康度](https://knowledge.hubspot.com/help-desk/customize-a-health-score-in-the-customer-success-workspace)适合发现风险，[Gainsight 成功计划](https://support.gainsight.com/docs/success-plan-overview?highlight=success+plans)组织目标与行动，[GitLab 的客户成果交付](https://handbook.gitlab.com/handbook/customer-experience/csm/success-plans/deliverables/)提供目标、基线和客户认可的衔接。[ERPNext 项目成本](https://docs.frappe.io/erpnext/project-costing)以实际工时与活动费率为成本依据。[英国政府服务测量指南](https://www.gov.uk/service-manual/measuring-success/measuring-service-benefits)强调先建立基线，[效率框架](https://www.gov.uk/government/publications/the-government-efficiency-framework/the-government-efficiency-framework--2)区分可兑现的开支变化和其他收益。

同一个项目的响应达标率、操作时间节省和现金支出可以朝三个不同方向变化。保留成功计划原有健康与续约流程，另加[配对复盘](../service/README.md)。当最快一项解释了 19 分钟净节省里的 18 分钟时，页面直接给出删除最好样本后的结果。复核后只提取授权范围内的汇总字段。没有承诺真实 ROI，也没有接入财务或工资系统。

## 两批新公告对下一步的影响

| 输入 | 冻结先读加查漏 | 次读后放在首批 | 待核 | 每份按 4 分钟的模拟首轮成本 |
| --- | --- | --- | ---: | --- |
| [第一批 48 份](../radar/README.md) | 2 有效、3 误报、0 漏报 | 看过材料后调整并回放，2 有效、0 误报 | 1 | 20 降为 8 人分钟，另有 12 分钟推后 |
| [补充 40 份](../radar/next.md) | 2 有效、1 误报、0 漏报 | 规则冻结后再测，2 有效、1 误报 | 4 | 调整前后均为 12 人分钟 |

后一批先固定实现，再去重、判读并锁定标签，最后才评分。两批均为开发会话辅助核读，未做独立双人标注，真实网页也不表示真实成单。后一批精确率 2/3，误报率 1/34，漏报率 0/2。前者分母是进入首批的候选，后两者分别用已判无关和有效数作分母。阅读时间采用假设，未计附件追索和核验。若只有两个正例，任漏一份就会让漏报率增加 50 个百分点。不能据此声称全网或跨行业零漏报。

## 哪些能力值得持续投入

1. **采购材料能追到版本和包**。竞争力取决于更正后销售是否仍会误用旧日期、售前是否能找回一项可交付范围。积累可公开复算的公告变更、撤回和缺件样例。衡量漏掉关键变更、班次切换后的重复阅读、定位原文耗时。先别扩大无质量反馈的站点数。
2. **把成功经验带到下一单时还能知道何时不适用**。保留旧方法、新表述和不可沿用条件。新项目只能复用已审步骤。比较在相同权限、相同语料、相同问题上的任务完成率、错误建议率和人工澄清成本。若普通检索已满足任务，保留成本较低的实现。
3. **跨岗承诺可复核**。联访、变更和复测都可以留下责任、来源、版本与质疑路径。组织价值在于新员工能发现上游假设有误并退回。接下来要验证跨模块能否回查同一条需求。目前联访记录和工时情景尚未组成可迁移的统一承诺历史。
4. **留住失败样本**。不仅留最快一次，也要留返工、改口和终止。让错误分析进入下轮训练题与核验卡前，先去标识并由业务负责人复核。尚未做自动入库或从未批准的客户资料中学习。

## 下批建议顺序

以下为后续建议，未计入本轮 50 项。

| 顺序 | 工作与代码入口 | 建议验收条件 |
| --- | --- | --- |
| 先堵误报 | 雷达按采购对象、交付动作、清单行和包联合判别「模型计算服务器」等纯设备，保护软硬件混包。对待核项补录授权同版附件 | 按时间和采购主体留出，至少积累 30 个有效正例再评估。分别报首批、次读、漏报、未知、人工分钟，保留原排序对照和所有翻转项 |
| 再处理误荐 | 先区分应标承诺的指标定义和交付复测，再区分一标多包的归属。保留原始问题和跨主体材料拒答 | 两库均需业务首选较原方案提升，原命中无损失，无新增错答或负例误荐。另测问一轮后总时长。原题不能再用作独立验收 |
| 交接与可恢复性 | 新增联访记录的授权归档投影、依赖引用与撤权演练。按项目回查双人行动、已变更的会议版本和复测证据 | 全库备份与角色导出分开验收。原件撤权后历史视图不暴露引用。跨机恢复后活跃、退回、改派各走一轮 |
| 资源容量 | 先用只读可用区间对接经授权的团队日历。区分试算、暂占与正式预约，外部不可达时保留手填 | 同人跨项目冲突、时区、临时撤回和重试无双占。区间来源与更新时间可追溯。模拟结果不直接改客户日期 |
| 兑现效果 | 用授权样本做同任务交叉试用，记录新手独立完成、资深介入次数、返工、客户签认和总成本。分开看一次性与重复投入 | 锁定质量标准和样本排除规则。单列高损失项目。若返工上升或质量下滑，不能只凭工时改善推广 |

沿用既定限制。微信相关检查继续延期。两项连续 24 小时验证仍待安排。外部记忆与本地方案的独立效果、真人试点、生产部署和社区发布各自验收。
