# 设计依据与产品评审记录

本次调研围绕四个采购与销售团队会碰到的问题：怎样找下一件事、怎样看懂当前对象、怎样核实证据、怎样交给下一责任人。下表的第二列是厂商公开操作说明或设计规范，第三列是对 Anti-FOMO 的设计判断。核查日期为 2026 年 11 月 27 日。资料能证明交互机制；实际采用率和办理时长需要另行观察。

| 参照 | 已核对的细节 | Anti-FOMO 的取舍 |
|---|---|---|
| Microsoft Dynamics 365 Sales | 工作清单能筛选、分组并显示关联客户与活动；聚焦视图可在列表中切换记录并查看详情，办理完一项后可设为留在当前记录。[工作清单](https://learn.microsoft.com/en-us/dynamics365/sales/prioritize-sales-pipeline-through-work-list) · [聚焦视图](https://learn.microsoft.com/en-us/dynamics365/sales/focused-view) · [完成后的行为](https://learn.microsoft.com/en-us/dynamics365/sales/personalize-sales-accelerator) | 今日队列显示归属、到期、证据变化和下一动作。按真实业务字段排序；用户明确选择再切到下一条，便于核对刚才办理的结果。 |
| HubSpot CRM | 记录页区分对象属性、活动和关联记录；预览侧栏可按对象决定哪些字段优先出现。[记录页](https://knowledge.hubspot.com/records/work-with-records) · [记录预览](https://knowledge.hubspot.com/object-settings/customize-record-previews) | 商机有稳定标题，事实与历次办理分层，短证据能伴随当前条款阅读。首版提供固定的岗位顺序；自由拼装仪表盘会增加培训和测试成本。 |
| 纷享销客 | CRM 待办与对象详情均可进入阶段任务。商机阶段有任务及完成条件，阶段视图支持筛选。[查看阶段流程任务](https://help.fxiaoke.com/dbde/a539/df9f/9f87/b6f0) · [销售人员办理流程](https://help.fxiaoke.com/94b2/eebd/24fc/bb22/64e3) | 同一行提供“补证”与商机名两个入口，分别直达事项和全貌。用“核实资格”“准备首访”等岗位语言。项目销售阶段、包的资格、资料复核状态各有字段。 |
| Loopio | 同一响应条目能分别指派答题人和复核人，设置各自期限。提交复核和完成是不同步骤。[指派响应条目](https://support.loopio.com/hc/en-us/articles/27627060525843-How-Can-I-Assign-a-Project-Entry-to-Be-Answered) · [复核办理](https://support.loopio.com/hc/en-us/articles/360020468753-Can-I-Assign-a-Reviewer-for-a-Project-Entry) | 标包条款行展示当前责任人与待复核条件。原件、版本和决定同屏可核。交付独立签认沿用本项目更具体的人员约束。 |
| Jira Service Management | 服务队列用于查看、分派和分诊，常按 SLA 排序，行上可见距下一个目标的剩余时间。[官方队列说明](https://support.atlassian.com/jira-service-management-cloud/docs/check-out-your-queues/) | 合同时钟放到工单行；暂停时露出原因，缺合同显示待核。排序与人员安排可以解释，由现有服务端日历统一计算。 |
| IBM Carbon、Microsoft Fluent 2 | Carbon 区分表格工具栏、行内动作和选中后的批量栏。Fluent 将侧栏用于补充信息与简单任务，区分并排阅读及覆盖式面板，并提供同一族规则与填充图标。[Carbon 表格](https://www.carbondesignsystem.com/building-blocks/core/components/data-table/guidelines) · [Fluent 侧栏](https://fluent2.microsoft.design/components/web/react/core/drawer/usage) · [Fluent 图标](https://fluent2.microsoft.design/iconography/) | 筛选作用于全表，按钮可以从具体行发起补证。推荐参与、交付签认等高影响操作进入对象内复核。窄栏只容纳短引文，长文和版本比对保留阅读宽度。 |

## 产品与设计交叉评审如何改变了方案

两组分别从商业产品和企业设计角度评审同一版工作台，再互相提出反例。以下是本次方案取舍，真人用户研究安排在验收阶段。

| 分歧 | 产品侧反例 | 设计侧反例 | 达成的决定 |
|---|---|---|---|
| 收起 11 个入口，还是保持所有工具可见 | 新商机还没有待办，销售仍需要准备首访；服务同事不能靠猜测找到工单。 | 把 11 个入口全塞进“更多”，只会把同一个问题移动一层。 | 商机内固定四分区；售前四个常见动作有文字入口，管理员配置另置。已分派任务可以跨过分区首页。 |
| 所有事项能否在表格里一键办理 | 新人需要效率，同时可能把邻包的资格当成本包依据。 | 表格过度简化会藏掉版本、风险、接手人。 | 读原文、开练习和打开工单直接可达；改派明确人和期限后提交；投标推荐、会审决议、交付签认展示对象与影响，再由授权人决定。 |
| 证据始终占一栏，还是进入完整阅读页 | 来回翻页会让售前丢失正在核的条款。 | 长公告或双版差异被塞进窄栏时，用户只能不停滚动。 | 短引用伴读，长文全宽。每次打开都带包号、修订和锚点，关闭恢复原行；撤权立即清除正文。 |
| 按岗位重做四套首页，还是让所有人看到相同入口 | 交付和服务每天看的期限与销售不同。 | 四套菜单会让跨岗交接中的路径和名称对不上。 | 信息架构共用，待办按归属、期限和角色排序，同一商机链接由接手人重新鉴权。 |
| 是否用大图标、渐变和动效提升质感 | 临近截标时，用户只想知道还能办哪个包。 | 页面克制也可能变成一片淡灰，小字、无边界输入框同样难用。 | 视觉预算给对象名、风险范围、对齐、焦点和状态差异。品牌蓝集中于选择与主要动作，事实与后果用中文写清楚。 |

## 可以沿用的本地资产

[R4 旧功能清单](../../r4/legacy-capability-contract.md) 记录销售六卡、首访及两周计划；[R7 原始截图与验收](../README.md) 提供改版前证据。上一轮建立的蓝白／夜间黑、授权原文、负节时与真实分母是本次的设计约束。竞品的默认字段、销售评分、订阅权限和商业效果不作为本项目已具备的能力。
