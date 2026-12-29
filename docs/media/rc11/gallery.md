# Anti-FOMO 3.0.0-rc.11 · 项目现场 / Product tour

[中文首页](../../../README.md) · [English overview](../../../README.en.md) · [工作台操作指引 / Workbench guide](../../native-wave/README.md) · [独立试用 / Candidate services](../../native-wave/profiles.md)

**“验收培训要留签字记录吗？”** 新售前接手项目时，先找到招标文件里的那一句。交付同事据此可以提前准备签字记录，把它列入验收材料。

**“Do we need a signed training record?”** A new sales engineer can find the exact clause before answering. Delivery can then add the signed record to the acceptance checklist.

以下 18 张原图来自隔离环境中的不同演示项目。客户、项目、人员和文件均为合成样本。窄屏图来自浏览器模拟。

These 18 unedited browser captures show separate demo projects with synthetic accounts, people and files. Narrow screens use simulated viewports.

## 售前 · 从标包找到验收原句 / Pre-sales · Find the exact requirement

**02 包，内网培训。** 在「商机档案 → 资料与历史 → 原文核对」检索 `training`，找到一处匹配。卷 1 第 1 页要求保留签字记录。点「核对原段」即可回看上下文。[窄屏 / Narrow view](evidence-mobile.png)

Search Lot 02 for `training`. The single match on page 1 of volume 1 reads “Acceptance training must include a signed record.” Open the passage to check the surrounding text.

![售前在第 02 包定位到培训签字条款 / Training clause and source location](evidence.png)

**如果开标延期，原证明还有效吗？** 在同一标包切到「标书核对」，先核实原卷和证明，再填入新的截止、开标和履约日期，推演需跟进的条款。图中是推演前的两页原卷。[窄屏 / Narrow view](tender-mobile.png)

A delay can affect certificate coverage. Check the two-page source in the same lot, then enter the revised submission, opening and performance dates to preview affected clauses. This screen shows the starting point.

![两页原卷与三个延期日期 / Bid review before a schedule change](tender.png)

## 销售 · 把客户意向变成下一次有效沟通 / Sales · Prepare the next conversation

**客户很积极，谁能批准预算？** 新人先练习确认立项阶段、预算负责人和正式采购时间，再约定下一次跟进。图中是六步练习的第一题，练习结果不计入独立完成率。[窄屏 / Narrow view](coach-mobile.png)

An enthusiastic sponsor may still need funding approval. The first guided exercise asks a new rep to establish the project stage, budget owner and purchasing timeline before scheduling a follow-up. Guided attempts stay out of independent completion scores.

![销售新人练习预算与决策链识别 / First sales coaching exercise](coach.png)

**同事休假，客户上一次确认了什么？** 回访记录显示「缺少已核验接触」。接手人可按主题补录时间、渠道和可回查的依据，交由另一位同事核验。临时代岗不增加审批权限。[窄屏 / Narrow view](followup-mobile.png)

A covering rep sees that no verified contact is on file for this topic. Record the time, channel and supporting evidence for a colleague to verify. Temporary coverage leaves approval rights unchanged.

![需求确认缺少可核验的客户接触记录 / Missing verified contact on the requirements topic](followup.png)

**查了哪些地区，还有哪里没查？** 在「情报雷达 → 赛道监测 → 采购跟进」保存法国和德国两个地区、两天共四页的查询批次。图中批次已暂停，尚未请求 TED。下次继续时，可以按日期和国家核对「未查」项。[窄屏 / Narrow view](radar-mobile.png) · [公开公告案例 / Public notice examples](../../acceptance/ted.md)

A saved search covers France and Germany over two days with a four-page budget. The paused batch shows each country and day still awaiting review. This isolated run sent no queries to TED.

![法国和德国两日查询计划已暂停，各地区均待查 / Paused search with four pending country and date combinations](radar.png)

## 协作与交付 · 核对资料和责任 / Partners and delivery · Check access and ownership

**合作方看到了哪份材料？** 当前邀请只允许查看客服试点标包。主办方核对可见范围、共享文本版本和签收状态。图中第 1 版仍待签收，换版后须重新确认。[窄屏 / Narrow view](partner-mobile.png)

The partner has view access to one lot. The host can check which text attachment was shared and whether the partner acknowledged that version. Version 1 is still pending. Replacing the attachment requires a new acknowledgment.

![合作方权限为查看，文本附件第 1 版待签收 / View access and pending receipt for version 1](partner.png)

**销售已赢单，交付今天能启动吗？** 门店知识检索接口已有交付负责人，拟定验收人仍为空，另有一项待实测或复验。启动会前可以先确认内网环境、脱敏问题集和排期依赖。此处只试算启动条件。[窄屏 / Narrow view](delivery-mobile.png)

