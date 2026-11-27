# 哪些界面值得借鉴，哪些要自己解决

核查日期为 2026 年 11 月 27 日。问题限定为中国企业 AI 与数字化项目的发现、资格核查、首访、交接和履约。选择材料的条件是能看到原页面、找到具体操作或数据语义、能据此设计一条可复验的任务。厂商自述支持识别交互方式；用户帖记录有人遇到过的问题；两者均不能给出赢单率、市场偏好或真实团队节时。[商业软件与招采原件](commercial-research.md) · [开源实现与社区讨论](open-research.md)

## 用六张自己的实机图校准问题

| 2.36.1 的实机原图 | 当时的人要做什么 | 画面里实际发生了什么 | 2.36.2 要改善的结果 |
|---|---|---|---|
| [今日工作，1440×900](../2.36.1/acceptance/screens/today.png) | 比较哪个商机最需要补材料 | “待补证 30”首屏只露出 3 条完整商机和第 4 条的一部分。连续行分隔约 168 像素。行内弱色区间、证据百分比、重复的待确认文案和右栏选中摘要共同占用阅读面积。 | 同宽高用真实中文长标题测试至少 6 条完整记录。眼睛沿同一列比较客户、具体变化、包号、经办与日期，逐条分析留到进档案后。 |
| [商机档案，1440×900](../2.36.1/acceptance/screens/opportunity-1440-light.png) | 辨认还能办的包，找到缺件 | 先读顶部黄色 02 包提示，再在表里经过已终止 01 包，又在侧栏看到“下一步跟进”。表内经办人是售前，侧栏跟进人为销售，两人做不同的事，关系得靠读者拼。 | 02 包第一行写缺哪件原件、谁核资格、去哪核。销售联系事项独立写联系人和跟进期限；01 包保留终止原因与来源。 |
| [售前新人首次拜访](../2.36.1/acceptance/screens/presales-first-visit.png) | 从公告缺件出发，准备能问出口的问题 | 项目页、分区、工具、场景和角色占据前段，第一个可填写的问题约在纵向 750 像素处。核对签发主体、范围、签章的业务内容有价值。 | 带着商机、包号和条款进入一页工作单。第一屏可编辑待问事项，查看出处；销售和售前据同一段拟不同问题。训练复盘收在后续入口。 |
| [手机档案，390×844](../2.36.1/acceptance/screens/opportunity-390-light.png) | 外出时复核当前包并约下一次沟通 | 多级导航和“全部工具”占据首部，“我的待办”无事项仍在下一步前面。 | 先见当前包、真实缺件、经办和可办动作。原文单独阅读，返回定位到刚才那条依据。 |
| [服务，1280 夜间](../2.36.1/acceptance/screens/service-team-dark-1280.png) | 判断该等客户、安排回访，还是升级超时 | “等待客户”、醒目的“剩余 360 分钟”、另一处“暂停”同时出现；缺合同时也用了警示色。 | 计时区标明“已暂停／暂停时余 6 小时”，回访在单独的日期栏。缺日历或合同显示具体缺项和核查人。 |
| [岗位成效及筛选](../2.36.1/acceptance/screens/filtered-role-outcomes.png) | 主管判断试点有没有加重岗位负担 | 筛选、刷新、导出占据较大面积，“节时 -3”需要二次翻译；读者还需找哪些记录参加了比较。 | 汇总写“多用 3 分钟”，同处显示入组配对数、范围、剔除原因；钻取保持筛选。CSV 保留带符号原值与单位。 |

这些图属于已实现版本的隔离数据。行高、可见条数和表单位置只描述所列截图。待验证的关联是这些设计是否导致用户漏判或操作变慢。

## 观察到的设计细节

