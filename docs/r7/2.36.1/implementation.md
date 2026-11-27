# 商业工作台 2.36.1 实施与验收

2026 年 11 月 27 日。正式入口为登录后的 `/commercial`。本文记录本机工程和隔离账户的验收。2.36.1 是商业工作台里程碑。仓库 npm 包使用项目原有版本编号。设计样稿和原始估算可从[设计规格](delivery.md)回查。

## 一次具体办理

销售打开“今日工作 → 待补证”，点“公共服务知识检索平台采购”。商机概览并列显示 **01 包已终止**、**02 包待补证**。点击“查看条款与证据 → 核对条款原文”，即可查到第 02 包公告第 1 版第 5 段的供应商授权书要求。销售可以把这条要求带进新人首访准备，售前可以在相同包和条款下办理补证。三次激活从队列中的商机标题开始计，另点一次可进入全文与历史修订。[桌面实机](acceptance/screens/opportunity-1440-light.png) · [原条款](acceptance/screens/clause-and-requirement.png) · [夜间全文](acceptance/screens/evidence-1280-dark.png) · [手机商机](acceptance/screens/opportunity-390-light.png) · [手机原文](acceptance/screens/evidence-390-light.png)

同一条款会按岗位给出不同准备材料。遇到厂商或供应商授权书，销售先问采购方认可的签发人、取件责任人与补件时间。售前核对签发与被授权主体、覆盖的项目和产品型号、签章、有效期和复核记录。技术接口条款则追问系统边界和联调验证。问句来自可见的采购条款，是否满足资格仍由有权人员核定。[销售首访](acceptance/screens/sales-first-visit.png) · [售前首访](acceptance/screens/presales-first-visit.png) · [漏问分派记录](acceptance/screens/presales-action.png)

| 岗位 | 在正式页面能完成的事 | 约束 |
|---|---|---|
| 销售 | 从雷达和今日待办进入商机，按包查看缺口，记录客户原问，跟进指派事项 | 证据已失效的竞品答复要重新核实，不能直接用于对客承诺 |
| 售前 | 从资格条款读公告段落、比较可见版本，用同一条款准备首访，找出遗漏并明确下一位经办人 | 硬资格缺证、投标已截止或包已终止时，保留原有服务端推荐限制 |
| 交付 | 从商机“交付与服务”读取被冻结的承诺与检验条件，登记实测，交由另一人复验 | 提交者与复验者由后端独立校验 |
| 服务 | 从服务队列进入指定工单，核查有效合同、暂停原因、回访及续约，再返回原队列 | 合同缺失显示待核，暂停时间和截止按服务端时钟展示 |
| 空间负责人 | 从“空间管理 → 岗位成效”筛选环境、难度和时间，核对配对分母、负节时和费用，导出 CSV，回原商机 | 返回可恢复原筛选、观察条目和键盘焦点，受限空间按角色呈现 |

## 工程改动

