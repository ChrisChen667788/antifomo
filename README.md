# Anti-FOMO

**开源 AI 商业工作台**　·　`3.0.0-rc.12`　·　[English](./README.en.md)　·　[本版核验](./docs/releases/3.0.0-rc.12.md)

销售找到一条招标公告，售前要判断能不能投，交付要知道承诺了什么。Anti-FOMO 把**标书原文、项目分工和验收记录**放在同一份商机档案里，换人接手也能查到依据。

<!-- logic24:start -->

[**看 39 秒实机演示**](./docs/media/logic-24/review.mp4)　·　[46 张界面原图](./docs/media/logic-24/gallery.md)　·　[试用独立工作台](./docs/structured-wave/README.md#复现)　·　[查看评测](./docs/logic-wave/README.md)

**客户签收了 80 台，能报全部验收吗？** 交付查到两份验收记录，分别通过 75 台和 3 台。把数字填进复算表，差额是 2 台。下一步，找客户核对这两台的验收记录。

[![展开凭证复算，核对 75 台和 3 台，发现还差 2 台。点击查看完整短片。](./docs/media/logic-24/acceptance.gif)](./docs/media/logic-24/review.mp4)

**本次新增的业务核对能力**在独立工作台 `/console`（`24.49.0-alpha.5`）试用。日常工作台 `/commercial` 保持 `3.0.0-rc.12`。演示使用合成项目和真实浏览器操作帧，停留时间经过剪辑。

| 团队现场问题 | 打开工作台能看到什么 |
| --- | --- |
| 销售追款，第二笔能计入吗？ | [金额未确认，先补流水](./docs/media/logic-24/bank.png)，避免把未知金额当成零。 |
| 原厂开账号、额外培训、返工复验，分别找谁？ | [按原话核对三个岗位](./docs/media/logic-24/owners.png)，再[筛出剩下的一项](./docs/media/logic-24/remaining.png)。 |
| 总预算没超，两期都符合约定吗？ | [查看两期互抵的差额](./docs/media/logic-24/chromium-ledger.png)，分别复查少花和多花的部分。 |

### 日常工作台 · 从商机到验收

<!-- logic24:end -->

[本地运行](#quick-start)　·　[浏览 18 张实机原图](./docs/media/rc11/gallery.md)　·　[看 76 秒产品片](#film)　·　[下载交付样件](#outputs)　·　[查看实测](#performance)

[![在真实工作台检索 02 包、查看培训签字原句、导出原文定位](./docs/media/rc11/source-zh.gif)](./docs/media/rc11/evidence.png)

**“培训已经做完，能验收了吗？”** 新售前在 02 包检索 `training`，只命中一条。第 1 卷第 1 页明确要求保留签字记录。把原文位置导出给交付同事，下一步就很具体了——提前确认谁签字、签在哪张表上。

这段操作来自当前候选版的合成标书。[看完整页面](./docs/media/rc11/evidence.png) · [查阅原文核对方法](./docs/next-wave/native-evidence.md)

> **可独立部署。** 默认使用本地岗位经验库。无需安装 Ollama 或 MemOS 即可开展项目核对。AI 可以整理问题和查找依据，报价承诺、签发、客户验收由人确认。

[销售找项目](#ted)　·　[客户推进](#sales)　·　[售前投标](#bids)　·　[交付复验](#delivery)　·　[服务续约](#service)　·　[新人带教](#coaching)　·　[伙伴协作](#partner)　·　[技术架构](#architecture)

## 换人接手时，下一位同事能拿到什么？

| 岗位 | 拿到什么 | 交给下一位同事 |
| --- | --- | --- |
| 销售 | 公告原文、采购限制、客户关系 | 带出处的跟进理由、首访议程和确认日期 |
| 售前 | 客户原话、招标原件、变更通知 | 逐条响应、证明缺口、澄清问题和复核结论 |
| 交付 | 已签范围、排除项、验收条件 | 接收或退回理由、整改记录和复验结果 |
| 服务 | 合同标准、历史工单、值班安排 | 本次服务依据、未解决风险和续约建议 |
| 主管与产品 | 退回原因、重复需求、试点结果 | 带教反馈、产品验证任务和下一次检查时间 |

**第一次试用**　登录 `/commercial`，从「商机档案 → 查找工具」进入项目核对。已有项目可以直接找“回访与代岗”“原文核对”或“启动与复验”。新空间需要先添加获准使用的样本。

<details>
<summary>展开四张工作流原图　决策链、标书、权限与商业承诺</summary>

<table>
<tr>
<td width="50%" valign="top"><a href="./docs/media/field-notes/chromium-decisions.png"><img src="./docs/media/field-notes/chromium-decisions.png" width="100%" alt="销售发现批准链缺口"></a><br><b>销售发现批准链缺口</b><br>区分使用方、支持方与最终批准人，再安排下一次拜访。</td>
<td width="50%" valign="top"><a href="./docs/media/field-notes/chromium-reader.png"><img src="./docs/media/field-notes/chromium-reader.png" width="100%" alt="售前复核标书原句"></a><br><b>售前复核标书原句</b><br>从一条标包要求返回原文，核对同一依据影响的其他条目。</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="./docs/media/field-notes/chromium-lot-access.png"><img src="./docs/media/field-notes/chromium-lot-access.png" width="100%" alt="经理限定标包范围"></a><br><b>经理限定标包范围</b><br>分别指定经办人、可看标包和失效时间，给跨岗协作留出边界。</td>
<td width="50%" valign="top"><a href="./docs/media/field-notes/chromium-terms.png"><img src="./docs/media/field-notes/chromium-terms.png" width="100%" alt="交付复查商业承诺"></a><br><b>交付复查商业承诺</b><br>将报价和已提交条款逐句对照，定位需法务、财务或交付复核的承诺。</td>
</tr>
</table>

</details>

[查看桌面原图和深色窄屏对照](./docs/media/field-notes/README.md)

<a id="ted"></a>

## 海外雷达实查　法国这笔采购，值得派售前吗？

从法国 IT 服务公告里初筛。用 `FRA`、`72000000` 和 2026-12-21 至 24 日查询，欧盟 TED 返回 **47 条匹配**。这次只取前 3 条，其中一条是网站改版，一条是安全协作环境，还有一条混合了多类软件和服务。

[![法国公开采购查询结果和分类，三条公告均有 TED 原文链接](./docs/media/field-notes/chromium-ted.png)](./docs/media/field-notes/chromium-ted.png)

**如果团队主营企业协作软件，优先核读 [885249-2026](https://ted.europa.eu/en/notice/-/detail/885249-2026)。** 按公告号另查 TED 原始字段，Caisse des Dépôts 这项采购的标包估值为 **223.3 万欧元**，原公告接收投标截止为 **2027 年 1 月 21 日 11:30（UTC+1）**。销售先查更正和参与资格，售前再核实托管、安全证明及本地服务条件，暂不计入预测收入。

[跟着做一次三条公告分流](./docs/acceptance/ted.md)　·　[核查官方字段](./docs/acceptance/evidence/ted-public.json)　·　[运行复查脚本](./scripts/acceptance/ted_case.py)

**从一次检索到持续跟进。** 在新版「商机复核」里，销售运营可以按国家、采购分类和日期保存个人批次。下面是法国和德国的四页查询计划，已暂停、尚未请求 TED。继续时逐页确认，团队能分清已读范围和未查部分。

[![演练中的法德查询计划，已暂停，尚未发起外部查询](./docs/media/rc11/radar.png)](./docs/media/rc11/radar.png)

[个人批次、变更和复检规则](./docs/next-wave/native-radar.md) · [窄屏查看](./docs/media/rc11/radar-mobile.png)

<a id="radar"></a>

## 销售运营 · 哪两条公告值得今天就读？

按行业、地区、同义词和排除词订阅获准访问的公开来源。对采购意向、更正、结果和政策分开处理。政策线索先查适用对象、申报条件和截止时间，采购线索先查采购方、标包与原文。

<details>
<summary>看一次跨订阅去重，为什么 11 次命中只先读 2 条</summary>

[![2.193.2 演示片段，跨订阅去重后核对服务器和软件整包要求](./docs/media/frontline/radar.gif)](./docs/media/frontline/radar.gif)

**11 次命中，去重后 8 条，先核读 2 条。** 演示中，一条软件需求同时要求整包供应服务器。销售先确认供货和渠道能力，再决定要不要投入售前。[跨订阅核读](./docs/r17/radar/README.md) · [新版情报收件箱](./docs/media/workbench-2.304/radar.png) · [商机筛选](./docs/media/workbench-2.304/opportunities.png)

</details>

<details>
<summary>国内公开采购回放与漏报边界</summary>

### 在公开采购网上，筛出来的线索质量如何？

[![249 篇历史回放中 21 篇入队，另取 40 篇未见公告，3 篇进入优先清单](./docs/media/product-tour/radar.png)](./docs/media/product-tour/radar.png)

- [历史回放](./docs/r16/2.163.3-radar/README.md)　249 篇去重原文中，双订阅选出 21 篇。18 篇值得进一步核实，2 篇误报，1 篇需查附件。补充词表参考了之前的漏报。
- [冻结规则后另测](./docs/r19/radar/next.md)　中国政府采购网 40 篇新公告，优先清单含 **2 个软件项目和 1 个纯服务器误报**。其余 33 篇判为无关，4 篇待查附件。由一名 AI 评审者标注，样本不足以推算长期命中率或成交率。

</details>

<a id="sales"></a>

## 销售 · 见到业务负责人之后，下一步找谁？

**今天接手客户，先确认同事上次说了什么。** 回访记录按主题核对时间、渠道和出处。界面显示“缺少已核验接触”时，新人知道要先向同事求证，再决定是否给客户打电话。代岗只转交跟进任务，审批权限保持不变。

[![按主题核实客户接触记录和代岗范围](./docs/media/rc11/followup.png)](./docs/media/rc11/followup.png)

**业务支持和预算批准需要分别确认。** 展开两条引荐路径，区分直接联系、间接转介和仍有顾虑的角色。销售可以据此安排技术沟通和采购确认，向主管解释预测依据。

[![2.304 客户推进，六个角色的引荐路径、态度和待跟进关系](./docs/media/workbench-2.304/contacts.png)](./docs/media/workbench-2.304/contacts.png)

<details>
<summary>查看七个项目的晨会优先级</summary>

**七个项目排在一起，先处理快到期的申报。** 再核对仓配项目的预算联系人。负责人可以从待办回到具体商机，查看还差谁的回复。下图为 2.302.2 的晨会视图。[打开 2.304 待办原图](./docs/media/workbench-2.304/today.png)

[![七笔商机的到期顺序、下一步和跟进进度](./docs/media/workbench-2.302.2/01-priorities.png)](./docs/media/workbench-2.302.2/01-priorities.png)

</details>

<details>
<summary>首访、竞品异议与售前排班</summary>

**新销售带着问题出门。** 从六张行动卡中挑本次要问的议题。比如供应商授权由谁签、哪天能确认。会后记录客户原话、责任人和回访日期，售前据此准备材料。下图为 2.126 的首访议程。

[![新销售在首访前勾选议题并准备拜访材料](./docs/media/commercial-team-r12/sales-visit.png)](./docs/media/commercial-team-r12/sales-visit.png)

[销售如何追问采购方](./docs/r7/2.36.2/acceptance/screens/first-visit-sales.png) · [售前如何核实签发主体](./docs/r7/2.36.2/acceptance/screens/first-visit-sa.png) · [客户推进指南](./docs/r22/deals/README.md) · [带出处的集成简报样例](./docs/r8/acceptance/brief-example.txt)

### 客户问“断网后还能查吗”，团队怎么答？

经典版把异议、答复、适用范围和资料版本放在一起。这条答复只覆盖**已经同步到本地索引的内容**。一旦支撑资料失效或权限变化，旧答复会被隐藏，需重新取证。

[![经典版竞品异议，离线检索的答复、适用条件、来源版本和待核问题](./docs/r7/2.36.1/acceptance/screens/objection-supported.png)](./docs/r7/2.36.1/acceptance/screens/objection-supported.png)

[查看依据失效后的界面](./docs/r7/2.36.1/acceptance/screens/objection-withdrawn-dark.png) · [竞品异议与多岗位会审](./docs/r7/2.30-2.32-sales.md)

### 首访定在周五，哪位售前能接？

销售按技能、语言、时区和空闲时段寻找售前。冲突时改派或交给值班池，超时未接由候补跟进。临时代岗有有效期，团队能区分长期岗位和项目授权。[排班与代岗说明](./docs/r21/people/README.md)

[![2.251 新加坡双语演练，项目角色、成员与售前预约入口](./docs/r21/global/staffing.png)](./docs/r21/global/staffing.png)

</details>

### 售前见客户之前，怎么把材料讲成一个决定？

**同一份退款制度，销售要问清问题，售前要讲清试点，交付要说清怎么验。** 打开商机，从「全部工具」进入「AI 演示文稿」。输入听众、希望会议作出的决定和获准使用的材料，或把旧稿导入重排。确认过的页可以锁住，其他页逐页看差异，再决定采用哪一版。导出的文字和图形可在 PowerPoint 里继续改。

**会前只差一页？** 选「单页精作」，点「试用投标案例」。用「证据对照」并排看原授权和新截止日，或切到「流程推演」讲清谁补件、谁核验、谁签发。技术评审还可以用「分层架构」说明各层职责。先在本地预演，再生成初稿。到编辑器点「比较版式」，满意后再应用到本页，改错可以撤销。[查看单页写法与核稿步骤](./docs/slide-studio/README.md#单页精作)

[![查看门店试点的修改前后对照](./docs/slide-studio/compare.png)](./docs/slide-studio/README.md)

**用同一份材料比较五种版式。** 复盘试点时，从表格粘贴真实数值，做成可在 PowerPoint 中编辑数据的柱状图或折线图。打开试讲计时，发现哪一页难讲就直接退回那一页修改。[从两列数据到可编辑图表，附试讲步骤](./docs/slide-studio/native-workflow.md)

**让投标负责人一眼看清截止日和分工。** 同年的三个时间节点按日期对齐，办理责任另列。可读取品牌模板中的主题色、字体和页眉标志，按受众实测最多三种版式。服务器安装 LibreOffice 和 Poppler 后，还能逐页查看实际渲染和改排对照。[查看适用范围和实操样例](./docs/slide-studio/visual-design.md)

可选本地 Ollama 或[登记自定义模型 API](./docs/slide-studio/providers.md)，未配置模型时使用规则编排。已有 Agent 可通过 [Python SDK、命令行或 MCP](./tools/slide_agent/README.md) 自己写稿或调用团队模型。旧稿按内容重建，复杂母版和动画不会原样保留。下列样稿均为合成案例，含演讲备注。

[五套岗位样稿与使用指南](./docs/slide-studio/README.md) · [下载试点稿](./docs/slide-studio/samples/02-reviewed.pptx) · [下载补件评审稿](./docs/slide-studio/samples/04-bid.pptx)

<a id="bids"></a>

## 售前 · 有一份授权书，能覆盖这个标包吗？

**延期会让原来合格的证明失效。** 在「标书核对」里填入新截止日、开标日和履约日，先看哪些证明需要续期。下图显示推演前的两页原卷。

[![按 02 包的原卷核对三个日期](./docs/media/rc11/tender.png)](./docs/media/rc11/tender.png)

**经理发出提醒，原卷负责人按页签收。** 下面的独立候选操作台用两个账号演示。经理能回查签收时间。接下来仍要补齐证明，再由同事复核。

[![独立候选操作台，更新节点、签收提醒、回查时间](./docs/media/rc11/proof-handoff.gif)](./docs/media/rc11/proof-handoff.gif)

[工作台核对指南](./docs/next-wave/native-bid.md) · [独立操作台启动](./docs/next-wave/candidate-console.md) · [签收后原图](./docs/media/rc11/proof-inbox.png)

<details>
<summary>新人读标书　Word 之外还漏了哪四条？</summary>

## 接手一份标书，最容易漏掉哪四条？

新售前在 Word 里看到 76 条技术要求。把 Excel 验收表和 PDF 授权书放进来，才发现还有 **3 条服务验收条件和 1 条授权要求**。工作台保留每条要求来自哪份原件，方便把补件任务交到具体的人手上。

[![2.304 工作台在三份原件间切换，定位第 74 条并保留上下文](./docs/media/workbench-2.304/bid-review.gif)](./docs/media/workbench-2.304/bid-review.gif)

**输入 `#74`，直接找到第 74 条。** 清除筛选后，这条要求仍在眼前。往上看前提，往下看例外，再决定谁来补材料。[三份原件](./docs/media/workbench-2.304/tender.png) · [只看验收表](./docs/media/workbench-2.304/schedule.png) · [精确定位](./docs/media/workbench-2.304/clause.png) · [恢复上下文](./docs/media/workbench-2.304/context.png)

</details>

<details>
<summary>标包与授权范围　从原句到补件、书面澄清</summary>

**先锁定包号，再核对原件。** 2.302.2 的园区项目里，02 包 5 项要求只核对了 2 项。第 18 页第 1 行要求专项授权。另有案例待复核、质保期要澄清，不能把整包都标为满足。

[![02 包逐条核对，专项授权原文与处理情况并排显示](./docs/media/workbench-2.302.2/04-bid.png)](./docs/media/workbench-2.302.2/04-bid.png)

**把模糊的“缺材料”变成可执行的补件要求。** 授权书没列包号，期限也看不清。新人把问题挂到采购原句，指定补件人和日期，再请另一位同事核验。下方为 2.193.2 演示片段。

[![售前核对授权覆盖范围并向采购人准备书面澄清](./docs/media/frontline/proof.gif)](./docs/media/frontline/proof.gif)

</details>

<details>
<summary>更正公告与响应稿差异</summary>

**同题实测**　登记 02 包授权缺页并派工，从 **10 次控件操作降到 5 次**，业务写入从 2 次降到 1 次。两次都读回了责任人、期限和缺口，缺证仍拦截签发。统计不含登录、滚动和输入字数。[派工原图](./docs/r16/2.163.3-presales/candidate/dispatch.png) · [对照测试](./docs/r16/2.163.3-presales/README.md)

### 更正公告到了，响应稿该改哪一句？

在[签发样例](./docs/reviews/2026-12-11/field/outputs/signed-response.md)中，原公告要求提供权限审计报告，更正公告确认接受电子报告。最终响应写明“交付电子报告”，引用目录同时保留两份依据。评审人可以逐句核查。

[![2.302.2 夜间模式，核对第二次更正的来源、页码与内部意见](./docs/media/workbench-2.302.2/05-review.png)](./docs/media/workbench-2.302.2/05-review.png)

[投标核对](./docs/r22/bids/README.md)用于团队准备和内部决策。[正式响应簿](./docs/r17/presales/README.md)独立管理证明、签发和回执，两处附件与审批结果需分别核对。系统不会替团队报名或提交投标。

</details>

<a id="delivery"></a>

## 商务与交付 · 36 万元的报价，承诺覆盖多少家门店？

**首批 80 家。** 在第 9 版报价上，财务核对付款条件，法务核对合同边界，交付检查上线与验收约定。后来提出的二期扩面要另行确认。内部会签、交付接手、客户签字和回款凭据各有记录。

<details>
<summary>查看第九版报价、会签意见和交付清单</summary>

[![2.304 第九版报价及财务、法务、交付三方意见与独立凭据](./docs/media/workbench-2.304/review.png)](./docs/media/workbench-2.304/review.png)

付款条件变动交财务重审，工期变动交交付重审，仍然有效的其他意见可以保留。[非标评审规则](./docs/r21/promises/README.md) · [展开完整条款](./docs/media/workbench-2.302.2/06-terms.png) · [交付材料清单](./docs/r8/acceptance/screens/delivery-manifest.png) · [从回执回看承诺](./docs/media/frontline/review.gif)

</details>

**项目赢了，验收人还没定。** 另一份演示项目的启动检查显示，拟定验收人尚未指定，还有一项待测试或复验。交付负责人可以先把这两件事带到启动会上，逐项对照验收条件、环境和当前版本的结果。

[![交付启动检查，待指定验收人和待复验项](./docs/media/rc11/delivery.png)](./docs/media/rc11/delivery.png)

[交付与服务核对指南](./docs/next-wave/native-delivery.md) · [深色窄屏](./docs/media/rc11/delivery-mobile.png)

<details>
<summary>试点是否可扩大、验收差异与复验过程</summary>

**试点做得快，能直接扩面吗？** 在另一个 200 单的演示里，我方每单 12 分钟，对照组 19 分钟。夜班样本占比偏低，负责人决定补测后再修改预测。下图为 2.302.2，数字仅用于演示判断过程。

[![试点结果、对照组和夜班样本不足的复测意见](./docs/media/workbench-2.302.2/03-pilot.png)](./docs/media/workbench-2.302.2/03-pilot.png)

**验收差两项，先把差距讲清楚。** 同一批 50 项从 41 项合格提升到 46 项，距离门槛 48 项还差 2 项。若客户要求再联调一轮，交付先试算所需人日、费用和顺延，再提变更。下方为 2.193.2 演示片段。

[![交付按相同口径对照两轮验收并试算范围变化](./docs/media/frontline/verify.gif)](./docs/media/frontline/verify.gif)

**通过复验后，证据还要交给谁？** 另一笔知识检索项目首测 9/10，漏记了拒绝原因。修复后，售前与服务分别复验，均为 10/10。三轮记录都保留，交付负责人可以在封卷前回查。

[![2.156.2 交付台账，首测缺陷、两次复验及待封卷状态](./docs/media/handoff-film/screens/delivery-pass.png)](./docs/media/handoff-film/screens/delivery-pass.png)

[范围变更试算](./docs/r17/delivery/change.png) · [接管前核查](./docs/r17/delivery/README.md)

</details>

<!-- logic24:start -->

### 销售核对回款 · 第二笔还在路上，周报怎么填？

[![应收 8,000，已到账 6,000，第二笔未确认。展开核算依据。](./docs/media/logic-24/payment.gif)](./docs/media/logic-24/payment.mp4)

**独立工作台演示。** 已知首笔 6,000 元，第二笔金额未知，先补流水再判断。[另一笔订单](./docs/media/logic-24/chromium-receipt.png)两次到账共 85,000 元，随后退了 3,000 元，净收只有 82,000 元。两例均按输入核对，更新预测前仍要查真实银行流水。

<!-- logic24:end -->

<a id="outputs"></a>

## 看项目真正交出的文件

下面四份文件来自同一场**港区运维交接演练**，共用第 9 版基线和第 2 版移交包。点缩略图看 PDF，或下载 Word 对照。你可以沿着“漏派工单”检查方案、验证目标和验收记录是否一致。

| 方案 | POC | 验收 | 运维 |
| --- | --- | --- | --- |
| [![解决方案 PDF](./docs/r15/runs/2.139.1-pdf/solution.png)](./docs/r15/runs/2.139.1-pdf/solution.pdf) | [![验证报告 PDF](./docs/r15/runs/2.139.1-pdf/poc.png)](./docs/r15/runs/2.139.1-pdf/poc.pdf) | [![验收报告 PDF](./docs/r15/runs/2.139.1-pdf/acceptance.png)](./docs/r15/runs/2.139.1-pdf/acceptance.pdf) | [![运维手册 PDF](./docs/r15/runs/2.139.1-pdf/operations.png)](./docs/r15/runs/2.139.1-pdf/operations.pdf) |
| [PDF](./docs/r15/runs/2.139.1-pdf/solution.pdf) · [Word](./docs/reviews/2026-12-11/field/outputs/solution.docx) | [PDF](./docs/r15/runs/2.139.1-pdf/poc.pdf) · [Word](./docs/reviews/2026-12-11/field/outputs/poc.docx) | [PDF](./docs/r15/runs/2.139.1-pdf/acceptance.pdf) · [Word](./docs/reviews/2026-12-11/field/outputs/acceptance.docx) | [PDF](./docs/r15/runs/2.139.1-pdf/operations.pdf) · [Word](./docs/reviews/2026-12-11/field/outputs/operations.docx) |

方案把异常单无人负责列为优先问题。POC 目标为零漏派，结果仍标为“未实测”。验收报告保留缺失的测试记录与客户签认，运维手册写明回退到纸质值班表。接手人据此知道**还要补哪一步才能交付**。

[核对四份文件摘要](./docs/r15/runs/2.139.1-pdf/match.json) · [另一示例的逐条技术应答 PDF](./docs/r16/2.163.3-presales/artifacts/bid_technical.pdf) · [Word](./docs/r16/2.163.3-presales/artifacts/bid_technical.docx)

<a id="service"></a>

## 服务与续约 · 工单关了，销售能引用这次结果吗？

服务人员打开工单，直接回看签发时的验收条件。示例合同要求 50 路并发下检索 P95 不超过 300 毫秒。值班同事要确认测量条件一致、复测证据齐全，交班时还要说清谁负责回访。

[![2.304 服务工单中的合同标准、处理时限、复开与业务依据](./docs/media/workbench-2.304/service.png)](./docs/media/workbench-2.304/service.png)

**两个值班人都没接，谁来接续？** 独立候选操作台可在人工检查时识别主责和备岗会话超时，生成待接续任务。队长仍需认领。[查看队长队列](./docs/media/rc11/service-escalation.png) · [接续规则](./docs/next-wave/escalate-team.md)

<details>
<summary>复测、复开与续约交接</summary>

**沿时间线追溯一次续约交接。** 负责人核对复测口径，销售确认接收。若工单复开，原依据失效，需要再做核查。下图为 2.302.2，工单中的延迟数值仅属于虚构的客户系统。

[![复测记录、负责人复核和销售接收续约依据的时间线](./docs/media/workbench-2.302.2/08-renewal.png)](./docs/media/workbench-2.302.2/08-renewal.png)

[验收与复开规则](./docs/r22/service/README.md) · [交班和客户健康度动图](./docs/media/frontline/service.gif)

</details>

<a id="coaching"></a>

## 带新人 · 第一稿漏了什么，第二稿改对了吗？

“对方业务很热心，怎么弄明白谁手上有钱、谁能批下来？”新销售先判断采购意向、预算和审批权各有什么依据。导师可以追问缺失的证据，再看下一稿是否把责任人、问题和时间写清楚。

[![新人分步练习，确认预算和审批入口](./docs/media/rc11/coach.png)](./docs/media/rc11/coach.png)

[窄屏练习](./docs/media/rc11/coach-mobile.png) · [本地经验与导师复核](./docs/next-wave/native-coach.md) · [早期带教界面](./docs/media/workbench-2.304/discovery.png)

<details>
<summary>新人改稿、需求复盘和任务采纳</summary>

**把“再联系客户”改成明确的分工。** 第一稿只约运维。主管指出还需要信息中心共同签字。第二稿由销售确认双方签字人，售前核实日志使用范围。到期后再回看建议有没有采用。下图为 2.302.2。

[![同一商机的两次提交、退回意见和修订后的双签计划](./docs/media/workbench-2.302.2/10-rewrite.png)](./docs/media/workbench-2.302.2/10-rewrite.png)

**让经验在下一单出现。** 2.156.2 演练里，新人碰到 02 包授权主体不明。系统从本地命中已审核的做法，提醒先向采购方书面澄清。过去的经验用来提示问法，本次判断仍要引用本项目原文。

[![本地经验卡、适用条件、采购原句和外部服务使用情况](./docs/media/handoff-film/screens/mem-proof.png)](./docs/media/handoff-film/screens/mem-proof.png)

[主管如何复核与回访](./docs/r22/coaching/README.md) · [新人如何准备授权澄清](./docs/media/handoff-film/screens/coaching-filled.png) · [跨项目评审](./docs/r8/acceptance/screens/project-portfolio-dark-1280.png)

### 从项目复盘到产品验证

多个项目提出相似需求时，产品经理可以回到对应商机和原始反馈，判断哪些需要补访、哪些值得立项验证。经典版的复盘页可以登记排期、待验证或暂缓的决定，写明理由和复核日期。

[![经典版产品与商机复盘，追踪需求涉及的客户、相关项目和验证安排](./docs/r8/acceptance/screens/product-demand-dark-1280.png)](./docs/r8/acceptance/screens/product-demand-dark-1280.png)

### 岗位建议怎样变成待办？

在经典版里，先让本地工具读取商机版本，再从有权查看的材料里定位相关条款。经办人能核对工具和原段、取消建议，或在确定期限后采纳。采纳时，工作台同步给本人登记一条跟进事项。[取证与采纳规则](./docs/r8/materials.md)

[![经典版岗位建议的工具步骤、依据、采纳结果和跟进任务](./docs/r8/acceptance/screens/advice-adopted.png)](./docs/r8/acceptance/screens/advice-adopted.png)

</details>

<!-- logic24:start -->

### 新人接班 · 开会听到三件事，散会先找谁？

[![交接清单按原话区分售前、销售、交付。核对两项，筛出待复验事项。](./docs/media/logic-24/handoff.gif)](./docs/media/logic-24/handoff.mp4)

**独立工作台演示。** 售前找原厂开账号，销售核对免费培训是否在合同内，交付确认返工后的复验条件。前两项核对过，切到“只看未核对”就能看到剩下的交付任务。勾选只记录本次阅读进度，不会派单或关单。

<!-- logic24:end -->

<a id="partner"></a>

## 伙伴协作 · 同一家企业，两个标包可以互看吗？

核对邀请、企业、项目和标包后，伙伴才能查看授权范围内的材料。主工作台演示接收共享文本。单独试用的 PDF 操作台还会核对邀请和标包，文件替换后需要重新签收。

[![在当前项目重新核验伙伴的共享范围](./docs/media/rc11/partner.png)](./docs/media/rc11/partner.png)

[查看 PDF 回执](./docs/media/rc11/partner-ack.png) · [保留期冲突](./docs/media/rc11/retention.png) · [伙伴授权与试用边界](./docs/next-wave/native-partner.md)

<a id="architecture"></a>

## AI 如何参与，团队保留哪些决定？

| 环节 | 工作台做什么 | 团队把关 |
| --- | --- | --- |
| 情报采集 | 后台任务按订阅读取获准来源，保留命中原句与更正依据 | 核实采购主体、政策适用性、渠道与投标资格 |
| 项目研究 | LangGraph 编排多步研究，结合可读材料整理首访问题、竞品异议和缺口 | 核实原文和引用范围，决定对客口径 |
| 组织经验 | 默认使用本地岗位经验库，按项目权限展示经过审核的做法 | 复盘实际结果，更新适用条件和失效依据 |
| 商业承诺 | Next.js 展示项目状态，FastAPI 校验成员、岗位和材料权限，SQL 保存版本与回执 | 分开复核签发、客户签字、交付接收与服务结论 |

本地岗位经验库默认启用。感谢 [MemOS](https://github.com/MemTensor/MemOS) 和 Memmy 开源社区。组织记忆与个人上下文可按需接入，关闭后仍可使用原生工作流。

**加上记忆插件，新人会选得更准吗？** 在 72 道合成岗位题中，原生方案答对 47 道，混合检索 48 道，接入 MemOS 本地插件 47 道。44 道题由前置规则处理，28 道实际调用插件。本轮未观察到插件提高正确率。退出插件后，124 道本地检索题复测结果一致。

[模型与记忆对照](./docs/native-wave/experiments.md) · [早期检索试验](./docs/r17/memory/README.md) · [断网与回退](./docs/r15/outage/README.md)

<a id="performance"></a>

## 性能与可靠性 · 哪些数据可以复核？

<!-- logic24:start -->

### 独立工作台 · 判断质量和耗时一起看

| 验证问题 | V20.13 | V24 候选 |
| --- | ---: | ---: |
| 历史 492 题，严格命中多少？ | 412 | **463** |
| 168 道信息明确的题，有几次多问？ | 40 | **17** |
| 160 道历史交接题，几次完整识别有效事项？ | 140 | **160** |
| 第三批独立合成题，首次见题时命中多少？ | 54/96 | **54/96**（α4） |
| 本地检索中位耗时 / P95 | 6.44 / 28.59 毫秒 | **9.37 / 43.75 毫秒**（α5） |

历史题改善，第三批首测持平。看过错题并修订后，α5 回放该批命中 56/96。**四轮本地检索耗时均有上升。** 在 Apple M1 Max 上预热后单进程串行运行，每轮 828 道合成题。仅计空项目检索函数，未计网络、数据库、浏览器与人工操作时间。

[评测报告与适用范围](./docs/logic-wave/README.md) · [测速回执](./docs/logic-wave/finder24.json) · [原始纳秒样本](./docs/logic-wave/timings.json) · [复测脚本](./scripts/benchmark_finder24.py)

### 日常工作台 · 较早的应用快照

<!-- logic24:end -->

**3.0.0-rc.11**　1,079 项前端和 2,348 项后端测试通过，另 4 项在专用环境补测通过。独立还原后，WebKit 桌面雷达首次超时一次，整套重跑 28 个场景全部通过，单独再测 5 次通过。首次超时原因待查。

[应用快照测试摘要](./docs/native-wave/rc11-checks.json) · [复现步骤和边界](./docs/native-wave/verification.md) · [独立服务说明](./docs/native-wave/profiles.md)

**历史专项实测**　以下测试使用本机、合成项目或独立测试库，保留各自版本的回执。不能由此推算生产容量、团队赢单率或节省工时。

| 现场问题 | 本机验证 | 怎么解读 |
|---|---|---|
| 600 页标书逐页作答、复核，能否保存？ | [SQLite 文件库](./docs/acceptance/evidence/volume.json) 连续 1,200 次独立事务，失败 0 次，P95 为 1.086 秒 | 串行单写者，复核人与作答人分离。改派第 301 页后，另外 599 页保留状态 |
| 启用标包权限后，重启会丢复核记录吗？ | [PostgreSQL 16.15](./docs/acceptance/evidence/volume-pg-restricted.json) 连续 1,200 笔提交，0 失败。冷恢复后 1,212 份修订、600 页批准记录相符 | 本机串行，P95 为 1.986 秒，P99 约 5 秒。尚需降低慢请求耗时，再验证多用户容量 |
| 迁移中途退出，接班进程能否继续？ | [PostgreSQL 双进程](./docs/acceptance/evidence/history-pg.json) 核对七类共 256 条修订，冷恢复后无重复、漏项或跨空间混入 | 两个空间各 256 条，在同一台 Mac 上执行 |
| 多个标包有页数上限，交出去的是哪一版？ | [LibreOffice 真转换](./docs/acceptance/evidence/office.json) 三卷共 5 页，4 页限额被拒，5 页限额通过，撤回后禁止下载 | 合成长文本，已比对 Word 与 PDF 文件摘要。其他办公套件需另测 |
| 新人想找团队以前的做法，向量检索有帮助吗？ | [12 道正题](./docs/acceptance/evidence/v4-retrieval.json) 前五命中从 6 道升至 12 道。3 道无关题中仍有 1 道返回结果 | 合成小样本。MemOS 叠加后的收益仍待证明，保留可关闭选项 |
| 多人同时核对回款，会不会重复入账？ | [8 轮并发对账](./docs/acceptance/evidence/v5-postgres.json)，每轮 8 个请求。最终仅 2 笔通过复核，合计 1,500.00 新元，冷恢复后相符 | 合成流水，未连接银行。撤权提交后旧写请求全部被拒，正在读取的请求可能已拿到旧数据 |

[查看完整回执、复现条件与生产缺口](./docs/acceptance/README.md)

<details>
<summary>查看历次下载性能、团队回归、手机画面和原始采集记录</summary>

**签发件下载。** 2.166.1 在本地 PostgreSQL 16.15 上，用 4 个账号并发下载约 64 KB 的已签发 ZIP。三轮各 20 次请求，P95 从 **642–1,278 毫秒降至 89–93 毫秒**。文件生成、签发和公网传输另计。

[![三轮已签发 ZIP 下载 P95 前后对比与串行查询计数](./docs/media/product-tour/download.png)](./docs/media/product-tour/download.png)

单次请求内复用相同项目和修订的读取结果，发送前仍复查权限和文件依据。独立串行诊断中，单次下载的 SELECT 从 282 条降至 40 条，减少 85.8%。比例仅指查询次数。[原始数据、SQLite 对照与测试环境](./docs/r17/capacity/README.md)

**跨岗协作。** [七岗同题演练](./docs/r22/release/trial.json)在一笔合成商机上核对了 17 个环节，包括阻止本人自审，以及工单复开后原接收结论失效。

**2.304 界面回归。** 8 个岗位各 2 道题，在桌面和窄屏模拟环境各跑两轮，64/64 次达到脚本预期。另查 102 个页面状态，macOS Safari 的 9 个场景均未发现整页横向溢出。前端 690 项、后端含数据库补测 1,848 项通过。真人学习时间和实体触屏仍需单独验证。[验收记录与限制](./docs/r32/README.md)

[![2.304 英文深色界面，原始业务记录保留录入语言](./docs/media/workbench-2.304/english.png)](./docs/media/workbench-2.304/english.png)

[390 像素窄屏](./docs/media/workbench-2.304/phone.png) · [角色权限变更](./docs/media/workbench-2.304/member.png) · [英语工作流与地区设置](./docs/r21/global/README.md)

**早期采集原始记录。** 2.126 在同一公开采购栏目两轮续扫，工作台和独立采集进程接续处理，共新增 4 份公告、1 条待评估线索。下图保留当时的工程回归数字。[完整回执](./docs/media/commercial-team-r12/evidence.md)

[![2.126 两轮公开采购栏目续扫与历史工程回归报告](./docs/media/commercial-team-r12/evidence.png)](./docs/media/commercial-team-r12/evidence.png)

</details>

## 这个版本可以试用到哪一步？

[主工作台](./docs/native-wave/README.md)提供 59 项可操作入口。另有 23 项独立候选接口、10 项工具和 8 项隔离演练。V3、V4、V5 是研发分组。伙伴 PDF、签发快照和部分权限迁移需要单独的试用服务。真实企业身份、异地容灾和团队生产力仍需验证。

[重要更新](./CHANGELOG.md) · [100 项能力与缺口](./docs/native-wave/matrix.md) · [30 个岗位场景](./docs/next-wave/hub.md) · [试用工具](./docs/next-wave/tools.md) · [完整规划](./docs/next-wave/README.md)

<a id="quick-start"></a>

## 快速开始

使用 Node.js 22 和 Python 3.11。首次试用请使用空目录和独立数据库。已有部署先看[升级和回退](./PUBLISHING.md)。

```sh
git clone --single-branch https://github.com/ChrisChen667788/antifomo.git antifomo
cd antifomo
npm run version:check
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

1. 按[团队启动指南](./docs/r5/team-quickstart.md)建立独立数据库、创建空间和分岗账号，启动后端。
2. 在另一终端的仓库根目录运行 `NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES='*' NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run dev`，打开 [本机工作台](http://127.0.0.1:3010/commercial)。星号只用于独立试用，已有团队可按空间 ID 启用。
3. 新空间初始为空。用一份获准的测试材料登记来源、认领商机、安排首访，再用另一岗位账号复核。模型和外部服务按需[单独配置](./backend/README.md)。

运行 `npm run version:check` 核对源码版本，再查后端 `GET /healthz` 的 `version`。两者应一致。旧版回退点、数据迁移与试用边界见[版本管理说明](./PUBLISHING.md)。

## 工程与可信边界

Next.js 提供桌面和移动界面，FastAPI 校验团队身份与材料权限，LangGraph 编排多步任务，SQL 保存项目状态与修订。可本地部署，外接模型前请确认资料授权。团队业务演示使用合成记录，公开采购示例另有标注，演示时长不代表真实工时。

[界面验收](./docs/r32/README.md) · [受控性能测试](./docs/r17/capacity/README.md) · [后续重点](./docs/public-roadmap.md) · [参与贡献](./CONTRIBUTING.zh-CN.md) · [报告安全问题](./SECURITY.md) · [MIT](./LICENSE)

<a id="film"></a>

## 产品片与历代实机图册

[![点击观看《从第一条线索到最后一次验收》](./docs/media/frontline/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/film.mp4)

[76 秒主片](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/film.mp4) · [24 秒横版](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/teaser.mp4) · [24 秒竖版](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/vertical.mp4) · [中文字幕](https://raw.githubusercontent.com/ChrisChen667788/antifomo/bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/zh-CN.vtt) · [English VTT](https://raw.githubusercontent.com/ChrisChen667788/antifomo/bebf60388a1ef990f71b6c533df05f9c52017e6b/docs/media/frontline/en.vtt) · [逐段原图](./docs/media/frontline/README.md)

产品片取自 2.193.2 的合成项目，含两段 Seedance 剧情和实机界面演示。短片可下载。另有 [2.302.2 的 12 张原图](./docs/media/workbench-2.302.2/README.md)、[2.156.2 交接讲解](./docs/media/handoff-film/README.md)和 [2.126 岗位图册](./docs/media/commercial-team-r12/gallery.md)。

<details>
<summary>经典版工作流程</summary>

**经典版 2.46.2** 保留线索筛选、首访行动卡、竞品异议、标包更正影响和交付签收。[标包变更示例](./docs/r8/acceptance/screens/lot-impact.png) · [经典流程指南](./docs/r7/README.md)

[![经典版实机导览，销售筛选、初访、投标核对和交付材料签收](./docs/media/commercial-team-workflow.gif)](./docs/media/commercial-team-workflow.gif)

</details>

[2.304 版封面与工作台图集](./docs/media/workbench-2.304/README.md) · [商业工作台验收资料](./docs/acceptance/README.md)
