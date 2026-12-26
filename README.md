# Anti-FOMO · 销售、售前与交付的 AI 商业工作台

一条采购公告里藏着几个标包。销售要知道先跟哪一包，售前要核实原厂授权，交付要找到签过的承诺，服务要知道下一班谁接。Anti-FOMO 把这些问题连到采购原文、责任人和验收记录上，让新人也能沿着团队的打单流程做下一步。

[English](./README.en.md) · [团队版启动指南](./docs/r5/team-quickstart.md) · [实测记录](./docs/media/commercial-team-r12/evidence.md) · [MIT 许可证](./LICENSE)

[![从第一条线索到最后一次验收 · 点击播放](./docs/media/frontline/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/film.mp4)

[76 秒产品片](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/film.mp4) · [下载高清 MP4](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/frontline/film.mp4) · [24 秒横版](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/teaser.mp4) · [24 秒竖版](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/frontline/vertical.mp4) · [中文字幕](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/frontline/zh-CN.vtt) · [English VTT](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/frontline/en.vtt)

**商业工作台 2.302.2 · 本地开发候选**　[50 个业务版本](./docs/r22/README.md) · [实机图集](./docs/r22/showcase.html) · [逐版核验](./docs/r22/release/versions.md)

打开「我的待办」，售前能找到需要补证的标包，销售能核对预测背后的客户承诺，交付与服务能把工单追溯到签发范围。新人可以引用项目原话，提交自己的判断，接受负责人复核，再回来看项目是否真的发生了变化。

**商业工作台 2.252.2 · 历史候选**　[六个业务版本](./docs/r21/README.md) · [18 张实机截图](./docs/r21/showcase.html) · [英文操作指南](./docs/r21/global/README.md) · [验收与边界](./docs/r21/release/README.md)

从「项目协同」开始，销售引用首访原话、找有空且合适的售前。付款条件改动后，团队知道该找谁重新复核。交付可以在赢单前退回风险，服务接班后继续按合同计时。复盘沿用本地经验库，其他项目的同岗新人可以看到经授权、经复核的结果统计。新加坡采用合成团队演练，英国公开公告按采购过程与标包核对。

**商业工作台 2.246.2 · 历史候选**　[六项更新](./docs/r20/README.md) · [企业协作评审](./docs/r20/review/README.md) · [海外试点建议](./docs/r20/global/README.md)

新人可以把核实过的客户需求交给[售前值班池](./docs/r20/organization/pool.png)，接手人直接进入商机。用“补件”或“SLA”[找项目工具](./docs/r20/project/finder.png)，在同一项目中[核对两地截止时间](./docs/r20/global/new-york.png)。[新版登录](./docs/r20/ux/login.png) · [工作队列](./docs/r20/ux/queue.png) · [验收边界](./docs/r20/release/README.md)

**商业工作台 2.243.2 · 历史候选**　[50 项逐版说明](./docs/r19/README.md) · [对标研究](./docs/r19/study/README.md) · [回归与安装验证](./docs/r19/release/README.md)

销售能追到具体标包的更正，识别两条引荐背后共同依赖的人。售前带着客户原话接单，交付按实际可用工时比较方案。服务把节省的时间、返工和质量放在一起复盘。增强经验检索仍按次选用。[采购沿革](./docs/r19/radar/timeline.png) · [决策链](./docs/r19/sales/screens/2.231-chain.png) · [人力排期](./docs/r19/service/2.238-level.png) · [配对复盘](./docs/r19/service/2.241-outcomes.png)

**商业工作台 2.218.2 · 历史候选**　[50 项逐版说明和实机演练](./docs/r18/README.md) · [研究与取舍](./docs/r18/study/README.md) · [本地安装与验收](./docs/r18/release/README.md)

销售可以把疑似漏掉的标包找回来。售前先核否决项，再按截标前剩余时间安排补件，交给另一人复核。交付把并行与串行两种变更方案放在一起比较。服务可以请同事复测，同时保留原工单责任和首响计时。[查看变更试算](./docs/r18/service/2.217-critical.png) · [查看投标推演](./docs/r18/presales/screens/2.206-portfolio.png) · [核对实抓样本](./docs/r18/radar/README.md)

[上一版 2.193.2](./docs/r17/README.md) · [该版实机原图和 6 张动图](./docs/media/frontline/README.md)

上方影片使用 2.193.2 界面和合成项目。开场和交付对话由 Seedance 生成，画面中的工时、金额与达标数用于演练。经典版独立维护。

## 一条采购公告，四个岗位怎么接

| 谁在做决定 | 在工作台上做什么 | 下一位同事收到什么 |
| --- | --- | --- |
| 销售 / 销售运营 | 订阅行业词、同义词、排除项和公开来源，核对采购人、截止时间与原文。遇到政策，先区分适用条件和待核问题，再决定认领或继续观察。 | 一条能追溯到公告的线索，附跟进负责人和首访要问的问题。 |
| 售前 / 解决方案架构师 | 按标包拆解资格、评分项和技术要求。把客户异议与可引用的竞品资料配对，登记证明、澄清或缺口，由另一位同事复核响应稿。 | 一份能逐条说明“依据在哪里、哪些已满足、还缺什么”的响应稿。 |
| 交付 | 接收冻结的范围与材料，逐条签收或退回。按同一版本记录抽验、整改和复验，范围有变化时保留前后修订。 | 服务同事能看到已验收的承诺、未决条件、下一位责任人。 |
| 服务 / 客户成功 | 从工单追踪服务承诺，按观察期记录采用与故障，在合同通知期前与销售核对遗留问题和续约依据。 | 销售接到有数据、合同节点和风险说明的续约建议。 |

经理可从逾期、退回和待补证的具体事项组织项目会审。商业化产品同事可从重复需求回到相关项目、客户反馈和证据，判断哪些值得做产品验证。

## 新人第一单怎么带

**新销售先练一次有结果的首访。** 面对一个缺拟投产品授权书的标包，从六张行动卡中挑本次要问的议题，写下要见的角色和要带的材料。会后登记客户原话、负责人和日期。带教人打开同一笔商机，就能指出漏问项并安排下一次跟进。[2.126 首访行动卡动图](./docs/media/commercial-team-r12/sales-visit.gif) · [首访议程原图](./docs/media/commercial-team-r12/sales-visit.png) · [演练与带教说明](./docs/r7/2.30-2.32-sales.md)

**新售前先练一句可签发的承诺。** “必须提供权限审计报告”是采购要求。售前要另找能证明拟投方案满足要求的材料。缺证明时可以登记“部分满足”、指定补证人，另一位成员核对修订和引文后再签发。练习时让新人解释一处缺口，比只检查有没有交文档更具体。[响应编审原图](./docs/media/commercial-team-r12/presales-response.png) · [竞品异议举证原图](./docs/r7/screens/competitor-objection.png)

**新交付先练一次有理由的退回。** 逐项检查冻结清单、承诺版本和验收材料。前置条件缺失时写明缺什么、谁来补；补齐后在同一记录签收。服务接手时还能回看这次处置。[交付原图](./docs/media/commercial-team-r12/delivery-acceptance.png) · [服务与续约原图](./docs/media/commercial-team-r12/customer-success.png)

[![新销售在项目内准备首访的工作台实机原图](./docs/media/commercial-team-r12/sales-visit.png)](./docs/media/commercial-team-r12/sales-visit.png)

*销售岗位实机。打开原图可以放大阅读，再到图册对照售前、交付与服务看到的内容。*

## 上午拿到八条线索，先看哪两条？

**销售先读原文。** 两个订阅共命中 11 次，去掉 3 次重复后留下 8 条。两条标成优先核读。另一条看似适合软件团队，却要求服务器和软件整包响应。点开限制原句，再决定要不要投入售前。

[![跨订阅去重与整包限制](./docs/media/frontline/radar.gif)](./docs/r17/radar/README.md)

**售前把疑点问清楚。** 授权书没写包号，也看不到有效期。新人可以把问题挂回采购条款，明确请谁补证。签发时再核对引用，交付接手时能查回签发原文。

[![授权核对与新人澄清](./docs/media/frontline/proof.gif)](./docs/r17/presales/README.md)

**交付把复验讲明白。** 同一批 50 项，合格数从 41 变成 46，离要求的 48 还差 2 项。客户想再加一轮联调时，先试算人日和费用，再决定是否变更。

[![复测对比与范围试算](./docs/media/frontline/verify.gif)](./docs/r17/delivery/README.md)

[从回执查承诺](./docs/media/frontline/review.gif) · [服务交班和客户健康](./docs/media/frontline/service.gif) · [24 秒动图](./docs/media/frontline/loop.gif) · [2.156.2 历史影片](./docs/media/handoff-film/README.md)

**公开版 2.126 旧片与原图**　[播放 80 秒高清讲解](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [下载 MP4](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [中文字幕](./docs/media/commercial-team-r12/subtitles.vtt) · [按岗位查看实机原图](./docs/media/commercial-team-r12/gallery.md)

## AI 在哪里帮忙，关键判断由谁负责

- **找资料。** 监测任务按登记的栏目范围、主题规则和采集预算读原文，保存链接、修订和进度。更正可回到原项目，负责人知道该重看哪一包。持续采集需要运行连接同一数据库的 worker。
- **准备会谈和应标。** 配置研究模型后，LangGraph 编排资料研究与草稿生成。岗位建议也有固定的本地取证工具，可定位原段、提出核查问题。业务人员决定是否采纳；标包候选规则和报告建议都需要复核。
- **让下一岗能接手。** Next.js 提供岗位视图，FastAPI 与 SQL 保存来源、材料修订、责任和办理回执。读取引文、签发、导出时按当前权限校验。团队可选用自托管 MemOS 召回已审阅的项目经验，个人工作上下文可单独选用 Memmy。[技术与功能边界](./docs/current-product-status.md) · [岗位建议的执行过程](./docs/r8/materials.md)

## 实测能说明什么

**2.193.2**　[本机容量演练](./docs/r17/capacity/README.md)中，签发件下载从每次 282 次查询减到 40 次。四账号负载下，PostgreSQL 三轮下载 P95 为 89–93 毫秒。[72 道合成检索题](./docs/r17/memory/README.md)中，普通混合检索找到更多方法，也多给了不该出现的候选。本地岗位库仍是默认选择。

**2.163.3**　[售前补件演练](./docs/r16/2.163.3-presales/README.md)中，登记同一缺口并派工由 10 步减到 5 步。[岗位检索测评](./docs/r16/2.163.3-search/field.md)分开列出未见新题和修复后回放。[公开商机实测](./docs/r16/2.163.3-radar/README.md)共读到 249 篇去重原文，双订阅回放有 21 条进入复核，其中 18 条值得跟进、2 条误报、1 条待补附件。工时采用模拟假设，尚未验证成交率和真人节省时间。

### 2.126 历史记录

2026 年 12 月 2 日，一次深圳市医保局政府采购栏目试搜中，工作台首轮读到两份公告；到下一轮，独立 worker 从保存的位置又读到两份。四份中有一条数智化平台设计咨询询价进入待评估队列，同批监理项目被标题排除词筛掉。两轮结束仍有 11 个链接待扫。销售打开原文即可核对设计咨询预算上限 20.12 万元、报价截止 12 月 9 日 23:59，再判断是否跟进；这组样本还无法估计全站召回率、成单率或新人节省的时间。[采购人原始公告](https://hsa.sz.gov.cn/xwzx/zfcg/content/post_13092187.html) · [采集与回归口径](./docs/media/commercial-team-r12/evidence.md)

[![测试记录截图，展示公开栏目两轮试搜、自动化回归和隔离浏览器结果](./docs/media/commercial-team-r12/evidence.png)](./docs/media/commercial-team-r12/evidence.png)

后端回归通过 **1,094 项**，前端最终专项复验通过 **236 项**；另有 **6 组**工作流在 PostgreSQL 16.15 上复验。两种界面布局各完成四个本轮场景，记录的页面异常均为零。浏览器演练使用合成账号；真人试点收益、连续 24 小时运行和公众号桌面采集另行验证。[逐项数据与来源](./docs/media/commercial-team-r12/evidence.md)

## 本地试用

准备 Node.js 22、Python 3.11 与 npm。在独立目录运行：

```sh
git clone --branch commercial-workbench --single-branch https://github.com/ChrisChen667788/antifomo.git
cd antifomo
python3.11 -m venv backend/.venv311
backend/.venv311/bin/python -m pip install -r backend/requirements.txt
npm ci
```

按团队指南迁移数据库、建立空间，分别创建销售、售前、交付账号，再启动前后端。访问 `http://127.0.0.1:3010/commercial`。首次试用可从一份合成公告开始，让销售登记，售前引用条款，交付从自己的账号接收材料。[完整启动命令](./docs/r5/team-quickstart.md) · [模型与后端配置](./backend/README.md)

[带教与会审](./docs/r7/README.md) · [赛道订阅与岗位移交](./docs/r10/releases/README.md) · [商机跟进与交付抽验](./docs/r11/README.md) · [连续采集与 worker](./docs/r10/track-worker.md) · [响应编审](./docs/r12/bid.md) · [已签发样本](./docs/r12/acceptance/response-example.md) · [客户成功与续约](./docs/r12/success.md)

## 开源致谢

**默认只查本地。** 不安装 MemOS 也能办理商机、审批岗位技能卡、移交和处理工单。新人可以查本项目已审步骤、停止条件和原件。外部召回须单独授权，故障回退到本地。详见[断网与故障演练](./docs/r15/outage/README.md)、[组织经验继承实测](./docs/r15/README.md)和[2.134–2.156 开发计划](./docs/r15/roadmap.md)。可下载[离线看板](./docs/r15/plan/index.html)或[46 项任务表](./docs/r15/plan/backlog.csv)。

感谢 **MemTensor/MemOS** 的维护者和开源社区贡献者。Anti-FOMO 的可选项目记忆适配器使用 MemOS 自托管 Product API，写入已批准的经验并检索匹配记录。MemOS 本地插件也为我们评估岗位技能复用提供了源码参考。团队可以把销售、售前、交付和服务的做法整理成技能卡，让新人看到办理步骤、何时应停下来核实、该交给下一岗什么，以及复核这些做法的来源。[MemOS 开源项目](https://github.com/MemTensor/MemOS) · [接入方案与实测](./docs/r13/memos/README.md)

[贡献指南](./CONTRIBUTING.zh-CN.md) · [安全反馈](./SECURITY.md) · [GitHub 源码](https://github.com/ChrisChen667788/antifomo) · [ModelScope 镜像](https://modelscope.cn/models/haozi667788/antifomo)
