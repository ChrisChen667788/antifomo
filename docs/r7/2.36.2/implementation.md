# 2.36.2 商业工作台实施与验收

2026 年 11 月 27 日。已接入登录后的 `/commercial`，供指定开发或试点空间启用。本文链接的截图取自本机生产构建、离线构造的采购项目和隔离登录账号。2.36.1 是默认工作台。2.36.2 是商业工作台里程碑，沿用仓库现有包版本。

## 用同一笔采购走一遍

1. **销售选项目。** 进入“工作队列”，按负责人、跟进日期或团队优先顺序看当前工作。点项目名称进档案；展开“跟进依据”留在原行。来源包号与商机跟进日期分别列示。[队列实机](acceptance/screens/queue-light.png)
2. **售前判断哪个包能办。** 打开“公共服务知识检索平台采购”。02 包缺拟投产品授权书，可以准备首访；01 包有终止公告，可以查决定与历史。点 02 包那一行的引注即可读第 1 版第 5 段，再展开全文。查看证据、登记跟进和签认标包是三种独立操作。[商机档案](acceptance/screens/opportunity-light.png) · [02 包引文](acceptance/screens/lot-evidence.png) · [手机](acceptance/screens/opportunity-mobile.png) · [夜间](acceptance/screens/opportunity-dark.png)
3. **新人带着问题去见客户。** 从 02 包点“准备首访”。销售可问采购经办人认可谁签发授权书，售前可核签发主体、覆盖产品、签章或有效期。两人可以各自改写问题、注明经办人和北京时间期限。保存后有可回查的商机事项；表单校验当前角色、引用修订和重试键。查看另一岗位工作单时保留当前草稿。[销售工作单](acceptance/screens/first-visit-sales.png) · [售前工作单](acceptance/screens/first-visit-sa.png)
4. **公告有更正时回到义务原文。** 在情报雷达从信号打开“核对本版变更事项”，也可在“公告更正”选指定修订。投标截止、开标、纸质保函、技术要求和文件格式单独列出。两项时点的旧值可以不同。没有旧技术条文时写“原值待核”。“依据目录”按当前空间列最近可读公告，支持在本页按标题、发布单位和包号查找。接口至多取近期 100 条信号记录，再归并，目录适用于近期核查。[公告更正](acceptance/screens/radar-correction.png) · [依据目录](acceptance/screens/evidence-directory.png)
5. **交付和服务分别接手。** 交付核对冻结版本、验收目标、单位和实测结果，由另一人复验。服务从工单直接打开履约记录；暂停计时和回访安排单列，缺合同时显示“时限未知”。服务转出续约候选后，可查销售的退回理由或接手结果、打开接手商机再返回工单。[交付复验](acceptance/screens/delivery-verification.png) · [服务回访](acceptance/screens/contract-followup.png) · [续约回执](acceptance/screens/renewal-receipt.png)
6. **负责人解释一个数字。** 进入“岗位成效”，选择观察期和环境，点已配对或用时增加人数，查看具体观察、岗位、商机和带符号的用时差。相同筛选用于导出 CSV。演练中一条负向配对显示“多用 3 分钟”；未配对、失败、放弃可按组查。四岗原有的六张行动卡、竞品异议、项目会审、知识与经验等可从商机分区或“全部工具”进入。[成效钻取](acceptance/screens/outcomes.png) · [历版业务复跑](acceptance/stable-r7.json)

## 按开发计划核对

