# 销售与售前联访 · 2.230.1–2.235.2

销售在客户现场说「准确率达到九成就能立项」，售前需要知道谁认可这个指标、用哪批样本、如何复测。商机线索里提到的指标、客户实际说过的话和团队内部判断，可信程度不同。联访页把三者放在一起核对。它还回答接下来该约谁、哪位同事能接单、复访时两人分别交出了什么。

进入「商机 → 售前与投标 → 拜访准备与记录 → 打开联访」。从「竞品异议 → 回收异议反馈」也可进入同一份记录。会后新增事实仍在原有「会后记录」填写。切回联访时点「刷新联访」获取最新记录。任务到「六卡与行动」办理。

## 产品取舍

[上一轮竞品练习](../../r18/presales/README.md)已能把有依据的问题留在项目里。原有拜访记录、客户角色登记和双人联访任务也都保留。此前欠缺三步衔接。

- **从角色名单找到下一位该见的人。** [Salesforce 商机联系人角色](https://trailhead.salesforce.com/content/learn/modules/leads_opportunities_lightning_experience/work-your-opportunities)按商机登记参与者。[Gong 商机风险](https://help.gong.io/docs/understanding-gong-deals)关注依赖单一联系人。这里保留原角色名单，再用会谈引荐关系计算断点，区分「有三个人」和「有三条独立联系路径」。
- **先说明为什么要请售前出场。** [GitLab 售前介入规范](https://handbook.gitlab.com/handbook/solutions-architects/rules-of-engagement/)强调先明确业务问题与客户评估条件。[Vivun 的商机策略实践](https://www.vivun.com/blog/a-sellers-guide-to-deal-strategy-and-account-planning)分别看技术适配、利益相关方和商业条件。这里要求引用业务影响，再补成功指标或实施边界，售前可退回申请，也能实查资源冲突。
- **把内部演练带回客户现场。** [Klue 的一线竞争信息回收](https://klue.com/blog/get-started-with-internal-intel-collection)强调从销售经历中追问缺失信息。[GitLab 协同推进计划](https://handbook.gitlab.com/handbook/sales/sales-operating-procedures/facilitate-the-opportunity/)涉及与关键买方约定下一步。本版落在团队内部两项分工和复访原句，不把内部任务完成等同于客户承诺。

以上资料用于产品对照，下面的算法、角色范围与演练结果均为本项目自身设计和验证。

## 十二项开发和验收

| 版本 | 面板与具体任务 | 实现和操作 | 验收与限制 |
|---|---|---|---|
| 2.230.1 | [首访核实](screens/2.230-discovery.png) · 找到值得追问的原句 | 从当前商机情报的来源段落分句，按业务影响、成功指标、决策流程、关键窗口、实施边界五类词项匹配，优先展示未核且有原文的问题 | 按命中的不同关键词数选句，同分用原顺序。无匹配时保留通用问题，不生成原文。跨空间及撤权用户被拒绝 |
| 2.230.2 | 首访核实 · 会后补齐事实 | 选择本项目会后记录的原句和核实维度，保留会谈 ID、版次和记录人。可用另一条原句更新 | 后端逐字校验客户事实，待核问题与自编文本不能引用。更新沿用版本与重试键保护。语义匹配仍由经办人判断 |
| 2.231.1 | [决策链](screens/2.231-chain.png) · 直接接触与引荐 | 查看原有角色登记作为提示。从会谈记录登记岗位代称、职责和引荐人。路径失效可展开原句，说明原因后撤回 | 引荐人必须已登记且与被引荐人同时出现在引文中。拒绝重复与自引荐。撤回限登记人、商机负责人或空间所有者 |
| 2.231.2 | 决策链 · 识别共同依赖 | 从团队直接接触的岗位开始遍历，依次移除一个联系人后重算四类职责能否触达，优先补空白，再补单点 | 撤掉唯一引荐会使依赖它的联系路径失效。新增直接接触后不再依赖上游引荐。岗位代称需要团队统一，不自动归并同义代称 |
| 2.232.1 | [竞争路线](screens/2.232-route.png) · 比较现实替代方案 | 在沿用现状、客户自研、其他厂商中选择一条主要路线。引用已核事实，写出假设及足以推翻它的条件 | 不允许无事实或把推翻条件写成同一句话。每轮只保留当前主要判断，旧版本留在版本记录中 |
| 2.232.2 | 竞争路线 · 找反证 | 再选另一场会谈原句，记录支持、推翻或证据不足的原因，系统复核商机原文版本和所引事实 | 不可用同场会谈自证。已推翻的判断阻止按原路线派工。证据不足仍可建验证任务，不能据此宣称领先 |
| 2.233.1 | [售前协同](screens/2.233-reservation.png) · 说明所需资源 | 引用业务影响及至少一项指标或边界，选另一位在职且可操作的成员、未来开始时间、15–240 分钟与交付物 | 不能自派或重复占用同一项目的有效时段。成员按空间权限验证，岗位名由团队指定，不对接人力或外部日历 |
| 2.233.2 | 售前协同 · 本人接单和冲突检查 | 指定成员接单或退回。接单加工作区写锁，检查同空间其他未关闭商机中此人的已接时段。相关人员可说明原因撤回 | 两项目重叠时拒绝第二单，不返回另一项目详情。相邻时段可排，撤回释放时段。申请本身不占用资源 |
| 2.234.1 | [异议反馈](screens/2.234-feedback.png) · 从练习回收反应 | 选择带可读原句的项目异议，核对版本、场景与限制。将会后事实归为认可、反例或未决，写明下一次需核实的材料 | 必须同时存在可用异议和真实存储的会后原句。仅保留本轮最近一次反馈，不写回产品事实库 |
| 2.234.2 | 异议反馈 · 失效保护 | 重新授权原竞品条目，沿用标包异议的子项版本检查。打开、保存、关联和继续推进时核验原问题版本 | 引用撤回、过期、异议改版时隐藏关联反馈。切后台或到期清空面板，最多保留 15 分钟，重新打开会重新查询 |
| 2.235.1 | [共同下一步](screens/2.235-actions.png) · 确认双人分工 | 售前接单后，由申请人确认两项不同的工作和共同期限，可关联当前反馈。在同一事务写入行动及版本记录 | 重试不重复派工。期限需覆盖协作时段。标题在商机内可见，应使用通用任务描述。证据原句不自动复制进去 |
| 2.235.2 | 共同下一步 · 复访决定 | 从行动台读取双方最新进度。用建单以后新增会谈的原句记录继续、调整或暂缓及原因 | 仅当前商机负责人或行动经办人可复盘。继续要求两项均完成且关联依据仍有效。调整或暂缓不会替代客户确认，也不会自动关闭未完成任务或改变商机阶段 |

## 实际演练

虚构项目「检索服务采购意向」中，运营主管每周需三天人工核对工单。技术团队希望离线检索准确率达到九成，但复测样本未统一。销售从首访记录引出三位参与者，预算和技术两条路径都经过运营主管，采购仍未接触。系统建议下一次请采购岗位参与。撤掉唯一的直接联络路径后，三位均不再计入可触达对象。

![联访中的决策链与引荐依赖](screens/2.231-chain.png)

售前登录后用另一场会谈记录标记证据不足，接下同环境复测。销售从竞品异议回收客户反例，约定确认脱敏样本，再将联系业务主管和核对测试环境分给两位成员。浏览器验证到两项任务成功创建时为止。另在接口测试中办完两项行动，登记新会谈，复盘后验证该轮结束。后者没有用浏览器代替人工办结。

后端联合回归 42 例通过，最终调整时间显示后复跑联访专测 13 例通过。前端 7 个测试文件共 38 例通过，局部 TypeScript、ESLint 与新增 Python 文件的 Ruff 检查均通过。另以种子 22312 生成 1,024 张含 1–6 个对象的关系图，用所有无重复节点的路径交集独立验证单点判断。四类职责的可达对象与单点依赖均与遍历结果一致。

[浏览器检查结果](report.json)另含 [390 像素窄屏](screens/2.231-mobile.png) 和 [系统深色](screens/2.231-dark.png)。测试使用独立数据库、虚构账号、合成公告和会谈记录。未调用外部日历、客户系统或推理服务，未运行公众号、桌面采集和长稳测试。没有真人试用、收入提升或工时节省的测量结果。

## 复跑和维护

在仓库根目录执行以下命令。依赖沿用本仓库的 Python 3.11、Node 22 及本机 Chrome。浏览器脚本会启动独立临时服务并拦截非本地请求。

```bash
export WECHAT_AGENT_AUTO_START=false COMMERCIAL_TEAM_MODE=false
export PENDING_ITEM_RECOVERY_ENABLED=false RESEARCH_JOB_WORKER_ENABLED=false
export DATABASE_URL="sqlite:///$(mktemp -d)/sales.sqlite"
(
  cd backend
  .venv311/bin/python -m pytest -q tests/test_commercial_r19_sales.py \
    tests/test_commercial_r7_sales.py tests/test_commercial_r9_deal.py \
    tests/test_commercial_r18_proposals.py -k 'not wechat and not weixin'
)
node_modules/.bin/vitest run src/components/commercial/{r19-pursuit,r7-sales,project-tools,project-workspace,project-review,first-visit-sheet,bid-strategy}.test.tsx
node scripts/r16_pipeline_ui.mjs --joint-discovery
```

- [前端](../../../src/components/commercial/r19-pursuit.tsx)读取已有会谈、竞品异议和行动记录。两个入口共用 [销售 API](../../../backend/app/api/commercial_r7_sales.py) 下的 `/api/commercial/opportunities/{oid}/sales-development/pursuit` 的 GET 与 POST 方法，最低权限为 reviewer。
- [命令字段](../../../backend/app/schemas/commercial_pursuit.py)区分各动作，写入需携带当前面板版本、情报修订 ID 和幂等键。[服务](../../../backend/app/services/commercial_pursuit.py)使用商机内唯一的 `r19_discovery` 工作记录和现有行动台。每次写入都重新检查项目授权及试点状态。重试后返回当前状态。
- [规则算法](../../../backend/app/services/commercial_pursuit_logic.py)、[接口与算法测试](../../../backend/tests/test_commercial_r19_sales.py)、[交互测试](../../../src/components/commercial/r19-pursuit.test.tsx)、[隔离演练](../../../scripts/r19_sales_ui.mjs)均可单独查阅。