| 工作包 | 实现及检查入口 |
|---|---|
| U1 旧版对照 | 从已交接的 2.36 源码包重建本地实例。两个版本使用同样的合成公告、工单和岗位脚本，独立创建临时库。保留[旧商机与标包](acceptance/screens/before-lot-before.png)、[旧工单](acceptance/screens/before-service-team.png)和[旧版登录回执](acceptance/journeys-236.json)。 |
| U2 页面位置 | [工作台](../../../src/components/commercial/commercial-workspace.tsx)用[导航与会话](../../../src/components/commercial/workspace-navigation.tsx)维护浏览器历史。地址只写入白名单视图、分区、工具和对象 UUID。筛选、滚动与焦点存在内存，刷新时重新登录、核对空间并从 API 读取。权限撤回和切空间都会丢弃之前的视图快照。 |
| U3 视觉与控件 | 保留蓝白及系统夜间模式。导航以标签和图形共同说明去向；空间管理默认收起。表单显示缺项、定位第一个问题、阻止重复提交。正文和输入边界分别使用颜色变量。22 类 Fluent 图形随源码按需提供，品牌图形独立维护。与原适配模块按同一编译压缩方法比较，gzip 629 B → 4,969 B，增加 4,340 B。[图标与许可](../../../public/licenses/fluent-system-icons-MIT.txt) |
| U4 今日、雷达与商机 | [今日队列](../../../src/components/commercial/business-panel.tsx)按商机 ID 选中行与摘要；[商机概览](../../../src/components/commercial/project-overview.tsx)从真实资格记录逐包判断。11 个既有工具集中在[四个分区和全部工具](../../../src/components/commercial/project-tools.tsx)。雷达分开收件箱、机会分派、来源运营与关注配置。 |
| U5 证据与新人 | [标包投影](../../../backend/app/services/commercial_r7_radar.py)返回具体包的状态、修订与来源；[阅读器](../../../src/components/commercial/evidence-reader.tsx)按当前授权读取定位段与附件版本；[新人演练](../../../src/components/commercial/project-review.tsx)可携带原商机、包和条款。详情优先给已有材料，在有意登记时展开表单。 |
| U6 交付、服务与成效 | [工单队列](../../../src/components/commercial/service-queue.tsx)保留经办位置，跳转合同履约时沿用原工单；[岗位成效](../../../src/components/commercial/r7-outcomes.tsx)恢复原筛选。按同一隔离工单及报告各往返三轮，默认和回退界面均核对来源撤回后的显示。[工单](acceptance/screens/service-paused-clock.png) · [成效](acceptance/screens/filtered-role-outcomes.png) |
| U7 工程验收 | 非微信商业回归、临时 PostgreSQL、旧版与候选版真实登录、界面性能和三个屏宽的证据均在本目录登记。四岗岗位账户使用合成数据，真人观察需另行组织。[R7 十版办理](acceptance/journeys-2361.json) · [历史业务路径](acceptance/r6-field.json) · [新版权限演练](acceptance/roles-2361.json) · [回退权限演练](acceptance/roles-classic.json) |

## 给接手者的代码入口

- 导航在工作台壳内建立独立于登录凭据的历史记录。查看旧分区映射、URL 参数和丢失对象的返回逻辑时，先读 [ProjectTools](../../../src/components/commercial/project-tools.tsx) 和 [workspace-navigation](../../../src/components/commercial/workspace-navigation.tsx)。新增商机工具要同时接入实际读取权限和分区注册表。
- 核对标包资格时，从 FastAPI 的 [R7 标包服务](../../../backend/app/services/commercial_r7_radar.py) 跟到 [标包工作台](../../../src/components/commercial/r7-radar.tsx)。条款使用商机、标包、修订和段落定位，阅读器每次打开都以当前用户请求可读版本。来源限制变更后还需使父级选择器里的已读列表失效。
- 具体问句按[采购条款类型和角色](../../../backend/app/services/commercial_clause_coaching.py)生成。训练建议和业务签认分别落在[首访辅导](../../../backend/app/services/commercial_meeting_guide.py)、[会审与演练页面](../../../src/components/commercial/project-review.tsx)和原有分派服务。核对一次“准备首访 → 复盘 → 生成待办”的输入、读回与幂等行为，可以运行[四岗位浏览器回放](../../../scripts/r7_access_browser.mjs)。

## 实测结果与适用范围

