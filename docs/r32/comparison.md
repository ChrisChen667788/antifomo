# R32 · 商业工作台跨产品同题评审

2026-12-26 核查。比较对象为 Anti-FOMO 商业工作台、Twenty、Frappe CRM 与 Atomic CRM。用同一个业务目标检查入口、上下文保留、核查依据和完成反馈。优先级最高的是 **切走再回来仍能继续工作，以及分清哪些材料尚未核验**。本次没有获得外部完整产品的对等操作数据，不能据此认定达到或超过任何厂商的体验水平。

## 同题补测

在 [Atomic CRM 官方演示与 Anti-FOMO 隔离库](list-comparison.md)分别完成筛选、查看任务和返回清单。两边均保留关键词与筛选后的结果数。下文将这项可操作的结果与功能有限的官网预览分开记录。

## 实际操作与边界

在两个独立的无头 Chromium 上下文，以 1440 × 960 窗口进行只读操作。外站仅开放官网页面与必要静态资源，未登录、填表、提交或采集个人资料。下表记录本次观察，外部预览内容可能变化。

| 同题步骤 | Anti-FOMO 隔离合成库 | [Twenty 官网预览](https://twenty.com/) |
| --- | --- | --- |
| 从一个业务清单缩小范围 | 商机档案输入「园区」，显示 1 条 | All Companies 中的 Filter 是文本元素，未找到所属按钮。点击后 500 毫秒内未观察到可见菜单、对话框或列表框，停止筛选步骤 |
| 切到任务清单，原路返回 | 工作队列显示 6 条，回商机档案仍为「园区」及 1 条 | 侧栏进入 Tasks 后显示 All Tasks，再选 Companies 后显示 All Companies。只证实能切换并返回，未验证筛选是否保留 |

[Twenty 预览侧栏源码](https://github.com/twentyhq/twenty/blob/b2182fd7938659c5678b0affb13f76d403f9684c/packages/twenty-website/src/app-preview/shell/PreviewSidebar.tsx#L203-L230)与完整 CRM 的产品文档适用范围不同。[Frappe 演示入口](https://frappecrm-demo.frappe.cloud/#login)要求登录，核查停在登录页。以下外部产品能力均取自官方文档或指定提交源码，不计作完成试用。未对外部产品进行性能计时、真人效率评分或无障碍认证。

## 四项工作任务

### 1. 销售在周会中切换任务，返回原商机清单

- **参照**　[Twenty 视图与侧栏](https://docs.twenty.com/getting-started/core-concepts/layout)将筛选、排序和可见字段放入视图，允许侧面预览或进入完整记录。Frappe 的[个人视图](https://docs.frappe.io/crm/view)、[共享视图](https://docs.frappe.io/crm/public-view)与[侧栏固定](https://docs.frappe.io/crm/pinned-view)分别解决重用、协作和入口问题。
- **本地核查**　[商机档案](../../src/components/commercial/record-list.tsx)与[工作队列](../../src/components/commercial/compact-work-queue.tsx)支持清除筛选后原位撤销。最近一次清除的快照只供当前视图临时使用，[回归脚本](../../scripts/r32/flow.mjs)覆盖操作后的焦点与失效边界。上表另验了页内往返。
- **建议与验收**　把临时条件与已保存视图区分显示。以销售和同事两个隔离账号复核，临时改动不应静默覆盖共享条件。清除后撤销恢复原条件，输入新条件后旧撤销入口消失，不得覆盖新输入。

### 2. 售前从关键人找到下一位能推进决策的人

- **参照**　[Frappe 商机详情](https://docs.frappe.io/crm/deal)并列活动时间线与联系人等详情，[联系人组件](https://github.com/frappe/crm/blob/033a9e2fec183464ded75f2f28e14ac5aa95ed0c/frontend/src/components/Contacts/DealContactsSection.vue#L63-L74)支持主联系人。[Twenty 数据模型](https://docs.twenty.com/getting-started/core-concepts/data-model)描述公司、人员、商机及自定义关系。
- **本地核查**　[客户决策链](../../src/components/commercial/r22-deals.tsx)按采购角色识别人选和关系路径。[专项检查](../../scripts/r32/visual.mjs)点选路径后检查目标联系人段落获得焦点。主要联系人身份本身不足以证明其决策权限。
- **建议与验收**　同时显示「由谁引荐」「待确认的角色」与信息来源。用一人多岗、关键角色空缺和两跳引荐三组样本测试。键盘往返应读出目标姓名与角色，原筛选不丢失，未知关系不得画作已确认关系。

### 3. 商务将待批承诺交给下一班交付人员

- **参照**　[Frappe 任务](https://docs.frappe.io/crm/task)把责任人、优先级、状态、到期日与线索或商机关联，提供提醒。这里对照的是任务移交，未验证对方的合同授权流程。
- **本地核查**　[商业承诺](../../src/components/commercial/r21-promises.tsx)区分多部门待审、退回与通过，[交接界面](../../src/components/commercial/r20-handoff.tsx)提供交班上下文。本项基于代码走查，未跨组织实际签发。
- **建议与验收**　在交接摘要并列呈现「谁接单」「谁有权批准」「最迟何时回复」。财务通过、法务退回时，即使交付已接单，也应继续显示退回理由与下一责任人。跨时区测试必须能辨认原时区与当地时间。

### 4. 投标负责人从长标书找到缺证条款并交给复核人

- **参照**　Frappe 的[附件列表](https://github.com/frappe/crm/blob/033a9e2fec183464ded75f2f28e14ac5aa95ed0c/frontend/src/components/Activities/AttachmentArea.vue#L1-L49)显示文件名、大小、时间和访问属性，可[另页打开文件](https://github.com/frappe/crm/blob/033a9e2fec183464ded75f2f28e14ac5aa95ed0c/frontend/src/components/Activities/AttachmentArea.vue#L97-L99)。该证据仅覆盖附件层，无法判断其完整产品或插件是否实现条款级核查。
- **本地核查**　[标书证据](../../src/components/commercial/r22-bids.tsx)区分录入行核对与原件清单完整性。[长表样本](../../scripts/r27/detail.mjs)及[按来源下钻](../../scripts/r32/visual.mjs)使用 80 条合成记录，按「服务验收.xlsx」缩至 3 条。此数只描述测试样本。
- **建议与验收**　持续显示当前来源、可见条款数和全部待核数。筛选内 3 条处理完毕、其余来源仍有缺证时，禁止展示全局完成。打开原件后返回原行，分别验证原件失效、无权访问和未获独立复核的反馈。

## 下一轮对照方法

取得获准的完整沙箱后，以相同虚构客户、权限、数据量和完成条件复测。分别记录是否独立完成、是否误改共享内容、能否回到原行、是否正确识别待审批或缺证状态。最后再统计任务耗时与求助次数。只有完成条件相同的样本可以横向比较，入口受阻的场景单列为未验证。
