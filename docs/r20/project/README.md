# 商机档案里的工具切换

## 问题

同一商机原有四个分区和 17 个入口。单是「售前与投标」就包含九个入口，新同事要预先知道「售前申请」在「拜访准备与记录」里面。已有工具既有全局目录也有分区折叠列表，不能按工作内容找。原来顶部还把一整串编号放在标题之前，赢单后仍突出首访动作。

## 调研与设计

- [Salesforce Lightning 工作台](https://trailhead.salesforce.com/en/content/learn/modules/lightning-experience-for-salesforce-classic-users/navigate-around)以主记录和关联子项组织上下文。这里保留当前商机，用分区切换处理不同工作。进入新工具时清除原有工单、行动、标包和条款目标，明确点「填写本包首访单」才携带选定标包和条款。
- [Microsoft Power Apps 模型驱动应用导航](https://learn.microsoft.com/en-us/power-apps/user/navigation)把应用、业务分区和常用入口放在不同层级。项目内保留固定四分区，在下面按当前页面、阶段和岗位提供最多三个相邻工作入口。它们只改变导航顺序，不能授予权限。系统不索引私人记录或保存最近访问的客户。
- 参照 [W3C APG 组合框](https://www.w3.org/WAI/ARIA/apg/patterns/combobox/)，输入过程中焦点留在输入框，列表同步标明当前结果。上下键选中，回车跳转，Esc 关闭并返回入口。中文输入法组字过程不会提前提交。Alt+K 避开表单输入、其他弹窗和系统组合键。原有浏览器历史与未保存确认仍由工作台路由管理。未做多平台读屏软件实测。
- 标题上方的返回动作和短编号分列显示。点编号才复制完整 ID，权限不足时可手动选择。工作台继续使用原蓝白和系统深色变量、现有 Fluent 图标，查找框和页面内容对齐。窄屏下分区使用原生选择器，相关工作可横向滚动，主页面保持单列。

## 怎样使用

在重构布局进入「商机档案」，选择一个商机。点击「查找工具」或在表单之外按 Alt+K。名称和常见业务用语匹配只在浏览器内执行。支持多个空格分隔的词、大小写及全角字符。英文别名用于跨语种协作，底层界面仍以中文为主。

| 想办的事 | 可以输入 | 到达的工具 |
| --- | --- | --- |
| 请售前一起核实需求 | 售前申请、联访、presales request | 拜访准备与记录，按「打开联访」查看售前协同 |
| 对照厂商资质与授权 | 授权、资质、tender | 标包资格与投标响应 |
| 分配补件或检查签发 | 补件、签发、RFP | 标包响应编审 |
| 看变更如何影响交付 | 排期、工期、schedule | 交付与服务移交 |
| 检查服务响应 | 首响、SLA、ticket | 工单与回访 |
| 复盘客户价值 | 成本、ROI | 客户成功计划 |

该查找框只返回工具入口。它不搜索合同内容，不代替提交申请、写入数据或作出审批。降为只读时不再用售前申请作为拜访入口的提示。赢单、关闭及常规服务处理时不再突出首访。原稳定布局与经典布局继续保留旧工具目录。

## 复验

[目录和关键词](../../../src/components/commercial/r20-project-catalog.ts) · [界面](../../../src/components/commercial/r20-project-nav.tsx) · [测试用例](../../../src/components/commercial/r20-project.test.tsx) · [无头演练](../../../scripts/r20_project.mjs)

从源码根目录使用 Node 22 与已有 Python 3.11 隔离环境。

~~~sh
export WECHAT_AGENT_AUTO_START=false
npx --no-install vitest run src/components/commercial/{r20-project,project-workspace,project-tools}.test.tsx
node scripts/r16_pipeline_ui.mjs --joint-discovery --project-nav
~~~

本次三个测试文件共 26 项通过。其中新增 9 项，覆盖 17 个入口、角色与阶段排序、键盘选择、输入法、无结果恢复、未保存确认、跨分区清除旧目标、首访携带标包、直接进入联访和复制失败回退。工作台仍由重构开关选择，前端显示与服务端授权独立。

## 当前界面

[五个检查点](report.json)使用临时项目与合成售前身份。1440 像素下从竞品异议查找售前申请，回车到达同一商机的联访入口。随系统切到深色，用 Alt+K 查投标，方向键选择后按 Esc 回到查找入口。随后切至 390 像素，搜索 SLA 并进入同一商机的工单与回访。五次截图时文档宽度均不超过视口。此次不含外部客户、线上应用、真人计时或其他地区操作系统。

![桌面查找商机工具](finder.png)

[联访入口](meeting.png) · [深色查找](finder-dark.png) · [移动联访](meeting-mobile.png) · [移动服务搜索](finder-mobile.png)