| 计划项 | 当前可检查的结果 |
|---|---|
| 01　基线与题本 | 保存了 2.36.1 同案回放，销售、售前、交付和服务各有两道任务及观察方法。[基线](acceptance/stable-ux.json) · [题本](acceptance/field-tasks.md) |
| 02　导航、主题和可访问性 | 桌面、手机和系统深色共用五个业务入口。用真实 Chrome 200% 缩放核过 02 包引注和键盘焦点。可访问性树可读表名、四个列名、包号和原文按钮，Esc 从全文回到原引注。可打印的单页 A4 包含准确修订、引文段落与出处。[可访问性实测](acceptance/accessibility.json) · [02 包 A4 样张](acceptance/screens/lot-02-revision.pdf) |
| 03　队列、雷达、档案 | 当前空间的已授权结果先排序，再按每页 25 条显示。账号与空间各自保存枚举筛选和经办标识，浏览器返回恢复当时页码、筛选与焦点。当前页可以展开依据，不需逐行请求。更正从公告或雷达入口直达指定修订。[登录回放](acceptance/workbench.json) |
| 04　原文、首访与分派 | 两个岗位单独登记，后端从商机事项读回。抖动、重试、来源收紧和错误角色写入均有独立断言。跨空间读取被拒绝，旧链接重新打开不返回已撤引文。另有关闭缓存的读取与人工延迟回放。[读取和权限回放](acceptance/workbench.json) · [首访接口测试](../../../backend/tests/test_commercial_workbench_first_visits.py) |
| 05　履约与续约 | 服务回访从 12 月 2 日调整至 12 月 4 日，暂停余额在调整前后相同。另有缺合同工单、不同人复验、销售先退回再接手、打开接手商机再返回工单。[三岗独立回执](acceptance/fulfillment-roles.json) |
| 06　成效与旧入口 | 岗位成效可按角色和配对情况查看组成记录，CSV 保留筛选口径和负用时差。四个账号分别打开 11 个既有工具；候选版也重跑 2.27–2.36 的十项历史办理断言，各断言的深度按项记录。[候选版逐项记录](acceptance/candidate-r7.json) · [旧布局记录](acceptance/stable-r7.json) |
| 07　回归、灰度与岗位观察 | 本地测试覆盖候选、稳定版和 classic 回退，具有按空间启停的独立开关。真人观察与扩大使用的决定待办。R6 回放检查 2.24–2.26；classic 复查撤权面与两种主题。[商业回归](acceptance/regression.json) · [历史现场路径](acceptance/r6-field.json) · [classic](acceptance/classic-roles.json) |

### 读回验收数据

本次商业回归通过 939 项后端、179 项前端和 9 项 Node 测试，ESLint、TypeScript 和 Next.js 生产构建通过。数据库检查包含临时 PostgreSQL 16.15，业务浏览器回放使用独立 SQLite。复跑时另发现知识检索晋级测试把微秒级模拟操作的墙钟波动当成策略差异，已把该测试的计时样本固定，并验证耗时恰好为基准两倍与刚超两倍的两侧行为。产品仍使用真实计时。[商业回归及排除项](acceptance/regression.json) · [前端复核](acceptance/final-client.json) · [检索晋级测试](../../../backend/tests/test_industry_knowledge_retrieval_benchmark.py)

- 1440×900 队列首屏完整显示 10 条。100 行压力样本含 48 个相近中文标题，分四页。从第 2 页进入真实商机后返回，筛选、展开行、页码和键盘焦点一致。30 次选行含前 20 次 A/B 交替，中位数 32 毫秒、p95 为 33 毫秒，错选 0 次，额外 API 请求 0 次。压力回放在登录后替换队列测试数据，保留真实按钮、路由和状态。耗时口径是选行到状态绘制，独立于数据库取数、原文加载和真人识别时间。[队列、选行与返回原始数据](acceptance/workbench.json)
- 从队列商机标题到 02 包第 1 版引文用两次激活，再一次打开全文。给跨包原件读取增加 450 毫秒延迟，检查待加载区没有上一个包的引文；售前切到销售、岗位读回尚未完成时也不能沿用上一个表单提交。[首访和公告变更的单次计时](acceptance/workbench.json)
- 同时扣住四类读取响应测试来源撤权。当前页、后退和重新打开旧链接均通过；另一真实隔离空间的读取和无签认权岗位的写入均返回 403，决定版本保持为 0。曾发现侧阅先清空、表格仍短暂保留条款名，已修正为重新核权时同步清除旧记录，并丢弃迟到结果。[权限实测](acceptance/workbench.json) · [修复位置](../../../src/components/commercial/project-overview.tsx)
- 候选、稳定和 classic 回退有各自的登录回放。岗位成效用同一筛选导出 1 条用时增加记录，CSV 保存 `saved_minutes=-3`。这笔数据来自隔离演练。[候选](acceptance/workbench.json) · [稳定](acceptance/stable-ux.json) · [classic](acceptance/classic-roles.json)

生产环境的大数据服务端分页、跨设备同步个人列配置，以及全部浏览器或读屏软件的适配，均未在本次演练中测量。

## 开通、回退与复跑

在已具备认证、空间成员和团队模式的部署上配置前端构建环境，再构建并重启前端。基础步骤见[团队模式配置](../../r3/quickstart-and-uat.md)。

