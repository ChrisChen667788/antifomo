# 从标包原句到项目异议 · 2.205.1–2.210.2

销售和售前在「标包响应编审 → 推演与核查」共用一个工作区。先判断哪些条件尚未确认，再安排剩余时间。写完逐段检查数值，争议项交给另一人复核。遇到竞品问题，可以沿用同一条采购要求查资料、练习提问，把待验证的问题交回项目。系统不会替团队投标、签发或联系客户。

## 为什么补这十二项

[上一轮售前工作](../../r17/presales/README.md)已能定位换版、补件、核读签发稿、对照两份手头资料。排班时仍要人工合计可投入的时间，核读勾选无法证明某段整改经过复核，竞品讨论与原标包也容易脱节。此次先补这三处交接。

- [Responsive 的投标判断清单](https://www.responsive.io/blog/should-i-bid-on-this-rfp-guide)把资源、时点和执行能力纳入参标判断。[合规矩阵做法](https://www.responsive.io/blog/proposal-compliance-matrix)强调从买方要求追踪到应答。这里把每一行可计算的分值保留在原句旁，先扣掉不可跳过的工作。利润、授权和最终决定留给团队。
- [Loopio 对答复内容的管理](https://loopio.com/platform/confident-answers/)提示复用时仍要检查信息来源和更新情况。这里按具体段落、作者和子项版本失效，避免只看整本稿子的更新时间。
- [Crayon 的分岗位竞品卡](https://www.crayon.co/blog/role-based-battlecards)和 [Klue 的竞品提问卡](https://klue.com/blog/competitive-battlecard-101-questions)分别启发了按岗位拆解问题、结合客户情况追问。这里以已审资料和当前采购原句为起点，冲突时先约定复测方法。

以上是产品思路参考。下述算法、限制与演练结果只适用于本工程。

## 逐版入口和验收

| 版本 | 从「推演与核查」进入 | 具体实现 | 验收要点与限制 |
|---|---|---|---|
| 2.205.1 | [投标推演](screens/2.205-qualification.png) → 只显示必备缺口 | 将否决项、必备子项、应交文件、未回答的澄清与待重定的原句逐行定位，直达对应编审步骤 | 有待答疑项时暂停估算可覆盖分值。跨项目用户无权读取。参标资格由人认定 |
| 2.205.2 | 投标推演 → 重新试算 | 以截标时刻扣预留，再取与可投入时间的较小值。逐行可改 1–480 分钟。默认复核或编入正文每子项 15 分钟，其余 45 分钟 | 拒绝重复、过期、错包及已完成的工时项。试算不写库，按单人串行估算，不调真实排班 |
| 2.206.1 | 投标推演 → 原文明示分值合计 | 仅取评分行明示且唯一的分值，以百分之一分为单位。相同原句不重复计算，拆出的子项全部完成才算正文覆盖 | 全角数字、小数可识别。每项扣分、多个分值及「分钟」排除。覆盖分值不表示评委打分 |
| 2.206.2 | [投标推演 → 剩余时间优先补](screens/2.206-portfolio.png) | 扣除必备工作，用整数分钟的 0/1 背包求可选项最大分值组合，同分优先用时短 | 合成案例仅剩 60 分钟时，两项各 30 分钟的 8＋7 分优于 60 分钟的 12 分。未排入项仍须说明偏差或补证 |
| 2.207.1 | [应答核对](screens/2.207-numeric.png) → 核对这段 | 按同一子项、指标、单位族与不等号核对原句和应答，提示漏写、可能未达标、额外承诺与方向冲突 | 200 毫秒与 0.2 秒相等，0.25 秒触发提示。工作日不折算自然日。规则未命中仍须人工通读 |
| 2.207.2 | 应答核对 → 跨段口径差异 | 按子项和指标归组，列出不同段落的原值和入口 | 同子项 P95 写成 180 毫秒和 0.25 秒会提示，P99 不混入。不同测试环境仍需人核实 |
| 2.208.1 | [段落修订](screens/2.208-revision.png) → 提交修订并送审 | 记录原因、时间、作者及旧稿摘要，沿用原编审版本。送审后增加签发拦截 | 无变化的重复提交被拒，内部整改理由不进入对外正文。已有签发回执时先处理回执 |
| 2.208.2 | [段落修订 → 保存复核结论](screens/2.208-check.png) | 另一名可复核成员通过或退回。绑定段落、标题、作者、正文、标包版本与子项版次 | 拒绝自审。改写、换作者或依据变更后原结论失效。仅主动送修的段落增加此门槛，原签发核查仍独立执行 |
| 2.209.1 | [竞品应对](screens/2.209-sources.png) → 选择验收子项 → 匹配已审竞品依据 | 先查项目可见、在有效期内且有原句的已审竞品资料，按采购要求与正文、标题、场景的词项交集排序，标题或场景命中加权 | 排除未审和无权资料。仅查前 200 条可见候选，最多展示 12 条、每条 3 段引文。纯同义改写可能漏检 |
| 2.209.2 | 竞品应对 → 待复测 | 仅在主体、产品版本、场景一致时比较数值及「支持／不支持」表达。标出 14 天内到期的材料 | 不跨版本断言矛盾，每条最多展开 4 项分歧，按展示资料和冲突来源中最早到期的时刻清空，最长 15 分钟。两份记录的差异不证明任何一方真伪 |
| 2.210.1 | [竞品应对 → 检查问法](screens/2.210-practice.png) | 销售问业务影响，售前问同条件复测，交付问验收和回退责任。校验具体能力、验证动作、问句、绝对承诺与分歧提示 | 「我们一定能赢」会收到改写建议。关键词练习不属于事实审核，练习内容随切页或超时清空 |
| 2.210.2 | [保存到项目竞品异议](screens/2.210-feedback.png) | 经用户确认，将问题、待补反证、岗位、验收子项指纹和竞品版本保存到当前项目 | 重试仅产生一条记录。改版后旧请求被拒，原问题隐藏、提示重审。不会自动分派任务、改写知识库或对外发送 |

## 一次试算怎么读

合成案例的硬性门槛写明 P95 响应时间不超过 200 毫秒。正文甲写了 0.25 秒，换算后为 250 毫秒，超过要求 50 毫秒。正文乙写了 180 毫秒，这可能是额外承诺。售前先核查测试记录，再决定修订哪一段。演练只修改甲，刻意保留乙。另一人通过甲的复核后，[界面仍提示乙待查](screens/2.207-dark.png)。这两种提示分别处理，人的复核结论不会抹去其他异常。

三项可选内容合计 27 分。若投入 60 分钟，且单独为上传预留 30 分钟，截标前还要至少有 90 分钟才能用满预算。此时按工时可覆盖 15 分。若此时再送修一段必备应答，待复核工作也会占用工时。按默认 15 分钟计，仅余 45 分钟，可选组合降为 8 分。团队可以据此调整分工，并向负责人说明哪几项仍需处理。这是有条件的覆盖测算，合成试验未衡量中标率和人工节省。

![投标推演的工时与可选项组合](screens/2.206-portfolio.png)

## 演练与复跑

截图来自隔离库的虚构标包和竞品材料。[脚本记录](report.json)包含页面检查、宽度与试算结果。可对照 [390 像素窄屏](screens/2.207-mobile.png) 和 [随系统深色显示](screens/2.207-dark.png)。浏览器按售前、项目负责人两个身份实际提交和复核，分别核对请求响应、签发拦截和异议引用。未接入外部模型或客户系统，未运行微信、桌面控制、长稳或真人试点。

本轮联测后端 46 例、前端 8 个文件 37 例及 10 个浏览器检查点通过。最后补入修订复核工时与冲突证据清屏后，复跑本轮后端 22 例、前端 37 例、全部浏览器检查点及局部类型和静态检查均通过。另以固定种子 2162 为 1–10 项可选任务随机生成 1,024 组工时与分值，用穷举验证最优组合。所有组合均达到最大分值，同分时工时最少。

安装仓库前后端测试依赖后，从仓库根目录执行。后端按项目环境选用 Python 3.11 虚拟环境，脚本在临时目录启动自己的服务。

```bash
export WECHAT_AGENT_AUTO_START=false COMMERCIAL_TEAM_MODE=false
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export DATABASE_URL="sqlite:///$(mktemp -d)/presales.sqlite"
(
  cd backend
  .venv311/bin/python -m pytest -q tests/test_commercial_r18_proposals.py \
    tests/test_commercial_r7_sales.py tests/test_commercial_r12_bid.py \
    tests/test_r17_bid_meeting.py tests/test_commercial_r17_publication.py \
    tests/test_commercial_bid_publication.py -k 'not wechat and not weixin'
)
node_modules/.bin/vitest run src/components/commercial/{bid-strategy,r7-sales,bid-meeting,r12-bid,bid-final-check,bid-impact,bid-publication,project-bid}.test.tsx
node scripts/r16_pipeline_ui.mjs --bid-strategy
```

## 维护入口

- [投标试算](../../../backend/app/services/commercial_bid_strategy.py)、[数值与修订](../../../backend/app/services/commercial_bid_quality.py)、[竞品证据](../../../backend/app/services/commercial_bid_compete.py)沿用 [响应编审接口](../../../backend/app/api/commercial_r12_bid.py)。读取用 `brief=strategy` 或 `brief=compete&criterion_id=…`。提交动作分别为 `simulate_bid`、`revise_section`、`review_section`。写请求带上当前编审版、标包版和幂等键。
- [项目异议](../../../backend/app/services/commercial_r7_sales.py)沿用原读写权限，新增可选的 `bid_focus`。旧记录无此字段，沿用原流程。带来源的记录在写入和重新读取时复查来源。
- [编审面板](../../../src/components/commercial/bid-strategy.tsx)、[岗位练习](../../../src/components/commercial/bid-strategy-compete.tsx)、[按子版本编号的后端测试](../../../backend/tests/test_commercial_r18_proposals.py)、[交互测试](../../../src/components/commercial/bid-strategy.test.tsx)、[浏览器断言](../../../scripts/r18_bid_strategy.mjs)。
