# 商业工作台 2.37–2.46 交接与验收

后续十个业务版本见 [2.47–2.56 商业工作台](../r9/README.md)。

本批开发围绕同一笔商机推进。销售可以从一段获准资料发现线索、建档并准备拜访。售前可以查明哪一包受更正影响，与销售交叉复核简报。交付和服务在同一项目接续材料、回访和续约工作。空间负责人可以从一条重复需求查回具体客户、商机及缺口，也可以对比两次复盘之间哪些跟进真正发生了变化。

**使用入口**为登录后的 `/commercial`。进入有权限的团队空间后，从「情报雷达」「商机档案」「空间管理」办理。2.37–2.46 是业务版本，2.36.1 是稳定界面，2.36.2 是可按空间启用的候选界面。本批沿用原有账户、来源权限、修订记录和蓝白／随系统夜间主题。[启动团队空间](../r5/team-quickstart.md) · [迭代任务与验收约定](iteration-plan.md)

2.46.2 之后的[界面补丁 2.46.3](2.46.3/README.md)补充品牌标记、分区图标和工作队列空态配图，排在下一个业务版本之前。

## 各版本可以完成的工作

| 业务版本 | 第一个小版本 | 第二个小版本 | 操作与实机 |
|---|---|---|---|
| 2.37 商机检索 | 组合公告类别、采购主体、地域词和行业词查获准信号。 | 保存个人检索条件，按当前权限重新运行。 | [雷达检索](acceptance/screens/radar-search.png) |
| 2.38 招采更正 | 按采购项目与标包列出受影响的义务，核对旧值、新值及原段。 | 对单项义务登记已调整、待核或无影响，保留经办与修订。 | [标包处置](acceptance/screens/lot-impact.png) |
| 2.39 项目简报 | 逐条写判断，选择原文修订，另列待核问题。 | 由另一位成员复核，下载带来源网址、修订、引文和遗留问题的简报。 | [已复核简报](acceptance/screens/reviewed-research.png) |
| 2.40 拜访准备 | 从本项目六张行动卡选择议题，查看来源报告。 | 回填客户答复，将待核问题转为有负责人、期限的项目待办。 | [拜访议程](acceptance/screens/visit-agenda.png) |
| 2.41 交付交接 | 售前引用已冻结的范围条目，提交相关材料及未决条件。 | 交付可退回或签收，售前补正再送审，保留每一轮办理意见。 | [材料签收](acceptance/screens/delivery-manifest.png) |
| 2.42 续约协作 | 以单张服务工单核对合同、回访日期与实际反馈，列出缺项。 | 被指派的销售和服务分别登记各自进展，双方结果可读回。 | [续约准备](acceptance/screens/renewal-readiness.png) |
| 2.43 资料取证 | 预览 EML 邮件正文、WebVTT 字幕及每段出处。 | 经办人勾选获准段落，按来源范围入库，重试可读回相同修订。 | [按段取证](acceptance/screens/material-selected-original.png) |
| 2.44 岗位建议 | 按本岗和商机在一至两个本地工具步骤内查询条款，显示依据与步骤。 | 本人取消或采纳并写明理由，采纳后生成一条有期限的跟进事项。 | [采纳回执](acceptance/screens/advice-adopted.png) |
| 2.45 需求取舍 | 分别统计不同客户、涉及商机和缺口次数，下钻查看依据。 | 负责人登记排期、待验证或暂缓，写明理由及复核日，依据变化后重核。 | [产品需求](acceptance/screens/product-demands.png) |
| 2.46 商机复盘 | 按北京时间查看逾期、已有计划、日期待定和已结案商机。 | 存一次基线，对比同批可见商机的阶段、期限和跟进状态，单列新增可见。 | [组合差异](acceptance/screens/pipeline-comparison.png) |

## 一份邮件怎样变成项目简报

隔离演练使用一封两段邮件，销售只核准第一段。售前在雷达以独特用语检回该信号，销售用同一信号建立商机、引用原段写简报，再由售前复核。浏览器下载的正文保留了原始网址和被选段落。回执逐一比对入库、检索、建商机三个信号 ID，以及入库和简报所用的修订 ID。未选段落的检索命中为零，简报页面和下载正文中均未出现其专属文字。[下载的简报样本（合成项目）](acceptance/brief-example.txt) · [从来源到简报实机](acceptance/screens/source-to-brief.png) · [完整回执中的 cross_domain](acceptance/workbench.json)

## 接手开发与复验

- 雷达、标包义务与简报的接口、引文校验及代码入口见[情报与投标说明](radar.md)与[六项专项回执](acceptance/radar.json)。
- 六张卡的来源、拜访待办、冻结清单和分岗签认见[拜访、交付与续约说明](revenue.md)。
- 支持的邮件、字幕格式，选段授权，工具预算和采纳条件见[资料取证与建议说明](materials.md)。
- 客户去重口径、业务日定义、快照可比范围和历史内容授权见[需求与组合说明](portfolio.md)与[四项专项回执](acceptance/portfolio.json)。

