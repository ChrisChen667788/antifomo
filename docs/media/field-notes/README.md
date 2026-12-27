# 现场图册　从一条采购公告到交付复核

[返回产品首页](../../../README.md) · [稳定版图库](../workbench-2.304/README.md) · [14 个浏览器场景回执](../../acceptance/evidence/browser.json) · [截图校验清单](screens.json)

2026-12-27 本机生产构建。左侧是 Mac 上 Google Chrome 159 的 1440 × 960 桌面窗口，右侧是 Playwright WebKit 的 390 × 844 深色触控模拟。点击任意一幅图可查看原始 PNG。两列不代表跨设备同步。所有操作都在隔离的团队账号下执行。TED 通过服务端请求真实公开接口，其余业务内容使用合成数据。

20 张不同原图来自 10 个业务状态。一次场景能经过多个状态，校验时去除了四份重复帧。没有在图片上重绘产品文字。

## 01　销售运营 · 初筛海外公开采购

同一查询有 47 条匹配，仅读取前三条。注意第三条混合多种分类，先读原文中的标包。[按公告号核对金额与期限](../../acceptance/ted.md)

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-ted.png"><img width="100%" alt="销售运营 · 初筛海外公开采购 · 桌面" src="chromium-ted.png"></a></td>
<td width="24%" valign="top"><a href="webkit-ted.png"><img width="100%" alt="销售运营 · 初筛海外公开采购 · 窄屏模拟" src="webkit-ted.png"></a></td>
</tr>
</table>

## 02　销售 · 记住跟进条件

固定未来 24 小时到期的项目范围。再次打开时恢复时间条件，临时搜索词不会进入固定视图。

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-views.png"><img width="100%" alt="销售 · 记住跟进条件 · 桌面" src="chromium-views.png"></a></td>
<td width="24%" valign="top"><a href="webkit-views.png"><img width="100%" alt="销售 · 记住跟进条件 · 窄屏模拟" src="webkit-views.png"></a></td>
</tr>
</table>

## 03　销售 · 推进客户决策

按参与人、关系和行动分区读项目。拜访前确认内部支持人和正式决策路径。

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-decisions.png"><img width="100%" alt="销售 · 推进客户决策 · 桌面" src="chromium-decisions.png"></a></td>
<td width="24%" valign="top"><a href="webkit-decisions.png"><img width="100%" alt="销售 · 推进客户决策 · 窄屏模拟" src="webkit-decisions.png"></a></td>
</tr>
</table>

## 04　售前 · 交班前先看问题

把仍待答复或需要澄清的要求和已通过的条款分开。下一班能定位待办和出处。

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-handoff.png"><img width="100%" alt="售前 · 交班前先看问题 · 桌面" src="chromium-handoff.png"></a></td>
<td width="24%" valign="top"><a href="webkit-handoff.png"><img width="100%" alt="售前 · 交班前先看问题 · 窄屏模拟" src="webkit-handoff.png"></a></td>
</tr>
</table>

## 05　标务 · 登记原件

这里记录还没有长卷时的办理入口，方便首次使用者理解原件和标包的关系。

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-volumes.png"><img width="100%" alt="标务 · 登记原件 · 桌面" src="chromium-volumes.png"></a></td>
<td width="24%" valign="top"><a href="webkit-volumes.png"><img width="100%" alt="标务 · 登记原件 · 窄屏模拟" src="webkit-volumes.png"></a></td>
</tr>
</table>

## 06　售前 · 按标包逐页复核

演练有两卷、共九页。打开 02 包检查原文位置、责任和复核进度。[600 页持久化验收](../../acceptance/README.md)

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-lot-review.png"><img width="100%" alt="售前 · 按标包逐页复核 · 桌面" src="chromium-lot-review.png"></a></td>
<td width="24%" valign="top"><a href="webkit-lot-review.png"><img width="100%" alt="售前 · 按标包逐页复核 · 窄屏模拟" src="webkit-lot-review.png"></a></td>
</tr>
</table>

## 07　项目经理 · 控制协作范围

经理给三位同事分别限定标包和到期时间。实测销售可见一卷，售前可见两卷。

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-lot-access.png"><img width="100%" alt="项目经理 · 控制协作范围 · 桌面" src="chromium-lot-access.png"></a></td>
<td width="24%" valign="top"><a href="webkit-lot-access.png"><img width="100%" alt="项目经理 · 控制协作范围 · 窄屏模拟" src="webkit-lot-access.png"></a></td>
</tr>
</table>

## 08　资料管理员 · 清点可迁移的引用

按来源与映射状态核查历史证据，遇到冲突时先回到原件。此处开启了隔离演练开关。[七类历史修订验证](../../acceptance/evidence/history-pg.json)

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-mapping.png"><img width="100%" alt="资料管理员 · 清点可迁移的引用 · 桌面" src="chromium-mapping.png"></a></td>
<td width="24%" valign="top"><a href="webkit-mapping.png"><img width="100%" alt="资料管理员 · 清点可迁移的引用 · 窄屏模拟" src="webkit-mapping.png"></a></td>
</tr>
</table>

## 09　复核人 · 找回原句

复核选中原文与摘要，查看同一证据涉及的要求，减少反复翻阅。

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-reader.png"><img width="100%" alt="复核人 · 找回原句 · 桌面" src="chromium-reader.png"></a></td>
<td width="24%" valign="top"><a href="webkit-reader.png"><img width="100%" alt="复核人 · 找回原句 · 窄屏模拟" src="webkit-reader.png"></a></td>
</tr>
</table>

## 10　交付与法务 · 逐句核对承诺

核对范围、价格与验收条件。本次在模型关闭时仍得到四条规则候选，保留独立复核。[三卷真实转换结果](../../acceptance/evidence/office.json)

<table>
<tr>
<td width="76%" valign="top"><a href="chromium-terms.png"><img width="100%" alt="交付与法务 · 逐句核对承诺 · 桌面" src="chromium-terms.png"></a></td>
<td width="24%" valign="top"><a href="webkit-terms.png"><img width="100%" alt="交付与法务 · 逐句核对承诺 · 窄屏模拟" src="webkit-terms.png"></a></td>
</tr>
</table>
