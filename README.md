# Anti-FOMO · 销售、售前与交付的 AI 商业工作台

Anti-FOMO 为企业 AI、软件和数字化项目团队保存一笔商机的来龙去脉：从公开采购公告，经过销售首访、售前核证，到交付验收与服务接手。团队可以在这里找到依据、责任人和下一次客户沟通要解决的问题。

| 选择产品线 | 适合从哪里开始 |
| --- | --- |
| **[商业工作台 · 重构版 2.126](https://github.com/ChrisChen667788/antifomo/tree/commercial-workbench)** | 想按行业和主题持续找项目、按标包编审响应稿，或核对服务履约和续约依据。使用独立分支 `commercial-workbench`。 |
| **当前默认分支 · 经典版 2.46.2** | 已在使用首访行动卡、采购更正和交付材料签收，或希望复现原有工作流。[经典版启动指南](./docs/r5/team-quickstart.md) |

[English](./README.en.md) · [重构版完整中文介绍与安装](https://github.com/ChrisChen667788/antifomo/tree/commercial-workbench) · [经典版 MIT 许可证](./LICENSE)

[![点击观看重构版商业工作台的中文讲解](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4)

**重构版实机演示**　[播放 80 秒中文讲解](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [下载 MP4](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [中文字幕](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/subtitles.vtt) · [九张岗位原图](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/commercial-team-r12/gallery.md)

- **带新销售跑首访。** 按当前商机选择行动卡和客户问题，记录下一步，在跟进清单回查。[首访动图](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/sales-visit.gif)
- **带新售前练应标。** 从采购原句拆解可以验收的子项，保存后重新登录核对。[标包编审动图](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/bid-response.gif)
- **让交付与服务接得住。** 从项目里核对交付材料、验收和遗留风险，再把有依据的续约意见交回销售。[交付原图](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/delivery-acceptance.png) · [服务原图](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/customer-success.png)

[![重构版商机雷达里的认领与岗位移交动图](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/radar-to-handoff.gif)](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/radar-to-handoff.gif)

[![新销售的首访议程与行动卡实机，点击查看原图](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/sales-visit.png)](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/sales-visit.png)

**公开栏目实测。** 2026 年 12 月 2 日，两轮试搜从深圳市医保局政府采购栏目读到四份公告，一份数智化平台设计咨询询价进入待评估队列。采购人原文写明预算上限 20.12 万元。另有 11 个链接待扫，销售仍需判断是否跟进。[采购公告原文](https://hsa.sz.gov.cn/xwzx/zfcg/content/post_13092187.html) · [实测数据截图](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/evidence.png) · [回执与统计口径](https://github.com/ChrisChen667788/antifomo/blob/commercial-workbench/docs/media/commercial-team-r12/evidence.md)

[![公开采集和工程回归的实测报告](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/evidence.png)](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/evidence.png)

```sh
git clone --branch commercial-workbench --single-branch https://github.com/ChrisChen667788/antifomo.git
```

## 经典版 · 默认分支

[![商业工作台实机截图导览：销售筛选线索、准备首访，售前核对标包更正，交付签收材料](./docs/media/commercial-team-workflow.gif)](./docs/media/commercial-team-workflow.mp4)

*合成项目的实机截图导览，依次呈现线索筛选、拜访议程、标包更正和交付签收。* [打开可暂停、放大的 MP4](./docs/media/commercial-team-workflow.mp4)

### 跟一单项目，团队如何分工

| 到了哪一步 | 谁来办、怎么办 | 下一位同事能拿到什么 |
|---|---|---|
| 找商机 | 销售在获准来源里按采购主体、地区和行业词找公告，保存自己的检索条件。遇到政策线索，逐项核对适用条件和缺项。 | 有来源、有项目归属的商机，以及值得向客户确认的问题。 |
| 做首访 | 销售和售前从行动卡中编排本次议题，分别准备客户问题和验证材料。会后逐项登记答复。 | 已确认的事实，以及带责任人、期限的待办。没有回答的问题可以原样留下。 |
| 决定如何投标 | 售前核对标包、资格和技术条款，比较更正前后的要求。简报中的每项判断可引用修订和段落，另一位成员负责复核。 | 可回查原文的投标简报、待补材料，以及每项变更如何处置。 |
| 把方案交给实施 | 售前从冻结的范围中选取具体条目，列出配套材料、未决条件。交付逐项核对，可退回补正或签收。 | 双方认可的交接版本、每轮修改意见，以及还需客户确认的条件。 |
| 服务与续约 | 服务从工单核对合同、回访日期和客户反馈，销售和服务分别登记本人进展。负责人按客户数、商机数和出现次数看重复需求。 | 销售可接续跟进。产品负责人可回到具体项目，判断需求应验证、排期还是暂缓。 |

[看标包更正处置](./docs/r8/acceptance/screens/lot-impact.png) · [看交付材料签收](./docs/r8/acceptance/screens/delivery-manifest.png) · [看续约准备清单](./docs/r8/acceptance/screens/renewal-readiness.png)

### 新人第一单怎么练

可让新销售、新售前和新交付分别用自己的账号练同一个项目。以工作台里的合成采购案例为例，01 包已终止，02 包还缺拟投产品授权书。三个岗位有各自的交卷标准。

1. **新销售能组织一次有目的的首访。** 打开 02 包的原文，先明确这次拜访要确认哪项资格、应问哪个岗位。六张行动卡覆盖甲方建联、方案差异、入场时机、拜访顺序、生态协作和两周计划。选出本次议题即可。会后让售前从自己的账号找到销售记录的客户答复、责任人和日期。[拜访议程实机](./docs/r8/acceptance/screens/visit-agenda.png)
2. **新售前能说清一句话有多少依据。** 对“拟投产品是否满足授权要求”，从对应标包引用原段，记录现有材料与缺口。竞品异议可留待举证。另一位成员能够顺着简报核实每个有据判断，也能一眼看出哪些问题仍要问客户。[标包与首访案例](./docs/r7/2.36.2/implementation.md) · [竞品异议实机](./docs/r7/screens/competitor-objection.png)
3. **新交付能判断一件材料能否签收。** 在同一商机查看已冻结的实施范围，核对移交材料、前置条件与未决事项。条件不足时写明缺什么、退给谁。补正后再次签收，后来者能还原售前承诺与交付接收的版本。[交接与签收说明](./docs/r8/revenue.md)

工作台的「新人演练」会列出首访漏问项。新人或带教人可选中一项，写下原本该怎么问、接下来向谁核实，并给负责人定一个期限。责任人在自己的行动清单里接续处理。[新人演练与带教操作](./docs/r7/2.30-2.32-sales.md)

团队试点时，可按岗位记录同类任务独立完成的用时、复核退回原因和遗漏项，保留没有节时的样本。这样才看得出新人在哪一步真正能独立办单。[岗位成效的统计方式](./docs/r7/README.md)

### AI 在哪几步帮忙

- **准备客户沟通。** 配置研究模型后，可用授权资料起草研究与方案材料，对照候选路线、证据和待验证问题。达到资料门槛的正式报告可作为行动卡来源，供销售和售前选择本次安排。证据不足时先补证。[研究与团队工作台的实现范围](./docs/current-product-status.md)
- **找到本岗位该查的条款。** 在商机内运行岗位建议，工作台展示使用的工具、所依据的原段和建议事项。当前执行器用一至两个本地固定工具步骤，先读商机，再按岗位找相关条款。本人核实后可以取消或采纳，采纳一次产生一条有期限的跟进事项。[岗位建议与运行边界](./docs/r8/materials.md)
- **把个人判断交给团队复用。** 项目简报区分有引文的判断和待核问题。主管或同事可复核、退回或批准导出。试用中，销售从一封两段邮件核准第一段，售前检回该信号，销售建商机并起草简报，售前再复核。下载文件保留原文网址与修订，未选段落没有进入简报。[打开实际导出的简报样本](./docs/r8/acceptance/brief-example.txt)

### 快速开始

<a id="quick-start"></a>

使用 Node.js 22、Python 3.11 和 npm。在独立目录安装依赖。

```sh
git clone https://github.com/ChrisChen667788/antifomo.git
cd antifomo
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

按启动指南建立试用数据库、迁移表、创建空间及分岗账号并启动前后端，随后打开 `http://127.0.0.1:3010/commercial`。新空间从空库开始，可先用一份合成采购材料完成“登记来源 → 建商机 → 分岗跟进”。需要直接查看效果的读者可先打开导览或简报样本。[团队版完整启动命令](./docs/r5/team-quickstart.md) · [研究模型与可选服务配置](./backend/README.md)

### 工程与验收

前端使用 Next.js 和 TypeScript，后端使用 FastAPI。研究任务支持 LangGraph 编排，团队工作流用 SQL 保存商机、材料修订、人工处置和任务回执。访问原文、导出简报及历史归档时重新检查来源权限。可选 MemOS 与 Memmy 适配器承接个人召回及审阅后的经验共享。[工程结构](./docs/product-surface-map.md) · [当前功能边界](./docs/current-product-status.md)

本仓库收录 2.37–2.46 十个业务里程碑，共 20 个小版本。默认和候选两套界面均已在隔离环境中从登录走完 20 项操作。商业回归通过后端 954 项、前端 194 项和两组 Node 测试共 9 项。上面展示的是合成项目的工程验收。真实团队的新人上手时间、节时和赢单率仍待现场验证。[版本任务与截图](./docs/r8/README.md) · [登录回放回执](./docs/r8/acceptance/stable-r8.json) · [回归记录](./docs/r8/acceptance/commercial-regression.json)

[迭代路线图](./docs/public-roadmap.md) · [R5 商机与交付](./docs/r5/README.md) · [R6 岗位协作](./docs/r6/README.md) · [R7 新人辅导与履约](./docs/r7/README.md) · [贡献指南](./CONTRIBUTING.zh-CN.md) · [安全反馈](./SECURITY.md)

源码镜像 · [GitHub](https://github.com/ChrisChen667788/antifomo) · [ModelScope](https://modelscope.cn/models/haozi667788/antifomo)