使用项目既有 Node 22、Python 3.11 环境和本机 Chrome。以下命令从仓库根目录执行，生成新的独立回执。浏览器创建临时数据库和账号，自动登录本地服务。「全流程」按 2.37.1 到 2.46.2 顺序执行，再跑上述跨版本用例。如只复查一组，可设置 `R8_DOMAIN=radar`、`revenue`、`materials`、`portfolio`、`cross` 或 `layout`。设置 `R8_BROWSER_SCREENSHOTS` 指向一个目录可保存实机画面。`R8_SAMPLE_BRIEF` 指定文件路径后，回放也会保留浏览器实际下载的简报。默认回放启用候选布局；设置 `R8_BROWSER_LAYOUT=stable` 可复验默认稳定工作台的表单登录、逐级导航、全部写入及跨岗复核。

```sh
R7_BROWSER_BUILD=production node scripts/r5_delivery_browser.mjs /tmp/anti-fomo-r8.json --r8
R8_DOMAIN=layout R7_BROWSER_BUILD=production node scripts/r5_delivery_browser.mjs /tmp/anti-fomo-r8-layout.json --r8
backend/.venv311/bin/python scripts/r6_release_check.py --pg-bin "$PG_BINDIR" --receipt /tmp/anti-fomo-commercial-regression.json
```

第三条命令的 `PG_BINDIR` 指向本机 PostgreSQL 可执行文件目录，需包含 `initdb` 与 `pg_ctl`。[候选布局的二十个小版本与跨版回执](acceptance/workbench.json) · [默认稳定布局的同套回放与入口检查](acceptance/stable-r8.json) · [商业回归回执](acceptance/commercial-regression.json) · [旧版稳定入口](acceptance/stable-r7.json) · [候选布局兼容回放](acceptance/previous-workbench.json)

**2026 年 11 月 27 日本地回归结果。** 商业回归通过后端 954 项、前端 194 项。两个 Node 测试组共 9 项通过。ESLint、Next 生产构建和临时 PostgreSQL 16.15 验证通过。默认稳定布局与候选布局分别按顺序完成全部 20 个业务切片和同源跨版用例，均记录到 0 个页面异常。19 张实机画面包含 11 张业务流程截图和 8 张手机／深色布局截图。

## 回归中特别核对的业务风险

| 办理条件发生变化 | 系统应留下的结果 |
|---|---|
| 同一邮件正文以不同获准出处或授权依据归档 | 每个回执指向对应出处与依据的修订。重放第一份申请仍返回第一份回执。 |
| 岗位建议已采纳，公告后来发布了新修订 | 本人仍有权读旧修订时，可查询签认时的引文、理由、事项和日期。若原文权限收回，相应内容退出可见范围。 |
| 管理员将来源范围从整个站点收窄到某个栏目 | 正文、衍生商机、产品缺口及历史基线归档按当前获准栏目过滤，同来源其他获准项目仍可见。 |
| 经办人切到原文、再返回继续填写 | 先重核身份、商机与依据，再恢复匹配的未提交内容。换人、撤权或相关修订变更时清理对应草稿。 |
| 负责人在北京时间午夜附近查看逾期项目 | 单次计算共用一个业务日，列表、截止日期和汇总结果采用一致的日期口径。 |

## 手机与夜间实机

在 390×844 手机浅色和 1280×800 桌面深色各检查了需求取舍、商机组合、信号检索、交付签收四页。八个页面状态的文档宽度均等于视口，主操作均能获得焦点并通过点击命中检查。手机需求卡逐项显示「客户」「商机」「缺口记录」，便于区分影响面和报告次数。[八项布局回执](acceptance/layout.json) · [手机需求卡](acceptance/screens/product-demand-light-390.png) · [夜间商机组合](acceptance/screens/project-portfolio-dark-1280.png) · [手机交付签收](acceptance/screens/delivery-materials-light-390.png)

## 适用范围

地域和行业筛选按原文关键词匹配。资料导入支持含可读纯文本的 EML 和 WebVTT，每份上限 128 KiB。本地岗位建议以固定工具读取商机和获准条款，外部推理费用为零。组合复盘统计当前可见商机，不能据此推算整个团队的赢单率。现有浏览器回放、截图与回归均来自隔离工程环境和合成岗位账号。真实新人独立办理、业务收益及生产签收仍需现场记录。连续 24 小时验收按负责人要求延期，微信公众号与桌面鼠标回放跳过。源码与演示素材可从 [GitHub](https://github.com/ChrisChen667788/antifomo) 或 [ModelScope](https://modelscope.cn/models/haozi667788/antifomo) 获取。
