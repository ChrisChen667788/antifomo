# Anti-FOMO 商业工作台 2.47–2.56

本轮从 2.46.3 继续，在已有商机、标包、POC、冻结范围、工单和项目行动上开发了十个业务版本。默认布局和按空间启用的候选布局均从登录后的 /commercial 进入。包清单沿用 2.9.5，业务版本由功能与验收记录标识。

| 业务版本 | 团队可完成的工作 | 入口与实机 |
|---|---|---|
| 2.47 雷达增量 | 销售保存个人视图基线，重跑时识别新增或修订的信号，确认已读。 | [操作](intake.md) · [实机](acceptance/screens/view-changes.png) |
| 2.48 标包更正 | 售前按包核对更正义务，把具体一项分派给有权限的负责人并给出期限。 | [操作](intake.md) · [实机](acceptance/screens/package-followup.png) |
| 2.49 简报补证 | 把一个待核判断补成有日期和原文依据的判断，逐项比较简报两版的差异。 | [操作](intake.md) · [实机](acceptance/screens/brief-revisions.png) |
| 2.50 客户角色 | 区分决策、使用、采购、技术评审四类角色，标明已核或假设，为缺口派核实任务。 | [操作](deal.md) · [实机](acceptance/screens/deal-role-coverage.png) |
| 2.51 投标测算 | 对照标包原文录入评分项、满分、拟响应及预估得分，显示缺项与分差。得分是本团队估算。 | [操作](deal.md) · [实机](acceptance/screens/deal-scoring.png) |
| 2.52 POC 准入 | 对已复核的 POC 实测设置权重、必过项及门槛，交给独立成员签署推进或整改意见。 | [操作](deal.md) · [实机](acceptance/screens/deal-gate-signature.png) |
| 2.53 交付变更 | 参照冻结条目申请变更，另一位成员退回、批准并注明适用边界，保留每版决定。 | [操作](delivery.md) · [实机](acceptance/screens/scope-amendment.png) |
| 2.54 风险销项 | 登记负责人、期限及风险评分，提交缓解证据，另一位成员核查后退回或关闭。 | [操作](delivery.md) · [实机](acceptance/screens/risk-closure.png) |
| 2.55 服务复发 | 关联同一商机的多个工单，登记观察窗口，记录验证或用新的独立工单举证复发。 | [操作](delivery.md) · [实机](acceptance/screens/service-recurrence.png) |
| 2.56 周会协调 | 经理从跨项目行动清单定位退回、待指派和逾期项，写明负责人、跟进日与决议；接手人在原任务办结。 | [操作](weekly.md) · [实机](acceptance/screens/weekly-triage.png) |

## 本轮实测结果

| 核验项 | 合成项目的实测结果 |
|---|---|
| 雷达与标包 | 确认 1 条新增命中后，未读归零。两个标包中定位到第 02 包，分派到对应落实行动。 |
| 标书与 POC | 第 02 包的具体条款满分 40，拟响应估 32.5 分，差额 7.5 分。准入验证从指定指标的原文实测取值，另一位成员签署结果。 |
| 项目交接 | 同一变更单完成退回、补正和批准；一次高风险从提交证据到退回补证，最后由独立成员销项。 |
| 服务与周会 | 两个工单关联为重复问题，第三张工单举证复发。经理重新分派角色核实行动后，售前从原行动办结，经理读回完成状态。 |

生产构建、TypeScript 和 ESLint 均通过。后端 979 项、前端 201 项、两组 Node 测试共 9 项通过。两套界面各完成 20 项新流程，均记录 0 个页面异常。上一批 2.37–2.46 的 20 项操作也已在默认界面重新执行。[旧流程兼容性回执](acceptance/previous-r8-stable.json)

## 如何验收

- [开发任务和依赖关系](iteration-plan.md)记录二十项交付及其前置对象。[R8](../r8/README.md)提供早期六张行动卡、拜访、简报、交付和续约等功能入口。
- [候选界面回执](acceptance/candidate.json)与[默认界面回执](acceptance/stable.json)分别记录二十项真实登录的操作。截图来自候选界面的合成项目。2.56 的演练从 2.50 新建角色核实任务，销售退回后，经理在周会改派给售前，售前在原任务完成，经理读回同一任务的结果。
- [商业回归回执](acceptance/commercial-regression.json)记录各步退出状态、前后端用例数、构建以及延期范围。浏览器演练使用临时 SQLite 和本机无头 Chrome，商业回归另启临时 PostgreSQL 执行仓库已有数据库用例。
- 真实团队试点和连续 24 小时稳定性验收仍待安排。微信公众号与桌面鼠标测试按要求延期。团队节时、转化率和签单周期需要由真实试点测量。

## 在本机重放

使用项目已有 Node、后端虚拟环境、Chrome、LibreOffice 和 PDF 工具。启动命令从仓库根目录执行。每轮浏览器演练创建并清理临时用户与数据库。替换下面的 PostgreSQL 工具目录以运行全量工程回归。

```sh
R7_BROWSER_BUILD=production node scripts/r5_delivery_browser.mjs /tmp/r9-candidate.json --r9
R9_BROWSER_LAYOUT=stable R7_BROWSER_BUILD=production node scripts/r5_delivery_browser.mjs /tmp/r9-stable.json --r9
backend/.venv311/bin/python scripts/r6_release_check.py --pg-bin /path/to/postgresql/bin --receipt /tmp/r9-regression.json
```

只核对一个业务域时，可在浏览器命令前设置 R9_DOMAIN 为 intake、deal、delivery 或 weekly。设置 R9_BROWSER_SCREENSHOTS 为本地目录可保存实机截图。团队操作请使用[启动指南](../r5/team-quickstart.md)。