The deal is won and a delivery lead is assigned. The acceptance reviewer is still missing, and one interface needs testing or retesting. Check network access, the redacted question set and schedule dependencies before formally accepting the handoff.

![赢单后的启动条件仍缺验收人 / Won project with no acceptance reviewer assigned](delivery.png)

### 窄屏夜间模式 / Narrow screens in dark mode

| 销售回访 · Follow-up | 新人练习 · Coaching | 启动复验 · Readiness |
| --- | --- | --- |
| ![客户接触记录 / Contact log](followup-mobile.png) | ![分步练习 / Guided practice](coach-mobile.png) | ![拟定验收人 / Acceptance reviewer](delivery-mobile.png) |

## 独立候选操作台 / Separate candidate consoles

以下四个场景需要单独启动候选服务，使用隔离账号进入 `/console`。它们与上方主工作台的示例数据相互独立。[试用条件 / Setup and limits](../../next-wave/candidate-console.md)

These four scenarios run in separately started candidate services at `/console` with their own test accounts and data.

**售前补件 · Proof renewal**

经理确认延期后，责任人收到第 1 卷第 1 页第 1 行的续期提醒。经理回查时已能看到签收时间。证明材料仍需补齐。

After a schedule change, the assignee acknowledges a renewal request tied to volume 1, page 1, line 1. The manager can verify receipt. The renewed document is still due.

![延期产生的证明提醒已签收 / Acknowledged proof renewal reminder](proof-inbox.png)

**跨班服务 · Shift handover**

主责和备岗的会话都已超时。负责人手动检查后，队长任务显示「待接续」，仍需队长认领。

Both duty sessions have timed out. A manual check places the case in the team lead’s queue, ready to be claimed.

![主责与备岗均离线，队长任务待接续 / Both duty sessions expired, handover pending](service-escalation.png)

| 资料保留冲突 · Retention conflict | 合作方回执 · Partner receipt |
| --- | --- |
| 保留至 2035 年的要求超出了 2030 年的销毁上限。负责人已签收冻结记录，原件保留待处理。 | 受邀人确认收到第 1 版 PDF，共 598 字节。文件换版后需重新下载、校验并签收。 |
| The retention date exceeds the deletion deadline. The owner acknowledged the hold. The original remains intact pending review. | The invited partner acknowledged version 1 of the 598-byte PDF. Each replacement requires a fresh download, verification and receipt. |
| ![保留期限冲突已签收 / Hold acknowledged](retention.png) | ![已确认收到指定 PDF 版本 / Specific PDF version acknowledged](partner-ack.png) |

## 复现 / Reproduce the screens

源码基线为 `fbb5859`。工作台截图采用 Chromium 的 1440 × 960 浅色视口和 320 × 740 深色触控模拟。另四张图由 Chromium 在候选服务的隔离测试中生成。截图可核对界面和操作状态，真实设备、生产账号及真人效率仍需另行验证。

The source baseline is `fbb5859`. Workbench images use Chromium at 1440 × 960 in light mode and an emulated 320 × 740 touch viewport in dark mode. The other four images come from the isolated Chromium console tests. Physical devices, production accounts and measured team productivity require separate validation.

在已安装前后端依赖、Playwright、Chromium 和 WebKit 的独立副本根目录执行。命令会写入该副本的 `output/rollout-100/`，新演示项目的编号和日期可能变化。

Run from a separate checkout with the application dependencies, Playwright, Chromium and WebKit installed. The scripts write to `output/rollout-100/`. Generated IDs and dates may differ.

```sh
export WECHAT_AGENT_AUTO_START=false WECHAT_URL_SEARCH_ENABLED=false
node scripts/next_wave/workbench_smoke.mjs
AF_CAPTURE_CONSOLE=1 node scripts/next_wave/candidate_console_test.mjs
```

[合成项目 / Fixtures](../../../scripts/r26/seed.py) · [工作台测试 / Browser scenarios](../../../scripts/next_wave/workbench_smoke.mjs) · [候选流程 / Console scenarios](../../../scripts/next_wave/candidate_console_test.mjs) · [环境要求 / Browser setup](../../next-wave/workbench-smoke.md)

## 动图说明 / Recording notes

[原文核对 · 中文](source-zh.gif) · [Source review · English](source-en.gif) · [双人签收 / Handoff](proof-handoff.gif)

前两段在中英文工作台上核对同一份英文标书。条款要求签字，签字人仍需向客户确认。第三段用独立候选操作台的两个账号演示更新、签收和回查。动图串联了实际浏览器画面，字幕、指针与点击提示为后期添加。上方原图保留未标注界面。

The two localized demos check the same English tender. It requires a signed record and leaves the signer to be confirmed. The handoff demo uses two accounts in the separate candidate console. The GIFs sequence browser captures with added captions and pointer cues. The still images above show the interface without annotations.