| 一手材料与看过的介质 | 值得移植的选择 | 在 Anti-FOMO 上的取舍 |
|---|---|---|
| Microsoft Dynamics 365 Sales，官方聚焦视图说明与线索实机图 | 左列压成对象与活动线索，可在相邻区域办理选中对象；标识和对象名称聚在一起。[官方说明](https://learn.microsoft.com/en-us/dynamics365/sales/focused-view) · [官方界面原图](https://learn.microsoft.com/en-us/dynamics365/sales/media/focused-view-lead-entity.png) | 认领清单时先释放表格宽度；点具体核查才展开伴读。空评分和资料不足的摘要隐藏，缺失事实写在相关单元格。 |
| Linear Triage，官方文档和夜间截图 | 对象标题占主行，来源与时间降一个层级；留白与细分隔已足以区分相邻项，少量颜色标识状态。[官方 Triage](https://linear.app/docs/triage) | 夜间重画边线和文字层级。中文长项目保留可区分的区域、批次、标包，即使资料来源相同也能一眼辨认。 |
| Attio，官方视图文档及 recruiting 列表原图 | 从一致列头向下扫描字段，筛选与列配置在表上方，不在每行重复。查看的示例是招聘清单。[视图说明](https://attio.com/help/reference/managing-your-data/views/create-and-manage-table-views) · [官方截图](https://a.storyblok.com/f/234930/2458x1464/5353aa7243/recruiting-list.png) | 保留列对齐、明确选区。只给需要介入的异常用色；客户、人员和所有分类同时染色会冲淡缺件提示。 |
| Stotles，官方公开招采 notice feed 和资格办理 | 机会列表可分派、判断相关性、保存筛选，并区分仅个人隐藏和团队可见性。[招采机会办理](https://help.stotles.com/identify-and-qualify-open-tender-opportunities) · [筛选与视图](https://help.stotles.com/filtering-and-saving-views-in-your-notice-feed) | 工作台要说明“谁的、哪个期间、什么条件”。个人只看在办不得改变同事的队列，也不能把采购方终止和个人隐藏混成一种关闭。 |
| Intercom Inbox；Gainsight CTA；Jira Service Management，各自的官方帮助 | 同一收件流程可切表格工作；CTA 上用执行人、任务、稍后提醒安排工作；SLA 支持到期时刻和剩余时间的读法。[Intercom](https://www.intercom.com/help/en/articles/6258745-the-inbox-explained) · [Gainsight](https://support.gainsight.com/docs/call-to-action-cta-detail-view) · [Jira](https://support.atlassian.com/jira-service-management-cloud/docs/set-up-sla-format-display/) | 销售和服务都能用队列，但字段和时钟不同。服务用合同日历，销售回访是人的约定；稍后提醒不会延长合同。 |
| 欧盟 eForms 更正公告结构，北京市疾控中心项目正式更正公告 | eForms 关联先前公告并记录此次变更；北京这次公告同一包中至少有投标截止、纸质保函递交、技术及格式等不同义务。[eForms 说明](https://docs.ted.europa.eu/eforms/latest/schema/change-notice.html) · [北京公告](https://ggzyfw.beijing.gov.cn/jyxxgzsx/20260826/5684986.html) | 变更应当定位到具体义务、版本、受影响材料与包号。北京案例用于验任务，欧洲规范作为数据结构参考。 |
| GOV.UK Task list、USWDS Table、SAP UI5 Dynamic Side Content、Ant Design 数据格式 | 有依赖的步骤应表达前置条件；密集表的数据类型和移动显示要单独设计；伴读随可用宽度变化；符号、缺失和单位需要统一。[GOV.UK](https://design-system.service.gov.uk/components/task-list/) · [USWDS](https://designsystem.digital.gov/components/table/) · [SAP UI5](https://ui5.sap.com/1.38.68/docs/api/symbols/sap.ui.layout.DynamicSideContent.html) · [Ant Design](https://ant.design/docs/spec/data-format/) | 两行中文以可读为准。超期、未提供、未授权、正在读取有独立文案和行为。原文复验按权限和依赖办理；可并行的取件不强制串行。 |
| W3C WCAG 2.2 Understanding | 指针目标大小有准则和例外；键盘焦点不能被作者内容完全遮住。[2.5.8](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html) · [2.4.11](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html) | 自定手机主要按钮热区 44 CSS px。另测放大、固定导航、焦点复位、屏幕阅读器名称与宽表；表格不拦截全局方向键。 |
| AtomGit/GitCode 的标书预检项目；Hugging Face 的 bidCorpus 数据卡 | 前者公开说明规则检查与人工复核；后者列出实体、关键词和对象相似度等数据配置。[标书预检](https://gitcode.com/qzp001/bid-precheck) · [数据卡](https://huggingface.co/datasets/tcepi/bidCorpus/blob/main/README.md?code=true) | 前者是小规模实现，后者是离线样本线索。两者可启发区分检查项和人工签认；如采用数据须另核许可、抽样与领域适配。没有用它们评价视觉质量。 |

本次还查了应用市场、厂商支持站、开放代码托管与社区。一部分 ModelScope 工具详情只返回客户端壳，未从该页提取设计结论。[ModelScope 检索样本](https://modelscope.cn/skills/@datadrivenconstruction/bid-analysis-comparator) 商业附录记录了 403、412 和历史手册的适用范围；开源附录记录可读的讨论及未取得正文的渠道。检索以能改变界面决策的具体任务为界，未将不同域名的镜像重复算作独立产品。以上为公开渠道抽样，私有租户配置、封闭社群和全网产品总数均无可核实的分母。