| 检查 | 结果 |
|---|---|
| 旧入口与新手任务 | 销售、售前、交付、服务四个隔离账号各从界面打开 11 个旧工具，44 次对应的授权读取全部返回 200。售前从 02 包授权书进入演练，记录 3 项遗漏，把其中 1 项指派给经办人。重放同一提交后读回 1 条匹配待办。[四岗与新人验收](acceptance/four-roles.json) |
| 从队列到原文 | 1440×900、1280×800 和 390×844 各走一轮。从待补证列表中的商机标题到 02 包已定位的引文均为 3 次激活，另 1 次展开全文。三轮从点击“核对条款原文”到短引文可见分别为 46、67、62 毫秒。依赖本机环回网络、合成数据与页面缓存；旧版可在三次激活内切到同包资格表，缺少对应的原文侧阅动作。[候选版逐轮数据](acceptance/ux-2361.json) · [旧版同案](acceptance/ux-236.json) |
| 选行与返回 | 两版加载相同的 100 行合成清单。候选版选行 30 次，其中前 20 次交替选择 A/B，摘要或行错位 0 次。生产构建从点击到两个动画帧后读回选中状态，中位数 33 毫秒、p95 为 34 毫秒，目标为 150 毫秒。该项测量在浏览器内扩展了已授权队列响应，与访问数据库和加载原文的耗时分别记录。旧版缺少同义的本地选行动作。另用延迟响应组件回归验证 20 次商机切换，先发的 19 次迟到响应均不能覆盖当前商机。 |
| 键盘、手机和主题 | 纯键盘从今日队列进入正确条款，立即关闭全文也能把焦点归还原按钮。三个宽度整页横向溢出均为 0；390 宽两个分包动作均高 44 CSS px。在 640 CSS px 的可用宽度复核重排。默认和兼容布局均检查浅色与夜间的空队列、撤权界面。工单按钮的普通／选中态实测文字对比度浅色 7.78／5.99、夜间 11.66／6.80。[夜间工单](acceptance/screens/service-team-dark-1280.png) · [夜间空队列](acceptance/screens/service-empty-dark.png) |
| 撤权与旧数据 | 归档版撤回依据并重新读取后，商机画像五个选择器仍有旧引文。修正父页面中留存的来源列表后，当前两种布局重新核对，原问、答复和引文在可见文本、表单值、属性中均为 0。此次验证覆盖重新读取、切回页面和界面清理。远程权限变化在客户端再次向服务端核实后反映到页面。[归档版对照](acceptance/roles-236.json) · [新版对照](acceptance/roles-2361.json) · [兼容布局对照](acceptance/roles-classic.json) |

最终候选源码通过 ESLint、TypeScript 与 Next.js 生产构建。商业回归通过 **934 项后端、166 项前端、9 项 Node 测试**。后端校验包含临时 PostgreSQL 16.15，浏览器办理使用独立 SQLite。旧版 2.36 的十版回放和候选版的十版回放各自保留原始回执。[完整回归及排除项](acceptance/regression.json)

工程验收使用隔离岗位账号。真人环节仍待安排，按原方案需销售、售前新人各 4 位，交付、服务代表各 1 位。验收关注独立定位正确包号和依据、说清待核事项、留下有经办人的下一步。[真人观察条件](delivery.md)

## 启用与回退

1. 在已有团队模式部署上使用正式工作台。新布局默认生效。按空间灰度时，在前端构建环境设置 `NEXT_PUBLIC_COMMERCIAL_PILOT_SPACES` 为获准空间 UUID，用逗号分隔，重建并重启前端。空值表示所有空间使用新布局。
2. 单次回看原布局可打开 `/commercial?layout=classic` 并登录。部署统一回退可在前端构建时设 `NEXT_PUBLIC_COMMERCIAL_LAYOUT=classic` 后重建。两种布局使用同一套后端权限和业务记录，回退无须迁移数据库。审批、推荐和导出仍走受鉴权的原有 API。
3. 本轮没有向 GitHub、ModelScope 或生产环境发布。真实团队办理时间、赢单率、续约增量留给真人试点。原定 2.20／2.21 连续 24 小时试验继续延期，微信公众号与桌面鼠标均未进入测试。

## 复现

使用项目锁定的依赖、Node 22、已装项目依赖的 Python 3.11、Chrome 和本机测试 PostgreSQL 的 bin 目录。商业回归自动建立并回收临时数据库，各个浏览器回放分别创建合成账户、临时 SQLite 和无头 Chrome 配置。截图目录按回放区分。不要将运行中产生的一次性登录凭据复制到交接包。

```sh
backend/.venv311/bin/python scripts/r6_release_check.py --pg-bin "$PG_BIN" --receipt /tmp/af-commercial.json
node scripts/r5_delivery_browser.mjs /tmp/af-r7.json --r7
R7_BROWSER_BUILD=production R7_BROWSER_SCREENSHOTS=/tmp/af-ux-screens node scripts/r5_delivery_browser.mjs /tmp/af-ux.json --r7-ux
node scripts/r5_delivery_browser.mjs /tmp/af-roles.json --r7-roles
node scripts/r5_delivery_browser.mjs /tmp/af-access.json --r7-access
node scripts/r5_delivery_browser.mjs /tmp/af-r6.json --r6-field
```
