# Anti-FOMO

[商业工作台 2.304](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/README.md) · [经典版 2.46.2](./docs/r5/team-quickstart.md) · [English](./README.en.md)

[![Anti-FOMO · 从发现商机到交付验收](./docs/media/workbench-2.304/cover.png)](./docs/media/workbench-2.304/cover.png)

**给销售、售前、交付和服务团队的开源 AI 商业工作台。** 销售找到一条采购公告，售前要确认授权书能不能用，交付要知道客户到底签了什么，服务要在续约前拿出复验记录。Anti-FOMO 把这些判断、依据和负责人留在项目里。

[看 76 秒产品片](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/film.mp4) · [新版实机图册](./docs/media/workbench-2.304/README.md) · [打开成套交付样件](#outputs) · [查看实测](#performance) · [本地试用](#quick-start)

**当前默认分支 `main` 保留经典版。要运行下图界面，请使用工作台分支。**

[商机雷达](#radar)　[客户推进](#sales)　[售前投标](#bids)　[会签与交付](#delivery)　[服务续约](#service)　[新人带教](#coaching)　[技术架构](#architecture)

## 接手一份标书，最容易漏掉哪四条？

新售前在 Word 里看到 76 条技术要求。把 Excel 验收表和 PDF 授权书放进来，才发现还有 **3 条服务验收条件和 1 条授权要求**。工作台保留每条要求来自哪份原件，方便把补件任务交到具体的人手上。

[![2.304 工作台在三份原件间切换，定位第 74 条并保留上下文](./docs/media/workbench-2.304/bid-review.gif)](./docs/media/workbench-2.304/bid-review.gif)

**输入 `#74`，直接找到第 74 条。** 清除筛选后，这条要求仍在眼前。往上看前提，往下看例外，再决定谁来补材料。[三份原件](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/tender.png) · [只看验收表](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/schedule.png) · [精确定位](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/clause.png) · [恢复上下文](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/context.png)

> 以下界面来自运行中的产品，业务数据取自多个独立的合成演示项目。点击截图可看原图。工作台主界面为 2.304，历史画面标注版本。公开公告采集与工程压测另列数据来源。

| 岗位 | 拿到什么 | 交给下一位同事 |
| --- | --- | --- |
| 销售 | 公告原文、采购限制、客户关系 | 带出处的跟进理由、首访议程和确认日期 |
| 售前 | 客户原话、招标原件、变更通知 | 逐条响应、证明缺口、澄清问题和复核结论 |
| 交付 | 已签范围、排除项、验收条件 | 接收或退回理由、整改记录和复验结果 |
| 服务 | 合同标准、历史工单、值班安排 | 本次服务依据、未解决风险和续约建议 |
| 主管与产品 | 退回原因、重复需求、试点结果 | 带教反馈、产品验证任务和下一次检查时间 |

<a id="radar"></a>

## 销售运营 · 哪两条公告值得今天就读？

按行业、地区、同义词和排除词订阅获准访问的公开来源。对采购意向、更正、结果和政策分开处理。政策线索先查适用对象、申报条件和截止时间，采购线索先查采购方、标包与原文。

[![2.193.2 演示片段，跨订阅去重后核对服务器和软件整包要求](./docs/media/frontline/radar.gif)](./docs/media/frontline/radar.gif)

**11 次命中，去重后 8 条，先核读 2 条。** 演示中，一条软件需求同时要求整包供应服务器。销售先确认供货和渠道能力，再决定要不要投入售前。[跨订阅核读](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/radar/README.md) · [新版情报收件箱](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/radar.png) · [商机筛选](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/opportunities.png)

### 在公开采购网上，筛出来的线索质量如何？

[![249 篇历史回放中 21 篇入队，另取 40 篇未见公告，3 篇进入优先清单](./docs/media/product-tour/radar.png)](./docs/media/product-tour/radar.png)

- [历史回放](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r16/2.163.3-radar/README.md)　249 篇去重原文中，双订阅选出 21 篇。18 篇值得进一步核实，2 篇误报，1 篇需查附件。补充词表参考了之前的漏报。
- [冻结规则后另测](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r19/radar/next.md)　中国政府采购网 40 篇新公告，优先清单含 **2 个软件项目和 1 个纯服务器误报**。其余 33 篇判为无关，4 篇待查附件。由一名 AI 评审者标注，样本不足以推算长期命中率或成交率。

<a id="sales"></a>

## 销售 · 见到业务负责人之后，下一步找谁？

**七个项目排在一起，先处理快到期的申报。** 再核对仓配项目的预算联系人。负责人可以从待办回到具体商机，查看还差谁的回复。下图为 2.302.2 的晨会视图。[打开 2.304 待办原图](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/today.png)

[![七笔商机的到期顺序、下一步和跟进进度](./docs/media/workbench-2.302.2/01-priorities.png)](./docs/media/workbench-2.302.2/01-priorities.png)

**业务支持和预算批准需要分别确认。** 展开两条引荐路径，区分直接联系、间接转介和仍有顾虑的角色。销售可以据此安排技术沟通和采购确认，向主管解释预测依据。

[![2.304 客户推进，六个角色的引荐路径、态度和待跟进关系](./docs/media/workbench-2.304/contacts.png)](./docs/media/workbench-2.304/contacts.png)

**新销售带着问题出门。** 从六张行动卡中挑本次要问的议题。比如供应商授权由谁签、哪天能确认。会后记录客户原话、责任人和回访日期，售前据此准备材料。下图为 2.126 的首访议程。

[![新销售在首访前勾选议题并准备拜访材料](./docs/media/commercial-team-r12/sales-visit.png)](./docs/media/commercial-team-r12/sales-visit.png)

[销售如何追问采购方](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r7/2.36.2/acceptance/screens/first-visit-sales.png) · [售前如何核实签发主体](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r7/2.36.2/acceptance/screens/first-visit-sa.png) · [客户推进指南](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/deals/README.md) · [带出处的集成简报样例](./docs/r8/acceptance/brief-example.txt)

### 客户问“断网后还能查吗”，团队怎么答？

经典版把异议、答复、适用范围和资料版本放在一起。这条答复只覆盖**已经同步到本地索引的内容**。一旦支撑资料失效或权限变化，旧答复会被隐藏，需重新取证。

[![经典版竞品异议，离线检索的答复、适用条件、来源版本和待核问题](./docs/r7/2.36.1/acceptance/screens/objection-supported.png)](./docs/r7/2.36.1/acceptance/screens/objection-supported.png)

[查看依据失效后的界面](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r7/2.36.1/acceptance/screens/objection-withdrawn-dark.png) · [竞品异议与多岗位会审](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r7/2.30-2.32-sales.md)

### 首访定在周五，哪位售前能接？

销售按技能、语言、时区和空闲时段寻找售前。冲突时改派或交给值班池，超时未接由候补跟进。临时代岗有有效期，团队能区分长期岗位和项目授权。[排班与代岗说明](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r21/people/README.md)

[![2.251 新加坡双语演练，项目角色、成员与售前预约入口](./docs/r21/global/staffing.png)](./docs/r21/global/staffing.png)

<a id="bids"></a>

## 售前 · 有一份授权书，能覆盖这个标包吗？

**先锁定包号，再核对原件。** 2.302.2 的园区项目里，02 包 5 项要求只核对了 2 项。第 18 页第 1 行要求专项授权。另有案例待复核、质保期要澄清，不能把整包都标为满足。

[![02 包逐条核对，专项授权原文与处理情况并排显示](./docs/media/workbench-2.302.2/04-bid.png)](./docs/media/workbench-2.302.2/04-bid.png)

**把模糊的“缺材料”变成可执行的补件要求。** 授权书没列包号，期限也看不清。新人把问题挂到采购原句，指定补件人和日期，再请另一位同事核验。下方为 2.193.2 演示片段。

[![售前核对授权覆盖范围并向采购人准备书面澄清](./docs/media/frontline/proof.gif)](./docs/media/frontline/proof.gif)

**同题实测**　登记 02 包授权缺页并派工，从 **10 次控件操作降到 5 次**，业务写入从 2 次降到 1 次。两次都读回了责任人、期限和缺口，缺证仍拦截签发。统计不含登录、滚动和输入字数。[派工原图](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r16/2.163.3-presales/candidate/dispatch.png) · [对照测试](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r16/2.163.3-presales/README.md)

### 更正公告到了，响应稿该改哪一句？

在[签发样例](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/reviews/2026-12-11/field/outputs/signed-response.md)中，原公告要求提供权限审计报告，更正公告确认接受电子报告。最终响应写明“交付电子报告”，引用目录同时保留两份依据。评审人可以逐句核查。

[![2.302.2 夜间模式，核对第二次更正的来源、页码与内部意见](./docs/media/workbench-2.302.2/05-review.png)](./docs/media/workbench-2.302.2/05-review.png)

[投标核对](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/bids/README.md)用于团队准备和内部决策。[正式响应簿](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/presales/README.md)独立管理证明、签发和回执，两处附件与审批结果需分别核对。系统不会替团队报名或提交投标。

<a id="delivery"></a>

## 商务与交付 · 36 万元的报价，承诺覆盖多少家门店？

**首批 80 家。** 在第 9 版报价上，财务核对付款条件，法务核对合同边界，交付检查上线与验收约定。后来提出的二期扩面要另行确认。内部会签、交付接手、客户签字和回款凭据各有记录。

[![2.304 第九版报价及财务、法务、交付三方意见与独立凭据](./docs/media/workbench-2.304/review.png)](./docs/media/workbench-2.304/review.png)

付款条件变动交财务重审，工期变动交交付重审，仍然有效的其他意见可以保留。[非标评审规则](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r21/promises/README.md) · [展开完整条款](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.302.2/06-terms.png) · [交付材料清单](./docs/r8/acceptance/screens/delivery-manifest.png) · [从回执回看承诺](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/frontline/review.gif)

**试点做得快，能直接扩面吗？** 在另一个 200 单的演示里，我方每单 12 分钟，对照组 19 分钟。夜班样本占比偏低，负责人决定补测后再修改预测。下图为 2.302.2，数字仅用于演示判断过程。

[![试点结果、对照组和夜班样本不足的复测意见](./docs/media/workbench-2.302.2/03-pilot.png)](./docs/media/workbench-2.302.2/03-pilot.png)

**验收差两项，先把差距讲清楚。** 同一批 50 项从 41 项合格提升到 46 项，距离门槛 48 项还差 2 项。若客户要求再联调一轮，交付先试算所需人日、费用和顺延，再提变更。下方为 2.193.2 演示片段。

[![交付按相同口径对照两轮验收并试算范围变化](./docs/media/frontline/verify.gif)](./docs/media/frontline/verify.gif)

**通过复验后，证据还要交给谁？** 另一笔知识检索项目首测 9/10，漏记了拒绝原因。修复后，售前与服务分别复验，均为 10/10。三轮记录都保留，交付负责人可以在封卷前回查。

[![2.156.2 交付台账，首测缺陷、两次复验及待封卷状态](./docs/media/handoff-film/screens/delivery-pass.png)](./docs/media/handoff-film/screens/delivery-pass.png)

[范围变更试算](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/delivery/change.png) · [接管前核查](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/delivery/README.md)

<a id="outputs"></a>

## 看项目真正交出的文件

下面四份文件来自同一场**港区运维交接演练**，共用第 9 版基线和第 2 版移交包。点缩略图看 PDF，或下载 Word 对照。你可以沿着“漏派工单”检查方案、验证目标和验收记录是否一致。

| 方案 | POC | 验收 | 运维 |
| --- | --- | --- | --- |
| [![解决方案 PDF](./docs/r15/runs/2.139.1-pdf/solution.png)](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/solution.pdf) | [![验证报告 PDF](./docs/r15/runs/2.139.1-pdf/poc.png)](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/poc.pdf) | [![验收报告 PDF](./docs/r15/runs/2.139.1-pdf/acceptance.png)](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/acceptance.pdf) | [![运维手册 PDF](./docs/r15/runs/2.139.1-pdf/operations.png)](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/operations.pdf) |
| [PDF](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/solution.pdf) · [Word](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/reviews/2026-12-11/field/outputs/solution.docx) | [PDF](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/poc.pdf) · [Word](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/reviews/2026-12-11/field/outputs/poc.docx) | [PDF](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/acceptance.pdf) · [Word](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/reviews/2026-12-11/field/outputs/acceptance.docx) | [PDF](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/operations.pdf) · [Word](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/reviews/2026-12-11/field/outputs/operations.docx) |

方案把异常单无人负责列为优先问题。POC 目标为零漏派，结果仍标为“未实测”。验收报告保留缺失的测试记录与客户签认，运维手册写明回退到纸质值班表。接手人据此知道**还要补哪一步才能交付**。

[核对四份文件摘要](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/runs/2.139.1-pdf/match.json) · [另一示例的逐条技术应答 PDF](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r16/2.163.3-presales/artifacts/bid_technical.pdf) · [Word](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r16/2.163.3-presales/artifacts/bid_technical.docx)

<a id="service"></a>

## 服务与续约 · 工单关了，销售能引用这次结果吗？

服务人员打开工单，直接回看签发时的验收条件。示例合同要求 50 路并发下检索 P95 不超过 300 毫秒。值班同事要确认测量条件一致、复测证据齐全，交班时还要说清谁负责回访。

[![2.304 服务工单中的合同标准、处理时限、复开与业务依据](./docs/media/workbench-2.304/service.png)](./docs/media/workbench-2.304/service.png)

**沿时间线追溯一次续约交接。** 负责人核对复测口径，销售确认接收。若工单复开，原依据失效，需要再做核查。下图为 2.302.2，工单中的延迟数值仅属于虚构的客户系统。

[![复测记录、负责人复核和销售接收续约依据的时间线](./docs/media/workbench-2.302.2/08-renewal.png)](./docs/media/workbench-2.302.2/08-renewal.png)

[验收与复开规则](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/service/README.md) · [交班和客户健康度动图](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/frontline/service.gif)

<a id="coaching"></a>

## 带新人 · 第一稿漏了什么，第二稿改对了吗？

**先让新人独立判断。** 引用当前项目的客户原话，写明下一步、负责人和时间。主管可以退回并说明缺失项，练习不会触发报价、投标或开单。

[![2.304 岗位带教页，左侧引用项目材料，右侧提交判断和依据](./docs/media/workbench-2.304/discovery.png)](./docs/media/workbench-2.304/discovery.png)

**把“再联系客户”改成明确的分工。** 第一稿只约运维。主管指出还需要信息中心共同签字。第二稿由销售确认双方签字人，售前核实日志使用范围。到期后再回看建议有没有采用。下图为 2.302.2。

[![同一商机的两次提交、退回意见和修订后的双签计划](./docs/media/workbench-2.302.2/10-rewrite.png)](./docs/media/workbench-2.302.2/10-rewrite.png)

**让经验在下一单出现。** 2.156.2 演练里，新人碰到 02 包授权主体不明。系统从本地命中已审核的做法，提醒先向采购方书面澄清。过去的经验用来提示问法，本次判断仍要引用本项目原文。

[![本地经验卡、适用条件、采购原句和外部服务使用情况](./docs/media/handoff-film/screens/mem-proof.png)](./docs/media/handoff-film/screens/mem-proof.png)

[主管如何复核与回访](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/coaching/README.md) · [新人如何准备授权澄清](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/handoff-film/screens/coaching-filled.png) · [跨项目评审](./docs/r8/acceptance/screens/project-portfolio-dark-1280.png)

### 从项目复盘到产品验证

多个项目提出相似需求时，产品经理可以回到对应商机和原始反馈，判断哪些需要补访、哪些值得立项验证。经典版的复盘页可以登记排期、待验证或暂缓的决定，写明理由和复核日期。

[![经典版产品与商机复盘，追踪需求涉及的客户、相关项目和验证安排](./docs/r8/acceptance/screens/product-demand-dark-1280.png)](./docs/r8/acceptance/screens/product-demand-dark-1280.png)

### 岗位建议怎样变成待办？

在经典版里，先让本地工具读取商机版本，再从有权查看的材料里定位相关条款。经办人能核对工具和原段、取消建议，或在确定期限后采纳。采纳时，工作台同步给本人登记一条跟进事项。[取证与采纳规则](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r8/materials.md)

[![经典版岗位建议的工具步骤、依据、采纳结果和跟进任务](./docs/r8/acceptance/screens/advice-adopted.png)](./docs/r8/acceptance/screens/advice-adopted.png)

<a id="performance"></a>

## 性能与可靠性 · 哪些数据可以复核？

**签发件下载。** 2.166.1 在本地 PostgreSQL 16.15 上，用 4 个账号并发下载约 64 KB 的已签发 ZIP。三轮各 20 次请求，P95 从 **642–1,278 毫秒降至 89–93 毫秒**。文件生成、签发和公网传输另计。

[![三轮已签发 ZIP 下载 P95 前后对比与串行查询计数](./docs/media/product-tour/download.png)](./docs/media/product-tour/download.png)

单次请求内复用相同项目和修订的读取结果，发送前仍复查权限和文件依据。独立串行诊断中，单次下载的 SELECT 从 282 条降至 40 条，减少 85.8%。比例仅指查询次数。[原始数据、SQLite 对照与测试环境](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/capacity/README.md)

**跨岗协作。** [七岗同题演练](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r22/release/trial.json)在一笔合成商机上核对了 17 个环节，包括阻止本人自审，以及工单复开后原接收结论失效。

**2.304 界面回归。** 8 个岗位各 2 道题，在桌面和窄屏模拟环境各跑两轮，64/64 次达到脚本预期。另查 102 个页面状态，macOS Safari 的 9 个场景均未发现整页横向溢出。前端 690 项、后端含数据库补测 1,848 项通过。真人学习时间和实体触屏仍需单独验证。[验收记录与限制](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r32/README.md)

[![2.304 英文深色界面，原始业务记录保留录入语言](./docs/media/workbench-2.304/english.png)](./docs/media/workbench-2.304/english.png)

[390 像素窄屏](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/phone.png) · [角色权限变更](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.304/member.png) · [英语工作流与地区设置](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r21/global/README.md)

**早期采集原始记录。** 2.126 在同一公开采购栏目两轮续扫，工作台和独立采集进程接续处理，共新增 4 份公告、1 条待评估线索。下图保留当时的工程回归数字。[完整回执](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/commercial-team-r12/evidence.md)

[![2.126 两轮公开采购栏目续扫与历史工程回归报告](./docs/media/commercial-team-r12/evidence.png)](./docs/media/commercial-team-r12/evidence.png)

<a id="architecture"></a>

## AI 如何参与，团队保留哪些决定？

| 环节 | 工作台做什么 | 团队把关 |
| --- | --- | --- |
| 情报采集 | 后台任务按订阅读取获准来源，保留命中原句与更正依据 | 核实采购主体、政策适用性、渠道与投标资格 |
| 项目研究 | LangGraph 编排多步研究，结合可读材料整理首访问题、竞品异议和缺口 | 核实原文和引用范围，决定对客口径 |
| 组织经验 | 默认使用本地岗位经验库，按项目权限展示经过审核的做法 | 复盘实际结果，更新适用条件和失效依据 |
| 商业承诺 | Next.js 展示项目状态，FastAPI 校验成员、岗位和材料权限，SQL 保存版本与回执 | 分开复核签发、客户签字、交付接收与服务结论 |

可选接入 [MemOS](https://github.com/MemTensor/MemOS) 增强组织记忆，或用 Memmy 提供个人上下文。感谢相关开源社区。本地岗位经验库可独立运行。72 道合成题中，普通混合检索在相同过滤条件下比本地方案多在 10 道方法题上把正确经验排在首位，也在 5 道应当留空的题上给出了候选。[检索对照](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/memory/README.md) · [断网与回退](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r15/outage/README.md)

## 产品片与历代实机图册

[![点击观看《从第一条线索到最后一次验收》](./docs/media/frontline/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/film.mp4)

[76 秒主片](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/film.mp4) · [24 秒横版](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/teaser.mp4) · [24 秒竖版](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/vertical.mp4) · [中文字幕](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/frontline/zh-CN.vtt) · [English VTT](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/frontline/en.vtt) · [逐段原图](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/frontline/README.md)

产品片取自 2.193.2 的合成项目，含两段 Seedance 剧情和实机界面演示。短片可下载。另有 [2.302.2 的 12 张原图](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/workbench-2.302.2/README.md)、[2.156.2 交接讲解](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/handoff-film/README.md)和 [2.126 岗位图册](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/commercial-team-r12/gallery.md)。

**经典版 2.46.2** 保留线索筛选、首访行动卡、竞品异议、标包更正影响和交付签收。[标包变更示例](./docs/r8/acceptance/screens/lot-impact.png) · [经典流程指南](./docs/r7/README.md)

[![经典版实机导览，销售筛选、初访、投标核对和交付材料签收](./docs/media/commercial-team-workflow.gif)](./docs/media/commercial-team-workflow.gif)

<a id="quick-start"></a>

## 快速开始

**工作台 2.304** 使用 `commercial-workbench`。准备 Node.js 22、npm 和 Python 3.11。以下命令在新目录安装依赖。

```sh
git clone --single-branch --branch commercial-workbench https://github.com/ChrisChen667788/antifomo.git antifomo
cd antifomo
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

1. 按[团队启动指南](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r5/team-quickstart.md)建立独立数据库、创建空间和分岗账号，启动后端。
2. 在另一终端的仓库根目录运行 `NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES='*' NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev`，打开 [本机工作台](http://127.0.0.1:3010/commercial)。星号只用于独立试用，已有团队可按空间 ID 启用。
3. 新空间初始为空。用一份获准的测试材料登记来源、认领商机、安排首访，再用另一岗位账号复核。模型和外部服务按需[单独配置](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/backend/README.md)。

**经典版 2.46.2** 位于 `main`，保留首访行动卡、采购更正与交付签收。[经典版启动指南](./docs/r5/team-quickstart.md)。两条产品线请使用独立目录和数据库。

## 工程与可信边界

Next.js 提供桌面和移动界面，FastAPI 校验团队身份与材料权限，LangGraph 编排多步任务，SQL 保存项目状态与修订。可本地部署，外接模型前请确认资料授权。图中均为合成记录，演示时长不代表真实工时。

[界面验收](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r32/README.md) · [受控性能测试](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/r17/capacity/README.md) · [后续重点](./docs/public-roadmap.md) · [参与贡献](./CONTRIBUTING.zh-CN.md) · [报告安全问题](./SECURITY.md) · [MIT](./LICENSE)
