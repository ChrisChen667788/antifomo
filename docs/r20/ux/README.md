# 从登录到找到下一项工作

[对照页](../showcase.html) · [本轮记录](report.json) · [基线记录](before/report.json) · [原创插画和提示词](artwork.md)

## 先看差异

| 任务 | 2.243.2 | 2.246.2 | 设计判断 |
| --- | --- | --- | --- |
| 登录团队空间 | [旧入口](before/login.png) | [桌面](login.png)、[深色](login-dark.png)、[窄屏](login-mobile.png) | 用一张原创插画建立识别，表单独立成列。密码显隐、大小写锁定提示和自动填充保留在输入点 |
| 从队列判断先做什么 | [原列表](before/queue.png) | [新版](queue.png)、[深色](queue-dark.png)、[移动](queue-narrow.png) | 负责人、跟进日期、阶段和下一步同屏。临期以文字补充颜色。常用筛选前置，详细条件按需展开 |
| 找到特定项目再返回 | 原先需记住项目名称或滚动 | [两个词筛选](filtered.png) | 在当前可见行内匹配多个词。唯一命中回车进入，浏览器返回保留当前检索，Esc 清空。不向后端发查询，不写入分享链接 |
| 临时跨模块查找 | 侧栏按业务模块浏览 | [搜索入口](launcher.png)、[窄屏导航](drawer.png) | Ctrl 或 Command 加 K 只查可见入口。商机内 Alt 加 K 按任务查找，两个入口各有明确范围。点击左上品牌回到队列，保持当前会话 |

参照[飞书项目表格视图](https://www.feishu.cn/content/1nknz2nf)让查找和筛选靠近表格。参照 [Carbon 数据表](https://v10.carbondesignsystem.com/components/data-table/usage/)把高频单项操作和列表视图分开。借鉴 [IBM 图标规范](https://www.ibm.com/design/language/iconography/ui-icons/usage/)控制图标尺寸和留白。高影响动作仍需进入核对页，没有加入批量签发、转交或自动承诺。

## 如何复验

从 289fc294 的旧版前端与本轮新版分别打开同一套隔离夹具。旧版用于对照登录和列表的视觉、布局。新版另测 10 条可见商机，「今天跟进」剩 1 条，关闭后恢复 10 条。输入“东亭 客服”后 1 条命中，回车进入同一项目，再返回仍为 1 条，Esc 后恢复 10 条。查“工单”转至交付与服务，再点品牌返回。测试没有采集员工操作历史、人工时长、口令或客户数据。队列按北京时间，跨区交接单独显示双方当地时间。合成数据的命中数不可用作真实线索质量或节省时间的估计。

~~~sh
export WECHAT_AGENT_AUTO_START=false
npx --no-install vitest run src/components/commercial/r20-workbench.test.tsx
node scripts/r16_pipeline_ui.mjs --workbench-review
~~~

浏览器只对 1440 和 390 像素视口、所列流程做了复验。后续试用要补齐 200% 缩放、低分屏、键盘和读屏实测，以及长英文、西文姓名、跨班交接缺少原文权限的场景。新版布局的空间需同时满足原有现代布局试点范围和本轮重构开关。强制经典、演示预览或不在试点范围时不显示全部改版能力。

## 使用中断与草稿保护

- 编辑跟进理由时切换依据、翻页、搜索、筛选或刷新，先确认未保存内容。取消后保留现有输入。新增客户、合并主体和接受线索的表单也登记草稿，成功提交后只解除自己的提醒。强制撤权与旧版失效时以移除无权内容为先。切走后不在浏览器存储草稿正文。
- 当空间访问被拒，禁用切换空间直到刷新权限，仍可退出。经典布局切换入口也检查已登记的未保存项。覆盖范围见[局部回归](../../../src/components/commercial/r20-unsaved.test.tsx)和[外壳回归](../../../src/components/commercial/commercial-workspace.test.tsx)。
- 一次并行构建期间，登录插画已出现，首次点显示密码却没有切换。页面绘制完成不能证明事件已绑定。现在服务端返回的输入框和按钮在浏览器接管前禁用。[登录回归](../../../src/components/commercial/r20-login.test.tsx)分别检查初始 HTML、接管后可用性及首次显隐。浏览器演练等控件启用，再核对两次类型变化。
