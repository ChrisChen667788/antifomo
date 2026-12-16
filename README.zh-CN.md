# Anti-FOMO · 销售、售前与交付的 AI 商业工作台

Anti-FOMO 帮助企业 AI、软件和数字化转型团队跟进一笔项目，从第一条采购线索，到投标、交付和续约。销售能查到公告为什么值得跟、首访该问谁；售前能找到每项承诺的原文和证明；交付与服务能查到团队承诺了什么、由谁验收、哪些问题还要向客户确认。

[English](./README.en.md) · [团队版启动指南](./docs/r5/team-quickstart.md) · [实测记录](./docs/media/commercial-team-r12/evidence.md) · [MIT 许可证](./LICENSE)

[![投标时的承诺，今天怎么验？点击观看 Anti-FOMO 产品片](./docs/media/handoff-film/poster.jpg)](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/handoff-film/film.mp4)

[播放 83 秒中文讲解](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/handoff-film/film.mp4) · [下载高清 MP4](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/handoff-film/film.mp4) · [20 秒横版](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/handoff-film/teaser.mp4) · [20 秒竖版](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/handoff-film/vertical.mp4) · [中文字幕](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/handoff-film/zh-CN.vtt) · [English VTT](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/handoff-film/en.vtt)

**本地 2.156.2 实机预览**　从一份权限审计报告看四个岗位如何协作。影片与下方新版动图使用虚构项目和隔离数据，抽验、履约数字均为演练记录。[分镜、六张动图与原始截图](./docs/media/handoff-film/README.md)

**商业工作台 2.163.3**　从 `commercial-workbench` 分支安装。销售能看哪些公告值得核实、每条线索需要多少复核成本。售前可一次登记缺证并派工，交付可用日常问法查项目经验。[本版操作与验收](./docs/r16/2.163.3/README.md) · [经典版 2.46.2 首页](https://github.com/ChrisChen667788/antifomo)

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

## 从标书到验收，看同一项承诺

**售前怎样发现缺口？** 公告写着“必须提供权限审计报告”。把采购原句、已有证明和责任人放在一起，先看清还缺什么。

[![在工作台核对采购原句、能力证明与责任人](./docs/media/handoff-film/proof.gif)](./docs/media/handoff-film/proof.gif)

**交付怎样确认修好？** 第一次抽验漏记一条访问。按原样本重跑后，由服务同事独立复验。下图为合成演练。

[![三轮抽验、整改与独立复验记录](./docs/media/handoff-film/verify.gif)](./docs/media/handoff-film/verify.gif)

[商机认领与移交](./docs/media/handoff-film/radar.gif) · [销售首访](./docs/media/handoff-film/visit.gif) · [服务续约](./docs/media/handoff-film/review.gif) · [新人查已审核经验](./docs/media/handoff-film/learn.gif) · [片头动图](./docs/media/handoff-film/loop.gif)

**公开版 2.126 旧片与原图**　[播放 80 秒高清讲解](https://cdn.jsdelivr.net/gh/ChrisChen667788/antifomo@commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [下载 MP4](https://raw.githubusercontent.com/ChrisChen667788/antifomo/commercial-workbench/docs/media/commercial-team-r12/walkthrough.mp4) · [中文字幕](./docs/media/commercial-team-r12/subtitles.vtt) · [按岗位查看实机原图](./docs/media/commercial-team-r12/gallery.md)

## AI 在哪里帮忙，关键判断由谁负责

- **找资料。** 监测任务按登记的栏目范围、主题规则和采集预算读原文，保存链接、修订和进度。更正可回到原项目，负责人知道该重看哪一包。持续采集需要运行连接同一数据库的 worker。
- **准备会谈和应标。** 配置研究模型后，LangGraph 编排资料研究与草稿生成。岗位建议也有固定的本地取证工具，可定位原段、提出核查问题。业务人员决定是否采纳；标包候选规则和报告建议都需要复核。
- **让下一岗能接手。** Next.js 提供岗位视图，FastAPI 与 SQL 保存来源、材料修订、责任和办理回执。读取引文、签发、导出时按当前权限校验。团队可选用自托管 MemOS 召回已审阅的项目经验，个人工作上下文可单独选用 Memmy。[技术与功能边界](./docs/current-product-status.md) · [岗位建议的执行过程](./docs/r8/materials.md)

## 实测能说明什么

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