| 配置或入口 | 生效范围 |
|---|---|
| `NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES` 未设置或空 | 使用现有布局选择规则，现代工作台默认 2.36.1。 |
| `NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES=<空间UUID>,<另一空间UUID>` | 只有原有现代布局白名单允许的登录空间可以进入 2.36.2。隔离回放用 `*` 匹配所有已获准的现代空间。 |
| `/commercial?layout=stable` | 此次登录使用原现代工作台；既有部署若强制 classic，仍按部署设置。 |
| `/commercial?layout=classic` 或构建时 `NEXT_PUBLIC_COMMERCIAL_LAYOUT=classic` | 使用兼容布局。部署回退到 2.36.1 可移除新空间名单后重新构建。灰度开关只决定呈现，读写授权仍由 API 核验。 |

可在浏览器主壳检查 `[data-workbench="2.36.2"]` 确认空间实际命中候选。预览和旧版 HTML 样稿有独立入口；复现本页截图请使用正式登录回放。以下命令在仓库根目录、已安装 Node 22、Chrome、项目 npm 依赖与后端 Python 3.11 虚拟环境时使用。用机上已安装的 PostgreSQL 二进制目录替换最后一个命令中的占位路径。

```sh
R7_BROWSER_BUILD=production R7_BROWSER_SCREENSHOTS="$PWD/docs/r7/2.36.2/acceptance/screens" \
  node scripts/r5_delivery_browser.mjs "$PWD/docs/r7/2.36.2/acceptance/workbench.json" --r7-redesign
node scripts/r5_delivery_browser.mjs "$PWD/docs/r7/2.36.2/acceptance/stable-r7.json" --r7
R7_BROWSER_BUILD=production node scripts/r5_delivery_browser.mjs "$PWD/docs/r7/2.36.2/acceptance/candidate-r7.json" --r7-journeys-redesign
node scripts/r5_delivery_browser.mjs "$PWD/docs/r7/2.36.2/acceptance/r6-field.json" --r6-field
backend/.venv311/bin/python scripts/r6_release_check.py --pg-bin /path/to/postgresql/bin \
  --receipt "$PWD/docs/r7/2.36.2/acceptance/regression.json"
```

浏览器回放在独立临时目录启动应用、API 和 SQLite，使用一次性账号，并将浏览器网络限定在本机。商业回归另起临时 PostgreSQL。工程回执、真人题本和历史原型分别保存。

## 接手开发时从哪里读

| 要排查的情况 | 实现入口 |
|---|---|
| 登错版、返回丢失上下文 | [工作台壳](../../../src/components/commercial/commercial-workspace.tsx)、[空间开关](../../../src/components/commercial/workbench-edition.tsx)、[导航历史](../../../src/components/commercial/workspace-navigation.tsx) |
| 队列看错日期、同名商机或包 | [工作队列](../../../src/components/commercial/compact-work-queue.tsx)、[按包档案](../../../src/components/commercial/lot-dossier.tsx)、[标包与来源](../../../backend/app/services/commercial_r7_radar.py) |
| 更正义务、首访或引用无法回查 | [原件与修订](../../../src/components/commercial/evidence-reader.tsx)、[首访工作单](../../../src/components/commercial/first-visit-sheet.tsx)、[首访回归](../../../backend/tests/test_commercial_workbench_first_visits.py) |
| 履约、回访或续约衔接 | [办理页面](../../../src/components/commercial/r7-service-panel.tsx)、[履约服务](../../../backend/app/services/commercial_r7_service.py)、[三岗回放](../../../scripts/r7_redesign_fulfillment.mjs) |
| 成效分母或导出不一致 | [成效页](../../../src/components/commercial/r7-outcomes.tsx)、[成效 API](../../../backend/app/api/commercial_r7_outcomes.py)、[过滤与导出回归](../../../backend/tests/test_commercial_r7_outcomes.py) |

## 试点与发布状态

工程与隔离演练完成后，由销售新人 4 位、售前新人 4 位、交付与服务各 1 位参加独立办理。题本已冻结，分别记录找对包、查对修订、问题是否适合岗位、办理时间、是否求助、是否留下经办事项。主管另做成效口径走查。当前没有这些真人观察数据，无法据此判断新人是否普遍上手更快或成交率是否提升。微信公众号与桌面鼠标测试按要求跳过，连续 24 小时验收继续延期。本轮交付在本地工程分支，扩围和公开发布由项目负责人决定。[岗位题本与评分](acceptance/field-tasks.md) · [原版任务及通过条件](delivery.md) · [后续迭代顺序](../iteration-plan.md)
