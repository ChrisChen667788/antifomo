# 开源工作台、公共服务与设计系统对照研究

2026 年 11 月 27 日。研究问题是：打开 02 包“供应商授权书”后，经办人如何知道自己在核哪一版、还缺什么、返回后从哪里继续。2.36.1 已有四个商机分区、按包定位、焦点返回和撤权回读。本轮重点查视图的所有权、读与写如何切换、长标题与资料作用范围如何共存、历史修订何时重新进入待办。[上轮研究](../2.36.1/research.md) · [当前正式工程与实机](../2.36.1/implementation.md)

## 两张官方画面值得细看

| 产品画面 | 可从原图直接辨认的选择 | 移植到本项目的取舍 |
|---|---|---|
| Cordys CRM 新建商机 | 官方手册图中，左侧选中“商机”，背景仍可识别名单和视图。右半页有标题、字段组及底部保存和取消；遮罩明确当前在填写。图中红色数字属于手册标注。 | 对需要保存多个字段的补证指派使用独立编辑面，标题写全“02 包 · 供应商授权书”，底部留“保存分派”“取消”。名单的只读预览保持可浏览。 [官方画面](https://docs.fit2cloud.com/img/cordys/user_manual/opportunity-management2.png) · [对应操作手册](https://docs.fit2cloud.com/cordys/user_manual/opportunity/) |
| Plane 工作项侧阅 | 图中从列表打开一个工作项，左侧仍能辨识原列表；详情先展示对象编号、标题和同行关键属性，子项与依赖有各自标题及对齐的行。大面积白底加少量分隔线已经足以组织内容。 | 商机名、包号、条款号、数据状态必须可以稳定定位。一级区域用间距和标题划分，同类标包用行。用户需要优先辨认的按钮保留中文动词。Plane 的多枚无字工具图标只适合熟练用户，本项目保留部分低频操作的文字菜单。 [官方画面](https://docs.plane.so/images/work-items/work-item-details/work-item-peek-hero.webp) · [侧阅与全页行为](https://docs.plane.so/work-items/work-item-details) |

两图均按原网址在隔离浏览器渲染查看，原始尺寸分别为 1459×915 和 3072×1992。以上对业务效率的建议属于本项目设计判断。截图链接指向各自发布方。

## 对照机制与工程含义

| 问题与证据类型 | 公开材料显示什么 | 在 Anti-FOMO 中如何实施与检查 |
|---|---|---|
| 视图属于谁，Frappe CRM 官方手册与源码 | 一个视图包含筛选、排序、列；默认个人可见，具名视图可以复制、置顶或公开。商机页面组合 ViewControls、名单、分组与看板。分组行和普通行均使用记录名作为键。 | 本版先交付固定岗位视图，批准个人配置时只存字段标识、排序键与列宽，存储按账户、空间及视图隔离。任何分享均需重新读取当前获准记录。列宽属于个人呈现，与更改团队配置分权。[视图手册](https://docs.frappe.io/crm/view) · [商机页面源码](https://github.com/frappe/crm/blob/ec8135806c466015064e0fae28028ca819826a8c/frontend/src/pages/Deals.vue#L19-L44) · [列表实现](https://github.com/frappe/crm/blob/ec8135806c466015064e0fae28028ca819826a8c/frontend/src/components/ListViews/ListRows.vue#L22-L44) |
| 有多少种视图值得出现，Cordys CRM 中文手册与源码 | 商机内置全部、我的、部门、成交等视图；同一视图可切换阶段看板。跟进记录保存已发生的动作，跟进计划另有状态筛选。桌面商机入口处理客户概览，移动端有搜索、快捷筛选、点记录进入详情。 | “我的本周到期”“待我补证”是同一商机集合的工作视角。详情把已办记录和未来行动分开，临时的筛选不改变商机主数据。移动版保留包号、关键条件和责任，改为单列浏览。阶段看板排在本轮之后，跨包资格对比优先用行列。[商机操作](https://docs.fit2cloud.com/cordys/user_manual/opportunity/) · [跟进记录与计划](https://docs.fit2cloud.com/cordys/user_manual/followup_plan/) · [桌面源码](https://github.com/1Panel-dev/CordysCRM/blob/6a1263cbadb7baf1ce3c358bf9312bd00f73a40e/frontend/packages/web/src/views/opportunity/index.vue#L14-L25) · [移动端源码](https://github.com/1Panel-dev/CordysCRM/blob/6a1263cbadb7baf1ce3c358bf9312bd00f73a40e/frontend/packages/mobile/src/views/opportunity/index.vue#L15-L60) |
| 行选中与屏幕抖动，Twenty 源码与已关闭缺陷 | RecordTableRow 显式隔离记录行的更新；已完成的 #21243 则追踪删除侧栏内子对象后误跳该对象类型的总列表，修复要保留父记录上下文。 | 相邻包名称相同也必须按稳定 ID 区分；删除、失效与撤权各测一次。子对象丢失后清空正文，若父项目仍可读则留在父项目并指明缺失对象。焦点回到原触发点或可读邻近位置。业务对象不得随焦点自动切换。[行实现](https://github.com/twentyhq/twenty/blob/198d824ee401f01c89eacece1b88fb8b836bfc0f/packages/twenty-front/src/modules/object-record/record-table/record-table-row/components/RecordTableRow.tsx#L13-L30) · [缺陷与修复记录](https://github.com/twentyhq/twenty/issues/21243) |
| 阅读一份长材料，Chatwoot 发布记录与 GitLab Pajamas | Chatwoot 将回复编辑器折成窄栏，明确点击回复或内部备注后展开。已保存筛选内的排序在继续加载下一页时延续。Pajamas 说明抽屉可覆盖内容或嵌入后推开内容，并明确打开、关闭和焦点的关系。 | 短引文伴读区域允许用户继续使用两侧内容；全页长文和真正的模态编辑各自管理焦点。授权书练习开头先给原文与三项核查条件，点击填答时只展开一项。列表翻页与实时刷新按相同排序，平局用稳定 ID 打破。[Chatwoot 发行说明](https://www.chatwoot.com/blog/collapsible-reply-box-sorting-for-filtered-views-and-other-inbox-improvements) · [GitLab 抽屉规范](https://design.gitlab.com/components/drawer/) |
| 工单、商机、来源名称重复，Zammad 官方操作说明 | 快速搜索先按对象类型分组，再打开对应导航标签；已有标签可复用。预置队列按负责人和状态分开。 | 雷达结果以“公告、商机、条款、工单”等名词展示类型和归属；同名对象要显示包号或当前权限范围内的来源。先测是否能找对，再考虑全局命令面板。权限不足的对象名、计数和命中片段均不得从搜索结果旁路泄露。[Zammad 查找工单](https://user-docs.zammad.org/en/7.2/basics/find-tickets.html) |
| 这份材料到底适用几个包，OCDS 扩展模式与 OpenProcurement 对象文档 | Open Contracting 的分包扩展明确区分单项商品或服务的 relatedLot 与文档、里程碑可引用多个包的 relatedLots；文档无该字段时，发布规范允许按整个招标理解。OpenProcurement 的 Lot 有自己的标识和状态。 | 在依据详情上同时显示文件版次与“适用范围：本包／多个包／整个项目／待核”。按来源声明或人工已核关系显示；既有历史记录若未传范围又缺发布规范，显示“范围待核”。测试一份两包通用附件和一份只适用 02 包的授权书；01 包结束不能修改另一包的判断。此建议是数据呈现方案，不能从采购标题推定法律上的适用关系。[OCDS 分包字段](https://github.com/open-contracting-extensions/ocds_lots_extension#example) · [OpenProcurement Lot](https://github.com/openprocurement/openprocurement.api/blob/master/docs/source/standard/lot.rst) |
| 谁看过、谁核过，GitLab 产品文档和 GitLab.org 合并记录 | 文件可标为 Viewed；文件内容发生变化或手动清除勾选后，文件重新出现。更改可切换版本查看。合并记录可追踪早期 UI 实施。 | 区分个人已看、指定经办人复核、正式签认。更正公告只令受影响包的相应条款进入待复核，保留原签认对应哪一版。显示“资格证明，第 2 版 → 第 3 版，签章要求有变”要求确有差异数据；缺语义差异时只显示“正文有更新”。[文件已阅机制](https://docs.gitlab.com/user/project/merge_requests/changes/#mark-files-as-viewed) · [实现讨论](https://gitlab.com/gitlab-org/gitlab/-/merge_requests/51513) |
| 联系人可见性，EspoCRM 官方手册 | 记录时间流的提及通知以被提及者有权访问记录流为前提。记录可以关联附件和留言。 | 跨岗交接只显示对方有权打开的引用；指派对象与资料权限分别检查。当经办人有工单权但无原件权时保留可授权的任务状态和申请路径，提示中不能回显撤权原文。[记录时间流](https://docs.espocrm.com/user-guide/stream/#mentions) |
| 屏宽、点击方式和键盘行为，OpenUI5 源码与 W3C 模式 | OpenUI5 FlexibleColumnLayout 在一个实现中以 960／1280 像素决定至多一、二、三列。W3C 交互表格要求实现方向键管理焦点，并区分导航与进入单元控件；数据选择有自己的选中状态。 | 先按产品内容的最小可读宽度来测双栏，不能直接照搬 SAP 的数字。本版默认语义化 table 加链接，复杂单元格编辑有明确需要时再实现完整 grid。光标移动、行预览、选中批量项和提交是不同操作。 [OpenUI5 布局实现](https://github.com/SAP/openui5/blob/master/src/sap.f/src/sap/f/FlexibleColumnLayout.js) · [W3C 交互表格](https://www.w3.org/WAI/ARIA/apg/patterns/grid/) |
| 操作收纳、图标与提交，Primer、Atlassian、GOV.UK | Primer 的 ActionBar 可在空间不足时把尾部动作收进更多菜单，同组内容保持同类型。Atlassian 将标准图标与需要视觉强调的 icon tile 区分。GOV.UK 在正式提交前采用检查答案页，每组可修改，返回时回填已有内容。 | 主操作有文字，独立图标仅用于已有约定的通用操作；选中态同时有形状或位置线索。审批或“推荐参与”最后一屏只列本包、修订、经办人、未决项及实际后果；日常查看原文直接打开。 [Primer 操作栏](https://primer.style/product/components/action-bar/guidelines/) · [Atlassian 图标](https://atlassian.design/components/icon/usage) · [GOV.UK 提交前核对](https://design-system.service.gov.uk/patterns/check-answers/) |

## 社区意见怎样进入验收

| 单个公开样本 | 对设计评审的价值 |
|---|---|
| 中文社区用户在 Cordys CRM #799 报告按模板导入的记录通过校验，能在名单看到，但点击详情、勾选操作报错。 | 加入一条跨层验收。输入合成旧记录，经列表、选行、原文读取直到下一步办理，核对 UI 与服务端回读相同。此 issue 说明该用户遇到的情景，不能据此判断当前版本频率。[中文 issue](https://github.com/1Panel-dev/CordysCRM/issues/799) |
| Frappe 框架 #44462 记录普通用户调整列宽遇到列表配置权限错误，议题已有对应完成关联。 | 将调整显示密度、对临时视图排序与修改团队字段分开鉴权。以销售普通成员验证可调整自己的视图且不会改变空间配置。[缺陷记录](https://github.com/frappe/frappe/issues/44462) |
| Zammad #6459 中维护者明确把“显示标签”与“按标签分组”拆开，并单独提问过多标签、外部人员能否看到标签。 | 默认行只留一个影响办理的主状态。附属标签可折叠，内外部授权单独检查。该议题作为设计讨论使用，不据以声明功能已发版。[议题原文](https://github.com/zammad/zammad/issues/6459) |
| Twenty 的 Reddit 讨论中有使用者强调系统外搜集会议、邮件和工单材料的劳动；Hacker News 的发布讨论中有参与者举例说外部工具拿不到附件，导出表格也不等于交接完整。 | 真人测试追踪“找到原件并让同事可打开”用时和重复录入数。用户评论仅用于提出观察问题，不支持采用率、效率增益或市场排名。[Reddit 讨论](https://www.reddit.com/r/selfhosted/comments/1srmjht/twenty_v20_selfhosted_crm/) · [HN 发布讨论](https://news.ycombinator.com/item?id=36791434) |
| Frappe 官方论坛的公开演示议程把名单、分组、看板、公私视图和任务管理列为不同环节。 | 把队列扫读、选择视图和保存待办拆成独立测试场景。议程能证明活动公开讨论的主题，不能据以推断现场意见。[公开演示议程](https://discuss.frappe.io/t/frappe-crm-demo-and-q-a/135441) |

## 密度与正确办理的裁决建议

1. **同名比多显示一列更危险。** 验收放入一组前 24 个汉字相同、末尾包号不同的商机，并加入一个 60 字名称、长机构名和缺截止时间。桌面首列最多两行，选择后可见全名；包号、待办动作、期限另占固定语义位置。窄屏优先保留标题、包号、主要缺口与一个动作。触摸和键盘都能查看完整信息。
2. **选择行与授权操作分开。** Tab 顺序可直接到“02 包核对授权书原文”，Enter 打开。在语义化表格中保留原生键盘顺序。若改为真正的方向键 grid，再验方向键移动、Enter 进入控件、Esc 返回单元。检查焦点环与“当前选中”同时出现也能辨认。不给只读表格附加不可操作的 ARIA grid 角色。
3. **明确四种空与停。** “当前条件无匹配”提供清除筛选；“尚未登记来源”给获准人员录入入口；读权限已撤回时立即清屏并回到仍可读的父空间；已终止的包保留历史期限、公告与终止原因。已终止和无权共用灰色禁用态会掩盖业务语义。
4. **决定使用哪种阅读容器。** 桌面并排时，原条款与引文各能完整展示对象、版次和正文开头；文本挤到要横向滚动才能读懂句子时，自动改单列或提供全页。窄屏沿“来源 → 条款 → 标包 → 队列”逐层返回。跨对象写操作的主要按钮始终说清动宾关系。
5. **控制第一期的成本。** 完全自定义视图、可拖动的销售漏斗、全局命令面板都可以产生新的培训、权限、迁移及键盘成本。本子版本优先验证固定视图和明确的取证动作。如果实际人员反复重建同组筛选，再投入个人具名视图；多人共享另做产品决策。

## 公开渠道范围与证据边界

检索覆盖官方帮助、实际界面图、设计系统、GitHub 源码与议题、GitLab.org 合并记录、Gitee 国内项目页、Frappe 论坛、Reddit 和 Hacker News。Gitee 中定位到悟空 CRM 官方仓库和问题入口；其公开 README 支持项目识别，本报告对中文交互和缺陷的判断采用上述能读到具体行为的 Cordys 原文。另查 X 与 Discord，X 产品资料入口返回 403；Twenty 的公开 Discord 邀请页没有可读频道讨论。二者没有纳入互动机制或用户反馈证据。搜索索引、账号与地区可见性会改变，公开来源始终是可复查的样本。[悟空 CRM 官方 Gitee 仓库](https://gitee.com/wukongcrm/crm_pro/blob/master/README.md) · [Gitee 议题入口](https://gitee.com/wukongcrm/crm_pro/issues) · [X 产品入口](https://x.com/twentycrm) · [Discord 邀请页](https://discord.com/invite/cx5n4Jzs57)

**产品与设计的交叉反例。** 产品评审指出，新商机可能既无待办，也无已约定期限，名单仍须提供“准备首访”；预览多个包时，自动覆盖上一包的证据会误导销售。设计采纳这两点：无约定如实留空态，主对象仍可打开；包标题用于单项查看，复选框只用于显式选择，对照时分别标明两包及各自版次。在新案假造一个“待补”会污染待办和统计。采购更正的另一类风险是不同义务碰巧改成同一时刻；一份[北京交易平台公开更正](https://ggzyfw.beijing.gov.cn/jyxxgzsx/20260826/5684986.html)分别修改第 2 包投标／开标与纸质保函送达的旧时点，[变更走查页](change-review.html)将其拆成两行。
